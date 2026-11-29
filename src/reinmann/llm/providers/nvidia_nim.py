"""
llm/providers/nvidia_nim.py — NVIDIA NIM / Integrate API saglayicisi.

Nemotron ve diger NVIDIA API uzerinden calisan modeller icin OpenAI-uyumlu
saglayici. Concurrency limiti kullanici talebi ve sistem sinirina gore
ayarlanabilir (varsayilan en fazla 8 eszamanli istek).
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from collections import deque
from typing import Any

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from ...core.response import Extracted, ParseStatus, extract, merge_reasoning
from ..base import Request, Usage

logger = logging.getLogger("reinmann.llm.nvidia_nim")

DEFAULT_URL = os.environ.get("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
DEFAULT_KEY = os.environ.get("NVIDIA_API_KEY", "")
DEFAULT_MAX_RPM = 36


def _resolve_nvidia_rpm(max_rpm: int | None) -> int:
    """Kullanici/ortam RPM limitini cozer (<=0 limiti kapatir; varsayilan 36 <= 40 RPM)."""
    if max_rpm is not None:
        return int(max_rpm)
    env_val = os.environ.get("NVIDIA_MAX_RPM")
    if env_val not in (None, ""):
        try:
            return int(env_val)
        except ValueError:
            logger.warning("Gecersiz NVIDIA_MAX_RPM=%r; varsayilan %d kullaniliyor", env_val, DEFAULT_MAX_RPM)
    return DEFAULT_MAX_RPM


class _SlidingWindowRateLimiter:
    """Is parcacigi guvenli 60 saniyelik kayan pencere RPM sinirlayicisi."""

    def __init__(
        self,
        max_rpm: int,
        window_s: float = 60.0,
        time_fn=time.monotonic,
        sleep_fn=time.sleep,
    ) -> None:
        self.max_rpm = int(max_rpm)
        self.window_s = float(window_s)
        self._time = time_fn
        self._sleep = sleep_fn
        self._lock = threading.Lock()
        self._timestamps: deque[float] = deque()

    def in_window_count(self) -> int:
        with self._lock:
            now = self._time()
            cutoff = now - self.window_s
            while self._timestamps and self._timestamps[0] <= cutoff:
                self._timestamps.popleft()
            return len(self._timestamps)

    def acquire(self, cancel_event: Any = None) -> float:
        """Pencere icinde bosluk acilana kadar bekler; toplam bekleme suresini doner."""
        if self.max_rpm <= 0:
            return 0.0
        waited_total = 0.0
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError("cancelled by race winner")
            wait_s = 0.0
            with self._lock:
                now = self._time()
                cutoff = now - self.window_s
                while self._timestamps and self._timestamps[0] <= cutoff:
                    self._timestamps.popleft()
                if len(self._timestamps) < self.max_rpm:
                    self._timestamps.append(now)
                    return waited_total
                oldest = self._timestamps[0]
                wait_s = max(0.01, (oldest + self.window_s) - now + 0.01)
            if cancel_event is not None:
                if cancel_event.wait(wait_s):
                    raise InterruptedError("cancelled by race winner")
            else:
                self._sleep(wait_s)
            waited_total += wait_s


_RPM_LIMITERS: dict[tuple[str, str, int], _SlidingWindowRateLimiter] = {}
_RPM_LIMITERS_LOCK = threading.Lock()


def _get_rpm_limiter(base_url: str, api_key: str, max_rpm: int) -> _SlidingWindowRateLimiter:
    key_hash = hashlib.sha256((api_key or "").encode("utf-8")).hexdigest()[:16]
    cache_key = (base_url.rstrip("/"), key_hash, int(max_rpm))
    with _RPM_LIMITERS_LOCK:
        lim = _RPM_LIMITERS.get(cache_key)
        if lim is None:
            lim = _SlidingWindowRateLimiter(max_rpm=max_rpm)
            _RPM_LIMITERS[cache_key] = lim
        return lim


class NvidiaNimModel:
    """NVIDIA NIM / Integrate uzerinden OpenAI-uyumlu bir model.
    llm/base.py ChatModel sozlesmesini uygular.
    """

    # Yedek API tavana: glm-5.3 (32K ctx) 16K tamamlamayi rahat alir;
    # nemotron-550b (16K ctx) icin asagida baglama gore kirpilir.
    MAX_NUM_PREDICT = 16384

    def __init__(
        self,
        model_id: str = "nvidia/nemotron-3-ultra-550b-a55b",
        base_url: str = DEFAULT_URL,
        api_key: str = DEFAULT_KEY,
        family: str = "nemotron",
        max_context: int = 16384,
        max_concurrency: int = 8,
        timeout: int = 180,
        max_num_predict: int = 16384,
        max_rpm: int | None = None,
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
        self.max_rpm = _resolve_nvidia_rpm(max_rpm)
        # DERIN DUSUNCE ZAMAN ASIMI: glm-5.3 tek bir cagriyi 15-25 dakikada
        # tamamlar. 180 sn'lik varsayilan onu kesiyordu (HARD_DBN 2026-10-15
        # probu: APITimeoutError). Yuva (MANIFEST.yaml) veya NVIDIA_TIMEOUT
        # ortam degiskeni ile asilir; kod ici model adi sabitlenmez.
        self.timeout = timeout
        # Tamamlama tavani YUVAYA gore degisir: nemotron-3.5-super-vl bir
        # turevde 32000 tok'a ihtiyac duydu (butce yetersiz kalinca cikti
        # kesiliyordu), glm-5.3 icin 16384 yeterli.
        self.max_num_predict = max_num_predict
        self.last_truncated = False
        # Butce/provenance izleri (sessiz davranis yok).
        self.last_budget_clamped = False
        self.last_budget_error = ""
        self.last_max_tokens: int | None = None
        self.last_served_model = ""

        self._semaphore = threading.Semaphore(max_concurrency)
        self._rpm_limiter = _get_rpm_limiter(self.base_url, self.api_key, self.max_rpm)
        self._active_requests = 0
        self._stats_lock = threading.Lock()
        self._client = None

    def _get_client(self):
        with self._stats_lock:
            if self._client is None:
                from openai import OpenAI
                self._client = OpenAI(
                    base_url=self.base_url,
                    api_key=self.api_key,
                    timeout=self.timeout,
                    max_retries=0,
                )
            return self._client

    def health(self) -> dict[str, Any]:
        """NVIDIA API erisimini ve model mevcudiyetini teyit eder."""
        out: dict[str, Any] = {"model_id": self.model_id, "ok": False, "url": self.base_url}
        try:
            client = self._get_client()
            models = client.models.list()
            ids = [m.id for m in models.data]
            out["available"] = self.model_id in ids
            # ok = model GERCEKTEN sunuluyor. Eskiden yalnizca API'ye
            # erisim vardi diye ok=True donuyordu; olmayan model "saglikli"
            # gorunuyordu.
            out["ok"] = bool(out["available"])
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
        empty_thinking_length = (
            req.schema is None
            and ex.finish_reason == "length"
            and not (ex.content or "").strip()
        )
        self.last_truncated = ex.status == ParseStatus.TRUNCATED or empty_thinking_length
        plain_complete = (
            req.schema is None
            and ex.finish_reason == "stop"
            and bool((ex.content or "").strip())
        )
        should_grow = (
            req.cancel_event is None
            and not plain_complete
            and (ex.status == ParseStatus.TRUNCATED or empty_thinking_length)
        )
        if should_grow and req.num_predict < self.max_num_predict:
            if req.cancel_event is not None and req.cancel_event.is_set():
                return ex, usage
            grown = min(self.max_num_predict, int(req.num_predict * 2))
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
                    enable_thinking=req.enable_thinking,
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
        if self.last_budget_clamped and ex.ok:
            ex.notes.append(
                f"butce kirpildi: max_tokens={self.last_max_tokens} "
                f"(istenen {req.num_predict})")
        return ex, usage

    def _create(self, client, kwargs: dict[str, Any], cancel_event=None):
        """Tek API cagrisini yurutur;
        (content, reasoning, finish, usage, served_model) doner.

        NEDEN AKIS (streaming zorunlu — HARD_DBN 20261015):
            Derin dusunen modeller (z-ai/glm-5.3) 15-25 dakika boyunca HICBIR
            byte gondermeden uretebiliyor. NIM gateway bu boslukta baglantiyi
            kesiyor ve `504 Gateway Timeout` donuyordu (olculdu: 302 sn sonra
            InternalServerError 504; iki denemede de ayni sonuc). Istemci
            tarafi timeout 3600 sn olsa bile gateway'i bu durdurmuyor.

            `stream=True` ile gateway her chunk'ta veri gonderiyor; bosluk
            olmadigi icin 504 olusmuyor. Delta parcalari biriktirilip
            AYNI alanlara (content / reasoning_content) konur.
        """
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("cancelled by race winner")
        call_t0 = time.perf_counter()
        wall_limit = min(float(self.timeout), 45.0) if cancel_event is not None else float(self.timeout)
        stream = client.chat.completions.create(
            **dict(kwargs, stream=True, stream_options={"include_usage": True}))
        if cancel_event is not None and cancel_event.is_set():
            try:
                stream.close()
            except Exception:  # noqa: BLE001
                pass
            raise InterruptedError("cancelled by race winner")
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        finish = None
        usage_obj = None
        served_model = ""
        done_ev = threading.Event()
        timed_out_ev = threading.Event()

        def _watch_cancel_and_wall() -> None:
            while not done_ev.is_set():
                if cancel_event is not None and cancel_event.wait(timeout=0.2):
                    if not done_ev.is_set():
                        try:
                            stream.close()
                        except Exception:  # noqa: BLE001
                            pass
                    return
                elif cancel_event is None and done_ev.wait(timeout=0.5):
                    return
                if (time.perf_counter() - call_t0) > wall_limit:
                    timed_out_ev.set()
                    if not done_ev.is_set():
                        try:
                            stream.close()
                        except Exception:  # noqa: BLE001
                            pass
                    return

        threading.Thread(
            target=_watch_cancel_and_wall,
            name="nim-cancel-watch",
            daemon=True,
        ).start()
        try:
            for chunk in stream:
                if cancel_event is not None and cancel_event.is_set():
                    raise InterruptedError("cancelled by race winner")
                if timed_out_ev.is_set() or (time.perf_counter() - call_t0) > wall_limit:
                    raise TimeoutError(f"NVIDIA NIM stream wall timeout ({wall_limit:.0f}s)")
                chunk_usage = getattr(chunk, "usage", None)
                if chunk_usage is not None:
                    usage_obj = chunk_usage
                chunk_model = getattr(chunk, "model", None)
                if chunk_model:
                    # Provenance: istenen ad ile FIILEN yanit veren ad farkli olabilir.
                    served_model = str(chunk_model)
                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    continue
                delta = getattr(choices[0], "delta", None)
                if delta is not None:
                    piece = getattr(delta, "content", None) or ""
                    think = (getattr(delta, "reasoning_content", None)
                             or getattr(delta, "reasoning", None) or "")
                    if piece:
                        content_parts.append(piece)
                    if think:
                        reasoning_parts.append(think)
                if getattr(choices[0], "finish_reason", None):
                    finish = choices[0].finish_reason
        except Exception:
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError("cancelled by race winner")
            if timed_out_ev.is_set():
                raise TimeoutError(f"NVIDIA NIM stream wall timeout ({wall_limit:.0f}s)")
            raise
        finally:
            done_ev.set()
            if cancel_event is not None and cancel_event.is_set():
                try:
                    stream.close()
                except Exception:  # noqa: BLE001
                    pass
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("cancelled by race winner")
        return ("".join(content_parts), "".join(reasoning_parts), finish,
                usage_obj, served_model)

    def _generate_once(self, req: Request) -> tuple[Extracted, Usage]:
        """Tek deneme. 429/503/504 ve okuma zaman asiminda yeniden dener."""
        temp = 0.0 if req.reproducible else req.temperature
        messages = []
        if req.system:
            messages.append({"role": "system", "content": req.system})
        messages.append({"role": "user", "content": req.prompt})

        # Butce: rol istegi + tavan + SLOT BAGLAMI (max_context - tahmini istem).
        # Tahmin: karakter/4 — Ingilizce icin guvenli alt sinir (GAP-34
        # throughput olcumu DEGIL, planlama). nemotron-550b (16K ctx) gibi
        # dar slotlarda tamamlamanin istemi astirip 400 donmesini onler.
        est_prompt = len((req.system or "") + (req.prompt or "")) // 4
        available = self.max_context - est_prompt
        # SESSIZ KUCULTME YOK: istem baglami neredeyse doldurduysa 1024
        # tokenlik sessiz bir kirpma yerine ACIK hata dondurulur.
        if available < 256:
            self.last_budget_error = (
                f"istem baglami asiyor: tahmini istem {est_prompt} token, "
                f"baglam {self.max_context} token")
            self.last_budget_clamped = True
            return (Extracted(ParseStatus.REFUSED,
                              error=self.last_budget_error), Usage())
        max_tokens = min(req.num_predict, self.max_num_predict,
                         max(1024, available))
        self.last_max_tokens = max_tokens
        self.last_budget_clamped = max_tokens < req.num_predict
        self.last_budget_error = ""

        client = self._get_client()

        with self._semaphore:
            with self._stats_lock:
                self._active_requests += 1

            t0 = time.perf_counter()
            data = None
            last_err: Exception | None = None
            extra_body: dict[str, Any] = {}
            # DUSUNME KANALI:
            #   req.enable_thinking verildiyse o esas.
            #   verilmediyse nemotron varsayilani KAPALI (token butcesi
            #   JSON'a girmeden bitmesin diye; olcum: 700 tok butcede 165 sn
            #   JSON YOK, think=false ile 334 tok / 57 sn JSON GECERLI).
            think = req.enable_thinking
            if think is None:
                think = False if "nemotron" in self.model_id.lower() else None
            if think is not None:
                extra_body["chat_template_kwargs"] = {"enable_thinking": think}

            in_race = req.cancel_event is not None
            is_kimi = ("kimi" in self.model_id.lower()) or self.family.lower().startswith("kimi")
            max_attempts = 1 if in_race else 4
            timeout_attempts = 0
            for attempt in range(max_attempts):
                if req.cancel_event is not None and req.cancel_event.is_set():
                    last_err = InterruptedError("cancelled by race winner")
                    break
                try:
                    kwargs: dict[str, Any] = {
                        "model": self.model_id,
                        "messages": messages,
                        "max_tokens": max_tokens,
                    }
                    if is_kimi:
                        # NIM Validation: moonshotai/kimi-k3.1-pro fixes top_p=0.95;
                        # non-thinking uses temperature=0.6 while thinking omits temperature.
                        kwargs["top_p"] = 0.95
                        if think is False:
                            kwargs["temperature"] = 0.6
                    else:
                        kwargs["temperature"] = temp
                        if temp > 0.0:
                            kwargs["top_p"] = req.top_p
                    if extra_body:
                        kwargs["extra_body"] = extra_body
                    if req.seed is not None:
                        kwargs["seed"] = req.seed

                    self._rpm_limiter.acquire(cancel_event=req.cancel_event)
                    data = self._create(client, kwargs, cancel_event=req.cancel_event)
                    break
                except InterruptedError as exc:
                    last_err = exc
                    break
                except Exception as exc:
                    if req.cancel_event is not None and req.cancel_event.is_set():
                        last_err = InterruptedError("cancelled by race winner")
                        break
                    err_msg = str(exc)
                    err_lower = err_msg.lower()
                    last_err = exc
                    # 429 Rate Limit, 503 Overloaded, 504 Gateway Timeout ve
                    # okuma zaman asimlari GECICIDIR. Ancak ardisik zaman asimlari
                    # takilan ucta dakikalarca beklemek yerine yedek yuvaya gecmek
                    # icin en fazla 2 denemede sinirlanir.
                    is_timeout = (
                        isinstance(exc, TimeoutError)
                        or "timed out" in err_lower
                        or "timeout" in err_lower
                    )
                    retryable = (
                        any(code in err_msg for code in ("429", "502", "503", "504"))
                        or "overloaded" in err_lower
                        or is_timeout
                    )
                    if is_timeout:
                        timeout_attempts += 1
                    else:
                        timeout_attempts = 0
                    if retryable and attempt < (max_attempts - 1) and (not is_timeout or timeout_attempts < 2):
                        if is_timeout:
                            sleep_time = 2.0 if in_race else 5.0
                        else:
                            sleep_time = 2.0 if in_race else min(15.0 * (attempt + 1), 120.0)
                        logger.warning(
                            "NVIDIA NIM %s (attempt %d/%d), sleeping %.1fs: %s",
                            self.model_id, attempt + 1, max_attempts, sleep_time, err_msg
                        )
                        if req.cancel_event is not None:
                            if req.cancel_event.wait(sleep_time):
                                break
                        else:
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

            # GLM audit (HARD_DBN 2026-10-15): derin-dusunen modeller ic
            # dusunmeyi AYRI alanda dondurur. Yalnizca `content` okundugu icin
            # glm-5.3'te 1378 sn'lik gercek dusunme COPE gidiyordu. Iki alan
            # da okunur ve TEK ham metinde birlestirilir (merge_reasoning);
            # extract() sonra thinking/content olarak AYRI AYRI geri verir.
            content, reasoning, finish, u, served_model = data
            self.last_served_model = served_model
            raw = merge_reasoning(content, reasoning)

            pt = int(getattr(u, "prompt_tokens", 0) or 0)
            ct = int(getattr(u, "completion_tokens", 0) or 0)
            if not pt and not ct:
                # Gateway `stream_options.include_usage`'i yok saydiysa:
                # olcum YOK saymak yerine karakter/4 kestirimi kullan ve
                # bunu not olarak dus (GAP-34: bu bir PLANLAMA olcumudur).
                prompt_chars = sum(len(str(m.get("content") or ""))
                                   for m in messages)
                pt = prompt_chars // 4
                ct = len(raw) // 4
                usage_estimated = True
            else:
                usage_estimated = False

            usage = Usage(
                prompt_tokens=pt,
                completion_tokens=ct,
                eval_s=round(wall, 3),
                tok_s=round(ct / wall, 2) if wall > 0 else 0.0,
                cold_start_s=0.0,
                served_model=served_model,
            )

            # GLM audit F4.2: no-op 'length if x==length else x' kaldırıldı —
            # finish_reason dogrudan geçirilir (extract TRUNCATED icin kullanir).
            done_reason = finish
            ex = extract(raw, schema=req.schema, done_reason=done_reason)
            if usage_estimated:
                ex.notes.append("usage kestirimi (gateway usage donmedi)")
            return ex, usage
