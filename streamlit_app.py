"""Streamlit transport for the Trendly Support Agent."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import streamlit as st

from app.main import build_runtime
from app.utils.logging import configure_logging


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_SESSION_KEY = "trendly_session_id"
MESSAGES_KEY = "trendly_messages"


def _configure_cloud_environment() -> None:
    os.environ.setdefault("TRENDLY_ORDERS_PATH", str(PROJECT_ROOT / "data" / "orders.json"))
    os.environ.setdefault("TRENDLY_POLICY_PATH", str(PROJECT_ROOT / "data" / "trendly_policy.md"))

    token = _secret("HUGGINGFACE_API_TOKEN")
    if token and not os.getenv("HUGGINGFACE_API_TOKEN"):
        os.environ["HUGGINGFACE_API_TOKEN"] = str(token)

    model = _secret("HUGGINGFACE_LLM_MODEL")
    if model and not os.getenv("HUGGINGFACE_LLM_MODEL"):
        os.environ["HUGGINGFACE_LLM_MODEL"] = str(model)

    log_level = _secret("TRENDLY_LOG_LEVEL")
    if log_level and not os.getenv("TRENDLY_LOG_LEVEL"):
        os.environ["TRENDLY_LOG_LEVEL"] = str(log_level)


def _secret(name: str) -> str | None:
    try:
        value = st.secrets.get(name, None)
    except Exception:
        return None
    return str(value) if value else None


@st.cache_resource(show_spinner="Starting Trendly Support Agent...")
def _runtime():
    configure_logging()
    _configure_cloud_environment()
    return build_runtime()


def _ensure_session() -> None:
    if DEFAULT_SESSION_KEY not in st.session_state:
        st.session_state[DEFAULT_SESSION_KEY] = f"streamlit-{uuid4()}"
    if MESSAGES_KEY not in st.session_state:
        st.session_state[MESSAGES_KEY] = [
            {"role": "assistant", "content": "Hi, welcome to Trendly Support Agent."}
        ]


def _clear_chat() -> None:
    session_id = st.session_state[DEFAULT_SESSION_KEY]
    _runtime().clear_session(session_id)
    st.session_state[DEFAULT_SESSION_KEY] = f"streamlit-{uuid4()}"
    st.session_state[MESSAGES_KEY] = [
        {"role": "assistant", "content": "Hi, welcome to Trendly Support Agent."}
    ]


def main() -> None:
    st.set_page_config(page_title="Trendly Support Agent", page_icon="T", layout="centered")
    _ensure_session()

    st.title("Trendly Support Agent")
    st.caption("Customer support assistant")

    if st.button("Clear chat"):
        _clear_chat()

    for message in st.session_state[MESSAGES_KEY]:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    user_message = st.chat_input("Ask about an order or policy")
    if not user_message:
        return

    st.session_state[MESSAGES_KEY].append({"role": "user", "content": user_message})
    with st.chat_message("user"):
        st.markdown(user_message)

    if user_message.strip().lower() == "stop":
        assistant_message = "Chat stopped. Clear chat to start a new session."
    else:
        with st.spinner("Thinking..."):
            response = _runtime().handle_message(
                session_id=st.session_state[DEFAULT_SESSION_KEY],
                user_message=user_message,
            )
        assistant_message = response.message

    st.session_state[MESSAGES_KEY].append({"role": "assistant", "content": assistant_message})
    with st.chat_message("assistant"):
        st.markdown(assistant_message)


if __name__ == "__main__":
    main()
