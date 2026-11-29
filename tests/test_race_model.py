import threading
import time

from reinmann.core.response import Extracted, ParseStatus
from reinmann.llm.base import Request, Usage
from reinmann.llm.providers.race import RaceModel


class _FakeModel:
    def __init__(
        self,
        model_id: str,
        family: str,
        delay: float,
        ok: bool = True,
        extracted: Extracted | None = None,
    ):
        self.model_id = model_id
        self.family = family
        self.delay = delay
        self.ok = ok
        self.extracted = extracted
        self.cancelled = False

    def health(self) -> dict:
        return {"ok": True, "model_id": self.model_id}

    def generate(self, req: Request) -> tuple[Extracted, Usage]:
        if req.cancel_event is not None:
            if req.cancel_event.wait(self.delay):
                self.cancelled = True
                return Extracted(ParseStatus.REFUSED, error="cancelled"), Usage()
        else:
            time.sleep(self.delay)
        if self.extracted is not None:
            return self.extracted, Usage(completion_tokens=10)
        if not self.ok:
            return Extracted(ParseStatus.REFUSED, error="failed"), Usage()
        return Extracted(ParseStatus.OK, data={"ok": True}), Usage(completion_tokens=10)


def test_race_model_picks_fastest_and_cancels_losers():
    slow1 = _FakeModel("slow-1", "fam1", delay=2.0)
    fast = _FakeModel("fast-win", "fam_fast", delay=0.05)
    slow2 = _FakeModel("slow-2", "fam2", delay=2.0)

    race = RaceModel([("s1", slow1), ("fast", fast), ("s2", slow2)])
    t0 = time.perf_counter()
    ex, usage = race.generate(Request(prompt="test"))
    dt = time.perf_counter() - t0

    assert ex.ok
    assert dt < 0.8
    assert race.model_id == "fast-win"
    assert race.family == "fam_fast"
    assert any("RACE winner=fast" in n for n in ex.notes)
    time.sleep(0.1)
    assert slow1.cancelled
    assert slow2.cancelled


def test_race_model_skips_fast_failure_and_picks_next_valid():
    fast_fail = _FakeModel("fast-fail", "fam0", delay=0.02, ok=False)
    second_win = _FakeModel("second-win", "fam_second", delay=0.1, ok=True)
    slow = _FakeModel("slow", "fam2", delay=2.0, ok=True)

    race = RaceModel([("f", fast_fail), ("s", second_win), ("l", slow)])
    ex, _ = race.generate(Request(prompt="test"))

    assert ex.ok
    assert race.model_id == "second-win"
    assert any("RACE winner=s" in n for n in ex.notes)
    time.sleep(0.1)
    assert slow.cancelled


def test_race_model_accepts_plain_text_when_schema_is_none_and_skips_truncated():
    trunc = _FakeModel(
        "fast-trunc",
        "fam0",
        delay=0.01,
        extracted=Extracted(
            ParseStatus.PARSE_ERROR,
            cleaned="Partial math derivation...",
            finish_reason="length",
        ),
    )
    empty_think = _FakeModel(
        "fast-empty-think",
        "fam1",
        delay=0.02,
        extracted=Extracted(
            ParseStatus.PARSE_ERROR,
            raw="<think>only internal reasoning</think>",
            cleaned="",
            thinking="only internal reasoning",
            finish_reason="stop",
        ),
    )
    valid_text = _FakeModel(
        "text-win",
        "fam_text",
        delay=0.05,
        extracted=Extracted(
            ParseStatus.PARSE_ERROR,
            cleaned="[CLAIM_ID]: M0_00\n[STATEMENT]: Complete proof\n[CONCLUSION]: \\boxed{t=-1/2}",
            finish_reason="stop",
        ),
    )
    slow = _FakeModel(
        "slow",
        "fam2",
        delay=2.0,
        extracted=Extracted(
            ParseStatus.PARSE_ERROR,
            cleaned="[STATEMENT]: Slower proof",
            finish_reason="stop",
        ),
    )

    race = RaceModel([("t", trunc), ("e", empty_think), ("w", valid_text), ("s", slow)])
    ex, _ = race.generate(Request(prompt="test", schema=None))

    assert race.model_id == "text-win"
    assert race.family == "fam_text"
    assert any("RACE winner=w" in n for n in ex.notes)
    time.sleep(0.1)
    assert slow.cancelled


