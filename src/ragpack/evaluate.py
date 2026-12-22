"""Self-evaluation: check retrieval against evidence, then record judge verdicts."""

import json
from pathlib import Path

from ragpack.index import query


def _paths(citations: list[str]) -> set[str]:
    return {c.split(":")[0] for c in citations}


def eval_check(pack: Path, items: list[dict]) -> list[dict]:
    """items: [{question, answer, evidence: ["path:lines"]}]. Saves a draft report."""
    results = []
    for item in items:
        hits = query(pack, item["question"], k=5)
        retrieved = set().union(*(_paths(h["citations"]) for h in hits)) if hits else set()
        results.append({**item, "retrieved": [h["chunk_id"] for h in hits],
                        "citation_match": bool(retrieved & _paths(item.get("evidence", []))),
                        "judge": None, "context": [h["text"] for h in hits]})
    (pack / "eval").mkdir(exist_ok=True)
    (pack / "eval" / "draft.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    return results


def eval_record(pack: Path, verdicts: list[dict]) -> dict:
    """verdicts: [{index, judge: "supported"|"unsupported"}] for the draft from eval_check."""
    draft = pack / "eval" / "draft.json"
    if not draft.is_file():
        raise FileNotFoundError("run eval_check first")
    items = json.loads(draft.read_text(encoding="utf-8"))
    for v in verdicts:
        if v.get("judge") not in ("supported", "unsupported"):
            raise ValueError("judge must be 'supported' or 'unsupported'")
        items[v["index"]]["judge"] = v["judge"]
    for it in items:
        it.pop("context", None)
    supported = sum(it["citation_match"] and it["judge"] == "supported" for it in items)
    report = {"score": round(supported / len(items), 3) if items else 0.0, "total": len(items),
              "supported": supported, "items": items}
    (pack / "eval" / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return {k: report[k] for k in ("score", "total", "supported")}
