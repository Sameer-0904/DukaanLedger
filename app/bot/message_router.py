"""Message routing interface dispatching normalized messages to workflows."""

from typing import Protocol, runtime_checkable

from app.schemas.conversation import IncomingMessage


@runtime_checkable
class MessageRouterProtocol(Protocol):
    """Protocol for routing incoming shopkeeper messages to the workflow layer."""

    async def route_message(self, message: IncomingMessage) -> str:
        """Route a transport-agnostic message and return a formatted response text."""
        ...


class MessageRouter:
    """Placeholder message router decoupled from Telegram transport details."""

    async def route_message(self, message: IncomingMessage) -> str:
        """Placeholder for routing voice, text, and confirmation callback messages."""
        raise NotImplementedError("Message routing is not yet implemented.")
