#!/usr/bin/env python3
"""
fold_check.py — Reinmann durum katlamasinin davranissal testi.

spec_lint.py "belge ile sözlesme tutarli mi" sorusunu cevaplar.
Bu dosya "sözlesmede yazili olan gerçekten böyle mi davranir" sorusunu cevaplar:
katlama motoru spec/*.json'daki kurallari yükler ve degismezleri ihlal eden
her girisimi reddeder.

Kapsanan degismezler:
  INV-01  S:KERNEL_CHECKED yalnizca PROOF_CHECKER
  INV-02  S:REFUTED yalnizca sertifika ile; onayli iddia refut edilemez
  INV-03  izin matrisinin yasakli kenarlari
  INV-05  hicbir sey silinmez
  INV-09  yinelenen olay etkisiz, celiski sessizce son olmaz
  INV-10  kapsam kaydi olmadan S:ATTACKED_CLEAN
  INV-13  provenance eksikse reddedilir
  INV-18  gecersiz kilma yalniz X:REQUIRES uzerinden yayilir
  INV-07/08 replay determinizmi (siralamadan bagimsiz)

Kullanim:
    python tools/fold_check.py
"""
from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "spec"

results: list[tuple[str, bool, str]] = []


# ------------------------------------------------------------------- yukleme
def _load(name: str) -> dict:
    with open(SPEC / name, encoding="utf-8") as fh:
        return json.load(fh)


STATUSES = _load("statuses.json")
TRANSITIONS = _load("status_transitions.json")
PERMS = _load("permissions.json")
PROV = _load("provenance.json")
TAXONOMY = _load("attack_taxonomy.json")

STATUS_IDS = {s["id"] for s in STATUSES["statuses"]}
TERMINAL = {s["id"] for s in STATUSES["statuses"] if s["absorbing"]}

LEGAL: set[tuple[str, str]] = set()
for _tr in TRANSITIONS["transitions"]:
    for _to in _tr["to"]:
        LEGAL.add((_tr["from"], _to))

MACHINE = {c["id"] for c in TAXONOMY["classes"] if c["surface"] == "MACHINE"}
DETERMINISTIC = {c["id"] for c in TAXONOMY["classes"] if c["surface"] == "DETERMINISTIC"}
FORBIDDEN = {tuple(p.split(" -> ")) for p in PERMS["immutable_forbidden"]}

# provenance.json alan adlari -> zarf icindeki yollar
P_FIELD_MAP = {
    "P:event_id": ("event_id",),
    "P:event_type": ("event_type",),
    "P:event_version": ("event_version",),
    "P:aggregate_id": ("aggregate_id",),
    "P:aggregate_version": ("aggregate_version",),
    "P:actor.role": ("actor", "role"),
    "P:actor.agent_id": ("actor", "agent_id"),
    "P:actor.model.family": ("actor", "model", "family"),
    "P:actor.sampling.seed": ("actor", "sampling", "seed"),
    "P:actor.sampling.temperature": ("actor", "sampling", "temperature"),
    "P:actor.prompt_hash": ("actor", "prompt_hash"),
    "P:actor.toolchain": ("actor", "toolchain"),
    "P:occurred_at": ("occurred_at",),
    "P:recorded_at": ("recorded_at",),
    "P:causation_id": ("causation_id",),
    "P:correlation_id": ("correlation_id",),
}
REQUIRED_EVENT_KEYS = [P_FIELD_MAP[f] for f in PROV["required_on_every_event"]]
assert len(REQUIRED_EVENT_KEYS) == len(PROV["required_on_every_event"])

# Olay -> (hedef durum, zorunlu aktor, koruyucu)
EVENT_RULES: dict[str, tuple[str, str | None, str | None]] = {
    "E:ProofStepPublished":      ("S:PROPOSED", None, None),
    "E:AttackPlanned":           ("S:OPEN", None, None),
    "E:AttackCoverageRecorded":  ("S:ATTACKED_CLEAN", None, "coverage"),
    "E:FormalizationRequested":  ("S:FORMALIZING", None, None),
    "E:KernelCheckRequested":    ("S:FORMALIZED", None, None),
    "E:KernelCheckPassed":       ("S:KERNEL_CHECKED", "PROOF_CHECKER", None),
    "E:KernelCheckFailed":       ("S:KERNEL_FAILED", "PROOF_CHECKER", None),
    "E:CounterexampleCertified": ("S:REFUTED", "PROOF_CHECKER", "certificate"),
    "E:InvalidationPropagated":  ("S:INVALIDATED", "GRAPH_WRITER", "via_requires"),
    "E:ProofSuperseded":         ("S:SUPERSEDED", None, None),
    "E:HypothesisWithdrawn":     ("S:WITHDRAWN", None, None),
}


