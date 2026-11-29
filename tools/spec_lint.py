#!/usr/bin/env python3
"""
spec_lint.py — Reinmann spesifikasyon tutarlilik denetleyicisi.

Dokumanlardaki etiketli referanslari toplar ve spec/*.json beyanlariyla karsilastirir.
Hicbir harici bagimlilik kullanmaz.

Kullanim:
    python tools/spec_lint.py            # ozet + hatalar
    python tools/spec_lint.py --verbose  # her referansin konumu
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "spec"
DOCS = [ROOT / "README.md"] + sorted((ROOT / "docs").glob("*.md"))

# Referans sozdizimi: `X:NOM`  (X = tur kodu)  ve  `INV-01` / `GAP-01` / `CTR-01`
KINDS = ("SLO", "INV", "GAP", "CTR", "E", "N", "X", "S", "R", "A", "K")
TOKEN_RE = re.compile(r"`(" + "|".join(KINDS) + r"):([A-Za-z0-9_]+)`")
NAMED_RE = re.compile(r"`(INV-\d+|GAP-\d+|CTR-\d+)`")

errors: list[str] = []
warnings: list[str] = []
info: list[str] = []


def load(name: str) -> dict:
    with open(SPEC / name, encoding="utf-8") as fh:
        return json.load(fh)


def main() -> int:
    statuses = load("statuses.json")
    transitions = load("status_transitions.json")
    graph = load("graph_schema.json")
    events = load("event_contract.json")
    roles = load("roles.json")
    perms = load("permissions.json")
    prov = load("provenance.json")
    tax = load("attack_taxonomy.json")
    metrics = load("metrics.json")
    inv = load("invariants.json")
    gaps = load("gaps.json")

    # ---------------------------------------------------------------- registry
    declared: dict[str, set[str]] = {
        "S": {s["id"] for s in statuses["statuses"]},
        "N": {n["id"] for n in graph["node_types"]},
        "X": {e["id"] for e in graph["edge_types"]},
        "E": {e["id"] for e in events["catalog"]},
        "R": {r["id"] for r in roles["agent_roles"]},
        "A": {c["id"] for c in tax["classes"]},
        "K": {m["id"] for m in metrics["metrics"]},
        "SLO": {s["id"] for s in metrics["slos"]},
        "INV": {i["id"] for i in inv["invariants"]},
        "GAP": {g["id"] for g in gaps["gaps"]},
        "CTR": {c["id"] for c in gaps["contradictions_found_in_supplied_specs"]},
    }
    services = {s["id"] for s in roles["services"]}
    retired = set(statuses["retired_vocabulary"].values())

    # ------------------------------------------------------------- dokumanlar
    used: dict[str, set[str]] = defaultdict(set)

    for path in DOCS:
        if not path.exists():
            errors.append(f"dokuman bulunamadi: {path}")
            continue
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()
        for kind, name in TOKEN_RE.findall(text):
            used[kind].add(f"{kind}:{name}")
        for name in NAMED_RE.findall(text):
            used[name.split("-")[0]].add(name)

    # ------------------------------------------------- 1. tanimsiz referanslar
    for kind, names in used.items():
        for full in names:
            if full not in declared[kind]:
                rel = sorted(where)[0] if (where := _locate(full)) else "?"
                errors.append(f"tanimsiz referans {full} — {rel}")

    # ------------------------------------------- 2. hic kullanilmayan beyanlar
    for kind, names in declared.items():
        for name in sorted(names):
            if name not in used[kind]:
                warnings.append(f"beyan edilmis ama dokumanda kullanilmayan: {name}")

    # ------------------------------------------------------ 3. gecis tablosu
    outgoing: dict[str, set[str]] = defaultdict(set)
    for tr in transitions["transitions"]:
        src = tr["from"]
        if src not in declared["S"]:
            errors.append(f"gecis kaynagi tanimsiz: {src}")
            continue
        for dst in tr["to"]:
            if dst not in declared["S"]:
                errors.append(f"gecis hedefi tanimsiz: {dst}")
            outgoing[src].add(dst)
        for ev in _split_events(tr["by"]):
            if ev not in declared["E"]:
                errors.append(f"gecis tetikleyicisi tanimsiz: {ev} ({src})")

    terminal = {s["id"] for s in statuses["statuses"] if s["absorbing"]}
    for st in terminal:
        if outgoing[st] - {"S:SUPERSEDED", "S:INVALIDATED"}:
            errors.append(
                f"terminal durum cikisi var: {st} -> {sorted(outgoing[st])}"
            )
    covered = {t["from"] for t in transitions["transitions"]}
    for st in declared["S"] - terminal:
        if st not in covered:
            errors.append(f"terminal olmayan durum gecis tablosunda yok: {st}")

    # ------------------------------------------------------- 4. cekirdek kilidi
    kernel_events = {"E:KernelCheckPassed", "E:CounterexampleCertified"}
    for ev in events["catalog"]:
        if ev["id"] in kernel_events and ev["emits"] != ["PROOF_CHECKER"]:
            errors.append(
                f"{ev['id']} yalnizca PROOF_CHECKER tarafindan uretilmelidir, "
                f"bulunan: {ev['emits']}"
            )
    graph_writes = {
        e["id"] for e in events["catalog"] if e["emits"] == ["GRAPH_WRITER"]
    }
    required_writer = {"E:NodeStatusChanged", "E:InvalidationPropagated"}
    missing = required_writer - graph_writes
    if missing:
        errors.append(f"durum yazma olaylari GRAPH_WRITER'a ait degil: {sorted(missing)}")

    # ------------------------------------------- 5. rol/izin matrisi butunlugu
    matrix_roles = {r for row in perms["matrix"] for r in (row["from"], *row["to"])}
    for role in declared["R"]:
        if role not in matrix_roles:
            errors.append(f"izin matrisinde hicbir yerde geçmiyor: {role}")
    for row in perms["matrix"]:
        for r in (row["from"], *row["to"]):
            if r not in declared["R"]:
                errors.append(f"izin matrisinde tanimsiz rol: {r}")
        for tt in row.get("task_types", []):
            if tt not in perms["task_types"]:
                errors.append(f"izin matrisinde tanimsiz is tipi: {tt}")
    for pair in perms["immutable_forbidden"]:
        a, b = pair.split(" -> ")
        for row in perms["matrix"]:
            if row["from"] == a and b in row["to"]:
                errors.append(f"yasakli kenar izin matrisinde var: {pair}")

    # ------------------------------------------------------ 6. provenance/API
    if "P:context_ref" not in prov["required_on_every_claim_node"]:
        errors.append("iddia dugumu icin P:context_ref zorunlu degil (INV-06 ihlali)")
    if not prov["required_on_every_kernel_artifact"]:
        errors.append("bicimsel artefakt provenance alani bos")
    for ev in events["catalog"]:
        for h in ev["handles"]:
            if h not in services and f"R:{h}" not in declared["R"]:
                errors.append(f"{ev['id']} bilinmeyen bir rol/service'e isaret ediyor: {h}")
        for em in ev["emits"]:
            # emits R: ile oneklenir (ajan), handles oneksizdir (servis).
            if em != "R:*" and em not in declared["R"] and em not in services:
                errors.append(f"{ev['id']} bilinmeyen bir emit eden: {em}")

    # ------------------------------------------------- 7. kenar/iddia ayrimi
    demoted = set(graph["demoted_edges"]) - {"note"}
    for name in demoted:
        if name in graph["edge_types"]:
            errors.append(f"geri cekilen kenar hala kenar olarak tanimli: {name}")
    for edge in graph["edge_types"]:
        for field in ("justification", "participates_in_dag", "propagates_invalidation"):
            if field not in edge:
                errors.append(f"kenar {edge['id']} icin '{field}' alani eksik")

    # ---------------------------------------------- 8. saldiri taksonomisi
    for cls in tax["classes"]:
        if cls["surface"] not in tax["surface_kinds"]:
            errors.append(f"sinif {cls['id']} bilinmeyen yuzey turu: {cls['surface']}")
    machine = {c["id"] for c in tax["classes"] if c["surface"] == "MACHINE"}
    if not machine:
        errors.append("MACHINE yuzeyi tanimsiz (GAP-06 kapali degil)")

    # ------------------------------------------------------ 9. emekli sozluk
    for old, new in statuses["retired_vocabulary"].items():
        if new not in declared["S"] and not new.endswith("_CARRIER"):
            errors.append(f"emekli '{old}' -> tanimsiz durum: {new}")

    # ------------------------------------------------------------- rapor
    print("Reinmann spec lint")
    print("=" * 60)
    print(f"  spec dosyalari : {len(list(SPEC.glob('*.json')))}")
    print(f"  dokumanlar     : {len(DOCS)}")
    print(f"  beyan edilen   : {sum(len(v) for v in declared.values())}")
    print(f"  kullanilan ref : {sum(len(v) for v in used.values())}")
    print("-" * 60)

    for bucket, label in ((errors, "HATA"), (warnings, "UYARI"), (info, "BILGI")):
        if bucket:
            print(f"\n[{label}] {len(bucket)}")
            for line in bucket:
                print(f"  {line}")
        else:
            print(f"\n[{label}] 0")

    print("\n" + "=" * 60)
    print("SONUC:", "GECTI" if not errors else f"KALDI ({len(errors)} hata)")
    return 0 if not errors else 1


def _split_events(raw) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    return [x.strip() for x in str(raw).split("|") if x.strip()]


def _locate(token: str) -> list[str]:
    """Token'in gectigi tum dokumanlari dondurur."""
    return [p.relative_to(ROOT).as_posix() for p in DOCS
            if p.exists() and f"`{token}`" in p.read_text(encoding="utf-8")]


if __name__ == "__main__":
    sys.exit(main())
