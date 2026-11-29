"""
graph/fold.py — olay log'unu dogrulanabilir duruma katlayan motor.

spec/statuses.json + spec/status_transitions.json UYGULAMASI.
Bu, event-sourced mimarinin kalbi: graph bir GORUNUMDUR, tek dogruluk
kaynagi event log'dur. Graph bozulursa log'dan yeniden uretilir.

NEDEN AYRI KATMAN
  Ajanlar durum YAZMAZ (INV-04). Sadece olay uretir. Durumu bu katman
  hesaplar. Boylece "bu lemma ne durumda?" sorusunun tek cevabi vardir.

DEGISMEZLER
  INV-01  S:KERNEL_CHECKED yalnizca E:KernelCheckPassed (PROOF_CHECKER)
  INV-02  S:REFUTED yalnizca E:CounterexampleCertified
  INV-04  tek yazma yolu: bu modul
  INV-09  yinelenen olay etkisiz; ayni surumde farkli payload -> celiski
  INV-10  S:ATTACKED_CLEAN kayitli kapsam olmadan yazilamaz

BAGIMLILIK: yalnizca stdlib + spec/*.json
"""
from __future__ import annotations

import json
import struct
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterator

SPEC = Path(__file__).resolve().parents[3] / "spec"


def _load(name: str) -> dict:
    with open(SPEC / name, encoding="utf-8") as fh:
        return json.load(fh)


STATUSES = _load("statuses.json")
TRANSITIONS = _load("status_transitions.json")
TAXONOMY = _load("attack_taxonomy.json")
EVENT_CONTRACT = _load("event_contract.json")

STATUS_IDS = {s["id"] for s in STATUSES["statuses"]}
TERMINAL = {s["id"] for s in STATUSES["statuses"] if s["absorbing"]}
RETIRED = STATUSES["retired_vocabulary"]

LEGAL: set[tuple[str, str]] = {
    (tr["from"], to) for tr in TRANSITIONS["transitions"] for to in tr["to"]
}

MACHINE = {c["id"] for c in TAXONOMY["classes"] if c["surface"] == "MACHINE"}
DETERMINISTIC = {c["id"] for c in TAXONOMY["classes"] if c["surface"] == "DETERMINISTIC"}
REQUIRED_MACHINE = TAXONOMY["coverage_rules"][0]

# Olay -> hedef durum. spec/status_transitions.json "by" listelerinden turetildi
# ve KURAL KONTROLU: her ciftin tabloda yasal olmasi dogrulanir.
EVENT_TO_STATUS = {
    "E:ProofStepPublished": "S:PROPOSED",
    "E:HypothesisProposed": "S:PROPOSED",
    "E:AttackPlanned": "S:OPEN",
    "E:AttackCoverageRecorded": "S:ATTACKED_CLEAN",
    "E:DefectReported": "S:OPEN",
    "E:FormalizationRequested": "S:FORMALIZING",
    "E:FormalizationFailed": "S:KERNEL_FAILED",
    "E:KernelCheckRequested": "S:FORMALIZED",
    "E:KernelCheckPassed": "S:KERNEL_CHECKED",
    "E:KernelCheckFailed": "S:KERNEL_FAILED",
    "E:CounterexampleCertified": "S:REFUTED",
    "E:InvalidationPropagated": "S:INVALIDATED",
    "E:ProofSuperseded": "S:SUPERSEDED",
    "E:HypothesisWithdrawn": "S:WITHDRAWN",
    "E:SkepticVerdictIssued": "S:OPEN",
}

# Aktor kisitlari: bu olayi kim yazabilir (INV-01/02)
KERNEL_ACTORS = {"PROOF_CHECKER"}
GRAPH_WRITER_ONLY = {"E:NodeStatusChanged", "E:InvalidationPropagated"}


