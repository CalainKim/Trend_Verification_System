"""Local inference for the Wisenut/AI Hub 71603 KLUE-BERT checkpoint."""

import hashlib
import pickletools
import re
import sys
from pathlib import Path
from zipfile import ZipFile


CACHE = Path(__file__).resolve().parents[2] / ".work" / "sns_pilot"
MODEL_DIR = CACHE / "aihub_71603"
VOCAB_SHA256 = "aca2e1c1b22e58158b262d8ce417e570beb5d5213ab22011f85b0f70b282ddbb"
CHECKPOINT_SHA256 = "1dd768c1f5d33c871c1301a2ab4a2f01369576b4a8e62c2a28761983158288b5"
META_SHA256 = "001a264cd61ebbb864234750ace4a36708a121f0ef55f9811c3a09c765f5458f"
POLARITIES = {"긍정": "positive", "부정": "negative", "중립": "neutral"}


def label_tables(raw):
    """Read only strings from the three embedded arrays in this exact release."""
    if hashlib.sha256(raw).hexdigest() != META_SHA256:
        raise ValueError("Unsupported AI Hub label metadata")
    tables = []
    for match in re.finditer(rb"\x80\x02cnumpy", raw):
        strings = [value for op, value, _ in pickletools.genops(raw[match.start():])
                   if op.name == "BINUNICODE"]
        tables.append(strings[strings.index("PAD"):])
    if [len(table) for table in tables] != [226, 16, 8]:
        raise ValueError("Unexpected label vocabulary")
    return tables


def decode_crf(torch, emissions, weights, prefix):
    """Viterbi, using the same previous-tag -> next-tag matrix as torchcrf."""
    transitions = weights[prefix + ".transitions"]
    score = weights[prefix + ".start_transitions"] + emissions[0]
    parents = []
    for emission in emissions[1:]:
        score, previous = (score[:, None] + transitions).max(0)
        score = score + emission
        parents.append(previous)
    tag = int((score + weights[prefix + ".end_transitions"]).argmax())
    path = [tag]
    for previous in reversed(parents):
        tag = int(previous[tag])
        path.append(tag)
    return path[::-1]


class OfficialTagger:
    """Review spans only; callers resolve speaker, target and ontology linkage."""

    def __init__(self, model_dir=MODEL_DIR):
        model_dir = Path(model_dir)
        for runtime in (CACHE / "research-runtime", CACHE / "research-torch28"):
            if runtime.is_dir() and str(runtime) not in sys.path:
                sys.path.insert(0, str(runtime))
        import torch
        from transformers import BertConfig, BertModel, BertTokenizer

        vocab = model_dir / "vocab.txt"
        if hashlib.sha256(vocab.read_bytes()).hexdigest() != VOCAB_SHA256:
            raise ValueError("Expected published klue/bert-base vocabulary at 77c8b3d")
        self.tokenizer = BertTokenizer(vocab_file=str(vocab), do_lower_case=False)
        self.torch = torch
        torch.set_num_threads(4)
        with ZipFile(model_dir / "모델소스코드.zip") as archive:
            self.labels = label_tables(archive.read("ckpt/result_model/meta.bin"))
            checkpoint = model_dir / "checkpoint.bin"
            if checkpoint.is_file():
                source = checkpoint.open("rb")
            else:
                from io import BytesIO
                source = BytesIO(archive.read("ckpt/result_model/pytorch_model.bin"))
            with source:
                if hashlib.file_digest(source, "sha256").hexdigest() != CHECKPOINT_SHA256:
                    raise ValueError("Unexpected Wisenut checkpoint")
                source.seek(0)
                weights = torch.load(source, map_location="cpu", weights_only=True)
        self.bert = BertModel(BertConfig(vocab_size=32000)).eval()
        encoder = {k.removeprefix("bert."): v for k, v in weights.items()
                   if k.startswith("bert.") and k != "bert.embeddings.position_ids"}
        self.bert.load_state_dict(encoder, strict=True)
        self.heads = {k: v for k, v in weights.items() if not k.startswith("bert.")}

    def _tag_words(self, wordpieces):
        torch = self.torch
        flat = [self.tokenizer.cls_token_id]
        anchors = []
        for ids in wordpieces:
            anchors.append(len(flat))
            flat.extend(ids)
        flat.append(self.tokenizer.sep_token_id)
        length = len(flat)
        # The released forward() decodes all 512 positions, including padded ones.
        ids = torch.tensor([flat + [self.tokenizer.pad_token_id] * (512 - length)])
        mask = torch.arange(512)[None, :] < length
        heads = []
        with torch.inference_mode():
            hidden = self.bert(input_ids=ids, attention_mask=mask).last_hidden_state[0]
            for labels, linear, crf in zip(self.labels,
                    ("hidden2asptag", "hidden2asp2tag", "hidden2senttag"),
                    ("asp_crf", "asp2_crf", "sent_crf")):
                scores = torch.nn.functional.linear(hidden, self.heads[linear + ".weight"],
                                                    self.heads[linear + ".bias"])
                path = decode_crf(torch, scores, self.heads, crf)
                heads.append([labels[path[i]] for i in anchors])
        return list(zip(*heads))

    def predict(self, text):
        """Return joint fine-aspect/polarity spans with end-exclusive raw offsets."""
        words, pieces, used = [], [], 0
        spans = []

        def flush():
            if not words:
                return
            current = None
            for (start, end), (fine, coarse, sent) in zip(words, self._tag_words(pieces)):
                if fine[:2] not in ("B-", "I-") or sent[2:] not in POLARITIES:
                    current = None
                    continue
                aspect, polarity = fine[2:], POLARITIES[sent[2:]]
                if (current and fine.startswith("I-") and sent.startswith("I-")
                        and (current["aspect"], current["polarity"]) == (aspect, polarity)):
                    current["end"] = end
                else:
                    current = dict(start=start, end=end, aspect=aspect,
                                   coarse_aspect=coarse[2:] if coarse[:2] in ("B-", "I-") else None,
                                   polarity=polarity)
                    spans.append(current)
                current["text"] = text[current["start"]:current["end"]]

        def tokenize_word(start, end):
            ids = self.tokenizer.encode(text[start:end], add_special_tokens=False, verbose=False)
            if len(ids) <= 510:
                if ids:
                    yield (start, end), ids
                return
            # Long, unspaced online text can itself exceed a BERT window.
            # Keep its original offsets and send both halves through the model.
            middle = (start + end) // 2
            yield from tokenize_word(start, middle)
            yield from tokenize_word(middle, end)

        for match in re.finditer(r"\S+", text):
            for bounds, ids in tokenize_word(*match.span()):
                if used + len(ids) > 510:
                    flush()
                    words, pieces, used = [], [], 0
                words.append(bounds)
                pieces.append(ids)
                used += len(ids)
        flush()
        return spans
