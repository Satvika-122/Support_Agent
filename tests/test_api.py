from __future__ import annotations

from unittest import TestCase

from fastapi.testclient import TestClient

from app.api.app import create_app
from app.llm import AssistantResponse


class ApiTests(TestCase):
    def test_root_endpoint_returns_application_status(self) -> None:
        client = TestClient(create_app(runtime=_FakeRuntime()))

        response = client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"application": "Trendly Support Agent", "status": "running"})

    def test_health_endpoint_returns_healthy(self) -> None:
        client = TestClient(create_app(runtime=_FakeRuntime()))

        response = client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "healthy"})

    def test_chat_endpoint_calls_agent_runtime(self) -> None:
        runtime = _FakeRuntime()
        client = TestClient(create_app(runtime=runtime))

        response = client.post("/chat", json={"session_id": "abc", "message": "Can I return TR-4530?"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"session_id": "abc", "response": "Assistant reply."})
        self.assertEqual(runtime.messages, [("abc", "Can I return TR-4530?")])

    def test_chat_endpoint_reuses_injected_runtime(self) -> None:
        runtime = _FakeRuntime()
        client = TestClient(create_app(runtime=runtime))

        client.post("/chat", json={"session_id": "abc", "message": "Where is TR-4530?"})
        client.post("/chat", json={"session_id": "abc", "message": "Can I return it?"})

        self.assertEqual(
            runtime.messages,
            [
                ("abc", "Where is TR-4530?"),
                ("abc", "Can I return it?"),
            ],
        )

    def test_chat_request_validation_rejects_missing_message(self) -> None:
        client = TestClient(create_app(runtime=_FakeRuntime()))

        response = client.post("/chat", json={"session_id": "abc"})

        self.assertEqual(response.status_code, 422)
        self.assertIn("detail", response.json())

    def test_chat_request_validation_rejects_extra_fields(self) -> None:
        client = TestClient(create_app(runtime=_FakeRuntime()))

        response = client.post("/chat", json={"session_id": "abc", "message": "hi", "order_id": "TR-4530"})

        self.assertEqual(response.status_code, 422)

    def test_cors_headers_are_enabled(self) -> None:
        client = TestClient(create_app(runtime=_FakeRuntime()))

        response = client.options(
            "/chat",
            headers={
                "Origin": "http://localhost:8000",
                "Access-Control-Request-Method": "POST",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["access-control-allow-origin"], "*")

    def test_global_exception_handler_returns_500(self) -> None:
        client = TestClient(create_app(runtime=_FailingRuntime()), raise_server_exceptions=False)

        response = client.post("/chat", json={"session_id": "abc", "message": "hello"})

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["detail"], "Internal server error")

    def test_request_id_header_is_returned(self) -> None:
        client = TestClient(create_app(runtime=_FakeRuntime()))

        response = client.get("/health")

        self.assertIn("x-request-id", response.headers)


class _FakeRuntime:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def handle_message(self, *, session_id: str, user_message: str) -> AssistantResponse:
        self.messages.append((session_id, user_message))
        return AssistantResponse(message="Assistant reply.")


class _FailingRuntime:
    def handle_message(self, *, session_id: str, user_message: str) -> AssistantResponse:
        raise RuntimeError("boom")
