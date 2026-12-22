"""The hospital back-test (D-212): the seal holds, the engine reads no future, and a bad engine fails."""
import json
import pathlib
import re
import subprocess
import sys

import pytest

np = pytest.importorskip("numpy"); pd = pytest.importorskip("pandas")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import mirror_cost_reports as mirror  # noqa: E402
from tools.hospital import engine, panel, run_backtest, score, seal  # noqa: E402


@pytest.fixture(scope="module")
def dev():
    return panel.load()


def test_committed_panel_holds_no_sealed_row(dev):
    assert len(dev) > 10_000 and dev.file_year.max() == seal.LAST_DEV_YEAR
    assert not any(seal.held_out(c) for c in dev.ccn.unique())
    assert all(seal.is_cah(c) for c in dev.ccn.unique())


def test_no_count_from_1_to_10_is_published(dev):
    for c in mirror.COUNTS:
        assert not dev[c].between(1, 10).any(), c


def test_seal_refuses(tmp_path, monkeypatch):
    monkeypatch.setattr(seal, "UNSEAL", seal.REG / "absent.json")
    held = next(f"17{n}" for n in range(1300, 1400) if seal.held_out(f"17{n}"))
    seen = next(f"17{n}" for n in range(1300, 1400) if not seal.held_out(f"17{n}"))
    seal.check(seen, 2022)
    for ccn, y in ((held, 2015), (seen, 2023)):
        with pytest.raises(seal.SealedError):
            seal.check(ccn, y)
    with pytest.raises(seal.SealedError):
        mirror.parse(2023, tmp_path / "x.zip")
    with pytest.raises(seal.SealedError):
        mirror.parse(2015, tmp_path / "x.zip", unsealed=True)
    bad = tmp_path / "p.csv"
    pd.DataFrame({"ccn": [held], "file_year": [2015]}).to_csv(bad, index=False)
    with pytest.raises(seal.SealedError):
        panel.load(bad)
    monkeypatch.setattr(sys, "argv", ["run_backtest.py", "--cache", str(tmp_path)])
    with pytest.raises(seal.SealedError, match="registered, not run"):
        run_backtest.main()


def test_v1_ran_once_with_the_frozen_files_and_cannot_run_again(tmp_path):
    assert seal.open_seal()["merge_commit"]  # the nine files still match the hashes named before the run
    assert len((seal.REG / "RUN_STARTS.jsonl").read_text().splitlines()) == 1
    r = subprocess.run([sys.executable, str(ROOT / "tools/hospital/run_backtest.py"), "--cache", str(tmp_path)], capture_output=True, text=True)
    assert r.returncode and "runs once" in r.stderr


def test_published_verdicts_follow_the_registered_rule():
    ch = json.loads((seal.REG / "RESULTS.json").read_text())["channels"]
    assert {c: v["verdict"] for c, v in ch.items()} == {"operating_margin": "MISS", "days_cash_on_hand": "MISS", "acute_days": "PASS", "swing_days": "MISS"}
    assert all(len(v["tests"]) == 10 and (v["verdict"] == "PASS") == all(v["tests"].values()) for v in ch.values())


def test_unseal_needs_the_frozen_engine(tmp_path, monkeypatch):
    u = tmp_path / "UNSEAL.json"; monkeypatch.setattr(seal, "UNSEAL", u)
    good = {"merge_commit": "a" * 40, "sha256": seal.frozen_hashes()}
    u.write_text(json.dumps(good))
    assert seal.open_seal()
    for f in ("tools/hospital/engine.py", "validation/backtest/cah_v1/PREREGISTRATION.md"):
        u.write_text(json.dumps({**good, "sha256": {**good["sha256"], f: "0"}}))
        with pytest.raises(seal.SealedError, match=f):
            seal.open_seal()
    u.write_text(json.dumps({"sha256": good["sha256"]}))
    with pytest.raises(seal.SealedError, match="merge commit"):
        seal.open_seal()


def test_a_bad_download_stops_the_run(tmp_path):
    bad = tmp_path / "hosp10fy2015.zip"; bad.write_text("<html>not a zip</html>")
    with pytest.raises(RuntimeError, match="cannot read"):
        mirror.parse(2015, bad)


