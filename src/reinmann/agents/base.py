"""
agents/base.py — tum ajanlarin ortak tabani.

AJANLARIN UYGULAMASI ZORUNLU 7 KURAL
  1. Durumsuz. Durumu kendi sandbox'inda tutar, global graph'e yazamaz.
  2. Dogrudan konusmaz. Baska role mesaj gondermez; olay uretir.
  3. Durum yazmaz. Durumu graph/ hesaplar (INV-04).
  4. Provenance zorunludur. Eksikse olay OLUSMAZ (INV-13).
  5. Baglam gecmis degil, isaretci listesidir.
  6. Kendini dogrulamaz. S:KERNEL_CHECKED URETEMEZ (INV-01).
  7. Guven puani yayinlamaz. Belirsizlik yapisal raporlanir (INV-14).

ZINCIR
  girdi olaylari → rol istemi (prompt + sema) → model → ayristirma →
  sema denetimi → cikti olaylari

Her adim ayri olcumlenir. Hata sessizce yutulmaz.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.event import (ALLOWED_EMITTERS, Event, EventError, emit_error,
                          prompt_hash)
from ..core.response import Extracted, ParseStatus

ROOT = Path(__file__).resolve().parents[3]
PROMPT_DIR = ROOT / "src" / "reinmann" / "prompts" / "roles"

__all__ = ["Agent", "AgentResult", "StepTrace"]


@dataclass
class StepTrace:
    """Tek adimin olcumu. Hata ayiklama ve metrik kaynagi."""

    name: str
    ok: bool
    detail: str = ""
    elapsed_s: float = 0.0


@dataclass
class AgentResult:
    """Ajanin dondurdugu sey: cikti OLAYLARI + iz + ham cikti metni.

    Ham metin bilerek saklanir: kayip olmamalidir (INV-05 mantigi), cunku
    egitim verisi cikarimi ve hata analizi bunun uzerinden yapilir.
    """

    events: list[Event] = field(default_factory=list)
    trace: list[StepTrace] = field(default_factory=list)
    raw_text: str = ""
    extracted: Extracted | None = None
    usage: Any = None
    ok: bool = False
    error: str | None = None

    @property
    def event_types(self) -> list[str]:
        return [e.event_type for e in self.events]

    def summary(self) -> str:
        st = self.extracted.status.value if self.extracted else "—"
        return (f"{'OK' if self.ok else 'HATA'} | parse={st} | "
                f"{len(self.events)} olay | {', '.join(self.event_types) or '—'}")


class Agent:
    """Tum rol ajanlarinin tabani. Alt siniflar SADECE rol sabitlerini
    degistirir; davranis burada tek yerde kalir."""

    ROLE_ID: str = ""                 # ornek: "R:MATHEMATICIAN"
    PROMPT_NAME: str = ""             # ornek: "mathematician"
    SCHEMA_NAME: str | None = None    # ornek: "proof_attempt"
    OUTPUT_EVENTS: tuple[str, ...] = ()   # bu rolun uretebilecegi olaylar
    ALLOWED_INPUTS: tuple[str, ...] = ()  # bu rolun dinleyecegi olaylar
    AGENT_KIND: str = "llm"           # "llm" | "compute" | "readonly"

    def __init__(self, agent_id: str = "A-0001", seed: int = 41,
                 toolchain: str = "v1.0.0", model=None, model_family: str = ""):
        from ..llm.registry import get_registry
        reg = get_registry()
        self.registry = reg
        self.role_spec = reg.role(self.ROLE_ID)
        self.agent_id = agent_id
        self.seed = seed
        self.toolchain = toolchain
        self.slot = self.role_spec.slot if self.role_spec else ""
        self.model_family = (model_family
                             or (self._slot_family() or "unknown"))
        self._model = model
        self._schema = None
        self._prompt_text: str | None = None
        self._version_hint: dict[str, int] = {}

    # -------------------------------------------------------------- kaynaklar
    def _slot_family(self) -> str | None:
        s = self.registry.slot(self.slot)
        if not isinstance(s, dict):
            return None
        return s.get("family") or (s.get("model", {}) or {}).get("family")

    @property
    def model(self):
        """Model ornegi. Rol atamasi registry'den gelir (kodda model adi YOK)."""
        if self._model is None:
            if self.AGENT_KIND != "llm":
                return None
            self._model = self.registry.model(self.ROLE_ID)
        return self._model

    @property
    def schema(self) -> dict | None:
        if self._schema is None:
            name = self.SCHEMA_NAME or (
                self.role_spec.schema_name if self.role_spec else None)
            self._schema = self.registry.schema(name)
        return self._schema

    @property
    def system_prompt(self) -> str:
        """Rolun sistem prompt'u. Dil: INGLILIZCE (INV-32)."""
        if self._prompt_text is None:
            p = PROMPT_DIR / f"{self.PROMPT_NAME}.en.md"
            if not p.exists():
                raise FileNotFoundError(
                    f"rol prompt'u yok: {p}\n"
                    f"Prompt dosyasi zorunludur; ajan istemi kendisi yazmaz.")
            self._prompt_text = p.read_text(encoding="utf-8")
        return self._prompt_text

    # ------------------------------------------------------------ yetkiler
    def can_emit(self, event_type: str) -> bool:
        return emit_error(event_type, self.ROLE_ID) is None

    def assert_can_emit(self, event_type: str) -> None:
        err = emit_error(event_type, self.ROLE_ID)
        if err:
            raise PermissionError(err)

    def accepts(self, event_type: str) -> bool:
        return event_type in self.ALLOWED_INPUTS

    def consult_catalog(self, query: str, limit: int = 4) -> str:
        """Merkezi Lemma Kataloğunda arama yapar ve LLM için formatlanmış çıktıyı döner."""
        from ..catalog.lemma_catalog import get_catalog
        return get_catalog().format_query_for_llm(query, limit=limit)

    # ------------------------------------------------------------- calistirma
    def run(self, task: str, input_events: list[Event] | None = None,
            correlation_id: str = "", node_id: str = "",
            max_attempts: int = 3, task_strip_schema: bool = False
            ) -> AgentResult:
        """Tam zincir: istem → model → ayristirma → sema → olay.

        Dondurmedigi durumlar acikca raporlanir. Ozellikle:
          - TRUNCATED  : token butcesi dar (model hatasi DEGIL)
          - SCHEMA_INVALID : sema tutmadi
        Ikisi de retry edilir; sonunda basarisiz olursa hata doner.

        task_strip_schema=True: istem metnindeki semayi kirp. Gerekce:
        rol prompt'lari semayi zaten icerir (one-shot ornek), ajan semayi
        koddan dogrular. Ikinin birden gonderilmesi gereksiz ~800 token
        harcar ve kesilme riskini artirir (olculdu: 1575 token tukendi).
        """
        res = AgentResult()
        if self.model is None:
            res.error = f"{self.ROLE_ID} icin model atanmadi (slot={self.slot!r})"
            res.trace.append(StepTrace("model", False, res.error))
            return res

        from ..llm.base import Request

        req = Request(
            system=self.system_prompt,
            prompt=self._strip_schema(task) if task_strip_schema else task,
            num_predict=self.role_spec.num_predict if self.role_spec else 700,
            temperature=self.role_spec.temperature if self.role_spec else 0.2,
            seed=self.seed,
            schema=self.schema,
        )
        corr = correlation_id or node_id or "manual"

        for attempt in range(1, max_attempts + 1):
            t0 = time.perf_counter()
            # GLM audit F4.2 (audit O5): saglayici istisnalari (socket timeout,
            # bozuk JSON govde, json.JSONDecodeError, ...) AJANI OLDUREMEZ.
            # Eskiden run() icinde model.generate etrafinda try yoktu — tek
            # ag/parse hatasi butun koşuyu dusuruyordu. Artik kontrollü
            # basarisizlik + geri bildirimli retry.
            try:
                ex, usage = self.model.generate(req)
            except Exception as exc:  # noqa: BLE001
                dt = time.perf_counter() - t0
                err_msg = f"PROVIDER_ERROR {type(exc).__name__}: {exc}"
                res.trace.append(StepTrace(
                    f"generate#{attempt}", False, err_msg, dt))
                if attempt == max_attempts:
                    res.error = err_msg
                    res.trace.append(StepTrace(
                        "abandon", False, "PROVIDER_ERROR — son deneme"))
                    break
                backoff = [0, 4, 16][min(attempt, 2)]
                if backoff:
                    time.sleep(backoff)
                req = req.with_feedback(err_msg, attempt)
                res.trace.append(StepTrace(
                    "retry", True,
                    f"geri bildirim verildi; butce {req.num_predict}"))
                continue
            res.extracted, res.usage = ex, usage
            res.raw_text = ex.raw
            dt = time.perf_counter() - t0
            res.trace.append(StepTrace(
                f"generate#{attempt}", ex.ok, ex.summary(), dt))

            if ex.ok:
                res.ok = True
                break

            if not ex.needs_retry or attempt == max_attempts:
                res.error = f"{ex.status.value}: {ex.error}"
                res.trace.append(StepTrace(
                    "abandon", False, f"{ex.status.value} — son deneme"))
                break

            # Retry: hata modele geri bildirilir (llm/base.py)
            backoff = [0, 4, 16][min(attempt, 2)]
            if backoff:
                time.sleep(backoff)
            req = req.with_feedback(ex.error or ex.status.value, attempt)
            res.trace.append(StepTrace(
                "retry", True,
                f"geri bildirim verildi; butce {req.num_predict}"))

        if not res.ok:
            return res

        # Sema uyumlu nesne → cikti olaylari
        try:
            res.events = self.to_events(
                res.extracted.data, node_id=node_id, correlation_id=corr,
                start_version=self._next_version(node_id))
            for ev in res.events:
                if ev.aggregate_id:
                    self._version_hint[ev.aggregate_id] = max(
                        self._version_hint.get(ev.aggregate_id, 0),
                        ev.aggregate_version,
                    )
            res.trace.append(StepTrace(
                "events", True, ", ".join(res.event_types)))
        except (PermissionError, EventError) as exc:
            res.ok = False
            res.error = str(exc)
            res.trace.append(StepTrace("events", False, str(exc)))
        return res

    # ------------------------------------------------------------------ yardim
    def _next_version(self, node_id: str) -> int:
        """Aggregate surumu. Graph yazimi tek yoldur; ajan yalnizca
        bir sonraki surumu hesaplar, uygulamaz."""
        if not node_id:
            return 1
        return self._version_hint.get(node_id, 0) + 1

    @staticmethod
    def _strip_schema(task: str) -> str:
        """Istemin icindeki semayi kirpar (token tasarrufu).

        Kirpilan bloklar:
          - "Schema: {...}" / "schema: {...}" satiri
          - "Output shape: {...}" bloklari
        Gerekce: rol prompt'lari semayi one-shot ornegiyle zaten iceriyor ve
        ajan semayi koddan dogruluyor. Ikinci kez gondermek gereksiz token
        harcar (olcum: 1575 token tukendi, JSON'a ulasmadi).
        """
        out = []
        depth = 0
        for line in task.splitlines():
            low = line.lower()
            if depth == 0 and ("schema:" in low or "output shape:" in low
                               or low.strip().startswith("schema")
                               or low.strip().startswith("exact shape")):
                if "{" in line or "[" in line:
                    depth = line.count("{") - line.count("}")
                    continue
                continue
            if depth > 0:
                depth += line.count("{") - line.count("}")
                depth += line.count("[") - line.count("]")
                continue
            out.append(line)
        return "\n".join(out).strip()

    def bump(self, node_id: str) -> None:
        self._version_hint[node_id] = self._version_hint.get(node_id, 0) + 1

    def sync_version(self, node_id: str, version: int) -> None:
        """Orkestrator: bu ajanin `node_id` uzerindeki ILK olayi version+1 olsun.

        NEDEN: `_version_hint` ajana ozeldir. Ayni aggregate'e yazan iki farkli
        ajan (MATEMATICIAN -> ADVERSARY -> VERIFIER) birbirinin surumunu
        gormez; senkronize edilmezse `Graph.apply` payload celiskisi yazar ve
        olay sessizce dusurulur. Graph'in `version[node]` degeri buraya
        verilmelidir.
        """
        self._version_hint[node_id] = max(0, int(version))

    def to_events(self, data: Any, node_id: str = "",
                  correlation_id: str = "", start_version: int = 1
                  ) -> list[Event]:
        """Sema uyumlu nesneyi OLaya cevirir. Alt siniflar override eder."""
        raise NotImplementedError

    def _make_event(self, event_type: str, aggregate_id: str, payload: dict,
                    version: int, causation_id: str | None,
                    correlation_id: str) -> Event:
        """Ortak zarf kurulumu. Tum provenance burada dolar (INV-13)."""
        self.assert_can_emit(event_type)
        actual_family = (
            getattr(self._model, "family", None) or self.model_family
        )
        return Event(
            event_type=event_type,
            aggregate_id=aggregate_id,
            aggregate_version=version,
            actor_role=self.ROLE_ID,
            actor_agent_id=self.agent_id,
            model_family=actual_family,
            sampling_seed=self.seed,
            sampling_temperature=(self.role_spec.temperature
                                  if self.role_spec else 0.2),
            prompt_hash=prompt_hash(self.system_prompt),
            toolchain=self.toolchain,
            correlation_id=correlation_id or aggregate_id,
            causation_id=causation_id,
            payload=payload,
        )
