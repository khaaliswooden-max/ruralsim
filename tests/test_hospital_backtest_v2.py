"""Hospital back-test v2 (D-219): the new seal holds, the locked forecasts are the engine's, and a bad engine fails."""
import json
import pathlib
import re
import sys

import pytest

np = pytest.importorskip("numpy"); pd = pytest.importorskip("pandas")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.hospital.v2 import data, engine, run_backtest, score, seal  # noqa: E402

RULES = engine.RULES["operating_margin"]


@pytest.fixture(scope="module")
def W():
    return engine.matrices(data.channels(data.load()))


@pytest.fixture(scope="module")
def params():
    return json.loads(engine.PARAMS.read_text())


def test_panel_holds_no_sealed_year_and_no_small_count():
    p = data.load()
    assert len(p) > 19_000 and p.file_year.max() == seal.LAST_OPEN_YEAR == 2024
    assert not any(p[c].between(1, 10).any() for c in data.COUNTS) and not set(data.RAW_ONLY) & set(p.columns)
    assert p.period_begin.max() < "2024-10-01"


def test_seal_refuses_2025_even_though_v1_was_opened(tmp_path, monkeypatch):
    monkeypatch.setattr(seal, "UNSEAL", tmp_path / "UNSEAL.json")
    seal.check(2024)
    for y in (2025, 2026, 2027):
        with pytest.raises(seal.SealedError):
            data.parse(y, tmp_path / "absent.zip")
    bad = tmp_path / "p.csv"; pd.DataFrame({"ccn": ["171300"], "file_year": [2025]}).to_csv(bad, index=False)
    with pytest.raises(seal.SealedError):
        data.load(bad)
    monkeypatch.setattr(sys, "argv", ["run_backtest.py", "--look", "2025", "--cache", str(tmp_path / "c")])
    with pytest.raises(seal.SealedError, match="registered, not run"):
        run_backtest.main()
    assert not (tmp_path / "c").exists()  # it refused before it downloaded


def test_unseal_names_the_year_the_merge_and_the_files(tmp_path, monkeypatch):
    u = tmp_path / "UNSEAL.json"; monkeypatch.setattr(seal, "UNSEAL", u)
    good = {"merge_commit": "a" * 40, "years": [2025], "sha256": seal.frozen_hashes()}
    u.write_text(json.dumps(good)); assert seal.open_seal(2025)
    with pytest.raises(seal.SealedError, match="FY2026"):
        seal.open_seal(2026)
    f = "validation/backtest/cah_v2/FORECASTS_FY2025.csv"
    u.write_text(json.dumps({**good, "sha256": {**good["sha256"], f: "0"}}))
    with pytest.raises(seal.SealedError, match="FORECASTS"):
        seal.open_seal(2025)
    u.write_text(json.dumps({**good, "merge_commit": ""}))
    with pytest.raises(seal.SealedError, match="merge commit"):
        seal.open_seal(2025)


def test_nothing_new_calls_the_reader_that_v1_unsealed():
    # v1's unseal record would let it read any year, 2025 included
    known = {"tools/mirror_cost_reports.py", "tools/hospital/run_backtest.py", "tools/hospital/diagnose.py", "tests/test_hospital_backtest.py"}
    hits = {str(p.relative_to(ROOT)) for d in ("tools", "tests") for p in (ROOT / d).rglob("*.py")
            if re.search(r"unsealed\s*=\s*True", p.read_text(encoding="utf-8")) and p != pathlib.Path(__file__).resolve()}
    assert hits <= known, hits - known


def test_locked_forecasts_are_what_the_frozen_parameters_give(W, params):
    want = pd.read_csv(engine.LOCKED, dtype={"ccn": str}); got = engine.locked_table(W, params, 2024)
    assert (want.target_year == 2025).all() and list(want.columns) == list(got.columns) and len(want) == len(got)
    for c in want.columns[7:]:
        np.testing.assert_allclose(want[c], got[c], atol=2e-3, err_msg=c)
    a = want[want.channel == "acute_days"]
    assert not a["last"].between(1, 10).any()


def test_parameters_are_the_fitted_ones(W, params):
    b = engine.fit_margin(W, engine.FIT_TARGETS)
    assert params["operating_margin"]["intercept"] == pytest.approx(b["intercept"], abs=1e-3)
    y = engine.points(W, "operating_margin", 2024, b).engine
    np.testing.assert_allclose(y, engine.points(W, "operating_margin", 2024, params["operating_margin"]).engine, atol=.02)


def test_forecast_reads_nothing_after_its_origin(W, params):
    cut = {k: v if k == "info" else v.loc[:, [c for c in v.columns if c <= 2019]] for k, v in W.items()}
    cut["info"] = W["info"][W["info"].index.get_level_values("file_year") <= 2019]
    for ch in engine.CHANNELS:
        pd.testing.assert_frame_equal(engine.forecast(W, ch, 2019, params), engine.forecast(cut, ch, 2019, params))


@pytest.mark.parametrize("kind,test", [
    ("copies_last", "beats_last_by_3pct"), ("copies_half_rule", "beats_every_rule_beyond_chance"), ("too_high_5", "beats_every_rule_each_year"),
    ("ranges_half_width", "coverage_in_band"), ("ranges_4x", "range_beats_every_rule"), ("ranges_cancel_across_years", "coverage_holds_each_year"),
    ("ranges_wrong_for_volatile", "coverage_holds_for_steady_and_volatile"), ("one_state_9_off", "no_failing_group"),
    ("rule_plus_lucky_drift", "beats_every_rule_without_shared_drift"), ("good_in_one_year_only", "beats_every_rule_each_year"), ("good_but_6_point_shock", "coverage_in_band")])
