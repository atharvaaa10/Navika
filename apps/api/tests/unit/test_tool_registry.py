"""Unit tests validating read-only tool invariants and security boundaries."""

from app.ai.tools import default_tool_registry


def test_all_tools_are_strictly_read_only() -> None:
    """Verify that every registered tool enforces read_only=True."""
    tools = default_tool_registry.all_tools()
    assert len(tools) == 20
    names = {t.name for t in tools}
    assert {
        "get_sip_health",
        "compare_benchmark",
        "get_cost_drag",
        "get_goal_probability",
    }.issubset(names)
    for t in tools:
        assert t.read_only is True, f"Tool {t.name} must have read_only=True"


def test_no_tool_schema_exposes_user_id() -> None:
    """Security Invariant: user_id must NEVER be accepted as an LLM tool argument."""
    schemas = default_tool_registry.list_schemas()
    for s in schemas:
        params = s.get("parameters", {})
        props = params.get("properties", {})
        assert "user_id" not in props, f"Tool {s['name']} exposes user_id in arguments!"


def test_all_tools_forbid_extra_arguments() -> None:
    """Security Invariant: Tool Pydantic models must forbid extra parameters."""
    tools = default_tool_registry.all_tools()
    for t in tools:
        extra_cfg = getattr(
            t.args_model.model_config, "extra", None
        ) or t.args_model.model_config.get("extra")
        assert extra_cfg == "forbid", f"Tool {t.name} args_model must specify extra='forbid'"
