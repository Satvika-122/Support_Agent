"""Local entry point for the Trendly Support Assistant."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.append(str(Path(__file__).resolve().parents[1]))

from app.business_rules import BusinessRulesEngine
from app.cli import TerminalCLI
from app.data.orders_loader import OrdersLoader
from app.data.policy_loader import PolicyLoader
from app.llm import HuggingFaceClient, PromptBuilder, ResponseGenerator
from app.orchestration import Planner, ToolResultValidator
from app.rag import Retriever
from app.repositories import OrdersRepository, PolicyRepository
from app.runtime import AgentRuntime
from app.tools import (
    ConversationSummaryTool,
    CreateEscalationTool,
    EvaluateAddressChangeTool,
    EvaluateCancellationTool,
    EvaluateExchangeTool,
    EvaluateRefundTool,
    EvaluateReturnTool,
    EvaluateShippingTool,
    LookupOrderTool,
    RetrievePolicyTool,
    ToolRegistry,
)
from app.utils.logging import configure_logging

logger = logging.getLogger(__name__)


def build_runtime() -> AgentRuntime:
    orders_path = Path(os.getenv("TRENDLY_ORDERS_PATH", str(Path.home() / "Downloads" / "orders.json")))
    policy_path = Path(os.getenv("TRENDLY_POLICY_PATH", str(Path.home() / "Downloads" / "trendly_policy.md")))

    logger.info("[Runtime] Loading data orders_path=%s policy_path=%s", orders_path, policy_path)
    orders_data = OrdersLoader(orders_path).load()
    policy_data = PolicyLoader(policy_path).load()

    orders_repository = OrdersRepository(orders_data)
    policy_repository = PolicyRepository(policy_data)
    retriever = Retriever(policy_repository)
    business_rules = BusinessRulesEngine(orders_repository, retriever)
    tool_registry = ToolRegistry(
        (
            LookupOrderTool(orders_repository),
            RetrievePolicyTool(retriever),
            EvaluateReturnTool(business_rules),
            EvaluateExchangeTool(business_rules),
            EvaluateRefundTool(business_rules),
            EvaluateShippingTool(business_rules),
            EvaluateCancellationTool(business_rules),
            EvaluateAddressChangeTool(business_rules),
            CreateEscalationTool(),
            ConversationSummaryTool(),
        )
    )
    planner = Planner(tool_registry, ToolResultValidator())
    response_generator = ResponseGenerator(PromptBuilder(), HuggingFaceClient())
    return AgentRuntime(planner=planner, response_generator=response_generator)


def main() -> int:
    configure_logging()
    try:
        runtime = build_runtime()
    except Exception as exc:
        logger.error("[Runtime] Startup failed error=%s", exc)
        print(f"Startup failed: {exc}")
        return 1
    TerminalCLI(runtime).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
