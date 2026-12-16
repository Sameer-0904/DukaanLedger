"""API route definitions package."""

from fastapi import APIRouter

from app.api.routes import health, telegram_webhook

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(telegram_webhook.router)
