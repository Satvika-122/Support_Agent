"""Hugging Face Inference API client."""

from __future__ import annotations

import logging
import os
import time
from typing import Any

from app.llm.exceptions import EmptyLLMResponse, LLMConfigurationError, LLMRequestError

logger = logging.getLogger(__name__)


class HuggingFaceClient:
    """Generate text using a Hugging Face hosted model."""

    def __init__(
        self,
        *,
        api_token: str | None = None,
        model: str | None = None,
        fallback_model: str | None = None,
        timeout: float | None = None,
        retries: int | None = None,
    ) -> None:
        self._api_token = api_token or os.getenv("HUGGINGFACE_API_TOKEN")
        raw_model = model or os.getenv("HUGGINGFACE_LLM_MODEL")
        self._model, self._provider = _parse_model_and_provider(raw_model)
        self._fallback_model = fallback_model
        self._timeout = timeout if timeout is not None else float(os.getenv("HUGGINGFACE_TIMEOUT", "30"))
        self._retries = retries if retries is not None else int(os.getenv("HUGGINGFACE_RETRIES", "2"))

    @property
    def model(self) -> str:
        return self._model or ""

    def generate(self, prompt: str) -> str:
        if not self._api_token:
            raise LLMConfigurationError("HUGGINGFACE_API_TOKEN is required")
        if not self._model:
            raise LLMConfigurationError("HUGGINGFACE_LLM_MODEL is required")

        models = (self._model,) if self._fallback_model is None else (self._model, self._fallback_model)
        last_error: Exception | None = None
        for model_index, model in enumerate(models):
            if model_index > 0:
                logger.info("[LLM] Fallback activated model=%s", model)
            for attempt in range(self._retries + 1):
                started_at = time.monotonic()
                try:
                    logger.info("[LLM] Loading model model=%s provider=%s", model, self._provider or "auto")
                    logger.debug("[LLM] Sending prompt model=%s attempt=%s prompt_chars=%s", model, attempt + 1, len(prompt))
                    response = self._request(model, prompt)
                    latency_ms = int((time.monotonic() - started_at) * 1000)
                    logger.info("[LLM] Received response model=%s", model)
                    logger.info("[LLM] Inference latency model=%s latency_ms=%s", model, latency_ms)
                    return response
                except Exception as exc:
                    last_error = exc
                    latency_ms = int((time.monotonic() - started_at) * 1000)
                    logger.warning(
                        "[LLM] Fallback activated model=%s attempt=%s reason=%s latency_ms=%s error=%s",
                        model,
                        attempt + 1,
                        _classify_provider_error(exc),
                        latency_ms,
                        exc,
                    )
                    if attempt < self._retries:
                        time.sleep(min(2**attempt, 4))
        raise LLMRequestError(f"Hugging Face generation failed: {last_error}") from last_error

    def _request(self, model: str, prompt: str) -> str:
        try:
            from huggingface_hub import InferenceClient
        except ImportError as exc:
            raise LLMRequestError("huggingface_hub is required for HuggingFaceClient") from exc

        try:
            client = InferenceClient(token=self._api_token, timeout=self._timeout, provider=self._provider)
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=350,
                temperature=0.2,
            )
        except Exception as exc:
            raise LLMRequestError(f"Hugging Face request failed: {exc}") from exc
        return _extract_generated_text(response)


def _classify_provider_error(exc: Exception) -> str:
    text = str(exc).lower()
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if "quota" in text or "rate limit" in text or "429" in text:
        return "quota_exceeded"
    if "connection" in text or "network" in text or "dns" in text:
        return "network_failure"
    if "not supported" in text or "unavailable" in text or "not found" in text or "model" in text:
        return "unavailable_model"
    return "provider_error"


def _parse_model_and_provider(raw_model: str | None) -> tuple[str | None, str | None]:
    if raw_model is None:
        return None, None
    model = raw_model.strip()
    if not model:
        return None, None
    if "://" in model:
        return model, None
    if ":" not in model:
        return model, None
    model_name, provider = model.rsplit(":", 1)
    if "/" not in model_name or not provider:
        return model, None
    return model_name, provider


def _extract_generated_text(payload: Any) -> str:
    choices = getattr(payload, "choices", None)
    if isinstance(choices, list) and choices:
        first_choice = choices[0]
        message = getattr(first_choice, "message", None)
        content = getattr(message, "content", None)
        if isinstance(content, str) and content.strip():
            return content.strip()
    if isinstance(payload, dict):
        choices = payload.get("choices")
        if isinstance(choices, list) and choices:
            first_choice = choices[0]
            if isinstance(first_choice, dict):
                message = first_choice.get("message")
                if isinstance(message, dict):
                    content = message.get("content")
                    if isinstance(content, str) and content.strip():
                        return content.strip()
                text = first_choice.get("text")
                if isinstance(text, str) and text.strip():
                    return text.strip()
    if isinstance(payload, list) and payload:
        first = payload[0]
        if isinstance(first, dict):
            text = first.get("generated_text") or first.get("summary_text")
            if isinstance(text, str) and text.strip():
                return text.strip()
    if isinstance(payload, dict):
        text = payload.get("generated_text")
        if isinstance(text, str) and text.strip():
            return text.strip()
        if "error" in payload:
            raise LLMRequestError(str(payload["error"]))
    raise EmptyLLMResponse("Hugging Face returned no generated text")
