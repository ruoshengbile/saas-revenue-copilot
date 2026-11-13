#!/usr/bin/env python3
"""Allowlisted MCP tool discovery with optional adapter dependencies."""

from __future__ import annotations

import asyncio
import inspect
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "catalog" / "mcp_servers.yaml"
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_TOOLS = 20


@dataclass(frozen=True)
class MCPServerConfig:
    """One MCP server declaration with transport and tool allowlists."""

    name: str
    transport: str = "stdio"
    command: tuple[str, ...] = ()
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    allowed_tools: frozenset[str] = frozenset()

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "MCPServerConfig":
        """Validate one MCP server configuration."""
        name = str(value.get("name", "")).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("MCP server name must use letters, digits, _ or -")
        transport = str(value.get("transport", "stdio")).strip().lower()
        if transport not in {"stdio", "sse", "streamable_http"}:
            raise ValueError(f"unsupported MCP transport: {transport}")
        command = tuple(str(item) for item in value.get("command", []))
        url = str(value.get("url", "")).strip()
        if transport == "stdio" and not command:
            raise ValueError(f"MCP server {name} requires a command")
        if transport in {"sse", "streamable_http"} and not url:
            raise ValueError(f"MCP server {name} requires a URL")
        timeout = float(value.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS))
        if not 0 < timeout <= 300:
            raise ValueError("MCP timeout_seconds must be in (0, 300]")
        return cls(
            name=name,
            transport=transport,
            command=command,
            url=url,
            headers={
                str(key): str(item)
                for key, item in (value.get("headers") or {}).items()
            },
            env={
                str(key): str(item)
                for key, item in (value.get("env") or {}).items()
            },
            enabled=bool(value.get("enabled", True)),
            timeout_seconds=timeout,
            allowed_tools=frozenset(
                str(item).strip()
                for item in value.get("allowed_tools", [])
                if str(item).strip()
            ),
        )

    def client_dict(self) -> dict[str, Any]:
        """Render the transport dictionary expected by MCP clients."""
        if self.transport == "stdio":
            return {
                "transport": "stdio",
                "command": self.command[0],
                "args": list(self.command[1:]),
                "env": self.env,
            }
        payload: dict[str, Any] = {
            "transport": self.transport,
            "url": self.url,
        }
        if self.headers:
            payload["headers"] = self.headers
        return payload


@dataclass(frozen=True)
class MCPToolLoadResult:
    """Tools plus per-server failures from one discovery attempt."""

    status: str
    tools: tuple[Any, ...]
    errors: tuple[str, ...]
    skipped_tools: tuple[str, ...]

    def summary(self) -> dict[str, Any]:
        """Return a JSON-safe discovery summary without secrets."""
        return {
            "status": self.status,
            "tool_names": [str(getattr(tool, "name", "")) for tool in self.tools],
            "errors": list(self.errors),
            "skipped_tools": list(self.skipped_tools),
        }


def load_mcp_server_configs(path: Path | None = None) -> list[MCPServerConfig]:
    """Load enabled MCP server declarations from YAML."""
    configured = path or (
        Path(os.environ["SAAS_MCP_CONFIG_FILE"])
        if os.getenv("SAAS_MCP_CONFIG_FILE")
        else DEFAULT_CONFIG_PATH
    )
    payload = yaml.safe_load(Path(configured).read_text(encoding="utf-8")) or {}
    servers = []
    for item in payload.get("servers", []):
        if not isinstance(item, dict):
            continue
        config = MCPServerConfig.from_dict(item)
        if config.enabled:
            servers.append(config)
    return servers


def _default_client_factory(server_configs: dict[str, dict[str, Any]]) -> Any:
    """Create the optional LangChain multi-server MCP client."""
    try:
        from langchain_mcp_adapters.client import MultiServerMCPClient
    except ImportError as error:
        raise RuntimeError(
            "langchain-mcp-adapters is not installed; install optional MCP dependencies"
        ) from error
    return MultiServerMCPClient(server_configs)


def _safe_tool_name(name: str) -> str:
    """Normalize an external tool name into the project's MCP namespace."""
    normalized = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")
    if not normalized:
        raise ValueError("MCP tool name is empty after normalization")
    return normalized if normalized.startswith("mcp_") else f"mcp_{normalized}"


def _prefixed_tool(tool: Any, name: str) -> Any:
    """Return a tool copy with the safe MCP-prefixed name."""
    model_copy = getattr(tool, "model_copy", None)
    if callable(model_copy):
        return model_copy(update={"name": name})
    clone = getattr(tool, "copy", None)
    if callable(clone):
        try:
            return clone(update={"name": name})
        except TypeError:
            pass
    try:
        setattr(tool, "name", name)
    except (AttributeError, ValueError):
        pass
    return tool


async def discover_mcp_tools(
    server_configs: list[MCPServerConfig],
    *,
    client_factory: Callable[[dict[str, dict[str, Any]]], Any] | None = None,
    global_allowed_tools: set[str] | None = None,
    max_tools: int = DEFAULT_MAX_TOOLS,
) -> MCPToolLoadResult:
    """Discover, allowlist and prefix tools from configured MCP servers."""
    if not server_configs:
        return MCPToolLoadResult("disabled", (), (), ())
    if max_tools < 1:
        raise ValueError("max_tools must be positive")
    clients = {
        config.name: config.client_dict()
        for config in server_configs
    }
    factory = client_factory or _default_client_factory
    timeout = max(config.timeout_seconds for config in server_configs)
    try:
        client = factory(clients)
        discovered = client.get_tools()
        if inspect.isawaitable(discovered):
            discovered = await asyncio.wait_for(
                discovered,
                timeout=timeout,
            )
        raw_tools = list(discovered)
    except Exception as error:  # noqa: BLE001 - discovery failure is data
        return MCPToolLoadResult(
            "error",
            (),
            (f"MCP discovery failed: {type(error).__name__}: {error}",),
            (),
        )

    per_server_allowed = set().union(
        *(set(config.allowed_tools) for config in server_configs)
    )
    allowed = (
        set(global_allowed_tools or ())
        if global_allowed_tools is not None
        else per_server_allowed
    )
    tools: list[Any] = []
    skipped: list[str] = []
    for tool in raw_tools:
        original_name = str(getattr(tool, "name", "")).strip()
        if not original_name:
            continue
        prefixed_name = _safe_tool_name(original_name)
        if original_name not in allowed and prefixed_name not in allowed:
            skipped.append(original_name)
            continue
        if len(tools) >= max_tools:
            skipped.append(original_name)
            continue
        tools.append(_prefixed_tool(tool, prefixed_name))
    return MCPToolLoadResult(
        "success" if tools else "empty",
        tuple(tools),
        (),
        tuple(skipped),
    )
