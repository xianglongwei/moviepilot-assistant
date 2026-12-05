"""Small Streamable HTTP MCP client for one configured MoviePilot endpoint."""
from __future__ import annotations

import json
from typing import Any

import httpx


class MCPError(RuntimeError):
    """Raised when the configured MCP endpoint cannot complete a request."""


class MoviePilotMCP:
    def __init__(self, url: str, token: str, protocol_version: str) -> None:
        self.url = url
        self.token = token
        self.protocol_version = protocol_version
        self.session_id: str | None = None
        self._request_id = 0
        self._client = httpx.AsyncClient(timeout=30, follow_redirects=False)

    async def close(self) -> None:
        await self._client.aclose()

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
            headers["MCP-Protocol-Version"] = self.protocol_version
        return headers

    @staticmethod
    def _decode_response(response: httpx.Response) -> dict[str, Any] | None:
        if not response.content:
            return None
        content_type = response.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            data_lines = []
            for line in response.text.splitlines():
                if line.startswith("data:"):
                    data_lines.append(line[5:].strip())
                elif not line and data_lines:
                    payload = "\n".join(data_lines)
                    if payload and payload != "[DONE]":
                        return json.loads(payload)
                    data_lines.clear()
            if data_lines:
                payload = "\n".join(data_lines)
                if payload and payload != "[DONE]":
                    return json.loads(payload)
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise MCPError("MCP 服务返回了无法识别的响应格式") from exc

    async def _post(
        self, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any] | None:
        self._request_id += 1
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        response = await self._client.post(self.url, headers=self._headers(), json=payload)
        response.raise_for_status()
        if response.headers.get("mcp-session-id"):
            self.session_id = response.headers["mcp-session-id"]
        result = self._decode_response(response)
        if result and result.get("error"):
            message = result["error"].get("message", "MCP 请求失败")
            raise MCPError(message)
        return result

    async def _notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        response = await self._client.post(self.url, headers=self._headers(), json=payload)
        response.raise_for_status()

    async def connect(self) -> list[dict[str, Any]]:
        result = await self._post(
            "initialize",
            {
                "protocolVersion": self.protocol_version,
                "capabilities": {},
                "clientInfo": {"name": "moviepilot-assistant", "version": "0.1.0"},
            },
        )
        if not result or not result.get("result", {}).get("protocolVersion"):
            raise MCPError("MCP 初始化响应缺少协商后的协议版本")
        self.protocol_version = result["result"]["protocolVersion"]
        await self._notify("notifications/initialized")
        tools_result = await self._post("tools/list", {})
        return (tools_result or {}).get("result", {}).get("tools", [])

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = await self._post("tools/call", {"name": name, "arguments": arguments})
        return (result or {}).get("result", {})


def to_chat_tool(server_tool: dict[str, Any]) -> dict[str, Any]:
    """Translate an MCP tool description to OpenAI-compatible function schema."""
    return {
        "type": "function",
        "function": {
            "name": server_tool["name"],
            "description": server_tool.get("description", ""),
            "parameters": server_tool.get("inputSchema")
            or {"type": "object", "properties": {}, "additionalProperties": True},
        },
    }
