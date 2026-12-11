"""Local, revision-pinned inference on collected Korean fashion originals."""

import os
from pathlib import Path
import sys

RESEARCH = Path(__file__).resolve().parents[1] / "reader_research"
sys.path.insert(0, str(RESEARCH))
from aihub_71603.official_tagger import CACHE, CHECKPOINT_SHA256, OfficialTagger
from attribute_link_bench.kanana_runner import INSTRUCTION, MODEL_ID, REVISION

KANANA_VERSION = MODEL_ID + "@" + REVISION
SENTIMENT_VERSION = "AI-Hub-71603/Wisenut-KLUE-BERT@" + CHECKPOINT_SHA256
TRIAGE = (
    "한국어 원문을 읽고, 글쓴이 또는 화자가 구체적인 옷의 특정 특징을 직접 좋게 평가했는지 "
    "판단하세요. 그런 평가가 하나라도 있으면 Yes, 없으면 No입니다. 의류 목록, 착장 전체에 "
    "대한 칭찬, 질문, 계획, 다른 사람의 평은 No입니다. 영어 Yes 또는 No 한 단어로 답하세요."
)
NEGATIVE_INSTRUCTION = (
    "한국어 패션 원문에서 제시된 품목의 특정 특징에 대한 글쓴이 본인의 직접적인 불만이나 부정 평가가 "
    "있는지 판단하세요. 그 특징이 싫다, 별로다, 불편하다 등 직접 부정 평가를 했을 때만 Yes입니다. "
    "질문, 단순 설명, 상품명, 타인의 말, 다른 품목이나 다른 특징의 평가는 No입니다. "
    "예를 들어 '바지 워싱은 어때요?'는 질문이므로 No입니다. 영어 Yes 또는 No 한 단어로 답하세요."
)
LINK_INSTRUCTION = (
    "한국어 패션 원문에 제시된 품목과 특징의 연결이 실제로 있는지 판단하세요. "
    "그 품목 자체의 특징을 말하거나 상품명에 그 특징이 포함되면 Yes입니다. 호평일 필요는 없습니다. "
    "다른 옷의 특징, 착장 전체의 분위기, 가정만 있는 연결은 No입니다. "
    "별도 품목 문맥은 옷 식별에만 사용하고 없는 특징을 추가하지 마세요. "
    "영어 Yes 또는 No 한 단어로 답하세요."
)


