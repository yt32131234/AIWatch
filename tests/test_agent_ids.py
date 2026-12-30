"""测试工具：外部 agent_id 的归一化。"""

from aiwatch.core.config import AgentConfig, Config, resolve_agent_id


def _agents() -> list[AgentConfig]:
    return [
        AgentConfig(id="zcode-main", name="ZCode"),
        AgentConfig(id="dsh-main", name="DeepSeek Harness"),
        AgentConfig(id="trae-main", name="TRAE"),
        AgentConfig(id="off-main", name="Off", enabled=False),
    ]


def test_exact_id_wins() -> None:
    assert resolve_agent_id(_agents(), "dsh-main") == "dsh-main"


def test_prefix_alias_maps_to_configured_id() -> None:
    assert resolve_agent_id(_agents(), "zcode") == "zcode-main"
    assert resolve_agent_id(_agents(), "trae") == "trae-main"
    assert resolve_agent_id(_agents(), "DSH") == "dsh-main"


def test_case_insensitive_prefix() -> None:
    assert resolve_agent_id(_agents(), "ZcOdE") == "zcode-main"


def test_unknown_id_is_kept() -> None:
    assert resolve_agent_id(_agents(), "cursor") == "cursor"
    assert resolve_agent_id(_agents(), "") == ""


def test_disabled_agent_is_not_matched() -> None:
    assert resolve_agent_id(_agents(), "off") == "off"


def test_defaults_aliases() -> None:
    cfg = Config.defaults()
    assert resolve_agent_id(cfg.agents, "zcode") == "zcode-main"
    assert resolve_agent_id(cfg.agents, "claude") == "claude-main"
