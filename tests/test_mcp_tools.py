from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from agent.mcp_tools import (
    MCPServerConfig,
    discover_mcp_tools,
    load_mcp_server_configs,
)


class MCPToolsTest(unittest.TestCase):
    def test_loads_enabled_server_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mcp.yaml"
            path.write_text(
                """
version: 1
servers:
  - name: analytics
    transport: streamable_http
    url: http://127.0.0.1:9000/mcp
    timeout_seconds: 5
    allowed_tools: [search_metrics]
  - name: disabled
    transport: stdio
    command: [python, server.py]
    enabled: false
""",
                encoding="utf-8",
            )

            configs = load_mcp_server_configs(path)

        self.assertEqual(len(configs), 1)
        self.assertEqual(configs[0].name, "analytics")
        self.assertEqual(configs[0].allowed_tools, {"search_metrics"})
        self.assertNotIn("disabled", configs[0].client_dict())

    def test_discovers_allowlisted_prefixed_tools(self) -> None:
        class FakeClient:
            async def get_tools(self):
                return [
                    SimpleNamespace(name="search metrics"),
                    SimpleNamespace(name="delete_all"),
                ]

        config = MCPServerConfig.from_dict(
            {
                "name": "analytics",
                "transport": "stdio",
                "command": ["python", "server.py"],
                "allowed_tools": ["search metrics"],
            }
        )
        result = asyncio.run(
            discover_mcp_tools(
                [config],
                client_factory=lambda servers: FakeClient(),
                max_tools=5,
            )
        )

        self.assertEqual(result.status, "success")
        self.assertEqual([tool.name for tool in result.tools], ["mcp_search_metrics"])
        self.assertEqual(result.skipped_tools, ("delete_all",))

    def test_discovery_failure_is_structured(self) -> None:
        config = MCPServerConfig.from_dict(
            {
                "name": "broken",
                "transport": "stdio",
                "command": ["python", "server.py"],
            }
        )

        result = asyncio.run(
            discover_mcp_tools(
                [config],
                client_factory=lambda servers: (_ for _ in ()).throw(
                    RuntimeError("offline")
                ),
            )
        )

        self.assertEqual(result.status, "error")
        self.assertIn("offline", result.errors[0])
        self.assertEqual(result.tools, ())

    def test_no_servers_is_disabled(self) -> None:
        result = asyncio.run(discover_mcp_tools([]))

        self.assertEqual(result.status, "disabled")
        self.assertEqual(result.tools, ())


if __name__ == "__main__":
    unittest.main()
