# PyInstaller one-folder build of the ragpack sidecar.
# Build from the repository root:  uv sync --extra claude && uv run pyinstaller packaging/ragpack.spec --noconfirm
# Output: dist/ragpack/ragpack.exe (+ _internal/), bundled by the Tauri installer as a resource.
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []
for pkg in ("ragpack", "tree_sitter_language_pack", "fastembed", "onnxruntime", "tokenizers", "mcp", "keyring", "anthropic"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:  # optional package (anthropic) not installed
        continue
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ["../src/ragpack/__main__.py"],
    pathex=["../src"],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "onnx"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ragpack", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="ragpack")
