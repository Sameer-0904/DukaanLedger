"""Modular LangGraph workflow interface for orchestrating ledger turns."""

from typing import Protocol, runtime_checkable

from app.workflows.states import LedgerWorkflowState


@runtime_checkable
class LedgerWorkflowProtocol(Protocol):
    """Protocol decoupling workflow invocation from LangGraph internals."""

    async def run_turn(self, initial_state: LedgerWorkflowState) -> LedgerWorkflowState:
        """Execute one orchestration pass for an incoming shopkeeper turn."""
        ...


class LedgerWorkflow:
    """Placeholder LangGraph workflow builder and runner.

    Graph nodes and conditional edges (extraction -> validation -> readback /
    confirmation gate -> service execution) will be wired here later.
    """

    async def run_turn(self, initial_state: LedgerWorkflowState) -> LedgerWorkflowState:
        """Placeholder workflow turn execution."""
        raise NotImplementedError("LangGraph ledger workflow is not yet implemented.")
