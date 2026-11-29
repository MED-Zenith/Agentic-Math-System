"""
llm/base.py — model saglayicilari icin arayuz.

TUM SAGLAYICILAR BU sozlesmeyi uygular. Roller modelin ne oldugunu BILMEZ;
yalnizca bu arayuzu cagirir. Boylece model degistiginde roller degismez
(llm/roles.yaml degisir, kod degismez).

ZORUNLU: saglayici ham metni DONDURMEZ, kendisi core/response.extract()
uygular ve Extracted dondurur. Boylece "kirletici temizleme kurali" tek
yerde kalir (INV-29).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from ..core.response import Extracted


@dataclass
class Request:
    """Tek uretim istegi."""

    prompt: str
    system: str = ""
    num_predict: int = 700          # rol/rol + token butcesi (spec: token_budgets)
    temperature: float = 0.2
    top_p: float = 1.0
    seed: int | None = None
    num_ctx: int = 16384
    schema: dict | None = None      # dogrulanacak sema; None ise atlanir

    # Tekrarlanabilirlik. temperature>0 iken seed YETMEZ: Ollama'da seed
    # yalnizca sampler ilk adimini sabitler; onbellek kirpilmasi ve
    # yuvarlama farklari ciktiyi degistirir. OLCULDU: ayni ajan, ayni
    # prompt, ayni seed -> bir tur 5 olay, diger tur 0 olay.
    # Tekrarlanabilir sonuc isteyenler (replay, kernel kontrolu) True
    # demalidir; o durumda temperature 0'a cekilir.
    reproducible: bool = False

    # DUSUNME KANALI (dusunen modeller icin). None = saglayicinin/modelin
    # varsayilani. True = ic dusunme ACIK (`reasoning_content` ayri akista),
    # False = dusunme KAPALI (tum uretim `content` alaninda).
    #
    # NEDEN AYRI ALAN (HARD_DBN 20261015): derin-dusunen bir model ic dusunme
    # kanalini kapatmadigi sure butceyi TAMAMEN `reasoning_content`'e yiyip
    # `content`yi bos birakabiliyor (olculdu: 32000 tok'a kadar, glm-5.3 ve
    # nemotron-3.5-super-vl). Bazi roller iki sekli de ister: ic dusunme IZ
    # icin, yazili turetme IZ'in "serbest matematik" bolumu icin. Ayni model,
    # ayni istem, iki cagri:
    #   * enable_thinking=True  -> iz bolum 1A (reasoning_content)
    #   * enable_thinking=False -> iz bolum 1B (content)
    enable_thinking: bool | None = None
    cancel_event: Any = None

    def with_feedback(self, note: str, attempts: int) -> "Request":
        """Yeniden denemede hatayi modele geri bildir.

        Gerekce: model ayni hatayi tekrarlarsa bu KENDISI bir bulgudur ve
        dongu kapatilir (spec: retry.prompt_on_retry). Geri bildirim
        kisa tutulur; uzun hata metni baglami kirletir.

        DIKKAT: sema EKLENMEZ. Sema sistem mesajinda zaten var; ikinci
        kez gondermek gereksiz token harcar ve modeli semayi yeniden
        yorumlamaya itiyor (olcum: retry'de 'type' alani kayboldu).

        OLCULEN HATA: model, semayi degerilendirip TEK bir alt nesne
        donduruyordu ({n, text, justification, uses}) — ust nesne yerine.
        Geri bildirim bu tur "sema ihlali" demeli, modelin hatayi
        duzeltmesine izin vermeli, yoksa ayni hatayi tekrarlar.
        """
        head = f"[RETRY {attempts}] Your previous output was REJECTED: {note}\n\n"
        head += (
            "You returned the wrong object. Return the TOP-LEVEL object that "
            "the system prompt describes, containing EVERY required field "
            "(type, role, and all others). Do not return a single step or "
            "a single finding on its own.\n"
            "Output the JSON object and nothing else.\n\n")
        return Request(
            prompt=head + self.prompt,
            system=self.system,
            num_predict=min(int(self.num_predict * 1.5), 32768),
            temperature=self.temperature,
            top_p=self.top_p,
            seed=self.seed,
            num_ctx=self.num_ctx,
            schema=self.schema,
            reproducible=self.reproducible,
            enable_thinking=self.enable_thinking,
            cancel_event=self.cancel_event,
        )


@dataclass
class Usage:
    """Tek cagrinin olcumleri (provenance icin gerekli alanlar)."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    eval_s: float = 0.0
    tok_s: float = 0.0
    cold_start_s: float = 0.0
    # Gercekte yanit veren model kimligi (provider'in dondurdugu `model`).
    # Bos ise provider bu alani raporlamadi; provenance icin zorunlu degil.
    served_model: str = ""


@runtime_checkable
class ChatModel(Protocol):
    """Tum model saglayicilari bu sozlesmeyi uygular."""

    model_id: str
    family: str
    max_context: int

    def generate(self, req: Request) -> tuple[Extracted, Usage]:
        """Istegi calistirir ve AYRIŞTIRILMIŞ cikti dondurur.

        Donus: (Extracted, Usage)
          - Extracted.status OK ise data kullanilabilir
          - status TRUNCATED ise token butcesi dar (model hatasi DEGIL)
          - status SCHEMA_INVALID ise sema tutmadi
        Saglayici HICBIR durumda sessizce toparlama YAPMAZ.
        """
        ...

    def health(self) -> dict:
        """Model yuklenebilir mi? Yükleme suresi dahil."""
        ...
