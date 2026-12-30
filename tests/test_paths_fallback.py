"""数据目录全部不可写时，也要能启动（退化成临时目录）。"""

from __future__ import annotations

from pathlib import Path

from aiwatch.services import paths as paths_module


def test_resolve_falls_back_to_temp_when_nothing_writable(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("AIWATCH_HOME", raising=False)
    monkeypatch.setattr(paths_module, "writable", lambda _root: False)
    fake = tmp_path / "AIWatch-ephemeral"
    fake.mkdir()
    monkeypatch.setattr(paths_module.tempfile, "mkdtemp", lambda *a, **k: str(fake))
    resolved = paths_module.resolve()
    assert resolved.ephemeral is True
    assert resolved.root.exists()
    assert resolved.logs.exists()


def test_resolve_prefers_writable_candidate(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("AIWATCH_HOME", raising=False)
    good = tmp_path / "AIWatch"
    monkeypatch.setattr(paths_module, "writable", lambda root: Path(root) == good)
    monkeypatch.setattr(paths_module, "_candidates", lambda: [tmp_path / "nope", good])
    resolved = paths_module.resolve()
    assert resolved.root == good
    assert resolved.ephemeral is False


def test_error_message_lists_every_candidate(monkeypatch) -> None:
    def boom(*_args, **_kwargs):  # noqa: ANN001
        raise OSError("no way")

    monkeypatch.delenv("AIWATCH_HOME", raising=False)
    monkeypatch.setattr(paths_module, "writable", lambda _root: True)
    monkeypatch.setattr(paths_module, "Paths", lambda *_a, **_k: (_ for _ in ()).throw(OSError("boom")))
    monkeypatch.setattr(paths_module.tempfile, "mkdtemp", boom)
    try:
        paths_module.resolve()
    except RuntimeError as exc:
        assert "boom" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("应当抛 RuntimeError")


def test_override_env_must_be_writable(monkeypatch, tmp_path) -> None:
    bad = tmp_path / "blocked"
    monkeypatch.setenv("AIWATCH_HOME", str(bad))
    monkeypatch.setattr(paths_module, "writable", lambda _root: False)
    try:
        paths_module.resolve()
    except RuntimeError as exc:
        assert "AIWATCH_HOME" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("应当抛 RuntimeError")
