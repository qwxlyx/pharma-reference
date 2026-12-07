"""Минимальный MCP-хост: harness вызывает local-сервер через stdio."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from pharma_reference import ROOT


class MCPError(RuntimeError):
    """Понятная ошибка вызова MCP-инструмента."""


class LocalMCPClient:
    """Каждый вызов изолирован: initialize → tools/call → закрытие процесса."""

    def __init__(self, timeout: float = 90.0):
        # Каждый вызов порождает новый процесс MCP-сервера: на загруженной
        # машине (нехватка RAM, антивирус, диск) холодный старт + импорты
        # могут занимать десятки секунд — таймаут с запасом.
        self.timeout = timeout

    async def _call_async(self, name: str, arguments: dict) -> dict:
        environment = os.environ.copy()
        environment["PYTHONUNBUFFERED"] = "1"
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "pharma_reference.mcp_server"],
            cwd=str(ROOT),
            env=environment,
        )
        async with stdio_client(parameters) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments)
                if result.is_error:
                    text = result.content[0].text if result.content else "MCP error"
                    raise MCPError(text)
                if result.structured_content is not None:
                    return result.structured_content
                if not result.content:
                    raise MCPError("Пустой ответ MCP-сервера")
                return json.loads(result.content[0].text)

    def call(self, name: str, arguments: dict) -> dict:
        return asyncio.run(asyncio.wait_for(
            self._call_async(name, arguments), timeout=self.timeout))

    async def _list_async(self) -> list[dict]:
        environment = os.environ.copy()
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "pharma_reference.mcp_server"], cwd=str(ROOT),
            env=environment)
        async with stdio_client(parameters) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.list_tools()
                return [tool.model_dump(by_alias=True) for tool in result.tools]

    def list_tools(self) -> list[dict]:
        return asyncio.run(asyncio.wait_for(self._list_async(),
                                            timeout=self.timeout))
