"""
llm/providers/openrouter.py — OpenRouter API saglayicisi.

OpenRouter uzerinden calisan modeller icin OpenAI-uyumlu saglayici.
1M baglamli stealth modeller, openrouter/free ve diger OpenRouter modellerini destekler.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from ...core.response import Extracted, ParseStatus, extract
from ..base import Request, Usage

logger = logging.getLogger("reinmann.llm.openrouter")

DEFAULT_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
DEFAULT_KEY = os.environ.get("OPENROUTER_API_KEY", "")


class OpenRouterModel:
    """OpenRouter uzerinden OpenAI-uyumlu bir model.
    llm/base.py ChatModel sozlesmesini uygular.
    """

    MAX_NUM_PREDICT = 8192

    def __init__(
        self,
        model_id: str = "stealth/space-bunny-alpha",
        base_url: str = DEFAULT_URL,
        api_key: str = DEFAULT_KEY,
        family: str = "space_bunny",
        max_context: int = 65536,
        max_concurrency: int = 4,
        timeout: int = 180,
    ) -> None:
        self.model_id = model_id
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY", "")
        self.family = family
        self.max_context = max_context
        self.max_concurrency = max_concurrency
        self.timeout = timeout
        self.last_truncated = False

        self._semaphore = threading.Semaphore(max_concurrency)
        self._active_requests = 0
        self._stats_lock = threading.Lock()
        self._client = None

    def _get_client(self):
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(
                base_url=self.base_url,
                api_key=self.api_key,
                timeout=self.timeout,
                default_headers={
                    "HTTP-Referer": "https://github.com/caglar/reinmann",
                    "X-Title": "Reinmann Mathematical Discovery Core",
                }
            )
        return self._client

    def health(self) -> dict[str, Any]:
        """OpenRouter API erisimini ve model mevcudiyetini teyit eder."""
        out: dict[str, Any] = {"model_id": self.model_id, "ok": False, "url": self.base_url}
        try:
            client = self._get_client()
            models = client.models.list()
            ids = [m.id for m in models.data]
            out["available"] = self.model_id in ids
            out["ok"] = True
            out["total_models"] = len(ids)
        except Exception as exc:  # noqa: BLE001
            out["error"] = f"{type(exc).__name__}: {exc}"
            return out
        return out

    def generate(self, req: Request) -> tuple[Extracted, Usage]:
        """Istegi calistirir, ciktiyi ayristirir, olcumleri dondurur."""
        ex, usage = self._generate_once(req)
        self.last_truncated = ex.status == ParseStatus.TRUNCATED
        if self.last_truncated and req.num_predict < self.MAX_NUM_PREDICT:
            grown = min(self.MAX_NUM_PREDICT, int(req.num_predict * 2))
            ex2, usage2 = self._generate_once(
                Request(
                    prompt=req.prompt,
                    system=req.system,
                    num_predict=grown,
                    temperature=req.temperature,
                    top_p=req.top_p,
                    seed=req.seed,
                    num_ctx=req.num_ctx,
                    schema=req.schema,
                    reproducible=req.reproducible,
                )
            )
            usage.prompt_tokens += usage2.prompt_tokens
            usage.completion_tokens += usage2.completion_tokens
            usage.eval_s = round(usage.eval_s + usage2.eval_s, 3)
            if ex2.ok:
                ex2.notes.append(f"butce {req.num_predict}->{grown} ile tamamlandi")
                return ex2, usage
        return ex, usage

    def _generate_once(self, req: Request) -> tuple[Extracted, Usage]:
        """Tek deneme. max_concurrency semaphore korumasi ve 429/503 retry icerir."""
        temp = 0.0 if req.reproducible else req.temperature
        messages = []
        if req.system:
            messages.append({"role": "system", "content": req.system})
        messages.append({"role": "user", "content": req.prompt})

        max_tokens = min(req.num_predict, self.MAX_NUM_PREDICT)

        client = self._get_client()

        with self._semaphore:
            with self._stats_lock:
                self._active_requests += 1

            t0 = time.perf_counter()
            data = None
            last_err = None

            for attempt in range(8):
                try:
                    kwargs: dict[str, Any] = {
                        "model": self.model_id,
                        "messages": messages,
                        "temperature": temp,
                        "max_tokens": max_tokens,
                    }
                    if temp > 0.0:
                        kwargs["top_p"] = req.top_p
                    if req.seed is not None:
                        kwargs["seed"] = req.seed

                    data = client.chat.completions.create(**kwargs)
                    break
                except Exception as exc:
                    err_msg = str(exc)
                    last_err = exc
                    # 429 Rate Limit veya 503 Overloaded durumunda bekle
                    if "429" in err_msg or "503" in err_msg or "overloaded" in err_msg.lower():
                        sleep_time = 5.0 * (attempt + 1)
                        logger.warning(
                            "OpenRouter %s (attempt %d/8), sleeping %.1fs: %s",
                            self.model_id, attempt + 1, sleep_time, err_msg
                        )
                        time.sleep(sleep_time)
                    else:
                        logger.error("OpenRouter API error on %s: %s", self.model_id, err_msg)
                        break

            wall = time.perf_counter() - t0
            with self._stats_lock:
                self._active_requests -= 1

            if data is None:
                return (
                    Extracted(ParseStatus.REFUSED, error=f"OpenRouter API hatasi: {last_err}"),
                    Usage(eval_s=round(wall, 3)),
                )

            choices = data.choices or []
            msg = choices[0].message if choices else None
            raw = (getattr(msg, "content", None) or "") if msg else ""
            
            # Bazı reasoning modellerinde içerik 'reasoning' alanında olabilir
            reasoning = getattr(msg, "reasoning", None) or ""
            if not raw and reasoning:
                raw = reasoning

            finish = choices[0].finish_reason if choices else None

            u = data.usage
            pt = int(getattr(u, "prompt_tokens", 0) or 0)
            ct = int(getattr(u, "completion_tokens", 0) or 0)

            tok_s = round(ct / wall, 1) if wall > 0 else 0.0
            usage = Usage(
                prompt_tokens=pt,
                completion_tokens=ct,
                eval_s=round(wall, 3),
                tok_s=tok_s,
            )

            ext = extract(
                raw=raw,
                schema=req.schema,
                done_reason=finish,
            )
            return ext, usage
