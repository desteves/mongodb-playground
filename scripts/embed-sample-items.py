#!/usr/bin/env python3
"""Regenerate the `items` embeddings of the prebuilt sample_playground dataset with a real model.

Uses voyage-4-nano (open weights, free, runs locally) at 512 dimensions, so no API key is needed.
Rewrites, in place:
  crates/core/src/example_data.json   items documents, vector index definition, seed probe
  crates/core/src/examples.json       the `prebuilt-vector-search` example

Each item gets a `description` (the text that is embedded) and a root-level `search` object:

  search: {
    embedding:    [512 floats],      # what $vectorSearch reads (path: "search.embedding")
    model:        "voyage-4-nano",
    dimensions:   512,
    output_dtype: "float",           # quantization of the stored vector
    similarity:   "cosine",
    source_field: "description",     # the field the embedding was computed from
    input_type:   "document"
  }

Usage (once):
  python3 -m venv .venv-embed && .venv-embed/bin/pip install sentence-transformers
  .venv-embed/bin/python scripts/embed-sample-items.py
"""
import json
import re
from pathlib import Path

MODEL = "voyageai/voyage-4-nano"
MODEL_NAME = "voyage-4-nano"
DIMS = 512
SOURCE_FIELD = "description"
QUERY_TEXT = "something sweet and juicy to eat"
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "crates/core/src/example_data.json"
EXAMPLES = ROOT / "crates/core/src/examples.json"

DESCRIPTIONS = {
    "red apple": "A crisp, sweet red apple, a juicy fruit eaten fresh from the tree.",
    "green apple": "A tart, crunchy green apple, a fruit that is good for baking and snacking.",
    "banana": "A soft, sweet yellow banana, a tropical fruit with a peel you remove by hand.",
    "cherry": "A small, glossy red cherry, a sweet stone fruit with a pit in the middle.",
    "pear": "A soft, juicy pear with grainy sweet flesh, a fruit that ripens off the tree.",
    "orange": "A round orange citrus fruit with a bright peel and sweet, tangy, juicy segments.",
    "blue car": "A blue passenger car with four wheels and an engine, used for driving on roads.",
    "red car": "A red sports car, a fast road vehicle with four wheels and a petrol engine.",
    "bicycle": "A two-wheeled bicycle that you pedal, a human-powered vehicle for getting around.",
    "bus": "A large bus that carries many passengers along a fixed route in a city.",
    "tractor": "A heavy farm tractor with big rear wheels, a vehicle that pulls ploughs in fields.",
    "scooter": "A small, light scooter with two wheels, a vehicle for short rides through town.",
    "oak tree": "A tall oak tree with a thick trunk and broad leaves, a plant that lives for centuries.",
    "rose": "A rose, a garden plant with fragrant petals and thorny stems.",
    "cactus": "A spiny cactus that stores water in its stem, a plant of dry deserts.",
    "fern": "A green fern with feathery fronds, a shade-loving plant of damp forests.",
}


def compact_number_arrays(text: str) -> str:
    """Put each array of numbers on one line, so 512 floats do not take 512 lines."""
    num = r"-?\d+(?:\.\d+)?(?:e-?\d+)?"
    pat = re.compile(r"\[\s*(" + num + r"(?:\s*,\s*" + num + r")*)\s*\]")
    return pat.sub(lambda m: "[" + re.sub(r"\s*,\s*", ", ", m.group(1)) + "]", text)


def vec(v):
    return [round(float(x), 5) for x in v]


def main():
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(MODEL, trust_remote_code=True, truncate_dim=DIMS)
    data = json.loads(DATA.read_text())
    items = next(c for c in data["collections"] if c["name"] == "items")

    names = [d["name"] for d in items["documents"]]
    missing = [n for n in names if n not in DESCRIPTIONS]
    assert not missing, f"no description for {missing}"
    embs = model.encode_document([DESCRIPTIONS[n] for n in names], normalize_embeddings=True)
    docs = []
    for d, e in zip(items["documents"], embs):
        assert len(e) == DIMS
        docs.append(
            {
                "name": d["name"],
                "kind": d["kind"],
                SOURCE_FIELD: DESCRIPTIONS[d["name"]],
                "search": {
                    "embedding": vec(e),
                    "model": MODEL_NAME,
                    "dimensions": DIMS,
                    "output_dtype": "float",
                    "similarity": "cosine",
                    "source_field": SOURCE_FIELD,
                    "input_type": "document",
                },
            }
        )
    items["documents"] = docs

    q = vec(model.encode_query(QUERY_TEXT, normalize_embeddings=True))
    for f in items["searchIndex"]["definition"]["fields"]:
        if f["type"] == "vector":
            f["path"] = "search.embedding"
            f["numDimensions"] = DIMS
    for stage in items["probe"]:
        stage["$vectorSearch"]["path"] = "search.embedding"
        stage["$vectorSearch"]["queryVector"] = q
    DATA.write_text(compact_number_arrays(json.dumps(data, indent=1, ensure_ascii=False)) + "\n")

    new = (
        "// The vectors were made with voyage-4-nano (open weights, free): https://huggingface.co/voyageai/voyage-4-nano\n"
        f"// queryVector = its {DIMS}-dimension embedding of \"{QUERY_TEXT}\"; the playground does not embed text for you\n"
        'db.items.aggregate([\n  { $vectorSearch: { index: "vector_index", path: "search.embedding", '
        f"queryVector: {json.dumps(q)}, numCandidates: 16, limit: 3 }} }},\n  "
        '{ $project: { _id: 0, name: 1, kind: 1, description: 1, score: { $meta: "vectorSearchScore" } } }\n])'
    )
    text = EXAMPLES.read_text()
    # the script as it stands now, so the step can be run again
    old = next(e for e in json.loads(text) if e["id"] == "prebuilt-vector-search")["script"]
    assert json.dumps(old, ensure_ascii=False) in text, "prebuilt-vector-search script not found"
    EXAMPLES.write_text(text.replace(json.dumps(old, ensure_ascii=False), json.dumps(new, ensure_ascii=False)))
    print(f"embedded {len(docs)} items at {DIMS} dimensions with {MODEL_NAME}")


if __name__ == "__main__":
    main()
