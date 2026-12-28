"""Build-time only: download scanners, vulnerability databases, the embedding model and parsers
into assets/ so that ragpack never downloads anything at run time.

Usage: uv run python scripts/fetch_assets.py [--only gitleaks,osv,osv-db,semgrep-rules,model,parsers]
Pinned versions below; update them deliberately.
"""

import argparse
import io
import platform
import shutil
import sys
import tempfile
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


def _as_fp32(source: Path, target: Path) -> None:
    """The published model has FP16 weights, which onnxruntime cannot quantize."""
    import onnx
    from onnx import TensorProto, numpy_helper

    def convert(tensor) -> None:
        if tensor.data_type == TensorProto.FLOAT16:
            tensor.CopyFrom(numpy_helper.from_array(numpy_helper.to_array(tensor).astype("float32"), tensor.name))

    m = onnx.load(str(source))
    for tensor in m.graph.initializer:
        convert(tensor)
    for node in m.graph.node:
        for a in node.attribute:
            if node.op_type == "Cast" and a.name == "to" and a.i == TensorProto.FLOAT16:
                a.i = TensorProto.FLOAT
            elif a.type == onnx.AttributeProto.TENSOR:
                convert(a.t)
    for value in [*m.graph.input, *m.graph.output]:
        if value.type.tensor_type.elem_type == TensorProto.FLOAT16:
            value.type.tensor_type.elem_type = TensorProto.FLOAT
    del m.graph.value_info[:]
    onnx.save(m, str(target))


def model() -> None:
    """INT8 copy of the embedding model: about twice as fast on a CPU, with the same search quality."""
    from fastembed import TextEmbedding
    from onnx import TensorProto
    from onnxruntime.quantization import QuantType, quantize_dynamic

    from ragpack.index import EMBED_MODEL, MODEL_FOLDER
    target = ASSETS / "models" / MODEL_FOLDER
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        TextEmbedding(EMBED_MODEL, cache_dir=tmp)
        source = next(Path(tmp).rglob("model_optimized.onnx"))
        made = Path(tmp) / "int8"
        shutil.copytree(source.parent, made, ignore=shutil.ignore_patterns("*.onnx"))
        _as_fp32(source, Path(tmp) / "fp32.onnx")
        quantize_dynamic(Path(tmp) / "fp32.onnx", made / source.name, weight_type=QuantType.QInt8,
                         extra_options={"DefaultTensorType": TensorProto.FLOAT})
        list(TextEmbedding(EMBED_MODEL, specific_model_path=str(made), cache_dir=tmp).embed(["test"]))  # it must load
        if (ASSETS / "models").exists():
            shutil.rmtree(ASSETS / "models")  # also the model of an earlier version
        shutil.copytree(made, target)
    print(f"  model {MODEL_FOLDER} made")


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
