"""Building heights, shared by the county stage (boxes) and the town detail tiles (outlines).

A mapped height wins, then a mapped floor count (3 m a floor plus 1.5 m of roof), then a
height by building class (D-070 step 4). Every rule but the first is derived, and the layer
metadata says so.
"""
from __future__ import annotations


def _num(v) -> float | None:
    try:
        x = float(str(v).split(";")[0].replace("m", "").strip())
    except (TypeError, ValueError):
        return None
    return x if 1.0 <= x <= 600.0 else None


def by_class(kind: str) -> float:
    b = (kind or "").lower()
    if b in ("farm_auxiliary", "barn", "silo", "agricultural"): return 6.0
    if b in ("commercial", "retail", "supermarket"): return 6.5
    if b in ("industrial", "warehouse"): return 8.0
    if b in ("church", "school", "hospital", "public", "civic", "religious", "education"): return 9.0
    if b in ("house", "residential", "detached", "yes", ""): return 4.5
    return 5.0


def osm_height(props: dict) -> float:
    h = _num(props.get("height"))
    if h:
        return round(h, 1)
    lv = _num(props.get("building:levels"))
    if lv and lv <= 150:
        return round(3.0 * lv + 1.5, 1)
    return by_class(props.get("building") or "")


def overture_height(props: dict) -> float:
    h = _num(props.get("height"))
    if h:
        return round(h, 1)
    fl = _num(props.get("num_floors"))
    if fl and fl <= 150:
        return round(3.0 * fl + 1.5, 1)
    return by_class(props.get("class") or "")
