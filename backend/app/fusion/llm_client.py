from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

_ENV_LOADED = False
_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_ENV_CANDIDATES = [_BACKEND_ROOT / ".env", _BACKEND_ROOT.parent / ".env"]

DEFAULT_LLM_BASE_URL = "http://10.3.68.122:30088/llm-gw/v1"
DEFAULT_LLM_MODEL = "deepseek-v4.1-flash"
DEFAULT_FALLBACK_MODELS = (
    "deepseek-v4.1-flash",
    "glm-5.3-flash-test",
    "qwen3.8-27b",
    "deepseek-v4-flash",
)
_NON_CHAT_KEYWORDS = ("embed", "bge-", "rerank", "whisper", "tts", "dall-e")


def load_local_env(force: bool = False) -> None:
    """Load key=value pairs from backend/.env into os.environ without overriding explicit env vars."""
    global _ENV_LOADED
    if _ENV_LOADED and not force:
        return
    for env_path in _ENV_CANDIDATES:
        if not env_path.is_file():
            continue
        try:
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and (force or key not in os.environ or not os.environ.get(key)):
                    os.environ[key] = val
        except OSError:
            continue
    _ENV_LOADED = True


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    api_key: str
    model: str
    fallback_models: tuple[str, ...]
    timeout_seconds: float

    @property
    def configured(self) -> bool:
        key = self.api_key.strip()
        return bool(key) and key.lower() not in ("your_api_key_here", "changeme", "none", "null")

    @property
    def host_display(self) -> str:
        parsed = urlparse(self.base_url)
        return parsed.netloc or self.base_url


def get_llm_config() -> LLMConfig:
    cur_key = (os.getenv("LLM_API_KEY") or "").strip().lower()
    if not cur_key or cur_key in ("your_api_key_here", "changeme", "none", "null"):
        load_local_env(force=True)
    else:
        load_local_env(force=False)

    base_url = (os.getenv("LLM_BASE_URL") or DEFAULT_LLM_BASE_URL).strip().rstrip("/")
    api_key = (os.getenv("LLM_API_KEY") or "").strip()
    model = (os.getenv("LLM_MODEL") or DEFAULT_LLM_MODEL).strip()

    raw_fb = (os.getenv("LLM_FALLBACK_MODELS") or "").strip()
    if raw_fb:
        fb_list = [m.strip() for m in raw_fb.split(",") if m.strip()]
    else:
        fb_list = list(DEFAULT_FALLBACK_MODELS)

    ordered: list[str] = []
    for m in [model, *fb_list]:
        if m and m not in ordered:
            ordered.append(m)

    try:
        timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "90"))
    except ValueError:
        timeout = 90.0
    return LLMConfig(
        base_url=base_url,
        api_key=api_key,
        model=model,
        fallback_models=tuple(ordered),
        timeout_seconds=max(10.0, min(timeout, 180.0)),
    )


class LLMNotConfiguredError(RuntimeError):
    """Raised when LLM_API_KEY is missing or still a placeholder."""


class LLMCallError(RuntimeError):
    """Raised when upstream LLM gateway returns an HTTP/network/parsing error."""


def extract_json_object(raw_text: str) -> Any:
    """Robustly parse JSON returned by an LLM (handles <think> blocks, ```json fences, and surrounding prose)."""
    text = (raw_text or "").strip()
    if not text:
        raise LLMCallError("LLM 返回内容为空，无法解析 JSON。")

    # Strip reasoning <think>...</think> blocks emitted by reasoning models
    text = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()

    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    for start_ch, end_ch in (("{", "}"), ("[", "]")):
        s_idx = text.find(start_ch)
        e_idx = text.rfind(end_ch)
        if s_idx != -1 and e_idx > s_idx:
            try:
                return json.loads(text[s_idx : e_idx + 1])
            except json.JSONDecodeError:
                continue

    raise LLMCallError(f"LLM 输出不是合法 JSON：{text[:220]}")


def _is_chat_model_id(model_id: str) -> bool:
    low = model_id.lower()
    return not any(tok in low for tok in _NON_CHAT_KEYWORDS)


