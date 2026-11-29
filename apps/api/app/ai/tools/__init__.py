"""FolioPilot AI Assistant read-only tool registry initialization."""

from app.ai.tools.documents import list_documents_tool, search_documents_tool
from app.ai.tools.funds import get_fund_tool, search_funds_tool
from app.ai.tools.goals import get_goal_tool, list_goals_tool, project_goal_tool
from app.ai.tools.insights import (
    compare_benchmark_tool,
    get_cost_drag_tool,
    get_goal_probability_tool,
    get_sip_health_tool,
)
from app.ai.tools.portfolios import get_holdings_tool, list_portfolios_tool
from app.ai.tools.rebalance import get_rebalance_suggestions_tool
from app.ai.tools.registry import Tool, ToolContext, ToolRegistry
from app.ai.tools.risk import get_risk_score_tool
from app.ai.tools.sips import list_sips_tool
from app.ai.tools.transactions import list_transactions_tool
from app.ai.tools.valuation import (
    get_valuation_tool,
    get_value_history_tool,
    what_if_allocation_tool,
)


def create_default_tool_registry() -> ToolRegistry:
    """Create and populate standard read-only tool registry with all 14 Phase 7 tools."""
    registry = ToolRegistry()
    registry.register(list_portfolios_tool)
    registry.register(get_holdings_tool)
    registry.register(get_valuation_tool)
    registry.register(get_value_history_tool)
    registry.register(what_if_allocation_tool)
    registry.register(get_rebalance_suggestions_tool)
    registry.register(get_risk_score_tool)
    registry.register(list_goals_tool)
    registry.register(get_goal_tool)
    registry.register(project_goal_tool)
    registry.register(list_sips_tool)
    registry.register(list_transactions_tool)
    registry.register(search_funds_tool)
    registry.register(get_fund_tool)
    registry.register(search_documents_tool)
    registry.register(list_documents_tool)
    registry.register(get_sip_health_tool)
    registry.register(compare_benchmark_tool)
    registry.register(get_cost_drag_tool)
    registry.register(get_goal_probability_tool)
    return registry


default_tool_registry = create_default_tool_registry()

__all__ = [
    "Tool",
    "ToolContext",
    "ToolRegistry",
    "create_default_tool_registry",
    "default_tool_registry",
]
