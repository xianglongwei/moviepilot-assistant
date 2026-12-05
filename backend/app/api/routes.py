"""HTTP boundary for sessions, MCP status and event-stream chat."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.service import AgentService
from app.config import Settings
from app.storage.chat_store import ChatStore


class ChatRequest(BaseModel):
    session_id: str | None = None
    text: str = Field(min_length=1, max_length=12000)


def build_router(service: AgentService, store: ChatStore) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/sessions")
    async def list_sessions() -> list[dict[str, Any]]:
        return store.list_sessions()

    @router.get("/sessions/{session_id}")
    async def get_session(session_id: str) -> dict[str, Any]:
        sessions = {item["id"]: item for item in store.list_sessions()}
        if session_id not in sessions:
            raise HTTPException(status_code=404, detail="会话不存在")
        return {**sessions[session_id], "messages": store.get_messages(session_id)}

    @router.delete("/sessions/{session_id}")
    async def delete_session(session_id: str) -> dict[str, bool]:
        if not store.delete_session(session_id):
            raise HTTPException(status_code=404, detail="会话不存在")
        return {"deleted": True}

    @router.get("/mcp/tools")
    async def list_mcp_tools() -> dict[str, Any]:
        if not service.settings.mcp_url:
            return {"connected": False, "tools": []}
        try:
            tools = await service.list_mcp_tools()
            return {
                "connected": True,
                "tools": tools,
                "enabled_read_only_tools": sorted(service.settings.mcp_allowed_read_only_tools),
            }
        except Exception as exc:
            return {"connected": False, "tools": [], "error": str(exc)[:600]}

    @router.post("/chat/stream")
    async def stream_chat(request: ChatRequest) -> StreamingResponse:
        async def events():
            async for event in service.stream(request.session_id, request.text):
                yield event

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    return router


def create_service() -> tuple[AgentService, ChatStore]:
    settings = Settings.load()
    store = ChatStore(settings.database_path)
    return AgentService(settings, store), store
