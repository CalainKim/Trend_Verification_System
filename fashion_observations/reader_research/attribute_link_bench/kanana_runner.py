"""Run frozen Korean garment–feature candidates through the cached Kanana model."""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from time import perf_counter

HERE = Path(__file__).resolve().parent
CACHE = HERE.parents[1] / ".work" / "sns_pilot"
MODEL_ID = "kakaocorp/kanana-1.5-2.1b-instruct-2505"
REVISION = "7df4bc35ccd610e451809d7106e1c3cf82bfd44c"
INSTRUCTION = (
    "한국어 패션 글을 읽고 제시한 한 쌍의 품목과 특징에 대해 판단하세요. "
    "글쓴이 본인이 바로 그 옷의 바로 그 특징을 직접 좋게 평가했다는 근거가 있으면 Yes, "
    "그 밖에는 No입니다. 옷 이름에 특징이 들어간 것만으로는 호평이 아닙니다. "
    "다른 품목이나 다른 특징에 대한 평, 착장 전체에 대한 평, 타인의 말, 질문, 계획, "
    "부정과 근거 부족은 No입니다. 답은 영어 Yes 또는 No 한 단어입니다."
)


def run(cases_path, model_dir, threads):
    # The shared project runtime contains the CPU versions used by the earlier pilot.
    sys.path[:0] = [str(CACHE / "research-torch28"), str(CACHE / "research-runtime")]
    import torch
    import transformers
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.set_num_threads(threads)
    data = cases_path.read_bytes()
    cases = [json.loads(line) for line in data.decode("utf-8-sig").splitlines() if line.strip()]
    start = perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(
        model_dir, local_files_only=True, dtype=torch.float32
    ).eval()
    load_s = perf_counter() - start
    labels = [tokenizer.encode(s, add_special_tokens=False) for s in ("No", "Yes")]
    if any(len(t) != 1 for t in labels):
        raise ValueError("The benchmark needs one-token No and Yes answers.")
    tokens = [t[0] for t in labels]
    rows = []
    with torch.inference_mode():
        for case in cases:
            start = perf_counter()
            links, choices = [], []
            for candidate in case["candidates"]:
                question = (f"원문: {case['text']}\n"
                            f"확인할 품목: {candidate['item']}\n확인할 특징: {candidate['feature']}\n"
                            "글쓴이가 이 품목의 이 특징을 직접 좋게 평가했습니까?")
                prompt = tokenizer.apply_chat_template(
                    [{"role": "system", "content": INSTRUCTION}, {"role": "user", "content": question}],
                    tokenize=False, add_generation_prompt=True,
                )
                encoded = tokenizer(prompt, return_tensors="pt", add_special_tokens=False)
                logits = model(**encoded, use_cache=False).logits[0, -1, tokens]
                answer = logits.argmax().item()
                link = [candidate["item_id"], candidate["feature_id"]]
                if answer == 1:
                    links.append(link)
                choices.append({"link": link, "answer": ["No", "Yes"][answer],
                                "yes_minus_no_logit": round((logits[1] - logits[0]).item(), 4)})
            rows.append({"id": case["id"], "links": links, "seconds": round(perf_counter() - start, 4),
                         "choices": choices})
            print(f"{len(rows)}/{len(cases)} {case['id']}", flush=True)
    return {"model": MODEL_ID, "revision": REVISION, "method": "independent one-token No/Yes; argmax",
            "prompt": INSTRUCTION, "device": "CPU float32", "threads": threads, "torch": torch.__version__,
            "transformers": transformers.__version__, "load_s": round(load_s, 4),
            "input_sha256": hashlib.sha256(data).hexdigest(), "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=HERE / "cases.jsonl")
    parser.add_argument("--out", type=Path, default=HERE / "results_kanana.json")
    parser.add_argument("--model-dir", type=Path, default=CACHE / "research-kanana")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.threads <= 0:
        parser.error("--threads must be positive")
    report = run(args.cases, args.model_dir, args.threads)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=args.out.parent,
                                     delete=False, newline="\n") as pending:
        json.dump(report, pending, ensure_ascii=False, indent=2)
        pending.write("\n")
    Path(pending.name).replace(args.out)


if __name__ == "__main__":
    main()
