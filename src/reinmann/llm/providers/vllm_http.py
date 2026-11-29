"""
llm/providers/vllm_http.py — vLLM OpenAI-uyumlu sunucusu icin saglayici.

NEDEN AYRI BIR SAGLAYICI
  OllamaModel Ollama'nin OZEL API'sine (/api/generate) gider ve
  eval_count/eval_duration alanlarini okur. Kaggle'da Ollama YOKTUR;
  GPU'da vLLM sunucusu durur ve OpenAI uyumlu /v1/completions
  uclar. Iki protokol farklidir.

  Buradaki cozum KOD DEGISIKLIGI DEGIL, YENI SLOT COZUMUDUR
  (spec/resources.json ilkesi: "politika donanimi bilmez"). Roller
  bu modulu bilmez; llm/base.py ChatModel sozlesmesini gosterir,
  yalnizca bu saglayici o sozlesmeyi uygular.

SOZLESME UYUMU (llm/base.py)
  generate(Request) -> (Extracted, Usage)
  health() -> dict
  Saglayici ham metni DONDURMEZ; core.response.extract() uygular.
  Boylece "kirletici temizleme kurali" tek yerde kalir (INV-29).

OLCUM DILIMI
  vLLM yanitinda usage.prompt_tokens / completion_tokens vardir ve
  KESIN sayimdir. sure olcumu istemci tarafinda perf_counter ile
  yapilir; boylece kuyruk gecikmesi de iceride kalir.
  (Karakter/3.6 tahmini KULLANILMAZ — GAP-34: 42.5 -> 10.09 tok/s
  duzeltmesi.)

KURULUM (Kaggle)
  pip install vllm
  vllm serve <model> --tensor-parallel-size 2 --max-model-len 16384
  VEYA bu modulun yaninda sunucu kurulur (ops/kaggle/notebook).
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

from ...core.response import Extracted, ParseStatus, extract, merge_reasoning
from ..base import Request, Usage

DEFAULT_URL = os.environ.get("REINMANN_VLLM_URL", "http://localhost:8000")


class VLLMModel:
    """vLLM OpenAI-uyumlu sunucusu uzerinden bir model.

    llm/base.py ChatModel sozlesmesini UYGULAR. Ajanlar farki
    gormez; yalnizca registry'de secilir.
    """

    # OllamaModel ile ayni tavan mantigi; TPU v5e-8 sunucusu 64K baglam
    # acar (vllm --max-model-len 65536) -> derin dusunce rollerinin 32768
    # token tamamlama butcesi buraya kadar sigar.
    MAX_NUM_PREDICT = 32768

    def __init__(self, model_id: str, url: str = DEFAULT_URL,
                 family: str = "qwen3_5", max_context: int = 16384,
                 timeout: int = 3600, api_key: str = "ollama"):
        self.model_id = model_id
        self.family = family
        self.max_context = max_context
        self.url = url.rstrip("/")
        self.timeout = timeout
        # OpenAI-uyumlu Authorization; "ollama" = anahtar YOK (yerel sunucu).
        # Kaggle TPU tuneli KAGGLE_TPU_API_KEY isterse Bearer olarak gider.
        self.api_key = api_key
        self.last_truncated = False

    def _headers(self) -> dict:
        """Ortak HTTP basliklari. Anahtar gercekse Bearer eklenir."""
        h = {"Content-Type": "application/json"}
        if self.api_key and self.api_key not in ("ollama", ""):
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    # ------------------------------------------------------------------ api
    def _post(self, path: str, payload: dict,
              timeout: int | None = None) -> dict:
        req = urllib.request.Request(
            f"{self.url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(),
            method="POST")
        with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def health(self) -> dict:
        """Sunucu ayakta mi, model listede mi?

        Ajan cagrisindan ONCE calisir: sunucu yoksa ajanlar deneme
        deneme baglanip sure harcar. Bu erken teyit, hatanin
        "model bozuk" sanilmasi yerine "sunucu yok" demesini saglar.
        """
        out: dict[str, Any] = {"model_id": self.model_id, "ok": False,
                               "url": self.url}
        try:
            req = urllib.request.Request(
                f"{self.url}/v1/models", headers=self._headers())
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read().decode("utf-8"))
            ids = [m.get("id", "") for m in data.get("data", [])]
            # GLM audit F4.2: bos model listesi artik 'available' DEMEZ (fail-closed).
            # Eski: model_id in ids or not ids -> bos liste her modeli 'uygun' sanirdi.
            out["available"] = self.model_id in ids
            out["served"] = ids
            out["ok"] = bool(ids) and out["available"]
        except Exception as exc:  # noqa: BLE001
            out["error"] = f"{type(exc).__name__}: {exc}"
            return out
        return out

    # ------------------------------------------------------------- generate
    def generate(self, req: Request) -> tuple[Extracted, Usage]:
        """Istegi calistirir, ciktiyi AYRIŞTIRIR, olcumleri dondurur.

        OTOMATIK BUTCE TIRMASI
            OllamaModel ile ayni davranis: TRUNCATED donerse butce 2x
            artirilir ve bir kez daha denenir. Kesme hatasi
            `last_truncated` ile ayrica raporlanir.
        """
        ex, usage = self._generate_once(req)
        self.last_truncated = ex.status.value == "TRUNCATED"
        if self.last_truncated and req.num_predict < self.MAX_NUM_PREDICT:
            grown = min(self.MAX_NUM_PREDICT, int(req.num_predict * 2))
            ex, usage2 = self._generate_once(
                Request(prompt=req.prompt, system=req.system,
                        num_predict=grown, temperature=req.temperature,
                        top_p=req.top_p, seed=req.seed,
                        num_ctx=req.num_ctx, schema=req.schema,
                        reproducible=req.reproducible))
            usage.prompt_tokens += usage2.prompt_tokens
            usage.completion_tokens += usage2.completion_tokens
            usage.eval_s = round(usage.eval_s + usage2.eval_s, 3)
            if ex.ok:
                ex.notes.append(
                    f"butce {req.num_predict}->{grown} ile tamamlandi")
        return ex, usage

    def _generate_once(self, req: Request) -> tuple[Extracted, Usage]:
        """Tek deneme. Butce artirmaz.

        DETERMINIZM
          temperature>0 iken seed YETMEZ (bkz. llm/base.py Request).
          reproducible=True ise temperature 0'a cekilir; vLLM
          greedy sampling'de belirlenimci sonuc verir.
        """
        full = f"{req.system}\n\n{req.prompt}" if req.system else req.prompt
        temp = 0.0 if req.reproducible else req.temperature

        payload: dict[str, Any] = {
            "model": self.model_id,
            "prompt": full,
            "max_tokens": min(req.num_predict, self.MAX_NUM_PREDICT),
            "temperature": temp,
            "top_p": req.top_p,
            "stream": False,
        }
        if req.seed is not None:
            payload["seed"] = req.seed
        if temp == 0.0:
            # greedy: top_p anlamsiz ve bazi sunucular reddeder
            payload.pop("top_p", None)

        t0 = time.perf_counter()
        try:
            data = self._post("/v1/completions", payload)
        except urllib.error.URLError as exc:
            return (Extracted(ParseStatus.REFUSED, error=f"sunucu: {exc}"),
                    Usage(eval_s=round(time.perf_counter() - t0, 3)))
        except Exception as exc:  # noqa: BLE001
            return (Extracted(ParseStatus.REFUSED,
                              error=f"{type(exc).__name__}: {exc}"),
                    Usage(eval_s=round(time.perf_counter() - t0, 3)))
        wall = time.perf_counter() - t0

        # --- yanit ayristirma (saglayiciya ozgu) -----------------------
        choices = data.get("choices") or []
        raw = choices[0].get("text", "") if choices else ""
        # vLLM'nin dusunen modelleri (Qwen3, GLM vb.) ic dusunmeyi
        # `reasoning_content` / `reasoning` alaninda AYRI dondurur. Yalnizca
        # `text` okunursa dusunme COPE gider; merge_reasoning ile ikisi
        # birlestirilir, extract() ayirir.
        reasoning = ""
        if choices:
            reasoning = (choices[0].get("reasoning_content")
                         or choices[0].get("reasoning") or "")
        raw = merge_reasoning(raw, reasoning)
        finish = choices[0].get("finish_reason") if choices else None

        # --- OLCUM: usage alanlari KESIN sayimdir ----------------------
        u = data.get("usage") or {}
        pt = int(u.get("prompt_tokens", 0) or 0)
        ct = int(u.get("completion_tokens", 0) or 0)
        usage = Usage(
            prompt_tokens=pt,
            completion_tokens=ct,
            eval_s=round(wall, 3),
            # vLLM gercek uretim suresini ayri vermeyebilir; duzgun
            # oldugunda kullan, degilse duvar saati. char/3.6 YOK.
            tok_s=round(ct / wall, 2) if wall > 0 else 0.0,
            cold_start_s=0.0,
        )

        # GLM audit F4.2: 'length if finish=="length" else finish' tam bir
        # no-op'tu. finish_reason zaten OpenAI-uyumlu ('length'/'stop'/...);
        # extract() done_reason=='length' kontrolünü TRUNCATED siniflamasi icin
        # kullanir — dogrudan geçir.
        done_reason = finish
        ex = extract(raw, schema=req.schema, done_reason=done_reason)
        if ex.ok:
            usage.cold_start_s = 0.0
        return ex, usage

    # ------------------------------------------------------------- yardimci
    @staticmethod
    def list_served(url: str = DEFAULT_URL) -> list[str]:
        try:
            with urllib.request.urlopen(f"{url.rstrip('/')}/v1/models",
                                        timeout=15) as r:
                return [m.get("id", "") for m in
                        json.loads(r.read().decode("utf-8")).get("data", [])]
        except Exception:  # noqa: BLE001
            return []
