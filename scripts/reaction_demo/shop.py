"""Build the local shop's catalog and rank scoped SKUs by normalized E5 embeddings."""
import gzip
import json
import os
import sqlite3
import sys
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from common import BUILD, CACHE, CATALOG, EXPORT, ITEMS, ROOT, SCOPES, VOCAB, feature_name

sys.path.insert(0, str(ROOT / "src"))
from trend_pipeline.embeddings import DEFAULT_MODEL, EMBED_DIM

MODEL = BUILD / "models/e5"
REVISION = "d128750597153bb5987e10b1c3493a34e5a4502a"
MODEL_FILE = "model_qint8_avx512_vnni.onnx"
ENCODE_LOCK = threading.RLock()


@lru_cache(maxsize=1)
def encoder():
    sys.path.insert(0, str(CACHE / "runtime"))
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    if (MODEL / "revision.txt").read_text().strip() != REVISION:
        raise RuntimeError("E5 모델 버전을 확인하세요.")
    tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(str(MODEL / MODEL_FILE), sess_options=options,
                                  providers=["CPUExecutionProvider"])
    return np, tokenizer, session


def encode(texts, prefix):
    # The shared tokenizer cannot be borrowed concurrently by threaded requests.
    with ENCODE_LOCK:
        return _encode(texts, prefix)


def _encode(texts, prefix):
    np, tokenizer, session = encoder()
    batch = tokenizer.encode_batch([prefix + text for text in texts])
    mask = np.array([t.attention_mask for t in batch], dtype="int64")
    hidden, = session.run(None, {"input_ids": np.array([t.ids for t in batch], dtype="int64"),
                                 "attention_mask": mask})
    # E5 uses masked mean pooling followed by L2 normalization for cosine search.
    vectors = (hidden * mask[:, :, None].astype("float32")).sum(axis=1)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    assert vectors.shape == (len(texts), EMBED_DIM)
    return vectors


def prepare_model():
    from urllib.request import urlretrieve
    MODEL.mkdir(parents=True, exist_ok=True)
    revision = MODEL / "revision.txt"
    current = revision.is_file() and revision.read_text().strip() == REVISION
    for name in (MODEL_FILE, "tokenizer.json"):
        dest = MODEL / name
        if current and dest.is_file():
            continue
        with tempfile.NamedTemporaryFile(dir=MODEL, delete=False) as temp:
            partial = Path(temp.name)
        try:
            urlretrieve(f"https://huggingface.co/{DEFAULT_MODEL}/resolve/{REVISION}/onnx/{name}", partial)
            os.replace(partial, dest)
        finally:
            partial.unlink(missing_ok=True)
    revision.write_text(REVISION, encoding="ascii")


def build():
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=BUILD, suffix=".sqlite", delete=False) as temp:
        path = Path(temp.name)
    try:
        db = sqlite3.connect(path)
        try:
            db.executescript("""
                CREATE TABLE descriptions(id INTEGER PRIMARY KEY, text TEXT UNIQUE, vector BLOB);
                CREATE TABLE products(sku TEXT PRIMARY KEY, name TEXT, item TEXT, family TEXT,
                    url TEXT, claims TEXT, description INTEGER REFERENCES descriptions);
                CREATE INDEX product_item ON products(item, description);
                CREATE INDEX product_family ON products(family, description);
                CREATE TABLE model(name TEXT, revision TEXT);
            """)
            db.execute("INSERT INTO model VALUES (?,?)", (DEFAULT_MODEL, REVISION))
            descriptions = {}
            with gzip.open(EXPORT / "products.jsonl.gz", "rt", encoding="utf8") as source:
                for row in map(json.loads, source):
                    item = row.get("item")
                    if row.get("status") != "confirmed" or item not in ITEMS:
                        continue
                    claims = {c["value"]: c["quote"] for c in row.get("claims", [])
                              if c.get("value") in VOCAB and c.get("quote")}
                    # Products sharing exactly the same confirmed features share a vector.
                    description = " ".join([ITEMS[item], *(feature_name(k) for k in sorted(claims))])
                    if description not in descriptions:
                        descriptions[description] = db.execute("INSERT INTO descriptions(text) VALUES (?)",
                                                               (description,)).lastrowid
                    db.execute("INSERT INTO products VALUES (?,?,?,?,?,?,?)",
                               (row["platform"] + "/" + str(row["product_id"]), row["name"], item,
                                item.partition(".")[0], row["url"], json.dumps(claims, ensure_ascii=False),
                                descriptions[description]))
            ordered = sorted(descriptions, key=len)
            for i in range(0, len(ordered), 32):
                batch = ordered[i:i + 32]
                vectors = encode(batch, "passage: ")
                db.executemany("UPDATE descriptions SET vector=? WHERE id=?",
                               [(vec.tobytes(), descriptions[t]) for t, vec in zip(batch, vectors)])
                if i % 1024 == 0:
                    print(f"E5 {i}/{len(ordered)}", flush=True)
            db.commit()
            print("Indexed", db.execute("SELECT count(*) FROM products").fetchone()[0], flush=True)
        finally:
            db.close()
        os.replace(path, CATALOG)
    finally:
        path.unlink(missing_ok=True)


