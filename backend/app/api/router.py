from fastapi import APIRouter

from app.api.routes.catalog import router as catalog_router
from app.api.routes.health import router as health_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.offers import router as offers_router
from app.api.routes.recommendations import router as recommendations_router
from app.api.routes.watchlist import router as watchlist_router

api_router = APIRouter(prefix="/api")
api_router.include_router(health_router)
api_router.include_router(catalog_router)
api_router.include_router(offers_router)
api_router.include_router(watchlist_router)
api_router.include_router(notifications_router)
api_router.include_router(recommendations_router)