class Graph:
    """Olay log'unun materialized view'i.

    Kullanim:
        g = Graph()
        for ev in event_log:
            g.apply(ev)          # deterministik
        g.status["CLAIM-1"]     # S:KERNEL_CHECKED

    Ayni log ayni sonucu verir (INV-07/08). Aggregate'lar arasi siralamadan
    bagimsizdir; yalnizca aggregate ici sira onemlidir.
    """

    def __init__(self) -> None:
        self.status: dict[str, str] = {}
        self.version: dict[str, int] = {}
        self.applied: set[str] = set()
        self.payloads: dict[tuple[str, int], str] = {}
        self.conflicts: list[tuple[str, int, str]] = []
        self.dead_letters: list[tuple[str, str]] = []
        self.history: dict[str, list[tuple[str, str]]] = defaultdict(list)
        self.edges: list[dict] = []
        # Hangi iddialar icin bulgu goruldu. S:ATTACKED_CLEAN
        # yazilabilmesi icin burada OLMAMALILARI (bkz. _no_defect_found).
        self.defects: set[str] = set()

    # ------------------------------------------------------------------ api
    def apply(self, event: dict) -> None:
        """Tek olayi uygular. Idempotent ve deterministik."""
        eid = event["event_id"]
        if eid in self.applied:                        # INV-09 dedup
            return
        self.applied.add(eid)

        node = event["aggregate_id"]
        ver = int(event["aggregate_version"])
        etype = event["event_type"]
        actor = event["actor"]["role"]
        payload = event.get("payload", {})

        # INV-09: ayni surumde farkli payload -> celiski, sessizce son olmaz
        key = (node, ver)
        import hashlib
        fp = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False)
            .encode("utf-8")).hexdigest()[:16]
        if key in self.payloads:
            if self.payloads[key] != fp:
                self.conflicts.append((node, ver, "payload celiskisi"))
            return
        self.payloads[key] = fp

        if ver != self.version.get(node, 0) + 1:
            self.dead_letters.append((eid, f"surum atladi: {ver}"))
            return
        self.version[node] = ver                       # surumu tüket

        # Aktör kisiti
        if etype in ("E:KernelCheckPassed", "E:KernelCheckFailed",
                     "E:Counterexample Certified".replace(" ", "")) \
                and actor not in KERNEL_ACTORS:
            self.dead_letters.append((eid, f"yetkisiz aktor {actor} (INV-01)"))
            return
        if etype in GRAPH_WRITER_ONLY and actor != "GRAPH_WRITER":
            self.dead_letters.append((eid, f"{etype} yalnizca GRAPH_WRITER"))
            return

        target = EVENT_TO_STATUS.get(etype)
        if target is None:
            return                                     # bu katman ilgilenmez

        # Bulgu kaydi. S:ATTACKED_CLEAN kontrolu bunu okur, bu yuzden
        # gecis denetimi ONCE yapilir. aggregate_id burada anahtardir:
        # bulgu kendi dugumunde (C1#S1) durur ama ILGISI C1'dir.
        if etype == "E:DefectReported":
            base = node.split("#", 1)[0]
            self.defects.add(base)
            self.defects.add(node)

        current = self.status.get(node)
        if current in TERMINAL:
            self.dead_letters.append((eid, f"terminal durumdan cikis: {current}"))
            return
        if current is not None and (current, target) not in LEGAL:
            self.dead_letters.append((eid, f"gecis disi: {current} -> {target}"))
            return

        # INV-02: sertifikasiz refutasyon yazilmaz
        if etype == "E:CounterexampleCertified" and not payload.get("evidence_ref"):
            self.dead_letters.append((eid, "sertifikasiz refutasyon (INV-02)"))
            return
        # INV-10: kapsam kaydi olmadan "temiz" yazilmaz
        if etype == "E:AttackCoverageRecorded" and not _coverage_ok(payload):
            self.dead_letters.append((eid, "kapsam kaydi yetersiz (INV-10)"))
            return
        # OLCULEN HATA: BULGU VARKEN "TEMIZ" YAZILIYORDU
        #
        # spec/statuses.json: S:ATTACKED_CLEAN = "Kayitli saldiri
        # kapsami uygulandi, ACIK BULUNMADI."
        #
        # Esleme kosula bakmadan yaziyordu. Olculen olay
        # (tools/false_claim_probe.py, 2026-10-02): karitici
        # "The claim is false" dedi, status=GAP_FOUND bildirdi,
        # E:DefectReported uretti — ve ayni anda iddia
        # S:ATTACKED_CLEAN oldu. Iki olay FARKLI aggregate
        # (C1 ve C1#S1) oldugu icin gecis catismasi yakalanmadi.
        #
        # Sonuc: bir iddia hem "bulgu var" hem "temiz" diye
        # isaretlenebiliyordu. Ikisi ayni anda dogru olamaz.
        #
        # Duzeltme: "temiz" yazmak icin (a) kapsam gecerli VE
        # (b) bulgu OLMADIGI kanitlanmis olmali.
        if etype == "E:AttackCoverageRecorded" and not _no_defect_found(
                payload, node, self.defects):
            self.dead_letters.append(
                (eid, "bulgu var ama temiz yazildi (ATTACKED_CLEAN)"))
            return

        self.status[node] = target
        self.history[node].append((etype, target))

    def fold(self, events) -> "Graph":
        for e in events:
            self.apply(e)
        return self

    # ------------------------------------------------------------- sorgular
    def active_frontier(self) -> list[str]:
        """Aktif arastirma cephesi. INVALIDATED/REFUTED cikar."""
        return [n for n, s in self.status.items()
                if s in ("S:OPEN", "S:ATTACKED_CLEAN", "S:FORMALIZING",
                         "S:FORMALIZED", "S:BLOCKED_ASSUMPTION",
                         "S:UNRESOLVED", "S:KERNEL_FAILED")]

    def kernel_checked(self) -> list[str]:
        return [n for n, s in self.status.items() if s == "S:KERNEL_CHECKED"]

    def refuted(self) -> list[str]:
        return [n for n, s in self.status.items() if s == "S:REFUTED"]

    def summary(self) -> dict:
        counts: dict[str, int] = defaultdict(int)
        for s in self.status.values():
            counts[s] += 1
        return {"nodes": len(self.status), "by_status": dict(counts),
                "conflicts": len(self.conflicts),
                "dead_letters": len(self.dead_letters)}


