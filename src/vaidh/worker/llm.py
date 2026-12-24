"""Model calls. Every request that leaves this process was reserved with the supervisor first."""

from __future__ import annotations

import os
import random
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from .client import Client, GatewayError, sleep
from .context import Prompt

T = TypeVar("T", bound=BaseModel)
KEY_NAME = "GEMINI_API_KEY"
TRANSIENT = frozenset({408, 429, 500, 502, 503, 504, 529})


class ModelUnavailable(Exception):
    """No usable answer could be obtained: budget, daily limit or repeated errors."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class RequestFailed(Exception):
    def __init__(self, message: str, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


@dataclass
class Reply:
    text: str
    input_tokens: int | None
    output_tokens: int | None


def _safe(message: str) -> str:
    """Error text that cannot contain the key."""
    key = os.environ.get(KEY_NAME, "")
    return (message.replace(key, "[redacted]") if key else message)[:500]


class Gemini:
    """One request per call. The SDK's own retries and follow-up requests are switched off, because
    they would be sent without being counted."""

    def __init__(self) -> None:
        from google import genai

        self._client = genai.Client(api_key=os.environ[KEY_NAME])

    def send(self, model: str, system: str, user: str, schema: dict[str, Any], settings: dict) -> Reply:
        from google.genai import errors, types

        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=schema,
            max_output_tokens=settings["max_output_tokens"],
            thinking_config=types.ThinkingConfig(
                thinking_level=types.ThinkingLevel(settings["thinking_level"].upper())
            ),
            automatic_continuation=False,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            http_options=types.HttpOptions(timeout=int(settings["timeout_seconds"] * 1000)),
        )
        try:
            response = self._client.models.generate_content(model=model, contents=user, config=config)
        except errors.APIError as error:
            raise RequestFailed(
                _safe(f"HTTP {error.code} {error.status}: {error.message}"), error.code in TRANSIENT
            ) from None
        except Exception as error:  # network and timeout errors come from the SDK's HTTP library
            raise RequestFailed(_safe(f"{type(error).__name__}: {error}"), True) from None
        usage = response.usage_metadata
        output = None
        if usage and usage.candidates_token_count is not None:
            output = usage.candidates_token_count + (usage.thoughts_token_count or 0)
        return Reply(response.text or "", usage.prompt_token_count if usage else None, output)


class LanguageModel:
    def __init__(self, client: Client, prompts: dict[str, dict[str, str]], settings: dict[str, Any]) -> None:
        self._client = client
        self._prompts = prompts
        self._max_retries, self._wait = settings["max_retries"], settings["retry_wait"]
        self._max_wait = settings["max_wait"]
        self._gemini: Gemini | None = None
        self._lock = threading.Lock()

    def ask(
        self,
        module: str,
        role: str,
        prompt: str | Prompt,
        schema: type[T],
        task_id: str | None = None,
        may_resend: Callable[[], bool] = lambda: True,
    ) -> T:
        """A validated answer. An answer that does not fit the schema gets one repair attempt.
        `may_resend` is asked before each retry or repair, so that a caller can keep calls for later."""
        user = prompt if isinstance(prompt, str) else prompt.text()
        context = None if isinstance(prompt, str) else prompt.report()
        text = self._send(module, role, user, schema, "first", task_id, may_resend, context)
        try:
            return schema.model_validate_json(text)
        except ValidationError as error:
            problems = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'answer'}: {e['msg']}" for e in error.errors()[:5]
            )
        if not may_resend():
            raise ModelUnavailable("invalid_output", f"{module}: not valid JSON, and no call to spare")
        repair = (
            f"{user}\n\nYour previous answer did not fit the required JSON format.\nProblems: {problems}\n"
            f"Previous answer:\n{text[:4000]}\n\nReturn the corrected JSON only."
        )
        text = self._send(module, role, repair, schema, "repair", task_id, may_resend, context)
        try:
            return schema.model_validate_json(text)
        except ValidationError:
            raise ModelUnavailable("invalid_output", f"{module}: no valid JSON after one repair") from None

    def _send(
        self,
        module: str,
        role: str,
        user: str,
        schema: type[BaseModel],
        attempt: str,
        task_id: str | None,
        may_resend: Callable[[], bool],
        context: dict[str, Any] | None,
    ) -> str:
        prompt = self._prompts[module]
        request = {
            "role": role,
            "module": module,
            "prompt_version": prompt["version"],
            "system": prompt["text"],
            "user": user,
            "schema": schema.model_json_schema(),
        }
        for tries in range(self._max_retries + 1):
            grant = self._reserve(request, attempt if tries == 0 else "retry", task_id, context)
            started = time.monotonic()
            report: dict[str, Any] = {"call_id": grant["call_id"], "task_id": task_id}
            try:
                reply = self._reply(grant, request)
            except RequestFailed as error:
                latency = round(time.monotonic() - started, 3)
                status = "error" if error.transient else "rejected"
                self._client.request("llm_report", **report, status=status, error=str(error), latency=latency)
                if not error.transient or tries == self._max_retries or not may_resend():
                    raise ModelUnavailable("request_failed", str(error)) from None
                sleep(self._pause(tries))
                continue
            self._client.request(
                "llm_report",
                **report,
                status="ok",
                response=reply.text,
                input_tokens=reply.input_tokens,
                output_tokens=reply.output_tokens,
                latency=round(time.monotonic() - started, 3),
            )
            return reply.text
        raise AssertionError("unreachable")

    def _pause(self, tries: int) -> float:
        """Doubles with each try up to the cap. Half of it is random, so that callers do not return
        together."""
        longest = min(self._max_wait, self._wait * 2**tries)
        return longest / 2 + random.random() * longest / 2  # noqa: S311

    def _reserve(
        self, request: dict[str, Any], attempt: str, task_id: str | None, context: dict[str, Any] | None
    ) -> dict[str, Any]:
        message = {"request": request, "attempt": attempt, "task_id": task_id, "context": context}
        while True:
            try:
                return self._client.request("llm_reserve", **message)
            except GatewayError as error:
                if error.code != "rate_limited":
                    raise ModelUnavailable(error.code, str(error)) from None
                sleep(float(error.data["retry_after"]))

    def _reply(self, grant: dict[str, Any], request: dict[str, Any]) -> Reply:
        saved = grant["saved"]
        if saved is not None:
            if saved.get("error"):
                raise RequestFailed(saved["error"], transient=True)
            return Reply(saved["response"], saved["input_tokens"], saved["output_tokens"])
        with self._lock:
            if self._gemini is None:
                self._gemini = Gemini()
        return self._gemini.send(
            grant["model"], request["system"], request["user"], request["schema"], grant["settings"]
        )


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)
