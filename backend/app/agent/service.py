"""OpenAI-compatible streaming model and bounded MCP tool loop."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, AsyncIterator

import httpx

from app.agent.mcp.client import MCPError, MoviePilotMCP, to_chat_tool
from app.config import Settings
from app.storage.chat_store import ChatStore

PROMPT_PATH = Path(__file__).parent / "prompts" / "system.md"


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class AgentService:
    def __init__(self, settings: Settings, store: ChatStore) -> None:
        self.settings = settings
        self.store = store
        self.system_prompt = PROMPT_PATH.read_text(encoding="utf-8")

    async def list_mcp_tools(self) -> list[dict[str, Any]]:
        if not self.settings.mcp_url:
            return []
        client = MoviePilotMCP(
            self.settings.mcp_url,
            self.settings.mcp_token,
            self.settings.mcp_protocol_version,
        )
        try:
            return await client.connect()
        finally:
            await client.close()

    async def _model_stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[tuple[str, Any]]:
        if not self.settings.llm_api_key or not self.settings.llm_model:
            raise RuntimeError("请在 backend/.env 中设置 OPENAI_API_KEY 和 OPENAI_MODEL")
        payload: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": messages,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream(
                "POST",
                f"{self.settings.llm_base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.settings.llm_api_key}"},
                json=payload,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    value = line[5:].strip()
                    if not value or value == "[DONE]":
                        continue
                    chunk = json.loads(value)
                    delta = chunk.get("choices", [{}])[0].get("delta", {})
                    if delta.get("content"):
                        yield "delta", delta["content"]
                    for tool_call in delta.get("tool_calls", []):
                        yield "tool_delta", tool_call

    async def stream(self, session_id: str | None, text: str) -> AsyncIterator[str]:
        session_id = self.store.ensure_session(session_id, text)
        self.store.append_message(session_id, {"role": "user", "content": text})
        messages = [{"role": "system", "content": self.system_prompt}]
        messages.extend(self.store.get_messages(session_id))
        yield _sse("start", {"session_id": session_id})

        mcp: MoviePilotMCP | None = None
        try:
            tools_raw: list[dict[str, Any]] = []
            if self.settings.mcp_url:
                mcp = MoviePilotMCP(
                    self.settings.mcp_url,
                    self.settings.mcp_token,
                    self.settings.mcp_protocol_version,
                )
                tools_raw = await mcp.connect()
            allowed_tools = self.settings.mcp_allowed_read_only_tools
            tool_index = {
                tool["name"]: tool
                for tool in tools_raw
                if tool["name"] in allowed_tools
            }
            tool_schemas = [to_chat_tool(tool) for tool in tool_index.values()]

            for _round in range(self.settings.max_tool_rounds):
                tool_calls: dict[int, dict[str, Any]] = {}
                assistant_text: list[str] = []
                async for kind, item in self._model_stream(messages, tool_schemas):
                    if kind == "delta":
                        assistant_text.append(item)
                        yield _sse("delta", {"text": item})
                    else:
                        index = item.get("index", 0)
                        call = tool_calls.setdefault(
                            index,
                            {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                        )
                        if item.get("id"):
                            call["id"] = item["id"]
                        function = item.get("function", {})
                        call["function"]["name"] += function.get("name", "")
                        call["function"]["arguments"] += function.get("arguments", "")

                if not tool_calls:
                    final_text = "".join(assistant_text)
                    self.store.append_message(
                        session_id, {"role": "assistant", "content": final_text}
                    )
                    yield _sse("done", {"session_id": session_id})
                    return

                ordered_calls = [tool_calls[index] for index in sorted(tool_calls)]
                assistant_message = {
                    "role": "assistant",
                    "content": "".join(assistant_text) or None,
                    "tool_calls": ordered_calls,
                }
                self.store.append_message(session_id, assistant_message)
                messages.append(assistant_message)

                for call in ordered_calls:
                    name = call["function"]["name"]
                    call_id = call["id"]
                    yield _sse("tool", {"id": call_id, "name": name, "status": "running"})
                    try:
                        if not mcp or name not in tool_index:
                            raise MCPError(f"工具未在当前只读白名单中：{name}")
                        arguments = json.loads(call["function"]["arguments"] or "{}")
                        result = await mcp.call_tool(name, arguments)
                        text_parts = [
                            block.get("text", "")
                            for block in result.get("content", [])
                            if block.get("type") == "text"
                        ]
                        if result.get("isError"):
                            raise MCPError("\n".join(text_parts) or "MCP 工具执行失败")
                        result_text = "\n".join(text_parts) or json.dumps(
                            result, ensure_ascii=False
                        )
                        if len(result_text) > 12000:
                            result_text = result_text[:12000] + "\n[结果已截断]"
                        self.store.append_message(
                            session_id,
                            {"role": "tool", "tool_call_id": call_id, "content": result_text},
                        )
                        messages.append(
                            {"role": "tool", "tool_call_id": call_id, "content": result_text}
                        )
                        yield _sse("tool", {"id": call_id, "name": name, "status": "done"})
                    except Exception as exc:
                        message = str(exc)[:1000]
                        result_text = f"工具执行失败：{message}"
                        self.store.append_message(
                            session_id,
                            {"role": "tool", "tool_call_id": call_id, "content": result_text},
                        )
                        messages.append(
                            {"role": "tool", "tool_call_id": call_id, "content": result_text}
                        )
                        yield _sse("tool", {"id": call_id, "name": name, "status": "error", "message": message})

            raise RuntimeError("达到本轮工具调用上限，已停止自动执行")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            yield _sse("error", {"message": str(exc)[:1200], "session_id": session_id})
        finally:
            if mcp:
                await mcp.close()
