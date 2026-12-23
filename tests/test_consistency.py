import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from ragpack import jsonio


def test_update_json_from_threads_keeps_every_update(tmp_path):
    target = tmp_path / "data.json"
    jsonio.write_json(target, {"n": []})

    def add(i):
        jsonio.update_json(target, lambda d: {"n": [*d["n"], i]})

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(add, range(40)))
    assert sorted(json.loads(target.read_text(encoding="utf-8"))["n"]) == list(range(40))


def test_update_json_uses_default_for_missing_file(tmp_path):
    target = tmp_path / "sub" / "new.json"
    jsonio.update_json(target, lambda d: d + [1], default=[])
    assert json.loads(target.read_text(encoding="utf-8")) == [1]


def test_failed_update_leaves_old_file(tmp_path):
    target = tmp_path / "data.json"
    jsonio.write_json(target, {"ok": True})

    def boom(_):
        raise RuntimeError("stop")

    with pytest.raises(RuntimeError):
        jsonio.update_json(target, boom)
    assert json.loads(target.read_text(encoding="utf-8")) == {"ok": True}
    assert not list(tmp_path.glob("*.tmp"))


def test_unserializable_data_leaves_old_file(tmp_path):
    target = tmp_path / "data.json"
    jsonio.write_json(target, {"ok": True})
    with pytest.raises(TypeError):
        jsonio.write_json(target, {"bad": object()})
    assert json.loads(target.read_text(encoding="utf-8")) == {"ok": True}
    assert not list(tmp_path.glob("*.tmp"))


def test_lock_timeout_names_the_file(tmp_path, monkeypatch):
    target = tmp_path / "data.json"
    monkeypatch.setattr(jsonio, "LOCK_TIMEOUT", 0.2)
    held, release = threading.Event(), threading.Event()

    def holder():
        with jsonio.locked(target):
            held.set()
            release.wait(5)

    t = threading.Thread(target=holder)
    t.start()
    held.wait(5)
    try:
        with pytest.raises(TimeoutError, match="data.json"), jsonio.locked(target):
            pass
    finally:
        release.set()
        t.join()


def test_update_json_across_processes(tmp_path):
    import subprocess
    import sys
    target = tmp_path / "data.json"
    jsonio.write_json(target, [])
    code = ("import sys; from ragpack import jsonio\n"
            "for i in range(10): jsonio.update_json(sys.argv[1], lambda d: d + [sys.argv[2] + str(i)])")
    procs = [subprocess.Popen([sys.executable, "-c", code, str(target), f"p{n}-"]) for n in range(4)]
    assert all(p.wait(60) == 0 for p in procs)
    assert len(json.loads(target.read_text(encoding="utf-8"))) == 40
