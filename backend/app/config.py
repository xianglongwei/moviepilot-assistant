"""Configuration loaded from process environment; secrets never live in source."""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    mcp_url: str
    mcp_token: str
    mcp_protocol_version: str
    mcp_allowed_read_only_tools: frozenset[str]
    database_path: str
    max_tool_rounds: int

    @classmethod
    def load(cls) -> "Settings":
        allowed_tools = frozenset(
            name.strip()
            for name in os.getenv("MOVIEPILOT_MCP_ALLOWED_READ_ONLY_TOOLS", "").split(",")
            if name.strip()
        )
        return cls(
            llm_api_key=os.getenv("OPENAI_API_KEY", ""),
            llm_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
            llm_model=os.getenv("OPENAI_MODEL", ""),
            mcp_url=os.getenv("MOVIEPILOT_MCP_URL", ""),
            mcp_token=os.getenv("MOVIEPILOT_MCP_TOKEN", ""),
            mcp_protocol_version=os.getenv("MOVIEPILOT_MCP_PROTOCOL_VERSION", "2025-03-26"),
            mcp_allowed_read_only_tools=allowed_tools,
            database_path=os.getenv("ASSISTANT_DB_PATH", "./data/assistant.sqlite3"),
            max_tool_rounds=max(1, min(int(os.getenv("MAX_TOOL_ROUNDS", "6")), 12)),
        )