class Models:
    """Keep the two models lazy so ingestion and backfills can run one pass at a time."""

    def __init__(self, threads=None):
        self.threads = min(16, os.cpu_count() or 1) if threads is None else threads
        self.tagger = None
        self.language = None
        self.prefixes = {}

    def sentiment(self, text):
        if self.tagger is None:
            self.tagger = OfficialTagger()
            self.tagger.torch.set_num_threads(min(6, self.threads))
        return self.tagger.predict(text)

    def _load_kanana(self):
        for path in (CACHE / "research-torch28", CACHE / "research-runtime"):
            if str(path) not in sys.path:
                sys.path.insert(0, str(path))
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        torch.set_num_threads(self.threads)
        self.torch = torch
        directory = CACHE / "research-kanana"
        self.tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True)
        self.language = AutoModelForCausalLM.from_pretrained(
            directory, local_files_only=True, dtype=torch.float32
        ).eval()
        labels = [self.tokenizer.encode(word, add_special_tokens=False) for word in ("No", "Yes")]
        if any(len(ids) != 1 for ids in labels):
            raise ValueError("Expected one-token Kanana judgments.")
        self.answer_weights = self.language.get_output_embeddings().weight.detach()[
            [ids[0] for ids in labels]
        ].contiguous()

    def _windows(self, text):
        # Partition long documents without dropping the remainder or cutting a Korean character.
        tokens = self.tokenizer(text, add_special_tokens=False, return_offsets_mapping=True)
        offsets = tokens["offset_mapping"]
        if len(offsets) <= 384:
            yield text
            return
        for start in range(0, len(offsets), 336):
            end = min(start + 384, len(offsets))
            yield text[0 if start == 0 else offsets[start][0]:
                       len(text) if end == len(offsets) else offsets[end - 1][1]]
            if end == len(offsets):
                break

    def _prefix(self, instruction):
        if instruction not in self.prefixes:
            ids = self.tokenizer.apply_chat_template(
                [{"role": "system", "content": instruction}], add_generation_prompt=False
            )
            # Last token can merge with the subsequent user header in some chat templates.
            ids = ids[:-1]
            output = self.language.model(input_ids=self.torch.tensor([ids]), use_cache=True)
            self.prefixes[instruction] = (ids, output.past_key_values.to_legacy_cache())
        return self.prefixes[instruction]

    def _score_group(self, sequences, prefix):
        from transformers import DynamicCache

        torch = self.torch
        n = len(sequences)
        n_prefix = len(prefix[0]) if prefix else 0
        suffixes = [s[n_prefix:] for s in sequences]
        lengths = [len(s) for s in suffixes]
        width = max(lengths)
        ids = torch.full((n, width), self.tokenizer.pad_token_id, dtype=torch.long)
        for row, suffix in enumerate(suffixes):
            ids[row, :len(suffix)] = torch.tensor(suffix)
        mask = torch.arange(width)[None, :] < torch.tensor(lengths)[:, None]
        cache = None
        if prefix:
            mask = torch.cat([torch.ones((n, n_prefix), dtype=torch.bool), mask], dim=1)
            cache = DynamicCache.from_legacy_cache(tuple(
                (key.expand(n, -1, -1, -1), value.expand(n, -1, -1, -1))
                for key, value in prefix[1]
            ))
        encoded = self.language.model(input_ids=ids, attention_mask=mask,
                                      past_key_values=cache, use_cache=bool(prefix))
        last = encoded.last_hidden_state[torch.arange(n), torch.tensor(lengths) - 1]
        logits = torch.nn.functional.linear(last, self.answer_weights)
        return (logits[:, 1] - logits[:, 0]).tolist()

    def kanana(self, tasks):
        """One Yes/No per task. Unknown pairs request generic direct-praise triage."""
        if not tasks:
            return []
        if self.language is None:
            self._load_kanana()
        groups = {}
        margins = [float("-inf")] * len(tasks)
        with self.torch.inference_mode():
            for i, task in enumerate(tasks):
                unknown = task["item"] == task["feature"] == "미확인"
                mode = task.get("mode", "positive")
                instruction = {"negative": NEGATIVE_INSTRUCTION, "link": LINK_INSTRUCTION}.get(mode, TRIAGE if unknown else INSTRUCTION)
                prefix = self._prefix(instruction)
                for window in self._windows(task["text"]):
                    context = task.get("context") or ""
                    detail = f"품목을 식별하기 위한 문맥(호평 근거에서 제외): {context}\n" if context else ""
                    question = detail + f"원문: {window}\n"
                    if task.get("focus"):
                        question += f"이 원문에서 판독할 구절: {task['focus']}\n이 구절에 해당하는 연결과 평가만 판단하세요.\n"
                    if unknown:
                        question += "이 원문에 옷의 구체적인 특징에 대한 직접 호평이 있습니까?"
                    else:
                        question += (f"확인할 품목: {task['item']}\n확인할 특징: {task['feature']}\n"
                                     + {"negative": "글쓴이가 이 품목의 이 특징을 직접 부정적으로 평가했습니까?",
                                      "link": "판독할 구절에서 이 품목 자체에 이 특징이 연결됩니까?"}.get(mode,
                                     "글쓴이가 이 품목의 이 특징을 직접 좋게 평가했습니까?"))
                    ids = self.tokenizer.apply_chat_template(
                        [{"role": "system", "content": instruction}, {"role": "user", "content": question}],
                        add_generation_prompt=True,
                    )
                    if len(ids) > self.language.config.max_position_embeddings:
                        raise ValueError("Kanana task context exceeds its context window.")
                    key = instruction if ids[:len(prefix[0])] == prefix[0] else None
                    groups.setdefault(key, []).append((i, ids))
            for key, entries in groups.items():
                entries.sort(key=lambda entry: len(entry[1]))
                for start in range(0, len(entries), 6):
                    batch = entries[start:start + 6]
                    scores = self._score_group([ids for _, ids in batch], self.prefixes.get(key))
                    for (i, _), score in zip(batch, scores):
                        margins[i] = max(margins[i], score)
        return [{"answer": "Yes" if margin > 0 else "No", "margin": round(margin, 4)}
                for margin in margins]
