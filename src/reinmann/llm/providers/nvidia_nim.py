"""
llm/providers/nvidia_nim.py — NVIDIA NIM / Integrate API saglayicisi.

Nemotron ve diger NVIDIA API uzerinden calisan modeller icin OpenAI-uyumlu
saglayici. Concurrency limiti kullanici talebi ve sistem sinirina gore
ayarlanabilir (varsayilan en fazla 8 eszamanli istek).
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

logger = logging.getLogger("reinmann.llm.nvidia_nim")

DEFAULT_URL = os.environ.get("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
DEFAULT_KEY = os.environ.get("NVIDIA_API_KEY", "")


class NvidiaNimModel:
    """NVIDIA NIM / Integrate uzerinden OpenAI-uyumlu bir model.
    llm/base.py ChatModel sozlesmesini uygular.
    """

    MAX_NUM_PREDICT = 4096

    def __init__(
        self,
        model_id: str = "nvidia/nemotron-3-ultra-550b-a55b",
        base_url: str = DEFAULT_URL,
        api_key: str = DEFAULT_KEY,
        family: str = "nemotron",
        max_context: int = 16384,
        max_concurrency: int = 8,
        timeout: int = 180,
    ) -> None:
        # NVIDIA NIM API'sinde harici saglayicilar (z-ai, meta, vb.) cift onek almaz.
        if model_id.startswith("nvidia/") and model_id.count("/") >= 2:
            model_id = model_id[len("nvidia/"):]
        self.model_id = model_id
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or os.environ.get("NVIDIA_API_KEY", "")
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
            self._client = OpenAI(base_url=self.base_url, api_key=self.api_key, timeout=self.timeout)
        return self._client

    def health(self) -> dict[str, Any]:
        """NVIDIA API erisimini ve model mevcudiyetini teyit eder."""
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
        """Istegi calistirir, ciktiyi AYRISTIRIR, olcumleri dondurur.
        Token butcesi dolarsa otomatik buyutur.
        """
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
            extra_body: dict[str, Any] = {}
            if "nemotron" in self.model_id.lower():
                extra_body["chat_template_kwargs"] = {"enable_thinking": False}

            for attempt in range(8):
                try:
                    kwargs: dict[str, Any] = {
                        "model": self.model_id,
                        "messages": messages,
                        "temperature": temp,
                        "max_tokens": max_tokens,
                    }
                    if extra_body:
                        kwargs["extra_body"] = extra_body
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
                            "NVIDIA NIM %s (attempt %d/8), sleeping %.1fs: %s",
                            self.model_id, attempt + 1, sleep_time, err_msg
                        )
                        time.sleep(sleep_time)
                    else:
                        break

            wall = time.perf_counter() - t0
            with self._stats_lock:
                self._active_requests -= 1

            if data is None:
                return (
                    Extracted(ParseStatus.REFUSED, error=f"NVIDIA API hatasi: {last_err}"),
                    Usage(eval_s=round(wall, 3)),
                )

            choices = data.choices or []
            msg = choices[0].message if choices else None
            raw = (getattr(msg, "content", None) or "") if msg else ""
            reasoning = (getattr(msg, "reasoning_content", None) or getattr(msg, "reasoning", None) or "") if msg else ""
            if not raw and reasoning:
                raw = reasoning
            elif raw and reasoning and "[STATEMENT]" in reasoning and "[STATEMENT]" not in raw:
                # Eger cikarim mantigi reasoning_content icindeyse ikisini birlestir
                raw = f"{reasoning}\n\n{raw}"
            finish = choices[0].finish_reason if choices else None

            u = data.usage
            pt = int(getattr(u, "prompt_tokens", 0) or 0)
            ct = int(getattr(u, "completion_tokens", 0) or 0)

            usage = Usage(
                prompt_tokens=pt,
                completion_tokens=ct,
                eval_s=round(wall, 3),
                tok_s=round(ct / wall, 2) if wall > 0 else 0.0,
                cold_start_s=0.0,
            )

            # GLM audit F4.2: no-op 'length if x==length else x' kaldırıldı —
            # finish_reason dogrudan geçirilir (extract TRUNCATED icin kullanir).
            done_reason = finish
            ex = extract(raw, schema=req.schema, done_reason=done_reason)
            return ex, usage