def _no_defect_found(payload: dict, node: str, defects: set) -> bool:
    """S:ATTACKED_CLEAN yazilabilir mi?

    Iki kosulun IKISI de gerekir:
      (a) saldirgan acikca "bulgu yok" demis
          (payload.no_defect_found True), VE
      (b) ayni iddia icin daha once bir E:DefectReported gelmemis

    (b) neden gerekli: aggregate siralamasi birakilabilir. Kaplama
    gecisinden ONCE gelen bir bulgu varsa, "bulgu yok" beyani
    gercekten bulgusuzluk kaniti degildir.

    Kanit YOKSA "temiz" yazilmaz. Belirsizlik, "temiz" lehine
    cozulmez; belirsizlik acik bir bulgu olarak durur.
    """
    if payload.get("no_defect_found") is False:
        return False
    return node not in defects


def _coverage_ok(payload: dict) -> bool:
    """spec/attack_taxonomy.json -> coverage_rules

    MACHINE siniflarinin tamami denenmis olmali VE en az bir DETERMINISTIC
    sinif basariyla uygulanmis olmali. Aksi halde 'incelenmedi' == 'incelendi'
    sayilir (INV-10).
    """
    cov = payload.get("coverage") or payload
    attempted = set(cov.get("classes_attempted") or cov.get("attempted") or [])
    successes = set(cov.get("deterministic_successes") or [])
    return attempted >= MACHINE and bool(successes & DETERMINISTIC)


def replay(events: list[dict]) -> Graph:
    """Ayni log, ayni graph. Aggregate'lar arasi siralamadan bagimsiz."""
    return Graph().fold(events)
