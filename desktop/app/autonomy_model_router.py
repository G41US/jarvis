"""Task-aware cloud/local model routing for the JARVIS autonomy planner.

The router only returns text. It never authorizes or executes tools; the
AutonomyGovernor remains the independent permission boundary.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any


class ModelRouteError(RuntimeError):
    pass


class AutonomyModelRouter:
    def __init__(self, namespace: dict[str, Any], environ=None, http_post=None):
        self.ns = namespace
        self.http_post = http_post
        self.env = environ if environ is not None else os.environ
        self.provider = self.env.get("JARVIS_AUTONOMY_PROVIDER", "auto").strip().lower()
        if self.provider not in {"auto", "groq", "ollama", "openai-compatible"}:
            self.provider = "auto"
        self.endpoint = self.env.get("JARVIS_AUTONOMY_BASE_URL", "").strip().rstrip("/")
        self.api_key = self.env.get("JARVIS_AUTONOMY_API_KEY", "").strip()
        self.default_model = self.env.get("JARVIS_AUTONOMY_MODEL", "").strip()
        self.fallback = self.env.get("JARVIS_AUTONOMY_FALLBACK", "local").strip().lower() != "none"
        self._health_lock = threading.Lock()
        self._health = {
            name: {"calls": 0, "failures": 0, "last_latency_ms": None,
                   "last_success_at": None, "last_error": None}
            for name in ("groq", "ollama", "openai-compatible")
        }

    def _record_health(self, provider: str, elapsed: float, error: Exception | None = None) -> None:
        with self._health_lock:
            item = self._health[provider]
            item["calls"] += 1
            item["last_latency_ms"] = round(elapsed * 1000, 1)
            if error is None:
                item["last_success_at"] = time.time()
                item["last_error"] = None
            else:
                item["failures"] += 1
                item["last_error"] = f"{type(error).__name__}: {str(error)[:180]}"

    def _model(self, task: str, provider: str) -> str:
        task_key = "JARVIS_AUTONOMY_MODEL_" + str(task).upper().replace("-", "_")
        configured = self.env.get(task_key, "").strip()
        if configured:
            return configured
        if self.default_model and provider == "openai-compatible":
            return self.default_model
        if provider == "groq":
            return self.ns.get("GROQ_MODEL", "openai/gpt-oss-120b")
        return self.ns.get("OLLAMA_MODEL", "llama3.2:3b")

    def status(self) -> dict:
        custom_ready = bool(self.endpoint and self.default_model)
        groq_ready = bool(self.ns.get("groq_client") and self.ns.get("_groq_create"))
        ollama_ready = bool(self.ns.get("ollama") and self.ns.get("OLLAMA_MODEL"))
        return {
            "preference": self.provider,
            "custom_cloud_configured": custom_ready,
            "groq_available": groq_ready,
            "local_available": ollama_ready,
            "fallback_enabled": self.fallback,
            "secrets_configured": bool(self.api_key),
            "provider_health": self.health(),
        }

    def health(self) -> dict:
        # Never expose API keys, endpoint credentials, prompts or response text.
        with self._health_lock:
            return {name: dict(values) for name, values in self._health.items()}

    def _groq(self, messages: list, task: str, temperature: float, max_tokens: int) -> str:
        create = self.ns.get("_groq_create")
        if not callable(create) or not self.ns.get("groq_client"):
            raise ModelRouteError("Groq is not configured.")
        response = create(
            model=self._model(task, "groq"), messages=messages, stream=False,
            temperature=temperature, max_tokens=max_tokens,
        )
        content = response.choices[0].message.content
        if not content:
            raise ModelRouteError("Groq returned an empty response.")
        return str(content)

    def _ollama(self, messages: list, task: str, temperature: float, max_tokens: int) -> str:
        client = self.ns.get("ollama")
        if client is None:
            raise ModelRouteError("Ollama is not available.")
        response = client.chat(
            model=self._model(task, "ollama"),
            messages=messages,
            options={"temperature": temperature, "num_predict": max_tokens},
        )
        content = (response.get("message") or {}).get("content", "")
        if not content:
            raise ModelRouteError("Ollama returned an empty response.")
        return str(content)

    def _openai_compatible(self, messages: list, task: str, temperature: float, max_tokens: int) -> str:
        if not self.endpoint or not self.default_model:
            raise ModelRouteError("Configure JARVIS_AUTONOMY_BASE_URL and JARVIS_AUTONOMY_MODEL.")
        if self.http_post is None:
            import requests
            http_post = requests.post
        else:
            http_post = self.http_post
        url = self.endpoint if self.endpoint.endswith("/chat/completions") else self.endpoint + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        response = http_post(
            url, headers=headers,
            json={
                "model": self._model(task, "openai-compatible"),
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "stream": False,
            },
            timeout=(8, 90),
        )
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        if not content:
            raise ModelRouteError("OpenAI-compatible provider returned an empty response.")
        return str(content)

    def complete(self, messages: list, task: str = "planner",
                 temperature: float = 0.2, max_tokens: int = 1200) -> str:
        if not isinstance(messages, list) or not messages:
            raise ValueError("messages must be a non-empty list")
        preferred = self.provider
        if preferred == "auto":
            order = ["groq", "openai-compatible", "ollama"]
        else:
            order = [preferred]
            if self.fallback:
                order += [p for p in ("groq", "openai-compatible", "ollama") if p != preferred]
        errors = []
        for provider in order:
            started = time.monotonic()
            try:
                if provider == "groq":
                    result = self._groq(messages, task, temperature, max_tokens)
                elif provider == "ollama":
                    result = self._ollama(messages, task, temperature, max_tokens)
                elif provider == "openai-compatible":
                    result = self._openai_compatible(messages, task, temperature, max_tokens)
                else:
                    continue
                self._record_health(provider, time.monotonic() - started)
                return result
            except Exception as exc:
                self._record_health(provider, time.monotonic() - started, exc)
                errors.append(f"{provider}: {type(exc).__name__}: {str(exc)[:240]}")
        raise ModelRouteError("No autonomy model provider succeeded. " + " | ".join(errors))
