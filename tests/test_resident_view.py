"""Resident view drafts (D-129, D-402): parity, fixed lines, reading level, suppression, never published."""
import json
import re
from pathlib import Path

import pytest

from tools import build_resident_view as rv

ROOT = Path(__file__).resolve().parents[1]
META = json.loads((rv.SRC / "tx.json").read_text())["meta"]
FIPS = sorted(p.stem for p in (rv.SRC / "tx").glob("*.json"))


def page(f5, lang):
    d = json.loads((rv.SRC / "tx" / f"{f5}.json").read_text())
    return d, rv.render(d, META, lang)


@pytest.mark.parametrize("f5", FIPS)
def test_both_languages_carry_the_same_claims_in_the_same_order(f5):
    d, en = page(f5, "en")
    _, es = page(f5, "es")
    want = rv.claims(d, META)
    assert re.findall(r'data-claim="([^"]+)"', en) == want
    assert re.findall(r'data-claim="([^"]+)"', es) == want


@pytest.mark.parametrize("f5", FIPS)
def test_reading_level_and_suppression(f5):
    _, en = page(f5, "en")
    _, es = page(f5, "es")
    assert rv.fk_grade(rv.body_text(en)) <= 8.0          # spec §4: about grade 8 or below
    assert rv.inflesz(rv.body_text(es)) >= 65            # spec §4: INFLESZ >= 65
    for p in (en, es):                                   # D-401(e): no count 1-10 printed
        for para in re.findall(r'data-claim="(?:agreements_\w+|other_utilities)">(.*?)</p>', p):
            rest = para.replace("1 to 10", "").replace("de 1 a 10", "")
            assert not re.search(r"(?<![\d$.,])(?:[1-9]|10)(?!\d|[.,]\d)", rest), para


def test_fixed_lines_draft_marks_and_naming():
    for f5 in FIPS[:5] + ["48217"]:
        for lang in ("en", "es"):
            _, p = page(f5, lang)
            assert rv.BUILT_BY in p and rv.DISCLOSURE in p and rv.GLOSS[lang] in p
            assert 'class="draft"' in p and "D-402" in p and 'name="robots" content="noindex"' in p
            assert "LLC (in formation)" not in p and "A GRAD company" not in p
            assert not re.search(r"\b(should|debería|deberían)\b", rv.body_text(p), re.I)   # neutral voice
    _, es = page("48217", "es")
    assert "traducción automática" in es and "No se publica" in es


def test_no_test_has_run_so_nothing_passed_or_failed():
    d, en = page("48217", "en")
    assert "no test has been run" in en and "SPECULATIVE" in en


def test_drafts_are_never_published():
    src = (ROOT / "tools" / "build_site.py").read_text()
    assert "drafts" not in src
    assert "drafts/" in (ROOT / ".gitignore").read_text()


def test_numbers_two_significant_figures():
    assert rv.money(15_042_331, "en") == "$15 million"
    assert rv.money(2.149, "en") == "$2.10"
    assert rv.money(0, "es") == "$0"
    assert rv.count(4, "en") == "1 to 10" and rv.count(0, "es") == "ninguno" and rv.count(17, "en") == "17"
