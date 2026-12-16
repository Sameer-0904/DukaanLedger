"""SQLAlchemy repository for shopkeeper tenants."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Shop


class SQLAlchemyShopRepository:
    """Repository managing Shop records mapped to Telegram chats."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, shop_id: UUID) -> Shop | None:
        """Fetch a shop by primary key."""
        stmt = select(Shop).where(Shop.id == shop_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_chat_id(self, telegram_chat_id: str) -> Shop | None:
        """Fetch a shop by Telegram chat ID."""
        stmt = select(Shop).where(Shop.telegram_chat_id == telegram_chat_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_or_create_by_chat_id(
        self,
        *,
        telegram_chat_id: str,
        default_shop_name: str,
        preferred_language: str = "mixed",
    ) -> Shop:
        """Return existing shop for `telegram_chat_id` or create one safely."""
        existing = await self.get_by_chat_id(telegram_chat_id)
        if existing is not None:
            return existing

        shop = Shop(
            shop_name=default_shop_name,
            telegram_chat_id=telegram_chat_id,
            preferred_language=preferred_language,
        )
        self._session.add(shop)
        try:
            await self._session.flush()
        except IntegrityError:
            await self._session.rollback()
            existing = await self.get_by_chat_id(telegram_chat_id)
            if existing is None:
                raise
            return existing
        return shop

    async def update_preferred_language(
        self,
        *,
        shop_id: UUID,
        preferred_language: str,
    ) -> Shop | None:
        """Update a shop's preferred response language."""
        shop = await self.get_by_id(shop_id)
        if shop is None:
            return None
        shop.preferred_language = preferred_language
        await self._session.flush()
        return shop