def test_lemma_catalog_register_parses_three_digit_round_idx(tmp_path):
    from reinmann.catalog.lemma_catalog import LemmaCatalog

    cat = LemmaCatalog(db_path=tmp_path / "catalog.db")
    lemma_id = "MILESTONE_M0_00_HEAT_FLOW_CALIBRATION_TOY_MODEL_SOAK_TEST_R135"
    cat.register(
        lemma_id=lemma_id,
        statement="H_t(x) = x^2 - 1 - 2t satisfies unit backward heat flow.",
        derivation_text="Full derivation text for round 135.",
        kind="MILESTONE",
        status="KNOWN_THEOREM",
        claim_status="KNOWN_THEOREM",
        attempt_status="REVIEW_REJECTED",
        run_id="SOAK_TEST",
        claim_registry_id="M0_00_HEAT_FLOW_CALIBRATION_TOY_MODEL",
        convention_id="RODGERS_TAO_UNIT_PDE",
        verification_scope="NONE",
        citation_ids=["CANONICAL"],
    )
    with cat._connect() as conn:
        row = conn.execute(
            "SELECT round_idx FROM attempts WHERE attempt_id = ?;",
            (f"ATTEMPT_{lemma_id}",),
        ).fetchone()
    assert row is not None
    assert row["round_idx"] == 135


def test_race_model_accepts_long_plain_text_marked_truncated_when_stopped():
    long_plain = _FakeModel(
        "laguna-win",
        "fam_laguna",
        delay=0.03,
        extracted=Extracted(
            ParseStatus.TRUNCATED,
            cleaned="[STATEMENT]: Long LaTeX proof {unclosed brace " + ("x" * 4100),
            finish_reason="stop",
        ),
    )
    slow = _FakeModel("slow", "fam2", delay=2.0)

    race = RaceModel([("laguna", long_plain), ("s", slow)])
    ex, _ = race.generate(Request(prompt="test", schema=None))

    assert race.model_id == "laguna-win"
    assert any("RACE winner=laguna" in n for n in ex.notes)
    time.sleep(0.1)
    assert slow.cancelled


def test_race_model_enforces_race_timeout_when_candidates_hang():
    class _UninterruptibleHangModel:
        model_id = "hung-1"
        family = "fam_hung"

        def health(self) -> dict:
            return {"ok": True}

        def generate(self, req: Request) -> tuple[Extracted, Usage]:
            time.sleep(0.6)
            return Extracted(ParseStatus.OK, data={"ok": True}), Usage()

    race = RaceModel(
        [("h1", _UninterruptibleHangModel()), ("h2", _UninterruptibleHangModel())],
        race_timeout=0.15,
    )
    t0 = time.perf_counter()
    ex, _ = race.generate(Request(prompt="test"))
    dt = time.perf_counter() - t0

    assert ex.status == ParseStatus.REFUSED
    assert "timeout" in (ex.error or "").lower()
    assert dt < 0.45


def test_extract_preserves_embedded_python_fence_inside_math_proof():
    from reinmann.core.response import extract

    raw = (
        "[CLAIM_ID]: C1\n"
        "[STATEMENT]: Let P(x) minimize Dirichlet energy.\n"
        "[ARGUMENT]: Compute derivative.\n"
        "[VERIFICATION_CODE]:\n"
        "```python\n"
        "import sympy as sp\n"
        "x = sp.Symbol('x')\n"
        "RESULT_VALUE = sp.integrate(x**2, (x, 0, 1))\n"
        "VERIFIED = bool(sp.simplify(RESULT_VALUE - sp.Rational(1, 3)) == 0)\n"
        "```\n"
        "[CONCLUSION]: \\boxed{1/3}"
    )
    ex = extract(raw, schema=None, done_reason="stop")
    assert "[CLAIM_ID]: C1" in ex.content
    assert "[CONCLUSION]: \\boxed{1/3}" in ex.content
    assert "```python" in ex.content


def test_cas_sandbox_executes_generator_without_nameerror_and_enforces_timeout(tmp_path):
    from reinmann.verify.cas_oracle import CASOracle

    orc = CASOracle(db_path=tmp_path / "orc.db")
    ok_proof = (
        "[VERIFICATION_CODE]:\n"
        "```python\n"
        "import sympy as sp\n"
        "a = sp.symbols('a0:5')\n"
        "x = sp.Symbol('x')\n"
        "poly = sum(a[i] * x**i for i in range(5))\n"
        "RESULT_VALUE = poly.subs({a[0]: 1, a[1]: 2, a[2]: 0, a[3]: 0, a[4]: 0, x: 3})\n"
        "VERIFIED = bool(sp.simplify(RESULT_VALUE - 7) == 0)\n"
        "```"
    )
    ok, msg = orc._execute_verification_sandbox(ok_proof)
    assert ok is True, msg
    assert "SANDBOX_EXEC_OK" in msg

    slow_proof = (
        "[VERIFICATION_CODE]:\n"
        "```python\n"
        "x = 0\n"
        "while True:\n"
        "    x += 1\n"
        "```"
    )
    ok2, msg2 = orc._execute_verification_sandbox(slow_proof)
    assert ok2 is False
    assert "SANDBOX_TIMEOUT" in msg2 or "SANDBOX_AST_REJECTED" in msg2
