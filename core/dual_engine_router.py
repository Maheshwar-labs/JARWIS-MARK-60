# -*- coding: utf-8 -*-
"""
core/dual_engine_router.py - Production Dual-Engine AI Router (Groq + Gemini)
=============================================================================
Features:
  - Persistent HTTP Keep-Alive connection pooling (uses httpx if installed, else
    requests.Session, else pooled http.client.HTTPSConnection -> saves 200-350ms TLS/turn).
  - Independent User Toggles (loaded with mtime-cached zero-overhead hot-reload):
      * enable_gemini_engine (bool)
      * enable_groq_engine   (bool)
      * enable_smart_barge_in (bool)
      * primary_engine       ("auto" | "gemini" | "groq")
  - Circuit Breaker per provider: 3 consecutive failures -> 60s cooldown -> 0ms wasted retries.
  - Groq Whisper-Large-v3-Turbo STT + Groq Llama-3.1-8b-instant / Gemini 2.5 Flash (thinking_budget=0).
"""

from __future__ import annotations

import http.client
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DOWNLOADS_DIR = Path.home() / "Downloads"
CONFIG_PATH = DOWNLOADS_DIR / "telegram_call_config.json"


@dataclass
class EngineConfig:
    enable_gemini: bool = True
    enable_groq: bool = True
    enable_smart_barge_in: bool = True
    primary_engine: str = "auto"  # "auto" (Gemini LLM + Groq STT), "groq", "gemini"
    groq_api_key: str = ""
    groq_stt_model: str = "whisper-large-v3-turbo"
    groq_llm_model: str = "llama-3.1-8b-instant"
    gemini_keys: tuple[str, ...] = ()


class _ConfigHotCache:
    """Thread-safe mtime-cached config loader (zero redundant disk reads)."""

    def __init__(self, path: Path = CONFIG_PATH) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._last_mtime: float = -1.0
        self._cached: EngineConfig = EngineConfig()

    def get(self) -> EngineConfig:
        with self._lock:
            try:
                mtime = self.path.stat().st_mtime if self.path.exists() else 0.0
            except OSError:
                mtime = 0.0

            if mtime != self._last_mtime:
                data: dict[str, Any] = {}
                if self.path.exists():
                    try:
                        data = json.loads(self.path.read_text(encoding="utf-8"))
                    except Exception:
                        data = {}

                g_keys = [
                    str(data.get("gemini_api_key_1") or os.environ.get("GEMINI_API_KEY_1") or "").strip(),
                    str(data.get("gemini_api_key_2") or os.environ.get("GEMINI_API_KEY_2") or "").strip(),
                ]
                self._cached = EngineConfig(
                    enable_gemini=bool(data.get("enable_gemini_engine", True)),
                    enable_groq=bool(data.get("enable_groq_engine", True)),
                    enable_smart_barge_in=bool(data.get("enable_smart_barge_in", True)),
                    primary_engine=str(data.get("primary_voice_engine") or "auto").strip().lower(),
                    groq_api_key=str(data.get("groq_api_key") or os.environ.get("GROQ_API_KEY") or "").strip(),
                    groq_stt_model=str(data.get("groq_stt_model") or "whisper-large-v3-turbo").strip(),
                    groq_llm_model=str(data.get("groq_llm_model") or "llama-3.1-8b-instant").strip(),
                    gemini_keys=tuple(k for k in g_keys if k),
                )
                self._last_mtime = mtime
            return self._cached


class CircuitBreaker:
    """Prevents wasted timeout latency when an upstream provider is down/rate-limited."""

    def __init__(self, failure_threshold: int = 3, cooldown_s: float = 60.0) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self._failures = 0
        self._open_until = 0.0
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:
            if time.monotonic() < self._open_until:
                return False
            return True

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._open_until = 0.0

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._open_until = time.monotonic() + self.cooldown_s
                self._failures = 0