# -------------------------------------------------------------------- yardim
def _get(obj, path):
    for part in path:
        if not isinstance(obj, dict) or part not in obj:
            return None
        obj = obj[part]
    return obj


def ev(eid, node, etype, version, actor, payload=None, *, prov=True) -> dict:
    """Gecerli zarf uretir. prov=False ile eksik provenance senaryosu olusturulur."""
    event = {
        "event_id": eid,
        "event_type": etype,
        "event_version": 1,
        "aggregate_id": node,
        "aggregate_version": version,
        "causation_id": "root",
        "correlation_id": "LANE:test",
        "actor": {
            "role": actor,
            "agent_id": "A-0001",
            "model": {"family": "test-family"},
            "sampling": {"temperature": 0.2, "seed": 41},
            "prompt_hash": "sha256:test",
            "toolchain": "v1.0.0",
        },
        "occurred_at": "2026-01-01T00:00:00Z",
        "recorded_at": "2026-01-01T00:00:00Z",
        "payload": payload or {},
    }
    if not prov:
        del event["actor"]["prompt_hash"]
        del event["actor"]["sampling"]
    return event


def _cov(full_machine: bool = True, det_success: bool = True) -> dict:
    attempted = set(MACHINE) if full_machine else set(MACHINE) - {"A:TYPE_MISMATCH"}
    successes = {"A:BOUNDARY_CASE"} if det_success else set()
    return {
        "attempted": sorted(attempted),
        "deterministic_successes": sorted(successes),
    }


def _coverage_ok(cov) -> bool:
    if not cov:
        return False
    attempted = set(cov.get("attempted", []))
    successes = set(cov.get("deterministic_successes", []))
    return attempted >= MACHINE and bool(successes & DETERMINISTIC)


def _demo_log() -> list:
    return [
        ev("e1", "L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN"),
        ev("e2", "L1", "E:AttackPlanned", 2, "R:ADVERSARY"),
        ev("e3", "L1", "E:AttackCoverageRecorded", 3, "R:ADVERSARY",
           payload={"coverage": _cov()}),
        ev("e4", "L1", "E:FormalizationRequested", 4, "R:PROOF_ENGINEER"),
        ev("e5", "L1", "E:KernelCheckRequested", 5, "R:PROOF_ENGINEER"),
        ev("e6", "L1", "E:KernelCheckPassed", 6, "PROOF_CHECKER"),
        ev("e7", "L2", "E:ProofStepPublished", 1, "R:MATHEMATICIAN"),
        ev("e8", "L2", "E:AttackPlanned", 2, "R:ADVERSARY"),
    ]


def _status_tokens_in_docs() -> set[str]:
    ids: set[str] = set()
    for path in [ROOT / "README.md"] + sorted((ROOT / "docs").glob("*.md")):
        ids |= set(re.findall(r"S:[A-Z_]+", path.read_text(encoding="utf-8")))
    return ids


