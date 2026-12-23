"""Measure scan and query speed on a synthetic repository (offline, standard library only).

    uv run python scripts/bench_scan.py [--files 3000] [--chunks 20000] [--profile standard]

Generates a git repository of a few thousand files (plus a git-ignored build folder) in a temporary
folder, then times: a first scan, a rescan with no change, a rescan after changing one file, and the
p50/p95 latency of in-process queries over a pack padded to --chunks chunks. Set RAGPACK_ASSETS to use
bundled scanners, parsers and the embedding model. Prints one JSON object; nothing is written to the repo.
"""

import argparse
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WORDS = ("parse render load store cache index token query vector budget scan module config client "
         "server request response stream batch merge split filter report").split()


def _python_module(rng: random.Random, n: int) -> str:
    lines = [f'"""Module {n}: {" ".join(rng.sample(WORDS, 5))}."""', "", "import os", ""]
    for c in range(rng.randint(1, 3)):
        lines += [f"class {rng.choice(WORDS).title()}{n}x{c}:", f'    """{" ".join(rng.sample(WORDS, 6))}."""', ""]
        for m in range(rng.randint(2, 6)):
            body = [f"        value = {rng.randint(0, 999)} + len(os.sep)" for _ in range(rng.randint(3, 12))]
            lines += [f"    def {rng.choice(WORDS)}_{m}(self, item):", *body, "        return value", ""]
    for f in range(rng.randint(1, 4)):
        lines += [f"def {rng.choice(WORDS)}_{n}_{f}(x):", f"    return x * {rng.randint(1, 9)}", "", ""]
    return "\n".join(lines)


def generate(root: Path, files: int) -> Path:
    rng = random.Random(0)
    repo = root / "synthetic"
    for i in range(files):
        kind = i % 10
        if kind < 8:
            path, text = f"src/pkg{i % 40}/mod{i}.py", _python_module(rng, i)
        elif kind == 8:
            path, text = f"docs/page{i}.md", f"# Page {i}\n\n" + " ".join(rng.choices(WORDS, k=200)) + "\n"
        else:
            path, text = f"config/c{i}.json", json.dumps({w: rng.randint(0, 99) for w in rng.sample(WORDS, 8)})
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text, encoding="utf-8")
    (repo / "README.md").write_text("# synthetic\n\nA generated repository for timing ragpack.\n", encoding="utf-8")
    (repo / ".gitignore").write_text("build/\n", encoding="utf-8")
    for i in range(files):  # ignored output: never part of a pack, but folder walkers may still read it
        (repo / "build" / f"out{i % 20}").mkdir(parents=True, exist_ok=True)
        (repo / "build" / f"out{i % 20}" / f"gen{i}.js").write_text("var x = 1;\n" * 50, encoding="utf-8")
    git = ["git", "-C", str(repo)]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "-c", "user.name=bench", "-c", "user.email=bench@example.invalid",
                    "commit", "-q", "-m", "init"], check=True)
    return repo


def timed_scan(repo: Path, profile: str) -> dict:
    from ragpack import pack as pk
    t = time.perf_counter()
    summary = pk.scan(repo, profile)
    manifest = pk.load_manifest(Path(summary["pack"]))
    return {"seconds": round(time.perf_counter() - t, 2), "skipped_checks": summary["skipped_checks"],
            "incremental": manifest.get("incremental")}


def pad_pack(pack: Path, target: int, root: Path) -> Path:
    """Copy the pack and repeat its chunks (with varied ids and words) up to `target` chunks."""
    padded = root / "padded"
    shutil.copytree(pack, padded)
    chunks = [json.loads(line) for line in (pack / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    rng, out = random.Random(1), []
    while len(out) < target:
        c = dict(chunks[len(out) % len(chunks)])
        c["id"] = f"{c['id']}~{len(out)}"
        c["text"] += " " + " ".join(rng.choices(WORDS, k=5))
        out.append(c)
    (padded / "chunks.jsonl").write_text("".join(json.dumps(c) + "\n" for c in out), encoding="utf-8")
    if (pack / "vectors.npy").is_file():
        import numpy as np
        v = np.load(pack / "vectors.npy")
        np.save(padded / "vectors.npy", np.resize(v, (target, v.shape[1])).astype("float32"))
    return padded


def time_queries(pack: Path, n: int = 100) -> dict:
    from ragpack import index
    rng = random.Random(2)
    questions = [" ".join(rng.sample(WORDS, 3)) for _ in range(n)]
    t = time.perf_counter()
    index.query(pack, "how is the cache built", 5)
    first = time.perf_counter() - t
    times = []
    for q in questions:
        t = time.perf_counter()
        index.query(pack, q, 5)
        times.append((time.perf_counter() - t) * 1000)
    times.sort()
    return {"first_ms": round(first * 1000), "p50_ms": round(statistics.median(times), 1),
            "p95_ms": round(times[int(0.95 * len(times)) - 1], 1), "queries": n,
            "vector_search": (pack / "vectors.npy").is_file()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", type=int, default=3000)
    ap.add_argument("--chunks", type=int, default=20000)
    ap.add_argument("--profile", default="standard")
    args = ap.parse_args()
    root = Path(tempfile.mkdtemp(prefix="ragpack-bench-"))
    os.environ.setdefault("RAGPACK_HOME", str(root / "home"))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    try:
        repo = generate(root, args.files)
        result = {"files": args.files, "profile": args.profile, "first_scan": timed_scan(repo, args.profile),
                  "rescan_no_change": timed_scan(repo, args.profile)}
        changed = next((repo / "src" / "pkg1").glob("*.py"))
        changed.write_text(changed.read_text(encoding="utf-8") + "\n\ndef added_fn():\n    return 1\n", encoding="utf-8")
        result["rescan_one_change"] = timed_scan(repo, args.profile)
        from ragpack.paths import pack_dir_for
        result["query"] = time_queries(pad_pack(pack_dir_for(repo), args.chunks, root))
        print(json.dumps(result, indent=1))
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