def test_a_bad_engine_fails(kind, test):
    for s in range(3):
        r = score.score(score.synthetic(kind, s), RULES)
        assert r["verdict"] == "MISS" and not r["tests"][test], (kind, s)


def test_a_good_engine_can_pass():
    assert [score.score(score.synthetic("good", s), RULES)["verdict"] for s in range(4)] == ["PASS"] * 4


def test_the_first_look_can_never_say_pass():
    seen = set()
    for k in score.KINDS:
        d = score.synthetic(k, 7); one = d[d.target_year == 2025]
        seen.add(score.first_look(one, RULES)["verdict"])
        assert score.score(one, RULES)["verdict"] == "NOT SCORED"
    assert seen == {"MISS", "OPEN"}


def test_a_first_look_miss_always_fails_the_full_rule_and_stands():
    for k in score.KINDS:
        d = score.synthetic(k, 9)
        if score.first_look(d[d.target_year == 2025], RULES)["verdict"] == "MISS":
            assert score.score(d, RULES)["verdict"] == "MISS", k
    d = {y: {ch: g for ch in engine.CHANNELS} for y, g in score.synthetic("good", 1).groupby("target_year")}
    earlier = {"channels": {"operating_margin": {"verdict": "MISS"}, "acute_days": {"verdict": "OPEN"}}}
    got = run_backtest.look(2026, d, earlier)
    assert got["operating_margin"]["verdict"] == "MISS" and got["acute_days"]["verdict"] == "PASS"


def test_scoring_uses_the_locked_file_and_an_outcome_decides_only_presence(tmp_path, monkeypatch):
    monkeypatch.setattr(seal, "REG", tmp_path)
    monkeypatch.setattr(run_backtest, "locked", lambda y: engine.LOCKED)
    t = pd.read_csv(engine.LOCKED, dtype={"ccn": str}); m = t[t.channel == "operating_margin"]
    truth = pd.DataFrame({"ccn": m.ccn[:400], "operating_margin": m.engine[:400], "acute_days": 0.0})
    d = run_backtest.scored(2025, truth)["operating_margin"]
    assert len(d) == 400 and np.allclose(d.truth, d.engine)


def test_incomplete_year_is_not_complete():
    rows = [{"ccn": f"17{1300 + i}", "days_in_period": 365} for i in range(94)] + [{"ccn": "171399", "days_in_period": 120}]
    assert data.full_year_count(rows) == 94
    assert not 94 >= run_backtest.MIN_FILED * 100


def test_a_share_never_reveals_a_small_count():
    base = {"total_days": 400.0, "discharges": 100.0, "medicare_days": 200.0, "medicaid_days": 5.0}
    r = data.derive(dict(base)); assert (r["medicare_share"], r["medicaid_share"], r["length_of_stay"]) == (.5, None, 4.0)
    assert data.derive({**base, "medicare_days": 395.0})["medicare_share"] is None
    assert data.suppress([{"acute_days": 7.0, "swing_days_total": 0.0}]) == [{"acute_days": None, "swing_days_total": 0.0}]


def test_frozen_files_are_compared_with_the_merge_not_with_the_record(monkeypatch):
    class Out:
        returncode, stdout = 0, b"what was merged"
    monkeypatch.setattr(seal.subprocess, "run", lambda *a, **k: Out)
    assert seal.changed_since("a" * 40) == list(seal.FROZEN_FILES)
    assert "tools/hospital/panel.py" in seal.FROZEN_FILES and "data/hospital/cah_panel_v2.csv" in seal.FROZEN_FILES


def test_a_second_start_needs_a_stated_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(seal, "open_seal", lambda y: {"merge_commit": "a" * 40}); monkeypatch.setattr(seal, "changed_since", lambda m: [])
    monkeypatch.setattr(run_backtest, "git", lambda *a: type("R", (), {"returncode": 0, "stdout": ""})); monkeypatch.setattr(run_backtest, "result", lambda y: tmp_path / "none.json")
    s = tmp_path / "starts.jsonl"; monkeypatch.setattr(run_backtest, "STARTS", s)
    run_backtest.may_run(2025, None)
    s.write_text(json.dumps({"event": "incomplete", "year": 2025}) + "\n"); run_backtest.may_run(2025, None)
    s.write_text(json.dumps({"event": "look", "year": 2025}) + "\n")
    with pytest.raises(SystemExit, match="started before"):
        run_backtest.may_run(2025, None)
    run_backtest.may_run(2025, "disk full")


def test_the_document_quotes_the_rehearsal_it_ships_with():
    doc = (seal.REG / "PREREGISTRATION.md").read_text(); R = json.loads((seal.REG / "REHEARSAL.json").read_text())
    for pair, v in R["rehearsal"]["operating_margin"]["by_pair_of_years"].items():
        assert f"| {pair.replace('-', ', ')} | {v['verdict']}" in doc and " / ".join(f"{v['ratio'][m][0]:.3f}" for m in RULES) in doc
    assert not re.search(r"[A-Z]+_(TABLE|PARAGRAPH)", doc)
