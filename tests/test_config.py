"""配置层测试：默认值、深合并、未知字段保留、坏文件回退。"""

from __future__ import annotations

import json

from aiwatch.core.config import Config, config_path, load, save


def test_defaults_validate_clean():
    cfg = Config.defaults()
    assert cfg.validate() == []
    assert cfg.apps and cfg.agents
    assert any(app.id == "douyin" and app.selected for app in cfg.apps)


def test_roundtrip_save_load(tmp_path):
    cfg = Config.defaults()
    cfg.signal.port = 18001
    cfg.behavior.max_split = 2
    save(cfg, tmp_path)
    loaded = load(tmp_path)
    assert loaded.signal.port == 18001
    assert loaded.behavior.max_split == 2
    assert len(loaded.apps) == len(cfg.apps)


def test_partial_override_keeps_defaults(tmp_path):
    payload = {"schema_version": 1, "signal": {"port": 18002}, "speech": {"enabled": False}}
    config_path(tmp_path).write_text(json.dumps(payload), encoding="utf-8")
    cfg = load(tmp_path)
    assert cfg.signal.port == 18002
    assert cfg.signal.http_enabled is True  # 未写的字段取默认
    assert cfg.speech.enabled is False
    assert cfg.speech.volume == 85


def test_unknown_fields_preserved(tmp_path):
    payload = {"schema_version": 1, "my_custom_key": {"deep": [1, 2, 3]}}
    config_path(tmp_path).write_text(json.dumps(payload), encoding="utf-8")
    cfg = load(tmp_path)
    save(cfg, tmp_path)
    written = json.loads(config_path(tmp_path).read_text(encoding="utf-8"))
    assert written["my_custom_key"] == {"deep": [1, 2, 3]}


def test_corrupt_file_falls_back_and_backs_up(tmp_path):
    config_path(tmp_path).write_text("{ not json", encoding="utf-8")
    cfg = load(tmp_path)
    assert "已备份" in cfg.load_error or cfg.load_error
    assert cfg.validate() == []
    backups = list(tmp_path.glob("config.corrupt-*.json"))
    assert backups, "坏文件应被改名备份而不是直接覆盖"


def test_selected_apps_requires_process():
    cfg = Config.defaults()
    cfg.apps[0].selected = True
    cfg.apps[0].process = []
    assert all(app.process for app in cfg.selected_apps())


def test_invalid_values_caught_by_schema():
    cfg = Config.defaults()
    cfg.signal.port = 80  # 低于 1024
    errors = cfg.validate()
    assert any("port" in item for item in errors)
