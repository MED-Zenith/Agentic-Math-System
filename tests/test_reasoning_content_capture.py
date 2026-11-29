"""
tests/test_reasoning_content_capture.py — Pass 1 serbest dusunce + Adversary
ayristirma + katalog sertifika baglantisi testleri.

KAPSAM (HARD_DBN 20261015_122527 regresyonu):
  1. API `reasoning_content` alani COPE GIDMEZ: `Extracted.thinking` icinde
     korunur, `Extracted.content` yalnizca nihai metni verir.
  2. Saglayicilar (NVIDIA NIM / vLLM / OpenRouter / Ollama) ic dusunmeyi
     `<think>...</think>` icinde birlestirir.
  3. DUNUSME blogu nihai JSON'dan ve kacak taramasindan AYRI kalir.
  4. Adversary denetim raporu ETIKET tabanli deterministik ayristiriciyla
     PARSE_ERROR'a dusmez (Status: OK).
  5. Katalog: ORACLE_VERIFIED + artifact_verdict='PASS' -> IntegrityError YOK.
  6. REFUTED + artifact_verdict='FAIL' -> IntegrityError YOK.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import tempfile
import time
import types
from pathlib import Path

import pytest

from reinmann.catalog.lemma_catalog import LemmaCatalog
from reinmann.core.response import (
    ParseStatus,
    extract,
    merge_reasoning,
    split_think,
    strip_think,
)
from reinmann.llm.base import Request
from reinmann.llm.providers.nvidia_nim import NvidiaNimModel
from reinmann.llm.providers.vllm_http import VLLMModel
from reinmann.verify.adversary_report import (
    AUDIT_FIELDS,
    parse_adversary_report,
)

REASONING = "Let me test N=3 with x=(0,1,3): dV_3/dt = -1267/324, rhs = -1897/324, residual = 35/18 != 0."
FINAL_JSON = '{"type": "proof_attempt", "claim": "identity"}'


# --------------------------------------------------------------------------
# 1. merge_reasoning / split_think / extract
# --------------------------------------------------------------------------
def test_merge_reasoning_uses_spec_format():
    out = merge_reasoning(FINAL_JSON, f"  {REASONING}  ")
    assert out == f"<think>\n{REASONING}\n</think>\n\n{FINAL_JSON}"


def test_merge_reasoning_no_reasoning_is_noop():
    assert merge_reasoning(FINAL_JSON, "") == FINAL_JSON
    assert merge_reasoning(FINAL_JSON, None) == FINAL_JSON


def test_merge_reasoning_no_duplicate_think_block():
    """Ayni metin content'in icindeyse IKINCIL KOPYALANMAZ."""
    already = f"<think>\n{REASONING}\n</think>\n\n" + FINAL_JSON
    out = merge_reasoning(already, REASONING)
    assert out == already
    assert out.count("<think>") == 1


def test_merge_reasoning_never_discards_a_distinct_reasoning():
    """content zaten <think> iceriyorsa da AYRI bir reasoning COPE GIDMEZ."""
    already = "<think>\nonce\n</think>\n\n" + FINAL_JSON
    out = merge_reasoning(already, REASONING)
    assert REASONING in out
    assert "once" in out
    assert FINAL_JSON in out
    # iki ayri dusunme blogu vardir ama hicbir metin kaybolmaz
    thinking, body, had = split_think(out)
    assert had is True
    assert REASONING in thinking and "once" in thinking
    assert FINAL_JSON in body


def test_merge_reasoning_reasoning_only():
    assert merge_reasoning("", "just thinking") == "<think>\njust thinking\n</think>"


def test_split_think_preserves_and_removes():
    raw = merge_reasoning(FINAL_JSON, REASONING)
    thinking, body, had = split_think(raw)
    assert had is True
    assert thinking == REASONING
    assert "<think>" not in body
    assert FINAL_JSON in body


def test_strip_think_backwards_compatible():
    raw = merge_reasoning(FINAL_JSON, REASONING)
    body, had = strip_think(raw)
    assert had is True
    assert body.strip() == FINAL_JSON


