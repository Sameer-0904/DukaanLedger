"""SQLAlchemy declarative base for DukaanLedger ORM models.

Domain ORM tables (customers, transactions, ledger entries, confirmations) will
be defined here in subsequent implementation phases.
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""
