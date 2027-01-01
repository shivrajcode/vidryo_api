import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import get_settings
from app.core.supabase import init_supabase
from app.modules.ai_layer.dependencies import build_gateway
from app.modules.ai_layer.errors import GatewayError
from app.modules.ai_layer.router import router as ai_layer_router
from app.modules.assistant.router import router as assistant_router
from app.modules.attendance.router import router as attendance_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.finance_hr.router import router as finance_hr_router
from app.modules.monitoring.router import router as monitoring_router
from app.modules.notifications.router import router as notifications_router
from app.modules.operations.router import router as operations_router
from app.modules.report_cards.router import router as report_cards_router
from app.modules.users.router import router as users_router
from app.routers.system import router as system_router

# React app (web/), built with `npm run build` into web/dist.
WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"

NOT_BUILT_PAGE = """<!doctype html><meta charset="utf-8"><title>Vidyro</title>
<body style="font-family:system-ui;max-width:560px;margin:64px auto;padding:0 16px;line-height:1.5">
<h1>Vidyro API is running</h1>
<p>The React frontend has not been built yet. Either run it in dev mode
(<code>cd web &amp;&amp; npm install &amp;&amp; npm run dev</code>, then open http://localhost:5173),
or build it once (<code>cd web &amp;&amp; npm run build</code>) and reload this page.</p>
<p>API docs: <a href="/docs">/docs</a></p></body>"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    supabase = await init_supabase()
    app.state.supabase = supabase
    app.state.ai_gateway, app.state.ai_repo, llm = build_gateway(settings, supabase)
    try:
        yield
    finally:
        await llm.aclose()


async def gateway_error_handler(_: Request, exc: GatewayError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.to_dict())


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    app = FastAPI(title="Vidyro API", version="0.1.0", lifespan=lifespan)
    app.add_exception_handler(GatewayError, gateway_error_handler)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # All API routes live under /api so they never clash with frontend files.
    app.include_router(system_router, prefix="/api")
    app.include_router(ai_layer_router, prefix="/api/ai", tags=["AI layer (Shivraj)"])
    app.include_router(report_cards_router, prefix="/api/report-cards", tags=["Report-card comments (Shivraj)"])
    app.include_router(assistant_router, prefix="/api/assistant", tags=["Assistant (Samir)"])
    app.include_router(notifications_router, prefix="/api/notifications", tags=["Notifications (Samir)"])
    app.include_router(operations_router, prefix="/api/operations", tags=["Operations (Anuj)"])
    app.include_router(finance_hr_router, prefix="/api/finance-hr", tags=["Finance & HR (Rojesh)"])
    app.include_router(monitoring_router, prefix="/api/monitoring", tags=["Monitoring (Raj Krishna)"])
    app.include_router(attendance_router, prefix="/api/attendance", tags=["Attendance (Shivraj)"])
    app.include_router(dashboard_router, prefix="/api/dashboard", tags=["Dashboard (Shivraj)"])
    app.include_router(users_router, prefix="/api/users", tags=["Users (Shivraj)"])

    mount_frontend(app)
    return app


def mount_frontend(app: FastAPI) -> None:
    """Serve the built React app: hashed files under /assets are cached for a year,
    every other non-API path gets index.html so client-side routes work on reload."""

    @app.middleware("http")
    async def cache_headers(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif not path.startswith("/api"):
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    if (WEB_DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        index = WEB_DIST / "index.html"
        if not index.is_file():
            return HTMLResponse(NOT_BUILT_PAGE)
        file = (WEB_DIST / path).resolve()
        if path and file.is_file() and file.is_relative_to(WEB_DIST.resolve()):
            return FileResponse(file)  # favicon.svg and other files in web/public
        return FileResponse(index)


app = create_app()