def test_suppression_is_for_publication_only():
    row = {"acute_days": 7.0, "swing_days_total": 0.0, "nursery_days": 11.0}
    assert mirror.suppress([row]) == [{"acute_days": None, "swing_days_total": 0.0, "nursery_days": 11.0, "suppressed_1_to_10": "acute_days"}]
    assert row["acute_days"] == 7.0
    assert not {"swing_snf_days", "swing_nf_days"} & set(mirror.HEAD)


def test_one_year_alone_is_never_scored():
    d = score.synthetic("good", 1)
    assert score.score(d[d.target_year == 2023])["verdict"] == "NOT SCORED"


def test_sealed_files_are_hashed_and_hold_no_parsed_figure():
    files = json.loads((mirror.OUT / "cost_reports_meta.json").read_text())["files"]
    s = [f for f in files if f["year"] > seal.LAST_DEV_YEAR]
    assert [f["year"] for f in s] == [2023, 2024, 2025, 2026]
    for f in s:
        assert f["sealed"] and re.fullmatch("[0-9a-f]{64}", f["sha256"]) and "reports_kept" not in f


def test_forecast_reads_nothing_after_its_origin(dev):
    f = panel.channels(dev); W = engine.matrices(f); params = json.loads(engine.PARAMS.read_text())
    cut = {k: v.loc[:, [c for c in v.columns if c <= 2018]] for k, v in W.items()}
    for ch in panel.CHANNELS:
        pd.testing.assert_frame_equal(engine.forecast(W, ch, 2018, params), engine.forecast(cut, ch, 2018, params))


def test_committed_parameters_are_the_fitted_ones(dev):
    f = panel.channels(dev); W = engine.matrices(f); got = json.loads(engine.PARAMS.read_text())["channels"]
    for ch in panel.CHANNELS:
        want = engine.fit_channel(W, ch)
        for k, v in want["b"].items():
            assert got[ch]["b"][k] == pytest.approx(v, rel=1e-3, abs=1e-4), (ch, k)


@pytest.mark.parametrize("kind,test", [
    ("copies_last_value", "beats_naive_by_3pct"), ("random_walk", "beats_naive_beyond_chance"), ("always_optimistic", "beats_naive_by_3pct"),
    ("overconfident", "coverage_in_band"), ("two_wrong_years_cancel", "coverage_holds_each_year"),
    ("wrong_for_volatile_hospitals", "coverage_holds_for_steady_and_volatile"), ("copies_one_line_rule", "beats_one_line_rule"), ("modest", "beats_one_line_rule"), ("uselessly_wide", "coverage_in_band"), ("good_but_common_shock", "coverage_in_band"),
    ("fails_one_state", "no_failing_group"), ("fails_small_government", "no_failing_group"),
    ("memorised_development", "beats_naive_on_held_out_hospitals")])
def test_a_bad_engine_fails(kind, test):
    for seed in range(5):
        r = score.score(score.synthetic(kind, seed))
        assert r["verdict"] == "MISS" and not r["tests"][test], (kind, seed)


def test_a_good_engine_can_pass():
    assert [score.score(score.synthetic("good", s))["verdict"] for s in range(5)] == ["PASS"] * 5


def test_a_failing_state_shows_under_a_passing_average():
    r = [score.score(score.synthetic("fails_one_state", s)) for s in range(10)]
    assert sum(all(v for k, v in x["tests"].items() if k not in ("no_failing_group", "beats_one_line_rule")) for x in r) >= 3
    assert all({"state=S03"} <= {f'{g["by"]}={g["group"]}' for g in x["groups"] if g["verdict"] == "FAILS"} for x in r)


def test_small_groups_say_cannot_tell():
    d = score.synthetic("good", 1); d.loc[d.ccn < 12, "state"] = "TINY"
    g = next(x for x in score.group_table(d) if x["group"] == "TINY")
    assert g["verdict"] == "CANNOT TELL" and "ratio" not in g


def test_the_scoring_run_works_end_to_end_on_development_years(dev):
    out = run_backtest.evaluate(dev, json.loads(engine.PARAMS.read_text()), targets=(2021, 2022))
    assert out["target_years_scored"] == [2021, 2022] and set(out["channels"]) == set(panel.CHANNELS)
    # No held-out hospital is present, so nothing can pass here.
    assert all(v["verdict"] == "MISS" for v in out["channels"].values())
    late = dev[(dev.file_year < 2022) | (dev.ccn < "20")]
    assert run_backtest.evaluate(late, json.loads(engine.PARAMS.read_text()), targets=(2022,))["target_years_too_incomplete"] == [2022]