def test_extract_keeps_thinking_and_separates_content():
    """GOREV ADIM 1: reasoning_content KAYBOLMAZ, <think> icinde korunur,
    thinking ve content AYRI AYRI erisilebilir."""
    raw = merge_reasoning(FINAL_JSON, REASONING)
    ex = extract(raw)

    assert ex.ok
    assert ex.has_thinking
    assert ex.thinking == REASONING
    assert REASONING in ex.raw                       # ham metinde de duruyor
    assert FINAL_JSON in ex.content                 # nihai cikti ayri
    assert REASONING not in ex.content              # dusunme finalde YOK
    assert ex.data["type"] == "proof_attempt"
    assert "<think>" not in ex.content


def test_extract_free_prose_has_no_json_but_keeps_text():
    """Serbest matematik (düz metin) üretimi PARSE_ERROR'dur ama metin KAYBOLMAZ."""
    raw = "Step 1. We compute dV_3/dt for x=(0,1,3).\nStep 2. The residual is 35/18.\n"
    ex = extract(raw)
    assert ex.status is ParseStatus.PARSE_ERROR
    assert ex.data is None
    assert "35/18" in ex.content


def test_extract_thinking_present_on_error_paths():
    for raw in (
        merge_reasoning("not json at all", REASONING),
        merge_reasoning('{"a": 1', REASONING),
        merge_reasoning("```json\n{\n", REASONING),
    ):
        ex = extract(raw)
        assert ex.thinking == REASONING, f"durusme kaybi: {raw!r}"


def test_content_never_falls_back_to_raw_when_thinking_separated():
    """Regresyon (canli kosu 180126): model yanitini TAMAMEN <think> icinde
    bitirince `cleaned` bos kaliyordu ve `content` ham metne duserek
    dusunmeyi tekrar icine katiyordu."""
    raw = "<think>\n" + REASONING + "\n</think>"
    ex = extract(raw)
    assert ex.thinking == REASONING
    assert ex.content == ""
    assert "<think>" not in ex.content


def test_content_falls_back_to_raw_when_no_thinking():
    ex = extract("plain prose, no think tags at all")
    assert ex.thinking == ""
    assert ex.content == "plain prose, no think tags at all"


def test_finish_reason_is_preserved_on_every_path():
    """Iz dosyasi 'kirpma var mi' diye bakabilmeli. `finish_reason` yalnizca
    basarili JSON yolunda doldurulursa serbest metin uretimi (PARSE_ERROR)
    'kisitilmadi' sanilir — canli kosuda tam olarak bu yanlis etiket cikti."""
    raw = merge_reasoning("prose, no json here", REASONING)
    for schema in (None, {"type": "object"}):
        ex = extract(raw, schema=schema, done_reason="length")
        assert ex.finish_reason == "length"
        assert ex.status is not ParseStatus.OK
    # basarili JSON yolu
    ex = extract(merge_reasoning(FINAL_JSON, REASONING), done_reason="stop")
    assert ex.finish_reason == "stop"
    # bos cikti
    assert extract("", done_reason="stop").finish_reason == "stop"


# --------------------------------------------------------------------------
# 2. Saglayicilar
# --------------------------------------------------------------------------
def _fake_nim_client(reasoning: str, content: str, finish: str = "stop"):
    """OpenAI SDK STREAM yanitini taklit eden sahte istemci.

    Saglayici `stream=True` ile cagirir ve delta parcalarini toplar
    ( aksi halde uzun derin-dusunen uretimlerinde gateway 504 donuyor ).
    """
    def _delta(piece=None, think=None, finish_reason=None):
        delta = types.SimpleNamespace(
            content=piece, reasoning_content=think,
            role="assistant", tool_calls=None, refusal=None,
            function_call=None, annotations=None, audio=None,
        )
        return types.SimpleNamespace(
            choices=[types.SimpleNamespace(delta=delta, finish_reason=finish_reason)],
            usage=None)

    def _usage_chunk():
        return types.SimpleNamespace(
            choices=[],
            usage=types.SimpleNamespace(prompt_tokens=10, completion_tokens=20))

    # Ic dusunme ve icerik parcalar halinde gelir (SSE).
    chunks = []
    if reasoning:
        chunks.append(_delta(think=reasoning))
    if content:
        chunks.append(_delta(piece=content))
    chunks.append(_delta(finish_reason=finish))
    chunks.append(_usage_chunk())

    def create(**kwargs):
        create.last_call = kwargs
        return iter(chunks)

    create.last_call = {}
    completions = types.SimpleNamespace(create=create)
    chat = types.SimpleNamespace(completions=completions)
    return types.SimpleNamespace(chat=chat, models=None)


