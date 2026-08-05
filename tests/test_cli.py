from __future__ import annotations

from unittest import TestCase

from app.cli import TerminalCLI
from app.llm import AssistantResponse


class TerminalCLITests(TestCase):
    def test_exit_command_stops_loop(self) -> None:
        outputs: list[str] = []
        cli = TerminalCLI(_FakeRuntime(), input_func=_inputs("exit"), output_func=outputs.append)

        cli.run()

        self.assertIn("Trendly Support Assistant", outputs)
        self.assertEqual(outputs[-1], "Goodbye.")

    def test_quit_command_stops_loop(self) -> None:
        outputs: list[str] = []
        cli = TerminalCLI(_FakeRuntime(), input_func=_inputs("quit"), output_func=outputs.append)

        cli.run()

        self.assertEqual(outputs[-1], "Goodbye.")

    def test_clear_command_resets_runtime_session(self) -> None:
        runtime = _FakeRuntime()
        outputs: list[str] = []
        cli = TerminalCLI(runtime, session_id="s1", input_func=_inputs("clear", "exit"), output_func=outputs.append)

        cli.run()

        self.assertEqual(runtime.cleared_sessions, ["s1"])
        self.assertIn("Conversation cleared.", outputs)

    def test_user_message_calls_runtime_and_prints_response(self) -> None:
        runtime = _FakeRuntime()
        outputs: list[str] = []
        cli = TerminalCLI(runtime, session_id="s1", input_func=_inputs("Where is TR-4530?", "exit"), output_func=outputs.append)

        cli.run()

        self.assertEqual(runtime.messages, [("s1", "Where is TR-4530?")])
        self.assertIn("Assistant says hello.", outputs)


class _FakeRuntime:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []
        self.cleared_sessions: list[str] = []

    def handle_message(self, *, session_id: str, user_message: str) -> AssistantResponse:
        self.messages.append((session_id, user_message))
        return AssistantResponse(message="Assistant says hello.")

    def clear_session(self, session_id: str) -> None:
        self.cleared_sessions.append(session_id)


def _inputs(*values: str):
    iterator = iter(values)

    def _input(prompt: str) -> str:
        return next(iterator)

    return _input