# --------------------------------------------------------------------- motor
class Graph:
    """Olay log'unu deterministik olarak katlayan minimal motor (INV-07/08/09)."""

    def __init__(self) -> None:
        self.status: dict[str, str] = {}
        self.version: dict[str, int] = {}
        self.applied: set[str] = set()
        self.dead_letters: list[tuple[str, str]] = []
        self.conflicts: list[tuple[str, str, str]] = []
        self.payloads: dict[tuple[str, int], str] = {}

    def apply(self, event: dict) -> None:
        eid = event["event_id"]
        if eid in self.applied:                      # INV-09 dedup
            return
        self.applied.add(eid)

        missing = ["/".join(p) for p in REQUIRED_EVENT_KEYS if _get(event, p) is None]
        if missing:                                  # INV-13 provenance
            self.dead_letters.append((eid, f"provenance eksik: {missing}"))
            return

        node, ver = event["aggregate_id"], event["aggregate_version"]
        etype, actor = event["event_type"], event["actor"]["role"]

        key = (node, ver)
        fingerprint = json.dumps(event["payload"], sort_keys=True)
        if key in self.payloads:                     # INV-09 conflict
            if self.payloads[key] != fingerprint:
                self.conflicts.append((node, str(ver), "payload celiskisi"))
            return                                   # sessizce son olmaz
        self.payloads[key] = fingerprint

        if ver != self.version.get(node, 0) + 1:
            self.dead_letters.append((eid, f"surum atladi: {ver}"))
            return

        # Sürüm yazici tarafindan atanir: reddedilen olay da sürümü tüketir.
        # Böylece "reddedildi" ile "hiç olmadi" ayrimi log'da kaybolmaz.
        self.version[node] = ver

        if etype not in EVENT_RULES:
            self.dead_letters.append((eid, f"bilinmeyen olay tipi: {etype}"))
            return

        target, required_actor, guard = EVENT_RULES[etype]
        if required_actor and actor != required_actor:
            self.dead_letters.append((eid, f"yetkisiz aktor {actor} (INV-01/02)"))
            return

        current = self.status.get(node)
        if current is not None and current in TERMINAL:
            self.dead_letters.append((eid, f"terminal durumdan cikis: {current}"))
            return
        if current is not None and (current, target) not in LEGAL:
            self.dead_letters.append((eid, f"gecis tablosu disi: {current} -> {target}"))
            return

        payload = event["payload"]
        if guard == "certificate" and not payload.get("evidence_ref"):
            self.dead_letters.append((eid, "sertifikasiz refutasyon (INV-02)"))
            return
        if guard == "via_requires" and payload.get("via") != "X:REQUIRES":
            self.dead_letters.append((eid, "yalniz X:REQUIRES ile (INV-18)"))
            return
        if guard == "coverage" and not _coverage_ok(payload.get("coverage")):
            self.dead_letters.append((eid, "kapsam kaydi yetersiz (INV-10)"))
            return

        self.status[node] = target

    def fold(self, events) -> "Graph":
        for e in events:
            self.apply(e)
        return self

    @property
    def node_count(self) -> int:
        return len(self.status)


# -------------------------------------------------------------------- testler
def check(name: str):
    def deco(fn):
        try:
            results.append((name, True, fn() or ""))
        except AssertionError as exc:
            results.append((name, False, str(exc)))
        except Exception as exc:  # noqa: BLE001
            results.append((name, False, f"{type(exc).__name__}: {exc}"))
        return fn
    return deco


@check("INV-09  yinelenen olay durumu degistirmez")
def _():
    g = Graph().fold(_demo_log()[:2])
    once = dict(g.status)
    g.apply(_demo_log()[0])
    assert g.status == once, "yinelenen olay durumu degistirdi"
    return "tekrar uygulama etkisiz"


@check("INV-09  ayni surumde farkli payload sessizce son olmaz")
def _():
    g = Graph()
    g.apply(ev("e1", "L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN",
               payload={"step": 1}))
    g.apply(ev("e2", "L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN",
               payload={"step": 2}))
    assert g.conflicts, "celiski kaydedilmedi"
    assert g.status["L1"] == "S:PROPOSED", "celiskide son deger yazildi"
    return f"celiski yakalandi, ilk kayit korundu ({len(g.conflicts)} celiski)"


@check("INV-01  S:KERNEL_CHECKED yalnizca PROOF_CHECKER yazar")
def _():
    wrong = Graph().fold(_demo_log()[:5])
    wrong.apply(ev("e5b", "L1", "E:KernelCheckPassed", 5, "R:MATHEMATICIAN"))
    assert wrong.status["L1"] == "S:FORMALIZED", "LLM rolcekirdege yazdi"

    right = Graph().fold(_demo_log())
    assert right.status["L1"] == "S:KERNEL_CHECKED", "PROOF_CHECKER yazamadi"
    return "R:MATHEMATICIAN reddedildi, PROOF_CHECKER kabul edildi"