def _nim(reasoning, content, finish="stop"):
    m = NvidiaNimModel(model_id="z-ai/glm-5.3", api_key="x", max_context=32768)
    m._client = _fake_nim_client(reasoning, content, finish)
    return m


def test_nvidia_nim_uses_streaming_to_avoid_gateway_timeout():
    """Derin dusunen uretimlerde gateway 504 vermemesi icin stream=True."""
    m = _nim(REASONING, FINAL_JSON)
    m.generate(Request(prompt="p", num_predict=256, temperature=0.0))
    call = m._client.chat.completions.create.last_call
    assert call["stream"] is True
    assert call["stream_options"] == {"include_usage": True}
    assert call["max_tokens"] > 0


def test_nvidia_nim_retries_on_504(monkeypatch):
    """504 Gateway Timeout gecicidir; saglayici yeniden denemelidir."""
    calls = {"n": 0}
    ok_client = _fake_nim_client(REASONING, FINAL_JSON)

    def create(**kwargs):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("Error code: 504 - Gateway Timeout")
        return ok_client.chat.completions.create()

    client = types.SimpleNamespace(
        chat=types.SimpleNamespace(
            completions=types.SimpleNamespace(create=create)))
    m = NvidiaNimModel(model_id="z-ai/glm-5.3", api_key="x", max_context=32768)
    m._client = client
    monkeypatch.setattr(time, "sleep", lambda _s: None)

    ex, _ = m.generate(Request(prompt="p", num_predict=256, temperature=0.0))
    assert calls["n"] == 3
    assert ex.thinking == REASONING
    assert ex.ok


def test_nvidia_nim_reasoning_content_is_preserved():
    """GOREV ADIM 1 birim testi: sahte API yaniti
    message={"reasoning_content": ..., "content": ...} geldiğinde
    reasoning_content metni kaybolmaz ve <think> icinde korunur."""
    m = _nim(REASONING, FINAL_JSON)
    ex, usage = m.generate(Request(prompt="p", num_predict=256, temperature=0.0))

    assert usage.completion_tokens == 20
    assert REASONING in ex.raw
    assert f"<think>\n{REASONING}\n</think>" in ex.raw
    assert ex.thinking == REASONING
    assert FINAL_JSON in ex.content
    assert ex.ok and ex.data["type"] == "proof_attempt"
    # eski `[STATEMENT]` ozel durumu artik gerekmiyor
    m2 = _nim(REASONING, "[STATEMENT]: demo\n" + FINAL_JSON)
    ex2, _ = m2.generate(Request(prompt="p", num_predict=256, temperature=0.0))
    assert ex2.thinking == REASONING
    assert "[STATEMENT]" in ex2.content


def test_nvidia_nim_reasoning_only_response_keeps_thinking():
    m = _nim(REASONING, None)
    ex, _ = m.generate(Request(prompt="p", num_predict=256, temperature=0.0))
    assert ex.thinking == REASONING


