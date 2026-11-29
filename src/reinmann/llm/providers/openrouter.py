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

from ...core.response import Extracted, ParseStatus, extract, merge_reasoning
from ..base import Request, Usage

logger = logging.getLogger("reinmann.llm.openrouter")

DEFAULT_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
DEFAULT_KEY = os.environ.get("OPENROUTER_API_KEY", "")

FREE_MODEL_ALLOWLIST = ("openrouter/free",)


def is_free_openrouter_model(model_id: str) -> bool:
    """OpenRouter modelinin sifir maliyetli (:free veya allowlist) oldugunu dogrular."""
    mid = (model_id or "").strip()
    return mid.endswith(":free") or mid in FREE_MODEL_ALLOWLIST


class OpenRouterModel:
    """OpenRouter uzerinden OpenAI-uyumlu, yalnizca ucretsiz katman modeli.
    llm/base.py ChatModel sozlesmesini uygular.
    """

    MAX_NUM_PREDICT = 8192

    def __init__(
        self,
        model_id: str = "nvidia/nemotron-3-ultra-550b-a55b:free",
        base_url: str = DEFAULT_URL,
        api_key: str = DEFAULT_KEY,
        family: str = "nemotron",
        max_context: int = 1000000,
        max_concurrency: int = 4,
        timeout: int = 60,
        max_num_predict: int = 8192,
    ) -> None:
        if not is_free_openrouter_model(model_id) and os.environ.get("REINMANN_ALLOW_PAID_OPENROUTER") != "1":
            raise ValueError(
                f"Parali OpenRouter modeli yasaklandi (yalnizca :free veya openrouter/free): {model_id}"
            )
        self.model_id = model_id
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY", "")
        self.family = family
        self.max_context = max_context
        self.max_concurrency = max_concurrency
        self.timeout = timeout
        self.MAX_NUM_PREDICT = max_num_predict
        self.last_truncated = False

        self._semaphore = threading.Semaphore(max_concurrency)
        self._active_requests = 0
        self._stats_lock = threading.Lock()
        self._client = None
        self._no_think_rejected = False

    def _get_client(self):
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(
                base_url=self.base_url,
                api_key=self.api_key,
                timeout=self.timeout,
                max_retries=0,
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
            out["ok"] = bool(out["available"])
            out["total_models"] = len(ids)
        except Exception as exc:  # noqa: BLE001
            out["error"] = f"{type(exc).__name__}: {exc}"
            return out
        return out

    def generate(self, req: Request) -> tuple[Extracted, Usage]:
        """Istegi calistirir, ciktiyi ayristirir, olcumleri dondurur."""
        ex, usage = self._generate_once(req)
        incomplete_length = (
            ex.finish_reason == "length"
            and (
                not (ex.content or "").strip()
                or (req.schema is None and "\\boxed{" not in (ex.content or ""))
            )
        )
        self.last_truncated = ex.status == ParseStatus.TRUNCATED or incomplete_length
        plain_complete = (
            req.schema is None
            and ex.finish_reason == "stop"
            and bool((ex.content or "").strip())
        )
        should_grow = (
            req.cancel_event is None
            and not plain_complete
            and self.last_truncated
            and req.num_predict < self.MAX_NUM_PREDICT
        )
        if should_grow:
            grown = min(self.MAX_NUM_PREDICT, max(2048, int(req.num_predict * 2)))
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
                    enable_thinking=False,
                    cancel_event=req.cancel_event,
                )
            )
            usage.prompt_tokens += usage2.prompt_tokens
            usage.completion_tokens += usage2.completion_tokens
            usage.eval_s = round(usage.eval_s + usage2.eval_s, 3)
            usage.served_model = usage2.served_model or usage.served_model
            if ex2.ok or (req.schema is None and bool((ex2.content or "").strip())):
                ex2.notes.append(f"butce {req.num_predict}->{grown} ile tamamlandi")
                return ex2, usage
            if ex2.status == ParseStatus.REFUSED:
                return ex2, usage
        return ex, usage

    def _generate_once(self, req: Request) -> tuple[Extracted, Usage]:
        """Tek deneme. max_concurrency semaphore korumasi, zorunlu-reasoning butce kontrolu ve 429/503 retry icerir."""
        if req.cancel_event is not None and req.cancel_event.is_set():
            return Extracted(ParseStatus.REFUSED, error="cancelled by race winner"), Usage()

        temp = 0.0 if req.reproducible else req.temperature
        messages = []
        if req.system:
            messages.append({"role": "system", "content": req.system})
        messages.append({"role": "user", "content": req.prompt})

        max_tokens = min(req.num_predict, self.MAX_NUM_PREDICT)
        effort = "low" if (req.enable_thinking is False or max_tokens <= 4096) else "medium"
        if req.enable_thinking is False:
            if self._no_think_rejected:
                eb_candidates: list[dict[str, Any] | None] = [
                    {"reasoning": {"effort": "low"}},
                    None,
                ]
            else:
                eb_candidates = [
                    {"reasoning": {"enabled": False}},
                    {"reasoning": {"effort": "low"}},
                    None,
                ]
        else:
            eb_candidates = [{"reasoning": {"effort": effort}}, None]
        eb_idx = 0
        rate_retries = 0
        empty_retries = 0

        client = self._get_client()

        with self._semaphore:
            with self._stats_lock:
                self._active_requests += 1

            t0 = time.perf_counter()
            data = None
            last_err = None

            for _ in range(len(eb_candidates) + 3):
                if req.cancel_event is not None and req.cancel_event.is_set():
                    last_err = InterruptedError("cancelled by race winner")
                    break
                cur_eb = eb_candidates[eb_idx]
                try:
                    kwargs: dict[str, Any] = {
                        "model": self.model_id,
                        "messages": messages,
                        "temperature": temp,
                        "max_tokens": max_tokens,
                    }
                    if cur_eb is not None:
                        kwargs["extra_body"] = cur_eb
                    if temp > 0.0:
                        kwargs["top_p"] = req.top_p
                    if req.seed is not None:
                        kwargs["seed"] = req.seed

                    data = client.chat.completions.create(**kwargs)
                    _choices = getattr(data, "choices", None) or []
                    _msg = getattr(_choices[0], "message", None) if _choices else None
                    _c_chk = (getattr(_msg, "content", None) or "") if _msg else ""
                    _r_chk = (
                        (getattr(_msg, "reasoning", None) or getattr(_msg, "reasoning_content", None) or "")
                        if _msg else ""
                    )
                    if not (_c_chk.strip() or _r_chk.strip()):
                        data = None
                        if empty_retries == 0:
                            empty_retries += 1
                            sleep_time = 1.5
                            logger.warning(
                                "Provider %s (%s) returned empty HTTP 200 response; retrying once in %.1fs",
                                self.model_id, self.base_url, sleep_time,
                            )
                            if req.cancel_event is not None:
                                if req.cancel_event.wait(sleep_time):
                                    last_err = InterruptedError("cancelled by race winner")
                                    break
                            else:
                                time.sleep(sleep_time)
                            continue
                        last_err = RuntimeError("empty HTTP 200 response (no choices/content)")
                        logger.warning(
                            "Provider %s (%s) switching to next priority fallback after repeated empty HTTP 200",
                            self.model_id, self.base_url,
                        )
                        break
                    break
                except Exception as exc:
                    err_msg = str(exc)
                    last_err = exc
                    err_low = err_msg.lower()
                    if (
                        eb_idx + 1 < len(eb_candidates)
                        and "400" in err_msg
                        and (
                            "reasoning" in err_low
                            or "extra_body" in err_low
                            or "mandatory" in err_low
                            or "thinking" in err_low
                        )
                    ):
                        if cur_eb == {"reasoning": {"enabled": False}}:
                            self._no_think_rejected = True
                        eb_idx += 1
                        logger.info(
                            "Provider %s rejected reasoning extra_body=%s; downgrading to %s",
                            self.model_id, cur_eb, eb_candidates[eb_idx],
                        )
                        continue
                    if rate_retries == 0 and ("429" in err_msg or "503" in err_msg or "overloaded" in err_low):
                        rate_retries += 1
                        sleep_time = 1.5
                        logger.warning(
                            "Provider %s (%s) busy/rate-limited, quick retry in %.1fs before priority fallback: %s",
                            self.model_id, self.base_url, sleep_time, err_msg[:120]
                        )
                        if req.cancel_event is not None:
                            if req.cancel_event.wait(sleep_time):
                                break
                        else:
                            time.sleep(sleep_time)
                    else:
                        logger.warning("Provider %s (%s) switching to next priority fallback: %s", self.model_id, self.base_url, err_msg[:140])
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
            content = (getattr(msg, "content", None) or "") if msg else ""
            # Reasoning modelleri ic dusunmeyi `reasoning` ya da
            # `reasoning_content` alaninda AYRI dondurur. Iki alan da okunur
            # ve merge_reasoning ile TEK ham metinde birlestirilir; boylece
            # dusunme kaybolmaz, extract() thinking/content olarak ayirir.
            reasoning = ""
            if msg:
                reasoning = (getattr(msg, "reasoning", None)
                             or getattr(msg, "reasoning_content", None) or "")
            raw = merge_reasoning(content, reasoning)

            finish = choices[0].finish_reason if choices else None

            u = data.usage
            pt = int(getattr(u, "prompt_tokens", 0) or 0)
            ct = int(getattr(u, "completion_tokens", 0) or 0)
            served_model = str(getattr(data, "model", "") or self.model_id)

            tok_s = round(ct / wall, 1) if wall > 0 else 0.0
            usage = Usage(
                prompt_tokens=pt,
                completion_tokens=ct,
                eval_s=round(wall, 3),
                tok_s=tok_s,
                served_model=served_model,
            )

            ext = extract(
                raw=raw,
                schema=req.schema,
                done_reason=finish,
            )
            return ext, usage
