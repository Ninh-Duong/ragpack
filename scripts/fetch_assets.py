"""Build-time only: download scanners, vulnerability databases, the embedding model and parsers
into assets/ so that ragpack never downloads anything at run time.

Usage: uv run python scripts/fetch_assets.py [--only gitleaks,osv,osv-db,semgrep-rules,model,parsers]
Pinned versions below; update them deliberately.
"""

import argparse
import io
import platform
import sys
import urllib.request
import zipfile
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
GITLEAKS_VERSION = "8.28.0"
OSV_VERSION = "2.2.3"
OSV_ECOSYSTEMS = ["PyPI", "npm", "Go", "crates.io", "Maven", "NuGet", "RubyGems", "Packagist"]
SEMGREP_RULESETS = ["p/default"]
PARSERS = ["python", "javascript", "typescript", "tsx", "java", "go", "rust", "c", "cpp", "csharp",
           "ruby", "php", "kotlin", "swift", "scala", "bash", "powershell", "html", "css", "sql"]


def fetch(url: str) -> bytes:
    print(f"  GET {url}")
    with urllib.request.urlopen(url, timeout=300) as r:
        return r.read()


def _arch() -> tuple[str, str]:
    system = {"Windows": "windows", "Darwin": "darwin", "Linux": "linux"}[platform.system()]
    machine = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    return system, machine


def gitleaks() -> None:
    system, arch = _arch()
    ext = "zip" if system == "windows" else "tar.gz"
    data = fetch(f"https://github.com/gitleaks/gitleaks/releases/download/v{GITLEAKS_VERSION}/"
                 f"gitleaks_{GITLEAKS_VERSION}_{system}_{arch}.{ext}")
    bin_dir = ASSETS / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    if ext == "zip":
        zipfile.ZipFile(io.BytesIO(data)).extract("gitleaks.exe", bin_dir)
    else:
        import tarfile
        tarfile.open(fileobj=io.BytesIO(data)).extract("gitleaks", bin_dir, filter="data")


def osv() -> None:
    system, arch = _arch()
    arch = "amd64" if arch == "x64" else arch
    suffix = ".exe" if system == "windows" else ""
    data = fetch(f"https://github.com/google/osv-scanner/releases/download/v{OSV_VERSION}/"
                 f"osv-scanner_{system}_{arch}{suffix}")
    target = ASSETS / "bin" / f"osv-scanner{suffix}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    target.chmod(0o755)


def osv_db() -> None:
    # Layout read by osv-scanner --offline-vulnerabilities with OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY.
    for eco in OSV_ECOSYSTEMS:
        target = ASSETS / "osv-db" / "osv-scanner" / eco / "all.zip"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(fetch(f"https://osv-vulnerabilities.storage.googleapis.com/{eco}/all.zip"))


def semgrep_rules() -> None:
    target = ASSETS / "semgrep-rules"
    target.mkdir(parents=True, exist_ok=True)
    for ruleset in SEMGREP_RULESETS:
        (target / f"{ruleset.replace('/', '-')}.yml").write_bytes(fetch(f"https://semgrep.dev/c/{ruleset}"))


def model() -> None:
    from fastembed import TextEmbedding

    from ragpack.index import EMBED_MODEL
    TextEmbedding(EMBED_MODEL, cache_dir=str(ASSETS / "models"))
    print(f"  model {EMBED_MODEL} cached")


def parsers() -> None:
    import tree_sitter_language_pack as tslp
    pack = tslp.pack_with_config(tslp.PackConfig(cache_dir=str(ASSETS / "parsers")))
    pack.download(PARSERS)
    print(f"  parsers: {', '.join(sorted(pack.downloaded_languages()))}")


STEPS = {"gitleaks": gitleaks, "osv": osv, "osv-db": osv_db, "semgrep-rules": semgrep_rules,
         "model": model, "parsers": parsers}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", help="comma-separated steps: " + ",".join(STEPS))
    steps = (ap.parse_args().only or ",".join(STEPS)).split(",")
    failed = []
    for name in steps:
        print(f"[{name}]")
        try:
            STEPS[name]()
        except Exception as e:  # noqa: BLE001 - report every failed asset, keep going
            print(f"  FAILED: {e}")
            failed.append(name)
    print("done" if not failed else f"failed: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
