"""Repository interfaces and SQLAlchemy implementations."""

from app.database.repositories.audit_repository import (
    SQLAlchemyAuditRepository,
    SQLAlchemyUpdateRepository,
)
from app.database.repositories.base import (
    AuditRepositoryProtocol,
    ConfirmationRepositoryProtocol,
    CustomerRepositoryProtocol,
    ShopRepositoryProtocol,
    TransactionRepositoryProtocol,
)
from app.database.repositories.confirmation_repository import SQLAlchemyConfirmationRepository
from app.database.repositories.customer_repository import SQLAlchemyCustomerRepository
from app.database.repositories.shop_repository import SQLAlchemyShopRepository
from app.database.repositories.transaction_repository import SQLAlchemyTransactionRepository

__all__ = [
    "AuditRepositoryProtocol",
    "ConfirmationRepositoryProtocol",
    "CustomerRepositoryProtocol",
    "SQLAlchemyAuditRepository",
    "SQLAlchemyConfirmationRepository",
    "SQLAlchemyCustomerRepository",
    "SQLAlchemyShopRepository",
    "SQLAlchemyTransactionRepository",
    "SQLAlchemyUpdateRepository",
    "ShopRepositoryProtocol",
    "TransactionRepositoryProtocol",
]
