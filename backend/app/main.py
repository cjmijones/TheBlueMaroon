from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.routes_admin import router as admin_router
from app.api.routes_assets import router as assets_router
from app.api.routes_auctions import router as auctions_router
from app.api.routes_auth import router as auth_router
from app.api.routes_chain_reservations import router as chain_reservations_router
from app.api.routes_creator_applications import router as creator_applications_router
from app.api.routes_fractional import router as fractional_router
from app.api.routes_health import router as health_router
from app.api.routes_kyc import router as kyc_router
from app.api.routes_nfts import router as nfts_router
from app.api.routes_offerings import router as offerings_router
from app.api.routes_offering_publications import router as offering_publications_router
from app.api.routes_portfolio import router as portfolio_router
from app.api.routes_servicing import router as servicing_router
from app.api.routes_transactions import router as transactions_router
from app.api.routes_username import router as user_router
from app.api.routes_wallets import router as wallet_router
from app.core.config import get_settings
from app.core.logging_config import setup_logging

settings = get_settings()
setup_logging()

instr = Instrumentator()


@asynccontextmanager
async def lifespan(app: FastAPI):
    instr.expose(app)
    yield


app = FastAPI(title="Blue-Maroon API", lifespan=lifespan)
instr.instrument(app)


@app.middleware("http")
async def private_draft_cache_control(request: Request, call_next):
    response = await call_next(request)
    if (request.url.path == "/api/offerings/drafts" or request.url.path.startswith("/api/offerings/drafts/")
        or request.url.path == "/api/creator-application" or request.url.path.startswith("/api/creator-application/")
        or request.url.path == "/api/admin/creator-applications" or request.url.path.startswith("/api/admin/creator-applications/")
        or request.url.path == "/api/admin/offering-policy" or request.url.path == "/api/offerings/publication-policy"
        or request.url.path == "/api/public/offerings" or request.url.path.startswith("/api/public/offerings/")
        or request.url.path == "/api/auctions" or request.url.path.startswith("/api/auctions/")
        or request.url.path == "/api/servicing" or request.url.path.startswith("/api/servicing/")
        or request.url.path.startswith("/api/offerings/")):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.middleware("http")
async def validate_host(request: Request, call_next):
    host = request.headers.get("host", "").split(":")[0]
    if settings.debug or host in settings.allowed_hosts:
        return await call_next(request)
    raise HTTPException(status_code=400, detail="Invalid host header")


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://0.0.0.0:8000/",
        "http://localhost:8000",
        "https://fair-forcibly-kodiak.ngrok-free.app",
        "https://fair-forcibly-kodiak.ngrok-free.app/",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api_router = APIRouter(prefix="/api")
api_router.include_router(auth_router)
api_router.include_router(chain_reservations_router)
api_router.include_router(creator_applications_router)
api_router.include_router(health_router)
api_router.include_router(user_router)
api_router.include_router(wallet_router)
api_router.include_router(kyc_router)
api_router.include_router(fractional_router)
api_router.include_router(nfts_router)
api_router.include_router(offerings_router)
api_router.include_router(offering_publications_router)
api_router.include_router(auctions_router)
api_router.include_router(servicing_router)
api_router.include_router(assets_router)
api_router.include_router(portfolio_router)
api_router.include_router(transactions_router)
api_router.include_router(admin_router)

app.include_router(api_router)

MEDIA_DIR = Path(settings.media_root)
app.mount("/media", StaticFiles(directory=MEDIA_DIR, check_dir=False), name="media")

SPA_DIR = Path(__file__).parent.parent / "frontend" / "dist"
ASSET_DIR = SPA_DIR / "assets"
SPA_INDEX = SPA_DIR / "index.html"
SPA_AVAILABLE = SPA_INDEX.exists() and ASSET_DIR.exists()

if SPA_AVAILABLE:
    app.mount("/assets", StaticFiles(directory=ASSET_DIR), name="assets")


@app.get("/", include_in_schema=False)
async def spa_root():
    if SPA_AVAILABLE:
        return FileResponse(SPA_INDEX)
    return {"status": "api_only", "docs": "/docs", "health": "/api/health"}


@app.get("/{full_path:path}", include_in_schema=False)
@app.head("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str, request: Request):
    if full_path.startswith("api"):
        raise HTTPException(status_code=404)
    if not SPA_AVAILABLE:
        raise HTTPException(status_code=404)
    return FileResponse(SPA_INDEX)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
