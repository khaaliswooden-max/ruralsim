"""The provenance table (D-132) must say what the engine does, not what someone typed."""
import re

import pytest

pytest.importorskip("networkx")
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.harness import provenance as p  # noqa: E402

DOC = p.DOC.read_text()


def rows():
    out = {}
    for line in DOC.splitlines():
        m = re.match(r"\| \w+ \| `(\w+)` \| (.+) \| (.+) \|$", line)
        if m:
            out[m[1]] = ([c.split(" ")[0] for c in m[2].split(" | ")], m[3])
    return out


def test_every_indicator_has_one_row_with_a_current_code_line():
    r = rows()
    assert list(r) == [i for _, i in p.indicators()] and len(r) == 21
    for ind, (statuses, line) in r.items():
        assert len(statuses) == len(p.PILOTS) and set(statuses) <= set(p.STATUSES)
        assert line == (p.code_line(ind) or "no line: never computed"), f"{ind}: rerun tools.harness.provenance"


def test_the_document_matches_the_engine():
    """Chautauqua KS is the fastest pilot; its column must equal a fresh run of the engine."""
    col = list(p.PILOTS).index("20019")
    fresh = p.table("20019")   # same 2,000 households as the document: coverage decides a status
    assert {i: v["status"] for i, v in fresh.items()} == {i: s[col] for i, (s, _) in rows().items()}


def test_status_reads_the_tag():
    assert p.status(None) == p.status("") == "missing"
    assert p.status("observed (EIA-861)") == "observed"
    assert p.status("derived (road graph; speeds assumed)") == "derived"
    assert p.status("derived from assumed bandwidth") == "assumed"
    assert p.status("calibrated income minus assumed essentials share 0.62") == "assumed"
    assert p.status("missing (no public source)") == "missing"
