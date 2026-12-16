from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

# import app
from app.core.config import get_settings
from app.core.supabase import init_supabase
from app.modules.auth.router import router as auth_router
from app.modules.ai_layer.router import router as ai_layer_router
from app.modules.assistant.router import router as assistant_router
from app.modules.finance_hr.router import router as finance_hr_router
from app.modules.monitoring.router import router as monitoring_router
from app.modules.notifications.router import router as notifications_router
# from app.modules.operations.router import router as operations_router
from app.routers.system import router as system_router

from app.modules.operations.router import router as operations_router
from app.modules.school_context.router import router as school_context_router

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_supabase()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Vidyro API", version="0.1.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # All API routes live under /api so they never clash with frontend files.
    app.include_router(system_router, prefix="/api")
    app.include_router(
    auth_router,
    prefix="/api/auth",
    tags=["Authentication"],
)
    app.include_router(ai_layer_router, prefix="/api/ai", tags=["AI layer (Shivraj)"])
    app.include_router(assistant_router, prefix="/api/assistant", tags=["Assistant (Samir)"])
    app.include_router(notifications_router, prefix="/api/notifications", tags=["Notifications (Samir)"])
    app.include_router(operations_router, prefix="/api/operations", tags=["Operations (Anuj)"])

    app.include_router(
    school_context_router,
    prefix="/api/school-context",
    tags=["School Context"],
)

    app.include_router(finance_hr_router, prefix="/api/finance-hr", tags=["Finance & HR (Rojesh)"])
    app.include_router(monitoring_router, prefix="/api/monitoring", tags=["Monitoring (Raj Krishna)"])

    # Plain HTML/CSS/JS frontend, served at /
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    return app


app = create_app()