def search(scope, feature, terms):
    """Compatibility entry point: the selected feature is a required condition."""
    return search_conditions(scope, [feature], [], [], terms)["products"]


def search_conditions(scope, requiredFeatures, optionalFeatures, excludedFeatures, terms):
    if not CATALOG.is_file():
        raise RuntimeError("상품 색인을 먼저 준비하세요.")
    from common import features
    if scope not in SCOPES or any(f not in features(scope) for f in requiredFeatures + optionalFeatures + excludedFeatures):
        raise ValueError("품목과 특징을 확인하세요.")
    field = "item" if scope in ITEMS else "family"
    with sqlite3.connect(CATALOG.as_uri() + "?mode=ro", uri=True) as db:
        if db.execute("SELECT name,revision FROM model").fetchone() != (DEFAULT_MODEL, REVISION):
            raise RuntimeError("상품 색인을 다시 생성하세요.")
        rows = db.execute(f"SELECT sku,name,url,claims,description,item FROM products WHERE {field}=?", (scope,)).fetchall()
        eligible = []
        missing_required, excluded_count = 0, 0
        for row in rows:
            claims = json.loads(row[3])
            applicable = features(row[5])
            if any(not claims.get(f) or f not in applicable for f in requiredFeatures):
                missing_required += 1
                continue
            if any(claims.get(f) for f in excludedFeatures):
                excluded_count += 1
                continue
            eligible.append((row, claims))
        query = " ".join([SCOPES[scope], *(feature_name(f) for f in requiredFeatures + optionalFeatures),
                          *dict.fromkeys(terms)])
        summary = dict(scopeProducts=len(rows), eligibleProducts=len(eligible),
                       missingRequiredProducts=missing_required, excludedProducts=excluded_count, query=query)
        if not eligible:
            return dict(products=[], status="no_products_in_scope" if not rows else "no_matching_products", **summary)
        needed = {r[0][4] for r in eligible}
        descriptions = [(i, v) for i, v in db.execute("SELECT id,vector FROM descriptions ORDER BY id") if i in needed]
        if {d[0] for d in descriptions} != needed or any(not isinstance(v, bytes) or len(v) != EMBED_DIM * 4 for _, v in descriptions):
            raise RuntimeError("상품 벡터의 크기 또는 누락을 확인하세요. 색인을 다시 생성하세요.")
        np, _, _ = encoder()
        vector = encode([query], "query: ")[0]
        matrix = np.frombuffer(b"".join(v for _, v in descriptions), dtype="float32").reshape(-1, EMBED_DIM)
        if not np.isfinite(matrix).all() or not np.allclose(np.linalg.norm(matrix, axis=1), 1, atol=0.005):
            raise RuntimeError("상품 벡터의 정규화 또는 손상을 확인하세요.")
        scores = {d[0]: float(score) for d, score in zip(descriptions, matrix @ vector)}
        import heapq
        top = heapq.nsmallest(5, eligible, key=lambda r: (-scores[r[0][4]], r[0][0]))
        result = []
        for (sku, name, url, raw, desc, item), claims in top:
            applicable = features(item)
            matched = [dict(id=f, label=feature_name(f), quote=claims[f], required=f in requiredFeatures)
                       for f in requiredFeatures + optionalFeatures if claims.get(f) and f in applicable]
            missing = [dict(id=f, label=feature_name(f), reason="상품 설명에서 보조 특징의 근거를 확인하지 못했습니다.")
                       for f in optionalFeatures if not claims.get(f) or f not in applicable]
            feature = next(iter(requiredFeatures), "")
            result.append(dict(sku=sku, name=name, url=url, item=item, score=scores[desc],
                               quote=claims.get(feature, ""), featureMatched=bool(feature and feature in claims),
                               matchedFeatures=matched, missingFeatures=missing,
                               exclusionChecks=[dict(id=f, label=feature_name(f), status="not_mentioned",
                                                     reason="상품 설명에 기록되지 않았으며 실제 부재를 보증하지 않습니다.") for f in excludedFeatures]))
        return dict(products=result, status="matched", **summary)


def catalog_status():
    """Read the actual local index counts used by the presentation."""
    with sqlite3.connect(CATALOG.as_uri() + "?mode=ro", uri=True) as db:
        model = db.execute("SELECT name,revision FROM model").fetchone()
        if model != (DEFAULT_MODEL, REVISION):
            raise RuntimeError("상품 색인을 다시 생성하세요.")
        return dict(products=db.execute("SELECT count(*) FROM products").fetchone()[0],
                    vectors=db.execute("SELECT count(*) FROM descriptions WHERE vector IS NOT NULL").fetchone()[0],
                    scopes=dict(db.execute("SELECT item,count(*) FROM products GROUP BY item")),
                    groups=dict(db.execute("SELECT family,count(*) FROM products GROUP BY family")),
                    model=model[0], revision=model[1], dimensions=EMBED_DIM)


if __name__ == "__main__":
    prepare_model()
    build()
