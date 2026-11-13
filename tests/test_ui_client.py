from __future__ import annotations

import json
import unittest

import httpx

from ui.api_client import ApiClientError, SaasApiClient, parse_ndjson


class UiApiClientTest(unittest.TestCase):
    def test_parse_ndjson_skips_blank_lines(self) -> None:
        payloads = list(
            parse_ndjson(
                [
                    json.dumps({"type": "route"}),
                    "",
                    json.dumps({"type": "final"}),
                ]
            )
        )

        self.assertEqual([payload["type"] for payload in payloads], ["route", "final"])

    def test_parse_ndjson_rejects_invalid_line(self) -> None:
        with self.assertRaises(ApiClientError):
            list(parse_ndjson(['{"type": "route"}\n{broken\n']))

    def test_parse_ndjson_rejects_non_object(self) -> None:
        with self.assertRaises(ApiClientError):
            list(parse_ndjson(["[]"]))

    def test_stream_chat_uses_ndjson_contract(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/chat/stream")
            self.assertEqual(
                json.loads(request.content),
                {
                    "question": "Forecast",
                    "thread_id": "ui-thread",
                    "user_id": "default",
                },
            )
            return httpx.Response(
                200,
                text=(
                    '{"type":"route","data":{"route":"data_analysis"}}\n'
                    '{"type":"final","data":{"status":"success"}}\n'
                ),
                headers={"content-type": "application/x-ndjson"},
            )

        client = SaasApiClient(
            "http://test",
            transport=httpx.MockTransport(handler),
        )
        events = list(client.stream_chat("Forecast", "ui-thread"))

        self.assertEqual([event["type"] for event in events], ["route", "final"])

    def test_history_uses_thread_endpoint(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/threads/ui-thread/history")
            return httpx.Response(
                200,
                json={"thread_id": "ui-thread", "exists": True, "history": []},
            )

        client = SaasApiClient(
            "http://test",
            transport=httpx.MockTransport(handler),
        )

        self.assertTrue(client.history("ui-thread")["exists"])

    def test_health_error_includes_api_address_and_hint(self) -> None:
        client = SaasApiClient("http://127.0.0.1:9", timeout=1)

        with self.assertRaises(ApiClientError) as raised:
            client.health()

        message = str(raised.exception)
        self.assertIn("http://127.0.0.1:9", message)
        self.assertIn("uvicorn api.app:app", message)

    def test_memory_client_contract(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "POST":
                self.assertEqual(request.url.path, "/users/user-1/memories")
                return httpx.Response(
                    200,
                    json={
                        "memory": {
                            "key": "memory-1",
                            "text": "Prefer APAC.",
                        }
                    },
                )
            if request.method == "GET":
                return httpx.Response(
                    200,
                    json={
                        "memories": [
                            {"key": "memory-1", "text": "Prefer APAC."}
                        ]
                    },
                )
            self.assertEqual(
                request.url.path,
                "/users/user-1/memories/memory-1",
            )
            return httpx.Response(200, json={"deleted": "memory-1"})

        client = SaasApiClient(
            "http://test",
            transport=httpx.MockTransport(handler),
        )
        saved = client.add_memory("user-1", "Prefer APAC.")
        listed = client.list_memories("user-1")
        client.delete_memory("user-1", "memory-1")

        self.assertEqual(saved["key"], "memory-1")
        self.assertEqual(len(listed), 1)


if __name__ == "__main__":
    unittest.main()
