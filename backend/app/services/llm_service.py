"""Reusable Google Gemini chat model service via LangChain."""

import asyncio
import json
import logging
import re
from typing import Any, TypeVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, ValidationError

from app.core.config import settings

logger = logging.getLogger(__name__)

TModel = TypeVar("TModel", bound=BaseModel)


class LLMServiceError(Exception):
    """Raised when Gemini chat model configuration or generation fails."""


def is_quota_or_rate_limit_error(exc: Exception) -> bool:
    """Return whether an exception indicates API quota exhaustion or rate limiting."""
    combined = f"{type(exc).__name__} {exc}".lower()
    return any(
        token in combined
        for token in ("ratelimit", "resourceexhausted", "resource_exhausted", "429", "quota")
    )


def should_try_fallback_model(exc: Exception) -> bool:
    """Return whether a failure warrants trying an alternate Gemini model."""
    if is_quota_or_rate_limit_error(exc):
        return True
    combined = f"{type(exc).__name__} {exc}".lower()
    return any(
        token in combined
        for token in (
            "unavailable",
            "503",
            "not_found",
            "notfound",
            "404",
            "deadline_exceeded",
            "504",
            "timeout",
        )
    )


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Strip optional markdown code fences and parse a JSON object."""
    cleaned = raw_text.strip()
    fence_match = re.match(
        r"^```(?:json)?\s*\n?(.*?)\n?```$",
        cleaned,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("Model response did not contain a valid JSON object.")
        parsed = json.loads(cleaned[start : end + 1])

    if not isinstance(parsed, dict):
        raise ValueError("Expected a JSON object from the language model.")
    return parsed


class LLMService:
    """Provides configured ChatGoogleGenerativeAI instances and LCEL helpers."""

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        temperature: float | None = None,
        fallback_models: list[str] | None = None,
    ) -> None:
        self._api_key = api_key if api_key is not None else settings.GOOGLE_API_KEY
        self._model_name = (
            model_name if model_name is not None else settings.GEMINI_CHAT_MODEL
        )
        self._temperature = (
            temperature if temperature is not None else settings.GEMINI_TEMPERATURE
        )
        if fallback_models is not None:
            self._fallback_models = [
                m for m in fallback_models if m and m != self._model_name
            ]
        elif model_name is None:
            self._fallback_models = [
                m for m in settings.GEMINI_FALLBACK_MODELS if m != self._model_name
            ]
        else:
            self._fallback_models = []
        self._chat_model: BaseChatModel | None = None

    def get_fallback_model_names(self) -> list[str]:
        """Return ordered fallback Gemini chat model names for this service."""
        return list(self._fallback_models)

    def _build_chat_model(self, model_name: str) -> BaseChatModel:
        key = self._api_key.strip()
        if not key:
            raise LLMServiceError("Language model service is not configured.")
        try:
            return ChatGoogleGenerativeAI(
                model=model_name,
                api_key=key,
                temperature=self._temperature,
                request_timeout=settings.LLM_REQUEST_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            logger.error(
                "Failed to initialize Gemini chat model (%s).",
                type(exc).__name__,
            )
            raise LLMServiceError(
                "Language model service could not be initialized."
            ) from exc

    def get_chat_model(self, model_name: str | None = None) -> BaseChatModel:
        """Return a configured ChatGoogleGenerativeAI Runnable."""
        if model_name is not None:
            return self._build_chat_model(model_name)
        if self._chat_model is None:
            self._chat_model = self._build_chat_model(self._model_name)
        return self._chat_model

    async def ainvoke_structured_json(
        self,
        prompt: ChatPromptTemplate,
        variables: dict[str, Any],
        schema_cls: type[TModel],
        *,
        max_attempts: int = 2,
    ) -> TModel:
        """Run an LCEL prompt chain and parse/validate JSON output safely."""
        candidate_models: list[str | None] = [None]
        if type(self) is LLMService and self._api_key.strip():
            candidate_models.extend(self._fallback_models)

        last_error: Exception | None = None
        saw_quota_error = False

        for model_override in candidate_models:
            chat_model = (
                self.get_chat_model()
                if model_override is None
                else self.get_chat_model(model_override)
            )
            chain = prompt | chat_model | StrOutputParser()

            for attempt in range(max_attempts):
                try:
                    raw_output = str(await chain.ainvoke(variables))
                    payload = extract_json_object(raw_output)
                    return schema_cls.model_validate(payload)
                except (ValueError, ValidationError) as exc:
                    last_error = exc
                    logger.warning(
                        "Structured LLM output parsing failed on attempt %d (%s).",
                        attempt + 1,
                        type(exc).__name__,
                    )
                except Exception as exc:
                    last_error = exc
                    err_name = type(exc).__name__
                    logger.error("Gemini API call failed (%s).", err_name)
                    if is_quota_or_rate_limit_error(exc):
                        saw_quota_error = True
                        break
                    if should_try_fallback_model(exc):
                        if (
                            model_override == candidate_models[-1]
                            and attempt < max_attempts - 1
                        ):
                            await asyncio.sleep(1.0)
                            continue
                        break
                    raise LLMServiceError(
                        "Failed to generate a response from the language model."
                    ) from exc

            if last_error is not None and isinstance(last_error, (ValueError, ValidationError)):
                raise LLMServiceError(
                    "Language model returned an invalid structured response."
                ) from last_error

        if saw_quota_error:
            raise LLMServiceError(
                "Gemini API rate limit or daily quota exceeded. Please try again shortly."
            ) from last_error
        raise LLMServiceError(
            "Failed to generate a response from the language model."
        ) from last_error