class _GroqKeepAliveClient:
    """
    Persistent TLS Keep-Alive transport for api.groq.com.
    Prefers httpx.Client (HTTP/2 + keep-alive), falls back to requests.Session,
    falls back to a locked persistent http.client.HTTPSConnection.
    """

    HOST = "api.groq.com"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._mode = "stdlib"
        self._httpx_client: Any = None
        self._req_session: Any = None
        self._https_conn: http.client.HTTPSConnection | None = None

        try:
            import httpx
            self._httpx_client = httpx.Client(
                base_url=f"https://{self.HOST}",
                timeout=httpx.Timeout(8.0, connect=3.0),
                limits=httpx.Limits(max_keepalive_connections=4, max_connections=8),
            )
            self._mode = "httpx"
            return
        except Exception:
            pass

        try:
            import requests
            self._req_session = requests.Session()
            self._mode = "requests"
            return
        except Exception:
            pass

    def post(self, path: str, headers: dict[str, str], body: bytes, timeout: float = 8.0) -> tuple[int, bytes]:
        if self._mode == "httpx" and self._httpx_client is not None:
            r = self._httpx_client.post(path, headers=headers, content=body, timeout=timeout)
            return r.status_code, r.content

        if self._mode == "requests" and self._req_session is not None:
            r = self._req_session.post(f"https://{self.HOST}{path}", headers=headers, data=body, timeout=timeout)
            return r.status_code, r.content

        with self._lock:
            for attempt in range(2):
                try:
                    if self._https_conn is None:
                        self._https_conn = http.client.HTTPSConnection(self.HOST, timeout=timeout)
                    hdrs = dict(headers)
                    hdrs["Connection"] = "keep-alive"
                    hdrs["Content-Length"] = str(len(body))
                    self._https_conn.request("POST", path, body=body, headers=hdrs)
                    resp = self._https_conn.getresponse()
                    raw = resp.read()
                    return resp.status, raw
                except Exception:
                    try:
                        if self._https_conn is not None:
                            self._https_conn.close()
                    except Exception:
                        pass
                    self._https_conn = None
                    if attempt == 1:
                        raise
        return 500, b""


