"""Terminal interface for the Trendly assistant."""

from __future__ import annotations

import logging
from collections.abc import Callable

from app.runtime import AgentRuntime

logger = logging.getLogger(__name__)


class TerminalCLI:
    """Small terminal loop over AgentRuntime."""

    def __init__(
        self,
        runtime: AgentRuntime,
        *,
        session_id: str = "local-cli",
        input_func: Callable[[str], str] = input,
        output_func: Callable[[str], None] = print,
    ) -> None:
        self._runtime = runtime
        self._session_id = session_id
        self._input = input_func
        self._output = output_func

    def run(self) -> None:
        self._output("-------------------------------------")
        self._output("Trendly Support Assistant")
        self._output("-------------------------------------")
        while True:
            try:
                user_input = self._input("> ").strip()
            except EOFError:
                self._output("Goodbye.")
                return

            if not user_input:
                continue

            command = user_input.lower()
            if command in ("exit", "quit"):
                self._output("Goodbye.")
                return
            if command == "clear":
                self._runtime.clear_session(self._session_id)
                self._output("Conversation cleared.")
                continue

            logger.info("[CLI] User message received")
            response = self._runtime.handle_message(session_id=self._session_id, user_message=user_input)
            self._output(response.message)
