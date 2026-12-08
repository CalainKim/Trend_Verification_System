"""Batch the published BERT/CRF computation without truncating padded CRF paths."""
import re


def paths(torch, emissions, heads, prefix):
    score = heads[prefix + ".start_transitions"] + emissions[:, 0]
    parents = []
    for step in range(1, emissions.shape[1]):
        score, previous = (score[:, :, None] + heads[prefix + ".transitions"][None]).max(1)
        score = score + emissions[:, step]
        parents.append(previous)
    tag = (score + heads[prefix + ".end_transitions"]).argmax(1)
    decoded = [tag]
    for previous in reversed(parents):
        tag = previous.gather(1, tag[:, None]).squeeze(1)
        decoded.append(tag)
    return torch.stack(decoded[::-1], dim=1).tolist()


def predict_many(tagger, texts, batch_size=8):
    torch = tagger.torch
    windows = []
    for document, text in enumerate(texts):
        words, pieces, used = [], [], 0

        def tokenize(start, end):
            tokens = tagger.tokenizer.encode(text[start:end], add_special_tokens=False, verbose=False)
            if len(tokens) <= 510:
                if tokens:
                    yield (start, end), tokens
            else:
                middle = (start + end) // 2
                yield from tokenize(start, middle)
                yield from tokenize(middle, end)

        for match in re.finditer(r"\S+", text):
            for bounds, tokens in tokenize(*match.span()):
                if used + len(tokens) > 510:
                    windows.append((document, words, pieces))
                    words, pieces, used = [], [], 0
                words.append(bounds)
                pieces.append(tokens)
                used += len(tokens)
        if words:
            windows.append((document, words, pieces))
    results = [[] for _ in texts]
    for offset in range(0, len(windows), batch_size):
        batch = windows[offset:offset + batch_size]
        inputs, masks, anchors = [], [], []
        for _, _, pieces in batch:
            flat = [tagger.tokenizer.cls_token_id]
            positions = []
            for tokens in pieces:
                positions.append(len(flat))
                flat.extend(tokens)
            flat.append(tagger.tokenizer.sep_token_id)
            inputs.append(flat + [tagger.tokenizer.pad_token_id] * (512 - len(flat)))
            masks.append([True] * len(flat) + [False] * (512 - len(flat)))
            anchors.append(positions)
        with torch.inference_mode():
            hidden = tagger.bert(input_ids=torch.tensor(inputs), attention_mask=torch.tensor(masks)).last_hidden_state
            outputs = []
            for labels, linear, crf in zip(tagger.labels,
                    ("hidden2asptag", "hidden2asp2tag", "hidden2senttag"),
                    ("asp_crf", "asp2_crf", "sent_crf")):
                scores = torch.nn.functional.linear(hidden, tagger.heads[linear + ".weight"], tagger.heads[linear + ".bias"])
                decoded = paths(torch, scores, tagger.heads, crf)
                outputs.append([[labels[path[i]] for i in positions] for path, positions in zip(decoded, anchors)])
        for index, (document, words, _) in enumerate(batch):
            current = None
            for (start, end), (fine, coarse, sent) in zip(words, zip(*(output[index] for output in outputs))):
                polarities = {"긍정": "positive", "부정": "negative", "중립": "neutral"}
                if fine[:2] not in ("B-", "I-") or sent[2:] not in polarities:
                    current = None
                    continue
                aspect, polarity = fine[2:], polarities[sent[2:]]
                if current and fine.startswith("I-") and sent.startswith("I-") and (current["aspect"], current["polarity"]) == (aspect, polarity):
                    current["end"] = end
                else:
                    current = dict(start=start, end=end, aspect=aspect,
                                   coarse_aspect=coarse[2:] if coarse[:2] in ("B-", "I-") else None, polarity=polarity)
                    results[document].append(current)
                current["text"] = texts[document][current["start"]:current["end"]]
    return results
