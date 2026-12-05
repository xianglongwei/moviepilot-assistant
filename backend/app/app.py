"""Application factory."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import create_service, build_router

agent_service, chat_store = create_service()
app = FastAPI(title="MoviePilot Assistant", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)
app.include_router(build_router(agent_service, chat_store))


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
