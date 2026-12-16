"""Modular LangGraph workflow orchestrating DukaanLedger conversational turns."""

from typing import Protocol, runtime_checkable

from langgraph.graph import END, START, StateGraph

from app.workflows.nodes.clarification import clarification_node
from app.workflows.nodes.confirmation import pending_confirmation_node
from app.workflows.nodes.execution import execute_confirmation_node, ledger_query_node
from app.workflows.nodes.extraction import (
    WorkflowDeps,
    classify_message_node,
    gemini_extraction_node,
)
from app.workflows.nodes.validation import business_validation_node, schema_validation_node
from app.workflows.states import LedgerWorkflowState


@runtime_checkable
class LedgerWorkflowProtocol(Protocol):
    """Protocol decoupling workflow execution from LangGraph internals."""

    async def run_turn(self, initial_state: LedgerWorkflowState) -> LedgerWorkflowState:
        """Execute one orchestration pass for an incoming shopkeeper message."""
        ...


class LedgerWorkflow:
    """LangGraph StateGraph orchestrating extraction, validation, confirmation, and execution."""

    def __init__(self, *, deps: WorkflowDeps) -> None:
        self._deps = deps
        self._graph = self._compile_graph()

    def _compile_graph(self):
        graph = StateGraph(LedgerWorkflowState)

        async def _classify(state: LedgerWorkflowState) -> dict:
            return await classify_message_node(state, self._deps)

        async def _extract(state: LedgerWorkflowState) -> dict:
            return await gemini_extraction_node(state, self._deps)

        async def _schema_val(state: LedgerWorkflowState) -> dict:
            return await schema_validation_node(state, self._deps)

        async def _business_val(state: LedgerWorkflowState) -> dict:
            return await business_validation_node(state, self._deps)

        async def _ledger_query(state: LedgerWorkflowState) -> dict:
            return await ledger_query_node(state, self._deps)

        async def _clarification(state: LedgerWorkflowState) -> dict:
            return await clarification_node(state)

        async def _pending_conf(state: LedgerWorkflowState) -> dict:
            return await pending_confirmation_node(state, self._deps)

        async def _exec_conf(state: LedgerWorkflowState) -> dict:
            return await execute_confirmation_node(state, self._deps)

        graph.add_node("classify_message", _classify)
        graph.add_node("gemini_extraction", _extract)
        graph.add_node("schema_validation", _schema_val)
        graph.add_node("business_validation", _business_val)
        graph.add_node("ledger_query", _ledger_query)
        graph.add_node("clarification", _clarification)
        graph.add_node("pending_confirmation", _pending_conf)
        graph.add_node("execute_confirmation", _exec_conf)

        graph.add_edge(START, "classify_message")
        graph.add_conditional_edges(
            "classify_message",
            lambda s: s.get("route", "extract"),
            {
                "extract": "gemini_extraction",
                "command_query": "schema_validation",
                "confirmation_decision": "execute_confirmation",
            },
        )
        graph.add_conditional_edges(
            "gemini_extraction",
            lambda s: s.get("route", "extract"),
            {
                "extract": "schema_validation",
                "clarification": "clarification",
                "error": "clarification",
            },
        )
        graph.add_conditional_edges(
            "schema_validation",
            lambda s: s.get("route", "extract"),
            {
                "extract": "business_validation",
                "ledger_query": "ledger_query",
                "clarification": "clarification",
                "confirmation_decision": "execute_confirmation",
                "error": "clarification",
            },
        )
        graph.add_conditional_edges(
            "business_validation",
            lambda s: s.get("route", "clarification"),
            {
                "ledger_query": "ledger_query",
                "pending_confirmation": "pending_confirmation",
                "clarification": "clarification",
                "confirmation_decision": "execute_confirmation",
                "error": "clarification",
            },
        )

        graph.add_edge("ledger_query", END)
        graph.add_edge("clarification", END)
        graph.add_edge("pending_confirmation", END)
        graph.add_edge("execute_confirmation", END)

        return graph.compile()

    async def run_turn(self, initial_state: LedgerWorkflowState) -> LedgerWorkflowState:
        """Execute a complete LangGraph turn asynchronously."""
        return await self._graph.ainvoke(initial_state)