class OpenAICompatibleLLMClient:
    """
    Zero-SDK OpenAI Chat Completions client via httpx with automatic model discovery &
    multi-model failover (if the primary model returns 4xx/5xx on the gateway, automatically
    discovers live chat models via GET /models and tries the next healthy model).
    """

    def __init__(self, config: LLMConfig | None = None) -> None:
        self.config = config or get_llm_config()
        self.active_model: str = self.config.model
        self._discovered_models: list[str] | None = None
        self._lock = threading.Lock()
        self.usage_stats: dict[str, int] = {
            "calls": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "reasoning_tokens": 0,
            "total_tokens": 0,
            "elapsed_ms": 0,
        }

    def ensure_configured(self) -> None:
        if not self.config.configured:
            raise LLMNotConfiguredError(
                "尚未配置 LLM_API_KEY。请先在 backend/.env 中填入你的校内大模型网关或 OpenAI 兼容 API Key 后重试。"
            )

    def _client_kwargs(self) -> dict[str, Any]:
        is_lan = self.config.host_display.startswith(("10.", "127.", "192.168.", "172."))
        return {
            "timeout": self.config.timeout_seconds,
            "follow_redirects": True,
            "trust_env": not is_lan,
        }

    def _discover_chat_models(self) -> list[str]:
        """Query GET /models once to discover exact live chat model IDs registered on the gateway."""
        if self._discovered_models is not None:
            return self._discovered_models
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Accept": "application/json",
        }
        discovered: list[str] = []
        try:
            with httpx.Client(**self._client_kwargs()) as client:
                resp = client.get(f"{self.config.base_url}/models", headers=headers)
                if resp.status_code == 200:
                    payload = resp.json()
                    data = payload.get("data") if isinstance(payload, dict) else payload
                    if isinstance(data, list):
                        for entry in data:
                            mid = str(entry.get("id") or "").strip() if isinstance(entry, dict) else ""
                            if mid and _is_chat_model_id(mid) and mid not in discovered:
                                discovered.append(mid)
        except Exception:  # noqa: BLE001
            pass

        # Prioritize DeepSeek V4.1 -> Qwen -> GLM -> others
        def _priority(mid: str) -> tuple[int, str]:
            low = mid.lower()
            if "4.1" in low:
                return (0, low)
            if "qwen" in low:
                return (1, low)
            if "glm" in low:
                return (2, low)
            if "deepseek" in low:
                return (3, low)
            return (4, low)

        discovered.sort(key=_priority)
        self._discovered_models = discovered
        return discovered

    def _post_single_model(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float,
        max_tokens: int,
        json_mode: bool,
    ) -> str:
        endpoint = f"{self.config.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": model_id,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        t0 = time.monotonic()
        with httpx.Client(**self._client_kwargs()) as client:
            resp = client.post(endpoint, headers=headers, json=payload)
            if resp.status_code == 400 and json_mode:
                payload.pop("response_format", None)
                resp = client.post(endpoint, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        elapsed_ms = max(1, int((time.monotonic() - t0) * 1000))

        usage = data.get("usage") if isinstance(data, dict) else None
        with self._lock:
            if isinstance(usage, dict):
                details = usage.get("completion_tokens_details") or {}
                p_tok = int(usage.get("prompt_tokens") or 0)
                c_tok = int(usage.get("completion_tokens") or 0)
                r_tok = int(details.get("reasoning_tokens") or 0) if isinstance(details, dict) else 0
                t_tok = int(usage.get("total_tokens") or (p_tok + c_tok))
                self.usage_stats["calls"] += 1
                self.usage_stats["prompt_tokens"] += p_tok
                self.usage_stats["completion_tokens"] += c_tok
                self.usage_stats["reasoning_tokens"] += r_tok
                self.usage_stats["total_tokens"] += t_tok
                self.usage_stats["elapsed_ms"] += elapsed_ms
            else:
                self.usage_stats["calls"] += 1
                self.usage_stats["elapsed_ms"] += elapsed_ms

        choices = data.get("choices") or []
        if not choices:
            raise LLMCallError(f"模型 {model_id} 响应缺少 choices 字段。")
        message = choices[0].get("message") or {}
        content = message.get("content")
        finish_reason = choices[0].get("finish_reason")
        if isinstance(content, str) and content.strip():
            return content.strip()
        # Some reasoning models place draft text in reasoning_content when max_tokens is hit
        reasoning = message.get("reasoning_content")
        if isinstance(reasoning, str) and "{" in reasoning and "}" in reasoning:
            return reasoning.strip()
        raise LLMCallError(
            f"模型 {model_id} 返回内容为空（finish_reason={finish_reason}，可能思考链耗尽 token）。"
        )

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.0,
        max_tokens: int = 8192,
        json_mode: bool = False,
        require_json: bool = False,
    ) -> str:
        self.ensure_configured()

        candidates: list[str] = []
        for m in (self.active_model, *self.config.fallback_models):
            if m and m not in candidates:
                candidates.append(m)

        errors: list[str] = []
        tried: set[str] = set()
        idx = 0
        discovered_added = False

        def _append_discovered() -> None:
            nonlocal discovered_added
            if discovered_added:
                return
            discovered_added = True
            for d_mid in self._discover_chat_models():
                if d_mid not in tried and d_mid not in candidates:
                    candidates.append(d_mid)

        while idx < len(candidates):
            model_id = candidates[idx]
            idx += 1
            if model_id in tried:
                continue
            tried.add(model_id)

            try:
                content = self._post_single_model(
                    model_id,
                    system_prompt,
                    user_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=json_mode,
                )
                if require_json:
                    extract_json_object(content)
                self.active_model = model_id
                return content
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code if exc.response is not None else 0
                preview = exc.response.text[:160] if exc.response is not None else ""
                errors.append(f"{model_id}: HTTP {status} {preview}")
                if status == 401:
                    raise LLMCallError(f"API Key 鉴权失败（HTTP 401）：{preview}") from exc
                _append_discovered()
                continue
            except httpx.TimeoutException:
                errors.append(f"{model_id}: 请求超时({self.config.timeout_seconds:.0f}s)")
                _append_discovered()
                continue
            except LLMCallError as exc:
                # Empty content / unparseable JSON on one model -> failover to next healthy model
                errors.append(f"{model_id}: {exc}")
                _append_discovered()
                continue
            except Exception as exc:  # noqa: BLE001
                raise LLMCallError(
                    f"无法连接大模型网关（{self.config.host_display}）：{exc}。"
                    "若在校园网外调用校内网关，请先连接学校 VPN 或关闭代理 TUN 模式。"
                ) from exc

        raise LLMCallError(
            "所有候选模型均调用失败（" + " | ".join(errors[:4]) + "）"
        )

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.0,
        max_tokens: int = 8192,
    ) -> Any:
        raw = self.chat(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=True,
            require_json=True,
        )
        return extract_json_object(raw)
