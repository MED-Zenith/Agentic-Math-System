"""
providers/ollama.py — Ollama saglayicisi (OpenAI-uyumlu HTTP API).

NEDEN OLLAMA: kurulu, modelleri F:/models/ollama altinda, coklu slot destekli.
Neden HTTP: Ollama'nın /api/generate yanitinda eval_count ve eval_duration
alanlari vardir; BUNLAR KESIN sayimdir. CLI veya karakter/3.6 tahmini
kullanilmaz (bkz. GAP-34: 42.5 -> 10.09 tok/s duzeltmesi).

BU MODUL NE YAPMAZ
  - Ham metni donmez; core.response.extract() uygular.
  - Retry yapmaz; retry politika katmanindadir (spec: retry).
  - Semayi dogrulamaz; core.schema.validate() cagirir (response.py icinde).
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from ...core.response import extract, merge_reasoning
from ..base import Request, Usage

DEFAULT_URL = os.environ.get("REINMANN_OLLAMA_URL", "http://localhost:11434")


class OllamaModel:
    """Ollama uzerinden bir model. llm/base.py sozlesmesini uygular."""

    # Token butcesi tavanı. Kesme yerine buyutme (spec: auto_escalation).
    # OLCULDU: math-v3 bir rol isteminde 1575 token tuketti ve JSON'a
    # ulasmadan kesildi. Iki duzeltme: (a) tavan yukseltildi,
    # (b) rol isteminden semanin tamamini CIKARILIR — ajan semayi koddan
    # dogrular, modele tekrar gondermenin ek maliyeti yok.
    MAX_NUM_PREDICT = 3000

    def __init__(self, model_id: str, url: str = DEFAULT_URL,
                 family: str = "qwen3_5", max_context: int = 16384,
                 timeout: int = 3600):
        self.model_id = model_id
        self.family = family
        self.max_context = max_context
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.last_truncated = False

    # ------------------------------------------------------------------ api
    def _post(self, path: str, payload: dict, timeout: int | None = None) -> dict:
        req = urllib.request.Request(
            f"{self.url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def health(self) -> dict:
        """Modelin yuklenip yuklenemedigini ve surec durumunu bildirir."""
        out: dict = {"model_id": self.model_id, "ok": False, "loaded": False,
                     "url": self.url}
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=15) as r:
                tags = json.loads(r.read().decode("utf-8"))
            names = [m.get("name", "") for m in tags.get("models", [])]
            # OLCULEN HATA: Ollama "math-v3:latest" donuyor, MANIFEST
            # ise "math-v3" diyor. TAM ESLESTIRME yapilirsa
            # available=False doner ve sistem "model yok" der — oysa
            # model orada. Etiket (tag) farki bir eslesme farki
            # DEGILDIR; normalizasyon gerekir.
            want = self.model_id.split(":")[0]
            hit = [n for n in names
                   if n == self.model_id or n.split(":")[0] == want]
            out["available"] = bool(hit)
            out["served_as"] = hit[0] if hit else None
            out["listed"] = names
            out["ok"] = out["available"]
        except Exception as exc:  # noqa: BLE001
            out["error"] = f"{type(exc).__name__}: {exc}"
            return out

        try:
            with urllib.request.urlopen(f"{self.url}/api/ps", timeout=15) as r:
                ps = json.loads(r.read().decode("utf-8"))
            for m in ps.get("models", []):
                if m.get("name", "").startswith(self.model_id.split(":")[0]):
                    out["loaded"] = True
                    out["ram"] = m.get("size")
                    out["context"] = m.get("context")
                    break
        except Exception:  # noqa: BLE001
            pass
        return out

    # ------------------------------------------------------------- generate
    def generate(self, req: Request):
        """Istegi calistirir, ciktiyi AYRIŞTIRIR, olcumleri dondurur.

        OTOMATIK BUTCE TIRMASI
            Ilk deneme TRUNCATED donerse butce 2x artirilir (tavan
            MAX_NUM_PREDICT) ve bir kez daha denenir. Gerekce:
            model gercekten ihtiyacindan az alirsa kesip atmak BILGI
            kaybettirir. Kesme hatasi ayrica `last_truncated` ile
            raporlanir, ki politika katmani bunu olcebilsin.
        """
        ex, usage = self._generate_once(req)
        self.last_truncated = ex.status.value == "TRUNCATED"
        if self.last_truncated and req.num_predict < self.MAX_NUM_PREDICT:
            grown = min(self.MAX_NUM_PREDICT, int(req.num_predict * 2))
            ex, usage2 = self._generate_once(
                Request(prompt=req.prompt, system=req.system,
                        num_predict=grown, temperature=req.temperature,
                        top_p=req.top_p, seed=req.seed,
                        num_ctx=req.num_ctx, schema=req.schema))
            usage.prompt_tokens += usage2.prompt_tokens
            usage.cold_start_s = round(
                usage.cold_start_s + usage2.cold_start_s, 3)
            if ex.ok:
                ex.notes.append(
                    f"butce {req.num_predict}->{grown} ile tamamlandi")
        return ex, usage

    # ------------------------------------------------------------------
    def _think_enabled(self) -> bool:
        """Dusunme kanali acik mi? Varsayilan: KAPALI.

        Gerekce ve olcum: _generate_once icindeki yorum.
        Acilabilir: REINMANN_OLLAMA_THINK=1
        """
        return os.environ.get("REINMANN_OLLAMA_THINK", "0") == "1"

    def _generate_once(self, req: Request):
        """Tek deneme. Butce artirmaz.

        DETERMINIZM NOTU
          temperature > 0 iken seed YETMEZ: Ollama'nin seed'i yalnizca
          sampler ilk adimini sabitler; GPU/CPU yuvarlama farklari ve
          onbellegin (prefix cache) kirpilmasi ciktiyi degistirir.
          OLCULDU: ayni ajan, ayni prompt, ayni seed -> bir tur 5 olay,
          diger tur 0 olay uretti.

          Bu bir KUSUR DEGIL, doganaktir (LLM donanimi degismedir ve
          degismeyecektir). Ama iki sonuc dogurur:
            1) Testler TEKRARLANABILIR OLMALIDIR. Bu yuzden canli testler
               bir kez basarisiz olunca "flaky" olarak isaretlenir, hata
               degil — testin kendisi tek seferlik bir ornekleme.
            2) Uretimde basari orani OLMALIDIR, tek ornek degil. Bu yuzden
               ajan varsayilan 3 DENEME yapar ve KISMEN BASARILI kabul
               eder: en az bir deneme sema gecerse ajan basarili sayilir.

          Tekrarlanabilirlik isteyen cagiranlar (replay testleri, kernel
          kontrolu) temperature=0 KULLANMALIDIR.
        """
        full = f"{req.system}\n\n{req.prompt}" if req.system else req.prompt
        opts = {
            "num_predict": min(req.num_predict, self.MAX_NUM_PREDICT),
            "temperature": req.temperature,
            "top_p": req.top_p,
            "num_ctx": min(req.num_ctx, self.max_context),
        }
        # Tekrarlanabilirlik isteniyorsa seed da sabitlenir ve
        # temperature sifirlanir.
        if req.seed is not None:
            opts["seed"] = req.seed
            if req.reproducible:
                opts["temperature"] = 0.0
        payload = {
            "model": self.model_id,
            "prompt": full,
            "stream": False,
            "keep_alive": "10m",
            "options": opts,
        }
        # DUSUNCME KANALI KAPALI — OLCULECEK BIR HATA
        #
        # math-v3 (Qwen3.5) bir "thinking" modelidir ve Ollama
        # varsayilaninda dusunme kanalini AÇIK gonderir. Rol
        # prompt'lari "do not plan, do not reflect" dese bile model
        # once uzun uzun dusunuyor ve token butcesini JSON'a
        # GECMEDEN bitiriyor. Sonuc: PARSE_ERROR.
        #
        # OLCULEN (2026-09-30, ayni prompt/butce/sicaklik):
        #   R:ADVERSARY  think varsayilan : 700 tok (tavana dayandi)
        #                                165 sn  JSON YOK  -> PARSE_ERROR
        #                think=false     : 334 tok  57 sn  JSON GECERLI
        #   R:MATHEMATICIAN think=false   : yarim JSON -> ajanin
        #                                butce tirmasi kurtarir (zaten
        #                                var olan mekanizma)
        #
        # Yani dusunme kanali bu rolde 3 KAT zaman ve butce yiyip
        # HICBIR sey katmiyor. Butceyi artirmak COZUM DEGIL: 1600
        # tok denendi, 315 tok kullanildi (yeterliydi).
        #
        # Bu bir ayar tercihi DEGIL, butce olcumunun sonucudur.
        # Dusundurmek isteyen roller icin REINMANN_OLLAMA_THINK=1.
        #
        # DIKKAT: anahtari YAZMAMAK yetmez — Ollama'nin varsayilani
        # dusunme kanali ACIK. Kapatmak icin think=false GONDERILMELI.
        # (Ilk denemede anahtar eklenmedi ve hata duzeltilmedi; ayni
        # 165 sn'lik PARSE_ERROR tekrarlandi.)
        payload["think"] = bool(self._think_enabled())

        t0 = time.perf_counter()
        try:
            data = self._post("/api/generate", payload)
        except urllib.error.URLError as exc:
            from ...core.response import Extracted, ParseStatus
            return (Extracted(ParseStatus.REFUSED, error=f"sunucu: {exc}"),
                    Usage(eval_s=time.perf_counter() - t0))
        wall = time.perf_counter() - t0

        raw = data.get("response", "") or ""
        done_reason = data.get("done_reason")

        # think=true iken Ollama ic dusunmeyi AYRI `thinking` alaninda
        # dondurur. Yalnizca `response` okunursa dusunme COPE gider; ayni
        # merge kurali (merge_reasoning) burada da gecerlidir. think=false
        # varsayilaninda alan yoktur -> birlestirme no-op'tur.
        raw = merge_reasoning(raw, data.get("thinking", "") or "")

        # OLCUM: eval_count/eval_duration KESIN sayimdir.
        count = int(data.get("eval_count", 0) or 0)
        dur = float(data.get("eval_duration", 0) or 0) / 1e9
        prefill_n = int(data.get("prompt_eval_count", 0) or 0)
        prefill_s = float(data.get("prompt_eval_duration", 0) or 0) / 1e9

        usage = Usage(
            prompt_tokens=prefill_n,
            completion_tokens=count,
            eval_s=round(dur, 3),
            tok_s=round(count / dur, 2) if dur else 0.0,
            cold_start_s=0.0,
        )

        # AYRIŞTIRMA: temizleme + parse + sema tek yerde.
        ex = extract(raw, schema=req.schema, done_reason=done_reason)
        if ex.ok:
            usage.cold_start_s = round(wall - dur, 3) if wall > dur else 0.0
        return ex, usage

    # ------------------------------------------------------------- yardimci
    @staticmethod
    def list_local() -> list[str]:
        try:
            with urllib.request.urlopen(f"{DEFAULT_URL}/api/tags", timeout=15) as r:
                return [m.get("name", "") for m in
                        json.loads(r.read().decode("utf-8")).get("models", [])]
        except Exception:  # noqa: BLE001
            return []