class DualEngineRouter:
    """Unified thread-safe Voice STT + LLM router with Circuit Breakers and Keep-Alive."""

    def __init__(self, config_path: Path = CONFIG_PATH) -> None:
        self.cfg_cache = _ConfigHotCache(config_path)
        self.groq_http = _GroqKeepAliveClient()
        self.groq_stt_cb = CircuitBreaker(failure_threshold=3, cooldown_s=45.0)
        self.groq_llm_cb = CircuitBreaker(failure_threshold=3, cooldown_s=45.0)
        self.gemini_cb = CircuitBreaker(failure_threshold=3, cooldown_s=45.0)
        self._gemini_clients: dict[str, Any] = {}
        self._gemini_lock = threading.Lock()

    def get_config(self) -> EngineConfig:
        return self.cfg_cache.get()

    def transcribe_groq_turbo(self, wav_path: str | Path) -> tuple[str, float]:
        """Returns (transcript, latency_ms). Returns ('', ms) if disabled/unavailable."""
        t0 = time.perf_counter()
        cfg = self.get_config()
        if not (cfg.enable_groq and cfg.groq_api_key and self.groq_stt_cb.allow()):
            return "", 0.0

        p = Path(wav_path)
        if not p.exists() or p.stat().st_size < 1000:
            return "", 0.0

        boundary = f"----JarvisPro{uuid.uuid4().hex}"
        audio_bytes = p.read_bytes()
        parts: list[bytes] = []
        for name, val in [
            ("model", cfg.groq_stt_model),
            ("response_format", "json"),
            ("temperature", "0"),
        ]:
            parts.append(
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                f"{val}\r\n".encode("utf-8")
            )
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{p.name}"\r\n'
            f"Content-Type: audio/wav\r\n\r\n".encode("utf-8")
            + audio_bytes
            + b"\r\n"
            + f"--{boundary}--\r\n".encode("utf-8")
        )
        body = b"".join(parts)
        headers = {
            "Authorization": f"Bearer {cfg.groq_api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "Jarvis-Mark60-ProEngine/2.0",
        }
        try:
            status, raw = self.groq_http.post("/openai/v1/audio/transcriptions", headers, body, timeout=7.0)
            ms = (time.perf_counter() - t0) * 1000.0
            if 200 <= status < 300:
                txt = str(json.loads(raw.decode("utf-8", errors="ignore")).get("text") or "").strip()
                self.groq_stt_cb.record_success()
                return txt, ms
            self.groq_stt_cb.record_failure()
        except Exception:
            self.groq_stt_cb.record_failure()
        return "", (time.perf_counter() - t0) * 1000.0

    def _call_groq_llm(self, prompt: str, cfg: EngineConfig) -> tuple[str, float]:
        t0 = time.perf_counter()
        if not (cfg.enable_groq and cfg.groq_api_key and self.groq_llm_cb.allow()):
            return "", 0.0

        body = json.dumps({
            "model": cfg.groq_llm_model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are JARVIS Mark 60 on a live voice call with Maheshwar sir. "
                        "Reply naturally in 1 crisp Hindi/Hinglish sentence (max 16 words). No markdown."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.35,
            "max_tokens": 120,
        }).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {cfg.groq_api_key}",
            "Content-Type": "application/json",
            "User-Agent": "Jarvis-Mark60-ProEngine/2.0",
        }
        try:
            status, raw = self.groq_http.post("/openai/v1/chat/completions", headers, body, timeout=5.5)
            ms = (time.perf_counter() - t0) * 1000.0
            if 200 <= status < 300:
                choices = json.loads(raw.decode("utf-8", errors="ignore")).get("choices") or []
                if choices:
                    txt = str(choices[0].get("message", {}).get("content") or "").strip()
                    if txt:
                        self.groq_llm_cb.record_success()
                        return txt, ms
            self.groq_llm_cb.record_failure()
        except Exception:
            self.groq_llm_cb.record_failure()
        return "", (time.perf_counter() - t0) * 1000.0

    def _get_gemini_client(self, key: str) -> Any:
        with self._gemini_lock:
            cli = self._gemini_clients.get(key)
            if cli is None:
                from google import genai
                cli = genai.Client(api_key=key)
                self._gemini_clients[key] = cli
            return cli

    def _call_gemini_llm(self, prompt: str, cfg: EngineConfig) -> tuple[str, float]:
        t0 = time.perf_counter()
        if not (cfg.enable_gemini and cfg.gemini_keys and self.gemini_cb.allow()):
            return "", 0.0

        try:
            from google.genai import types as gtypes
            gcfg = None
            try:
                gcfg = gtypes.GenerateContentConfig(
                    temperature=0.35,
                    max_output_tokens=150,
                    thinking_config=gtypes.ThinkingConfig(thinking_budget=0),
                )
            except Exception:
                gcfg = None

            for key in cfg.gemini_keys:
                try:
                    cli = self._get_gemini_client(key)
                    kwargs: dict[str, Any] = {"model": "gemini-2.5-flash", "contents": prompt}
                    if gcfg is not None:
                        kwargs["config"] = gcfg
                    resp = cli.models.generate_content(**kwargs)
                    txt = (getattr(resp, "text", None) or "").strip()
                    if txt:
                        self.gemini_cb.record_success()
                        return txt, (time.perf_counter() - t0) * 1000.0
                except Exception:
                    continue
            self.gemini_cb.record_failure()
        except Exception:
            self.gemini_cb.record_failure()
        return "", (time.perf_counter() - t0) * 1000.0

    def generate_reply(self, prompt: str, fallback_gemini: Any = None) -> tuple[str, str, float]:
        """
        Routes prompt according to user's engine preference & ON/OFF toggles.
        Returns (reply_text, engine_used, latency_ms).
        """
        cfg = self.get_config()
        order: list[str]
        if cfg.primary_engine == "groq":
            order = ["groq", "gemini"]
        elif cfg.primary_engine == "gemini":
            order = ["gemini", "groq"]
        else:
            order = ["gemini", "groq"]

        for provider in order:
            if provider == "gemini" and cfg.enable_gemini:
                txt, ms = self._call_gemini_llm(prompt, cfg)
                if txt:
                    return txt, "gemini-2.5-flash", ms
            elif provider == "groq" and cfg.enable_groq:
                txt, ms = self._call_groq_llm(prompt, cfg)
                if txt:
                    return txt, cfg.groq_llm_model, ms

        if cfg.enable_gemini and fallback_gemini is not None:
            t0 = time.perf_counter()
            try:
                txt = str(fallback_gemini.text(prompt, timeout_ms=5000) or "").strip()
                if txt:
                    return txt, "gemini-classic", (time.perf_counter() - t0) * 1000.0
            except Exception:
                pass
        return "", "none", 0.0


_GLOBAL_ROUTER: DualEngineRouter | None = None


def get_router() -> DualEngineRouter:
    global _GLOBAL_ROUTER
    if _GLOBAL_ROUTER is None:
        _GLOBAL_ROUTER = DualEngineRouter()
    return _GLOBAL_ROUTER
