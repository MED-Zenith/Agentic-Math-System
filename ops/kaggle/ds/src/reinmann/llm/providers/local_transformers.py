"""
llm/providers/local_transformers.py — notebook icinde dogrudan calisan
transformers saglayicisi.

NEDEN VAR
  Kaggle'da vLLM sunucusu iki kosuda ayakta olmadi. Sistem, HTTP
  sunucusuna BAGIMLI OLMAMALIDIR: llm/base.py sozlesmesi zaten
  HTTP'yi degil, `ChatModel` protokolunu tanimlar. Bu modul o
  protokolun surec-ici (in-process) gerceklenmesidir.

  Yeni bir mimari karar DEGIL: OllamaModel ve VLLMModel ile ayni
  sozlesme. Kod degismez (INV-23), yalnizca saglayici degisir.

KAPSAM
  Yalnizca TEK istekli (generate) kullanilabilir. Es zamanlilik
  YAPILAMAZ: tek CUDA cihazinda iki thread ayni modeli paylasir ve
  vLLM'in toplama (batching) katmani burada yoktur. Bu yuzden bu
  saglayici OLcum icin KULLANILMAZ; yalnizca sozlesme/zincir
  dogrulamasi icindir. Hiz olcumu icin vLLM ya da benchmark
  notebook'unun dogrudan generate() yolu kullanilir.

SOZLESME
  generate(Request) -> (Extracted, Usage)   (llm/base.py)
  health() -> dict
  Saglayici ham metni DONDURMEZ; core.response.extract() uygular
  (INV-29: kirletici temizleme tek yerde).
"""
from __future__ import annotations

import time
from typing import Any

from ...core.response import Extracted, ParseStatus, extract
from ..base import Request, Usage


class LocalTransformersModel:
    """Surec ici transformers modeli. ChatModel sozlesmesini uygular."""

    def __init__(self, model: Any, tokenizer: Any, model_id: str = "local",
                 family: str = "qwen3_5", max_context: int = 16384):
        self.model = model
        self.tok = tokenizer
        self.model_id = model_id
        self.family = family
        self.max_context = max_context
        self.last_truncated = False

    def health(self) -> dict:
        out: dict[str, Any] = {"model_id": self.model_id, "ok": True,
                               "loaded": True, "in_process": True}
        try:
            dev = next(self.model.parameters()).device
            dtype = str(next(self.model.parameters()).dtype)
            out.update({"device": str(dev), "dtype": dtype})
        except Exception as exc:  # noqa: BLE001
            out.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        return out

    def generate(self, req: Request) -> tuple[Extracted, Usage]:
        """Tek deneme. Bütce artırma YOK (sunucu yok; OllamaModel ile
        aynı davranışı taklit etmek burada yanıltıcı olurdu çünkü
        hata kaynağı bütçe değil sunucudur)."""
        ex, usage = self._once(req)
        self.last_truncated = ex.status.value == "TRUNCATED"
        return ex, usage

    def _once(self, req: Request) -> tuple[Extracted, Usage]:
        import torch

        full = f"{req.system}\n\n{req.prompt}" if req.system else req.prompt
        temp = 0.0 if req.reproducible else req.temperature
        t0 = time.perf_counter()
        try:
            ids = self.tok(full, return_tensors="pt",
                           truncation=True,
                           max_length=min(req.num_ctx, self.max_context))
            ids = {k: v.to(self.model.device) for k, v in ids.items()}
            n_in = int(ids["input_ids"].shape[-1])

            gen_kw: dict[str, Any] = {
                "max_new_tokens": min(req.num_predict, self.MAX_NUM_PREDICT),
                "pad_token_id": self.tok.eos_token_id or 0,
            }
            if temp <= 0.0:
                gen_kw["do_sample"] = False
            else:
                gen_kw["do_sample"] = True
                gen_kw["temperature"] = temp
                gen_kw["top_p"] = req.top_p
            if req.seed is not None:
                torch.manual_seed(req.seed)

            with torch.no_grad():
                out = self.model.generate(**ids, **gen_kw)
            if isinstance(self.model.device, str) or \
                    self.model.device.type == "cuda":
                torch.cuda.synchronize()
            wall = time.perf_counter() - t0

            n_new = int(out.shape[-1]) - n_in
            raw = self.tok.decode(out[0][n_in:], skip_special_tokens=True)
            finish = "length" if n_new >= gen_kw["max_new_tokens"] else "stop"
        except Exception as exc:  # noqa: BLE001
            return (Extracted(ParseStatus.REFUSED,
                              error=f"{type(exc).__name__}: {exc}"),
                    Usage(eval_s=round(time.perf_counter() - t0, 3)))

        usage = Usage(
            prompt_tokens=n_in,
            completion_tokens=n_new,
            eval_s=round(wall, 3),
            # duvar saati: bu yolda kuyruk YOK (tek istek), dolayisiyla
            # duvar saati = gercek uretim suresi. VLLM yolundan farkli
            # olarak burada yaniltici degildir.
            tok_s=round(n_new / wall, 2) if wall > 0 else 0.0,
        )
        ex = extract(raw, schema=req.schema, done_reason=finish)
        return ex, usage

    MAX_NUM_PREDICT = 3000