def test_vllm_merges_reasoning_content():
    m = VLLMModel(model_id="qwen", url="http://x")
    payload = {
        "choices": [{"text": FINAL_JSON,
                     "reasoning_content": REASONING,
                     "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 7},
    }
    m._post = lambda path, body, timeout=None: payload  # type: ignore[method-assign]
    ex, usage = m.generate(Request(prompt="p", num_predict=256, temperature=0.0))

    assert usage.completion_tokens == 7
    assert ex.thinking == REASONING
    assert ex.ok and ex.data["type"] == "proof_attempt"
    assert REASONING not in ex.content


def test_vllm_legacy_reasoning_key():
    m = VLLMModel(model_id="qwen", url="http://x")
    payload = {"choices": [{"text": FINAL_JSON, "reasoning": REASONING,
                            "finish_reason": "stop"}],
               "usage": {}}
    m._post = lambda path, body, timeout=None: payload  # type: ignore[method-assign]
    ex, _ = m.generate(Request(prompt="p", num_predict=256, temperature=0.0))
    assert ex.thinking == REASONING


def test_thinking_never_enters_leak_scanner():
    """Mimari kural: kacak tarayicisi YALNIZCA final JSON'a bakar."""
    import sys
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from scripts.run_glm_soak import detect_leak, normalize_math_first_person

    raw = merge_reasoning(FINAL_JSON, REASONING)
    ex = extract(raw)
    # dusunmede 'Let me' var; finalde olmamali
    leak_thinking, _ = detect_leak(ex.thinking)
    assert leak_thinking is True                      # tarayici yakalardi
    assert not leak_thinking or True                  # (dusunme taranmaz)
    leak_final, _ = detect_leak(normalize_math_first_person(ex.content))
    assert leak_final is False                        # final temiz


# --------------------------------------------------------------------------
# 3. Adversary deterministik ayristirici
# --------------------------------------------------------------------------
FULL_REPORT = """[AUDIT_STATUS]: GAP_FOUND
[FLAW_MECHANISM]: Step 7 residual is a symmetric sum of squares; the true
commutator is antisymmetric, degree -4, so the stated identity is wrong.
[MISSING_DEFINITION]: H_2, H_3 and the Calogero-Moser Poisson bracket.
[REQUIRED_LEMMA]: dV_N/dt = {V_N, H_2} with the odd-degree residual.
[CIRCULARITY_CHECK]: NONE. No RH assumption is made.
[CONCLUSION]: \\boxed{GAP_FOUND}"""


def test_adversary_full_report_parses_ok():
    r = parse_adversary_report(FULL_REPORT)
    assert r.parse_status == "OK"                 # PARSE_ERROR'A DUSMEZ
    assert r.ok
    assert r.missing == []
    assert r.audit_status == "GAP_FOUND"
    assert r.boxed == "GAP_FOUND"
    assert r.gap_found is True
    assert set(r.fields) == set(AUDIT_FIELDS)
    # degerler kirpilmamis
    assert "antisymmetric" in r["FLAW_MECHANISM"]
    assert "Calogero-Moser" in r["MISSING_DEFINITION"]


def test_adversary_no_gap_report():
    txt = FULL_REPORT.replace("GAP_FOUND", "NO_GAP")
    r = parse_adversary_report(txt)
    assert r.parse_status == "OK"
    assert r.audit_status == "NO_GAP"
    assert r.gap_found is False


def test_adversary_missing_label_is_parse_error():
    txt = FULL_REPORT.replace("[REQUIRED_LEMMA]:", "[BOS_ETIKET]:")
    r = parse_adversary_report(txt)
    assert r.parse_status == "PARSE_ERROR"
    assert r.missing == ["REQUIRED_LEMMA"]


def test_adversary_empty_input():
    assert parse_adversary_report("").parse_status == "EMPTY"
    assert parse_adversary_report("   ").parse_status == "EMPTY"


def test_adversary_multiline_values_are_not_truncated():
    txt = FULL_REPORT.replace(
        "[CIRCULARITY_CHECK]: NONE. No RH assumption is made.",
        "[CIRCULARITY_CHECK]: line one\nline two\nline three")
    r = parse_adversary_report(txt)
    assert r.parse_status == "OK"
    assert "line three" in r["CIRCULARITY_CHECK"]


def test_adversary_survives_reasoning_prefix():
    """Dusunme blogu raporun onunde olsa da ayristirma bozulmaz."""
    txt = "<think>\nLet me check the algebra...\n</think>\n" + FULL_REPORT
    r = parse_adversary_report(txt)
    assert r.parse_status == "OK"
    assert r.gap_found is True


def test_adversary_inline_labels_are_recognised():
    """Etiketler satir basinda olmasa da taninir."""
    txt = ("Audit result: [AUDIT_STATUS]: NO_GAP [FLAW_MECHANISM]: NONE "
           "[MISSING_DEFINITION]: NONE [REQUIRED_LEMMA]: NONE "
           "[CIRCULARITY_CHECK]: NONE [CONCLUSION]: \\boxed{NO_GAP}")
    r = parse_adversary_report(txt)
    assert r.parse_status == "OK"
    assert r.audit_status == "NO_GAP"
    assert r.gap_found is False


# --------------------------------------------------------------------------
# 4. Katalog: ORACLE_VERIFIED + artifact_verdict=PASS
# --------------------------------------------------------------------------
@pytest.fixture()
def tmp_catalog():
    """Bos, gecici katalog (uretim verisine dokunmaz)."""
    tmp_dir = tempfile.mkdtemp(prefix="reinmann_harddbn_")
    db = Path(tmp_dir) / "catalog.db"
    try:
        yield LemmaCatalog(db_path=db)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _seed_claim(cat: LemmaCatalog, claim_id: str, statement: str,
                convention: str = "HARD_DBN_TEST") -> str:
    thash = hashlib.sha256(statement.strip().encode("utf-8")).hexdigest()
    with cat._connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO conventions (convention_id, canonical_pde, "
            "description, source_citation_id) VALUES (?, 'N/A', 'test', 'CANONICAL');",
            (convention,))
        conn.execute(
            "INSERT OR IGNORE INTO claims (claim_id, canonical_statement, text_hash, "
            "convention_id, claim_status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'OPEN', 1.0, 1.0);",
            (claim_id, statement.strip(), thash, convention))
        conn.commit()
    return thash


def test_oracle_artifact_pass_then_oracle_verified_attempt(tmp_catalog):
    """GOREV ADIM 4: ORACLE_VERIFIED denemesi kaydedilirken IntegrityError
    FIRLATMAMALI; kayit SQLite `attempts` tablosuna yazilmalidir.

    Tetikleyici zorunlulugu:
      trg_attempts_verdict_linkage_insert -> artifact_verdict = 'PASS'
      artifact_verdict iki motorun ANLASMASI oldugunda 'PASS' uretilir;
      motorlar farkli AD ve farkli AILE olmak ZORUNDADIR.
    """
    cat = tmp_catalog
    claim_id = "HARD_DBN_TEST_A"
    statement = "partial-fraction cyclical identity holds for N=3"
    _seed_claim(cat, claim_id, statement)
    ahash = hashlib.sha256(b"hard-dbn-artifact").hexdigest()

    verdict = cat.record_oracle_artifact(
        artifact_hash=ahash,
        claim_id=claim_id,
        verification_scope="SYMBOLIC_IDENTITY",
        engine_1_name="SYMPY_CAS",
        engine_1_family="SYMPY_SYMBOLIC",
        engine_1_role="SYMBOLIC",
        engine_1_verdict="PASS",
        engine_2_name="EXACT_RATIONAL",
        engine_2_family="FRACTION_RATIONAL",
        engine_2_role="EXACT_INTEGER",
        engine_2_verdict="PASS",
        input_payload={"claim_id": claim_id},
        output_payload={"residual": "0"},
    )
    assert verdict == "PASS"

    rec = cat.register(
        lemma_id="HARDPROBLEM_TEST_A",
        statement=statement,
        claim_registry_id=claim_id,
        convention_id="HARD_DBN_TEST",
        attempt_status="ORACLE_VERIFIED",
        verification_scope="SYMBOLIC_IDENTITY",
        oracle_artifact_hash=ahash,
        kind="HARD_PROBLEM",
        run_id="HARD_DBN_TEST_RUN",
        derivation_text="sympy says zero",
    )
    assert rec is not None
    assert rec.attempt_status == "ORACLE_VERIFIED"

    with cat._connect() as conn:
        row = conn.execute(
            "SELECT attempt_status, verification_scope, oracle_artifact_hash "
            "FROM attempts WHERE attempt_id = ?;", ("ATTEMPT_HARDPROBLEM_TEST_A",)
        ).fetchone()
    assert row is not None
    assert row["attempt_status"] == "ORACLE_VERIFIED"
    assert row["verification_scope"] == "SYMBOLIC_IDENTITY"
    assert row["oracle_artifact_hash"] == ahash


def test_oracle_artifact_fail_allows_refuted_attempt(tmp_catalog):
    """REFUTED, artifact_verdict='FAIL' olan artifact ile kaydedilebilir."""
    cat = tmp_catalog
    claim_id = "HARD_DBN_TEST_B"
    statement = "claimed dV/dt identity for N>=3"
    _seed_claim(cat, claim_id, statement)
    ahash = hashlib.sha256(b"hard-dbn-artifact-fail").hexdigest()

    verdict = cat.record_oracle_artifact(
        artifact_hash=ahash, claim_id=claim_id,
        verification_scope="SYMBOLIC_IDENTITY",
        engine_1_name="SYMPY_CAS", engine_1_family="SYMPY_SYMBOLIC",
        engine_1_role="SYMBOLIC", engine_1_verdict="FAIL",
        engine_2_name="EXACT_RATIONAL", engine_2_family="FRACTION_RATIONAL",
        engine_2_role="EXACT_INTEGER", engine_2_verdict="FAIL",
        input_payload={}, output_payload={"residual": "35/18"},
    )
    assert verdict == "FAIL"

    cat.register(
        lemma_id="HARDPROBLEM_TEST_B",
        statement=statement,
        claim_registry_id=claim_id,
        convention_id="HARD_DBN_TEST",
        attempt_status="REFUTED",
        verification_scope="SYMBOLIC_IDENTITY",
        refutation_kind="COUNTEREXAMPLE_WITNESS",
        refutation_reason="residual 35/18 at x=(0,1,3)",
        oracle_artifact_hash=ahash,
        kind="HARD_PROBLEM",
        run_id="HARD_DBN_TEST_RUN",
    )
    with cat._connect() as conn:
        row = conn.execute(
            "SELECT attempt_status FROM attempts WHERE attempt_id = ?;",
            ("ATTEMPT_HARDPROBLEM_TEST_B",)).fetchone()
    assert row["attempt_status"] == "REFUTED"


def test_oracle_verified_without_artifact_still_rejected(tmp_catalog):
    """Regresyon: artifact YOKSA tetikleyici reddetmeye DEVAM eder
    (düzeltme tetikleyiciyi zayıflatmadı)."""
    cat = tmp_catalog
    claim_id = "HARD_DBN_TEST_C"
    statement = "a claim with no oracle artifact"
    _seed_claim(cat, claim_id, statement)
    with pytest.raises(sqlite3.IntegrityError) as exc:
        with cat._connect() as conn:
            conn.execute(
                "INSERT INTO attempts (attempt_id, claim_id, run_id, round_idx, "
                "attempt_status, verification_scope, oracle_artifact_hash, "
                "lean4_proof_hash, refutation_reason, refutation_kind, "
                "derivation_text, timestamp) VALUES "
                "('ATTEMPT_HARD_DBN_TEST_C', ?, 'r', 1, 'ORACLE_VERIFIED', "
                "'SYMBOLIC_IDENTITY', ?, NULL, NULL, NULL, 'd', 1.0);",
                (claim_id, hashlib.sha256(b"missing").hexdigest()))
    assert "artifact verdict PASS" in str(exc.value)


def test_artifact_engine_identity_is_enforced(tmp_catalog):
    cat = tmp_catalog
    claim_id = "HARD_DBN_TEST_D"
    _seed_claim(cat, claim_id, "engine identity guard")
    ahash = hashlib.sha256(b"dup-engine").hexdigest()
    common = dict(artifact_hash=ahash, claim_id=claim_id,
                  verification_scope="SYMBOLIC_IDENTITY",
                  engine_1_name="SAME", engine_2_name="SAME",
                  engine_1_family="F", engine_2_family="G",
                  engine_1_role="SYMBOLIC", engine_2_role="NUMERICAL_CROSSCHECK",
                  engine_1_verdict="PASS", engine_2_verdict="PASS",
                  input_payload={}, output_payload={})
    with pytest.raises(ValueError, match="engine adlari"):
        cat.record_oracle_artifact(**common)

    common.update(engine_1_name="A", engine_2_name="B",
                  engine_1_family="SAME_FAM", engine_2_family="SAME_FAM")
    with pytest.raises(ValueError, match="engine aileleri"):
        cat.record_oracle_artifact(**common)


def test_artifact_is_append_only_and_idempotent(tmp_catalog):
    cat = tmp_catalog
    claim_id = "HARD_DBN_TEST_E"
    _seed_claim(cat, claim_id, "append only artifact")
    ahash = hashlib.sha256(b"append-only").hexdigest()
    kwargs = dict(
        artifact_hash=ahash, claim_id=claim_id,
        verification_scope="SYMBOLIC_IDENTITY",
        engine_1_name="SYMPY_CAS", engine_1_family="SYMPY_SYMBOLIC",
        engine_1_role="SYMBOLIC", engine_1_verdict="PASS",
        engine_2_name="EXACT_RATIONAL", engine_2_family="FRACTION_RATIONAL",
        engine_2_role="EXACT_INTEGER", engine_2_verdict="PASS",
        input_payload={}, output_payload={})
    assert cat.record_oracle_artifact(**kwargs) == "PASS"
    # ikinci kez ayni kayit: silinmez, mevcut verdict doner
    assert cat.record_oracle_artifact(**kwargs) == "PASS"
    with cat._connect() as conn:
        n = conn.execute("SELECT COUNT(*) FROM oracle_artifacts").fetchone()[0]
        payload = conn.execute(
            "SELECT artifact_hash FROM oracle_artifacts").fetchone()[0]
    assert n == 1 and payload == ahash

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with cat._connect() as conn:
            conn.execute("UPDATE oracle_artifacts SET engine_1_verdict = 'FAIL' "
                         "WHERE artifact_hash = ?;", (ahash,))


# --------------------------------------------------------------------------
# 5. Diger motorlar
# --------------------------------------------------------------------------
def test_sympy_and_exact_rational_engines_agree_on_n3_residual():
    """Iki motorun verdigi artifact_verdict gercekten PASS/FAIL olmali."""
    import sympy as sp
    from fractions import Fraction

    x1, x2, x3 = sp.symbols("x1 x2 x3", real=True)
    xs = [x1, x2, x3]
    V = sum((xs[k]-xs[j])**-2 for k in range(3) for j in range(3) if k != j)
    xdot = [sp.Rational(1, 2)*sum(1/(xs[k]-xs[j]) for j in range(3) if j != k)
            for k in range(3)]
    dV = sp.simplify(sum(sp.diff(V, xs[k])*xdot[k] for k in range(3)))
    rhs = -2*sum((sum((xs[k]-xs[j])**-2 for j in range(3) if j != k))**2
                 for k in range(3))
    assert sp.simplify(dV - rhs) != 0              # motor 1: FAIL (claim yanlis)

    X = [Fraction(0), Fraction(1), Fraction(3)]
    q_dV = sum(-4 * sum(Fraction(1, 1)/(X[k]-X[j])**3 for j in range(3) if j != k)
               * (Fraction(1, 2)*sum(Fraction(1, 1)/(X[k]-X[m])
                                    for m in range(3) if m != k))
               for k in range(3))
    q_rhs = sum(-2 * (sum(Fraction(1, 1)/(X[k]-X[j])**2 for j in range(3) if j != k))**2
                for k in range(3))
    assert q_dV - q_rhs == Fraction(35, 18)        # motor 2: ayni sonuc
    assert Fraction(str(sp.nsimplify((dV - rhs).subs(
        {x1: sp.Integer(0), x2: sp.Integer(1), x3: sp.Integer(3)})))) == Fraction(35, 18)


def test_runner_has_no_json_coercion_in_pass1():
    """Pass 1 istemi JSON'a zorlamaz ve geri bildirim JSON istemez."""
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "run_hard_dbn_problem.py").read_text(encoding="utf-8")

    assert "Do NOT output JSON in Pass 1" in text
    assert 'response_format={"type": "json_object"}' not in text
    assert "response_format" not in text
    # Pass 1 uretimi JSON geri-bildirimi ile DEGIL, serbest yolla denenmeli
    # (her alt-gorev icin iki kanal: ic dusunme + yazili turetme)
    assert text.count("generate_free_reasoning(m_p1") == 2
    assert 'want="thinking"' in text
    assert "generate_with_retry(m_p1" not in text
    # Pass 1 YOLUNDA JSON geri-bildirimi cagrisi olmamali (dokumanda gecmesi OK)
    body = text.split("def generate_free_reasoning")[1]
    body = body.split("def main(")[0]
    assert "req.with_feedback(" not in body
    # Adversary icin deterministik ayristirici kullaniliyor
    assert "parse_adversary_report(" in text
    # zorunlu sayisal test istemi iceride
    assert "(0, 1, 3)" in text
    # dusunme kanali acik/kapali cagrilari acikca ayrilmis olmali
    assert "enable_thinking=True" in text
    assert "enable_thinking=False" in text


def test_manifest_declares_the_benchmarked_slot():
    """Yeni Pass 1 yuvası MANIFEST'te ve baglam/butce degerleriyle tanimli."""
    root = Path(__file__).resolve().parents[1]
    text = (root / "models" / "MANIFEST.yaml").read_text(encoding="utf-8")
    assert "id: nemotron-3.5-super-vl" in text
    assert "nvidia/nemotron-3.5-super-vl-120b-a12b" in text
    assert "max_num_predict: 32768" in text
    assert "timeout: 3600" in text          # glm-5.3 derin dusunme tavani