@check("INV-02  sertifikasiz S:REFUTED reddedilir")
def _():
    g = Graph()
    g.apply(ev("e1", "L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN"))
    g.apply(ev("e2", "L1", "E:CounterexampleCertified", 2, "PROOF_CHECKER"))
    assert g.status["L1"] == "S:PROPOSED", "sertifikasiz refutasyon yazildi"
    g.apply(ev("e3", "L1", "E:CounterexampleCertified", 3, "PROOF_CHECKER",
               payload={"evidence_ref": "N:COUNTEREXAMPLE:7c1"}))
    assert g.status["L1"] == "S:REFUTED", "sertifikali refutasyon yazilmadi"
    return "kanitsiz itiraz yazmadi, sertifikali yazdi"


@check("INV-02  cekirdek onayli iddia refut edilemez")
def _():
    g = Graph().fold(_demo_log())
    assert g.status["L1"] == "S:KERNEL_CHECKED"
    g.apply(ev("e9", "L1", "E:CounterexampleCertified", 7, "PROOF_CHECKER",
               payload={"evidence_ref": "N:COUNTEREXAMPLE:9d"}))
    assert g.status["L1"] == "S:KERNEL_CHECKED", "onayli iddia curutuldu"
    return "gecirdigi iddia dokunulmadan kaldi"


@check("INV-10  kapsam kaydi olmadan S:ATTACKED_CLEAN yazilamaz")
def _():
    g = Graph()
    g.apply(ev("e1", "L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN"))
    g.apply(ev("e2", "L1", "E:AttackPlanned", 2, "R:ADVERSARY"))

    for n, cov in ((3, None), (4, _cov(full_machine=False)), (5, _cov(det_success=False))):
        payload = {"coverage": cov} if cov else {}
        g.apply(ev(f"c{n}", "L1", "E:AttackCoverageRecorded", n, "R:ADVERSARY",
                   payload=payload))
        assert g.status["L1"] == "S:OPEN", f"v{n}: yetersiz kapsam kabul edildi"

    g.apply(ev("c6", "L1", "E:AttackCoverageRecorded", 6, "R:ADVERSARY",
               payload={"coverage": _cov()}))
    assert g.status["L1"] == "S:ATTACKED_CLEAN", "tam kapsam reddedildi"
    return "dort kirp noktasi, tek gecis"


@check("INV-18  gecersiz kilma yalniz X:REQUIRES uzerinden yayilir")
def _():
    for via, should_change in (("X:REQUIRES", True), ("X:ASSUMES", False),
                               (None, False)):
        g = Graph()
        g.apply(ev("e1", "L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN"))
        g.apply(ev("e2", "L2", "E:ProofStepPublished", 1, "R:MATHEMATICIAN"))
        g.apply(ev("e3", "L2", "E:InvalidationPropagated", 2, "GRAPH_WRITER",
                   payload={"via": via, "root": "L1"}))
        changed = g.status.get("L2") == "S:INVALIDATED"
        assert changed is should_change, f"{via} icin yanlis davranis"
    return "kosulsuz bagimlilik yaydi; kosullu varsayim ve eksik kanit yaymadi"


@check("INV-05  hicbir sey silinmez")
def _():
    g = Graph()
    g.apply(ev("e1", "L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN"))
    g.apply(ev("e2", "L2", "E:ProofStepPublished", 1, "R:MATHEMATICIAN"))
    g.apply(ev("e3", "L1", "E:CounterexampleCertified", 2, "PROOF_CHECKER",
               payload={"evidence_ref": "N:COUNTEREXAMPLE:1"}))
    g.apply(ev("e4", "L2", "E:InvalidationPropagated", 2, "GRAPH_WRITER",
               payload={"via": "X:REQUIRES", "root": "L1"}))
    assert g.node_count == 2, "dugum silindi"
    assert g.status["L1"] == "S:REFUTED"
    assert g.status["L2"] == "S:INVALIDATED"
    return "cevrulen ve gecersiz kilinan dugumler graph'te kaldi (negatif iz korundu)"


