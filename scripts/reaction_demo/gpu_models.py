"""Run the existing, pinned local readers on CUDA without changing their prompts."""
import os
import sys

from common import ROOT
from original_models import Models, CACHE, OfficialTagger

RUNTIME = ROOT / "build/cuda-runtime"


class GPUModels(Models):
    def __init__(self, threads=6, sentiment_only=False):
        super().__init__(threads)
        for path in (CACHE / "research-runtime", RUNTIME):
            sys.path.insert(0, str(path))
        import torch
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA GPU를 사용할 수 없습니다.")
        self.torch = torch
        self.sentiment_only = sentiment_only
        torch.set_num_threads(threads)
        self.quantization = os.environ.get("REACTION_CUDA_QUANTIZATION", "float16")
        self.batch_size = 6 if self.quantization == "int8" else 2
        self.execution = dict(device=torch.cuda.get_device_name(0), torch=torch.__version__,
                              kanana_dtype=None if sentiment_only else self.quantization, sentiment_dtype="float32",
                              sentiment_device="cuda" if sentiment_only or self.quantization == "int8" else "cpu")

    def sentiment(self, text):
        if self.tagger is None:
            self.tagger = OfficialTagger()
            self.tagger.torch.set_num_threads(self.threads)
            if self.sentiment_only or self.quantization == "int8":
                torch = self.torch
                class CUDAEncoder(torch.nn.Module):
                    def __init__(self, encoder):
                        super().__init__()
                        self.encoder = encoder.to("cuda")

                    def forward(self, **inputs):
                        result = self.encoder(**{k: v.to("cuda") for k, v in inputs.items()})
                        # Keep the published CRF and full 512-position decoding unchanged.
                        result.last_hidden_state = result.last_hidden_state.cpu()
                        return result
                self.tagger.bert = CUDAEncoder(self.tagger.bert)
        return self.tagger.predict(text)

    def _load_kanana(self):
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
        torch = self.torch
        directory = CACHE / "research-kanana"
        self.tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True)
        options = dict(quantization_config=BitsAndBytesConfig(load_in_8bit=True), device_map={"": 0}) if self.quantization == "int8" else {}
        self.language = AutoModelForCausalLM.from_pretrained(
            directory, local_files_only=True, dtype=torch.float16,
            attn_implementation="sdpa", **options
        ).eval()
        if not options:
            self.language.to("cuda")
        labels = [self.tokenizer.encode(word, add_special_tokens=False) for word in ("No", "Yes")]
        if any(len(ids) != 1 for ids in labels):
            raise ValueError("Expected one-token Kanana judgments.")
        self.answer_weights = self.language.get_output_embeddings().weight.detach()[
            [ids[0] for ids in labels]
        ].contiguous()

    def sentiment_many(self, texts):
        from batched_tagger import predict_many
        if self.tagger is None:
            self.sentiment("")
        return predict_many(self.tagger, texts)

    def _prefix(self, instruction):
        if instruction not in self.prefixes:
            ids = self.tokenizer.apply_chat_template(
                [{"role": "system", "content": instruction}], add_generation_prompt=False
            )[:-1]
            output = self.language.model(input_ids=self.torch.tensor([ids], device="cuda"), use_cache=True)
            self.prefixes[instruction] = (ids, output.past_key_values.to_legacy_cache())
        return self.prefixes[instruction]

    def _score_group(self, sequences, prefix):
        # Limit activation memory on the presentation PC's 6 GB RTX 2060.
        if len(sequences) > self.batch_size:
            return [score for start in range(0, len(sequences), self.batch_size)
                    for score in self._score_group(sequences[start:start + self.batch_size], prefix)]
        from transformers import DynamicCache
        torch = self.torch
        n = len(sequences)
        n_prefix = len(prefix[0]) if prefix else 0
        suffixes = [s[n_prefix:] for s in sequences]
        lengths = torch.tensor([len(s) for s in suffixes], device="cuda")
        width = max(map(len, suffixes))
        ids = torch.full((n, width), self.tokenizer.pad_token_id, dtype=torch.long, device="cuda")
        for row, suffix in enumerate(suffixes):
            ids[row, :len(suffix)] = torch.tensor(suffix, device="cuda")
        mask = torch.arange(width, device="cuda")[None, :] < lengths[:, None]
        cache = None
        if prefix:
            mask = torch.cat([torch.ones((n, n_prefix), dtype=torch.bool, device="cuda"), mask], dim=1)
            cache = DynamicCache.from_legacy_cache(tuple(
                (key.expand(n, -1, -1, -1), value.expand(n, -1, -1, -1))
                for key, value in prefix[1]
            ))
        encoded = self.language.model(input_ids=ids, attention_mask=mask,
                                      past_key_values=cache, use_cache=bool(prefix))
        last = encoded.last_hidden_state[torch.arange(n, device="cuda"), lengths - 1]
        logits = torch.nn.functional.linear(last, self.answer_weights).float()
        margins = logits[:, 1] - logits[:, 0]
        if not torch.isfinite(margins).all():
            raise ValueError("GPU 모델 출력에 유효하지 않은 값이 있습니다.")
        return margins.tolist()

    def kanana(self, tasks):
        return [{**result, "execution": self.execution} for result in super().kanana(tasks)]


def create_models(threads, device="auto", sentiment_only=False):
    if device == "cuda" or (device == "auto" and (RUNTIME / "torch").is_dir()):
        return GPUModels(threads, sentiment_only=sentiment_only)
    return Models(threads=threads)
