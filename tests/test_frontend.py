from __future__ import annotations

from pathlib import Path
from unittest import TestCase


FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"


class FrontendTests(TestCase):
    def test_frontend_files_exist(self) -> None:
        self.assertTrue((FRONTEND_DIR / "index.html").exists())
        self.assertTrue((FRONTEND_DIR / "style.css").exists())
        self.assertTrue((FRONTEND_DIR / "script.js").exists())

    def test_frontend_uses_only_vanilla_assets(self) -> None:
        html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")

        self.assertIn('href="/frontend/style.css"', html)
        self.assertIn('src="/frontend/script.js"', html)
        self.assertNotIn("react", html.lower())
        self.assertNotIn("vue", html.lower())
        self.assertNotIn("streamlit", html.lower())
        self.assertNotIn("gradio", html.lower())

    def test_chat_ui_contains_required_controls(self) -> None:
        html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")

        self.assertIn('id="messages"', html)
        self.assertIn('id="typingIndicator"', html)
        self.assertIn('id="messageInput"', html)
        self.assertIn('id="sendButton"', html)
        self.assertIn('id="clearChat"', html)

    def test_javascript_calls_only_chat_endpoint(self) -> None:
        script = (FRONTEND_DIR / "script.js").read_text(encoding="utf-8")

        self.assertIn('fetch("/chat"', script)
        self.assertIn('method: "POST"', script)
        self.assertNotIn("app.", script)
        self.assertNotIn("python", script.lower())

    def test_javascript_supports_session_storage_enter_and_clear(self) -> None:
        script = (FRONTEND_DIR / "script.js").read_text(encoding="utf-8")

        self.assertIn("sessionStorage", script)
        self.assertIn('event.key === "Enter"', script)
        self.assertIn("clearButtonEl.addEventListener", script)
        self.assertIn("scrollTop", script)

    def test_javascript_starts_with_welcome_message(self) -> None:
        script = (FRONTEND_DIR / "script.js").read_text(encoding="utf-8")

        self.assertIn('WELCOME_MESSAGE = "Hi, welcome to Trendly Support Agent"', script)
        self.assertIn('messages = [{ role: "assistant", content: WELCOME_MESSAGE }]', script)

    def test_javascript_stops_only_on_exact_stop_keyword(self) -> None:
        script = (FRONTEND_DIR / "script.js").read_text(encoding="utf-8")

        self.assertIn('text.toLowerCase() === "stop"', script)
        self.assertIn('appendMessage("assistant", "Chat stopped.")', script)
        self.assertNotIn('text.toLowerCase() === "exit"', script)

    def test_css_supports_bubbles_spinner_and_responsive_layout(self) -> None:
        css = (FRONTEND_DIR / "style.css").read_text(encoding="utf-8")

        self.assertIn(".message.user", css)
        self.assertIn(".message.assistant", css)
        self.assertIn(".typing-indicator", css)
        self.assertIn(".spinner", css)
        self.assertIn("@media", css)