@check("INV-13  provenance eksikse yazim reddedilir")
def _():
    g = Graph()
    g.apply(ev("e1", "L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN", prov=False))
    assert "L1" not in g.status, "provenance'suz olay kabul edildi"
    assert g.dead_letters
    return f"eksik provenance reddedildi ({len(REQUIRED_EVENT_KEYS)} alan zorunlu)"


@check("gecis tablosu disi hedef reddedilir")
def _():
    g = Graph()
    g.apply(ev("e1", "L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN"))
    # S:PROPOSED -> S:KERNEL_CHECKED tabloda yok; arada S:FORMALIZED zorunlu.
    g.apply(ev("e2", "L1", "E:KernelCheckPassed", 2, "PROOF_CHECKER"))
    assert g.status["L1"] == "S:PROPOSED", "aradaki bicimsel kapi atlandi"
    return "S:PROPOSED -> S:KERNEL_CHECKED reddedildi (bicimsel kapi zorunlu)"


@check("terminal durumdan cikis reddedilir")
def _():
    g = Graph()
    g.apply(ev("e1", "L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN"))
    g.apply(ev("e2", "L1", "E:CounterexampleCertified", 2, "PROOF_CHECKER",
               payload={"evidence_ref": "N:COUNTEREXAMPLE:2"}))
    g.apply(ev("e3", "L1", "E:AttackPlanned", 3, "R:ADVERSARY"))
    assert g.status["L1"] == "S:REFUTED", "terminal durumdan cikildi"
    return "S:REFUTED terminal kaldi"


@check("surum atlama reddedilir (aggregate ici sira sertabilir)")
def _():
    g = Graph()
    g.apply(ev("e1", "L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN"))
    g.apply(ev("e3", "L1", "E:AttackPlanned", 7, "R:ADVERSARY"))
    assert g.status["L1"] == "S:PROPOSED", "surum atlandi ama yazildi"
    return "sira disi surum reddedildi"


@check("dokumanlardaki durumlar JSON ile ayni kume")
def _():
    in_docs = _status_tokens_in_docs()
    stray = in_docs - STATUS_IDS
    assert not stray, f"dokumanda tanimsiz durum: {sorted(stray)}"
    return f"{len(in_docs)} durum tutarli, tanimsiz kullanim yok"


@check("INV-03  yasakli kenarlar izin matrisinde gercekten yasak")
def _():
    for a, b in (("R:MATHEMATICIAN", "R:HYPOTHESIS_GENERATOR"),
                 ("R:ADVERSARY", "R:SKEPTIC"),
                 ("R:SKEPTIC", "R:VERIFIER"),
                 ("R:HYPOTHESIS_GENERATOR", "R:EXPERIMENTALIST")):
        assert (a, b) in FORBIDDEN, f"{a} -> {b} yasakli listede degil"
    return f"{len(FORBIDDEN)} yasakli kenar beyan edildi"


@check("INV-07/08  replay determinizmi: ayni log -> ayni sonuc")
def _():
    log = _demo_log()
    a, b = Graph().fold(log).status, Graph().fold(list(log)).status
    assert a == b, "replay farkli sonuc verdi"
    return f"{len(log)} olaydan bit bit ayni durum"


@check("INV-07/08  aggregate'lar arasi siralamadan bagimsiz")
def _():
    base = Graph().fold(_demo_log()).status
    rng = random.Random(7)
    log = _demo_log()
    for _ in range(50):
        by_node: dict[str, list] = {}
        for e in log:
            by_node.setdefault(e["aggregate_id"], []).append(e)
        nodes = list(by_node)
        rng.shuffle(nodes)
        mixed = [e for n in nodes for e in by_node[n]]
        assert Graph().fold(mixed).status == base, "siralamaya bagli sonuc"
    return "50 karisik sirada ayni sonuc (K:replay_divergence = 0)"


# ---------------------------------------------------------------------- main
def main() -> int:
    print("Reinmann fold (durum katlamasi) testleri")
    print("=" * 70)
    for name, ok, detail in results:
        print(f"  [{'GECTI' if ok else 'KALDI'}] {name}")
        if detail:
            print(f"          {detail}")
    passed = sum(1 for _, ok, _ in results if ok)
    print("=" * 70)
    print(f"{passed}/{len(results)} test gecti")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
