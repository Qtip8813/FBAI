import importlib.util
import os
import re
import stat
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("start", ROOT / "scripts" / "start.py")
start = importlib.util.module_from_spec(spec)
spec.loader.exec_module(start)

posix = pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")


def mode(p):
    return stat.S_IMODE(p.stat().st_mode)


@posix
def test_env_is_private_before_the_secret_becomes_visible(tmp_path, monkeypatch):
    seen = []
    real = os.replace

    def spy(src, dst):
        seen.append((mode(Path(src)), Path(dst).exists()))
        real(src, dst)

    monkeypatch.setattr(start.os, "replace", spy)
    old = os.umask(0)  # the most permissive umask must not matter
    try:
        start.save_env(tmp_path / ".env", {"K": "secret"})
    finally:
        os.umask(old)
    assert seen == [(0o600, False)] and mode(tmp_path / ".env") == 0o600


@posix
def test_existing_open_env_is_tightened(tmp_path):
    env = tmp_path / ".env"
    env.write_text("A=1")  # no trailing newline
    env.chmod(0o644)
    start.save_env(env, {"B": "2"})
    assert env.read_text() == "A=1\nB=2\n" and mode(env) == 0o600


def test_failed_save_keeps_the_old_file_and_leaves_no_copy(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("A=1\n")

    def boom(*a):
        raise OSError("disk full")

    monkeypatch.setattr(start.os, "replace", boom)
    with pytest.raises(OSError):
        start.save_env(env, {"B": "secret"})
    assert env.read_text() == "A=1\n" and [p.name for p in tmp_path.iterdir()] == [".env"]


@pytest.mark.parametrize("name", ["requirements.lock", "requirements-dev.lock"])
def test_lockfiles_pin_and_hash_every_direct_dependency(name):
    import tomllib
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    want = project["dependencies"] + (project["optional-dependencies"]["dev"] if "dev" in name else [])
    blocks = re.split(r"\n(?=[a-z0-9])", "\n" + (ROOT / name).read_text())[1:]
    locked = {re.match(r"[\w.-]+", b)[0] for b in blocks}
    assert {re.match(r"[\w.-]+", d)[0] for d in want} <= locked
    assert all("==" in b.split("\n")[0] and "--hash=sha256:" in b for b in blocks)
