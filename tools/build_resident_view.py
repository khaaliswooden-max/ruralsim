#!/usr/bin/env python3
"""Resident view drafts, English and Spanish (D-402, D-129): one sheet per Texas county, built
from the same source as the free county screen (site/data/screen/, D-128).

    PYTHONPATH=. python tools/build_resident_view.py                 # every county -> drafts/resident/
    PYTHONPATH=. python tools/build_resident_view.py --fips 48217     # one county
    PYTHONPATH=. python tools/build_resident_view.py --out DIR

DRAFTS ONLY. Nothing here is published, and tools/build_site.py never copies drafts/. D-402:
no machine-only translation is ever published, and no county's resident view ships until a
certified EN>ES translator and a community reviewer from the county are named on it. The
Spanish text below is a machine-made starting point for that review, and every Spanish sheet
says so at the top. The English sheet also waits for its plain-language reviewer.

Parity (RESIDENT_VIEW_SPEC §2): every claim carries a `data-claim` id. `claims()` lists the ids
the screen data supports; both language versions must carry exactly that set, in the same order.
Small-number suppression (D-401(e)): no count from 1 to 10 is printed.
"""
from __future__ import annotations

import argparse, html, json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.engines.ai_infra import fiscal, fiscal_exact as fx, fiscal_ranges  # noqa: E402

SRC = ROOT / "site" / "data" / "screen"
OUT = ROOT / "drafts" / "resident"

# The screen's default example (site/screen.html DEF), so both views show the same numbers.
MW, YEARS, KWH = 100, 10, 1000
CAPITAL = 100e6

# Fixed lines (Q6, Khaalis 2026-12-19; D-409 line; MTP disclosure line), verbatim.
BUILT_BY = "RuralSim is built by the team behind Get Rural America Done."
DISCLOSURE = "Simulated, screening-grade results with assumed parameters. Decision support, not a finding."
GLOSS = {"en": "In plain words: this is a computer test with guesses built in. It can help you decide. It does not prove what will happen.",
         "es": "En palabras sencillas: esta es una prueba hecha en computadora, con suposiciones. Le puede ayudar a decidir. No prueba lo que va a pasar."}
GRADE = {"en": "A first look, with many guesses.", "es": "Una primera mirada, con muchas suposiciones."}
PROGRAMS = ["ch312", "ch313", "ch380_381", "jeti"]


# ---------------------------------------------------------------- numbers
def sig2(x: float) -> float:
    """Round to two significant figures (RESIDENT_VIEW_SPEC §4)."""
    if x == 0:
        return 0.0
    from math import floor, log10
    return round(x, -int(floor(log10(abs(x)))) + 1)


def money(x: float, lang: str) -> str:
    x = sig2(x)
    if abs(x) >= 1e6:
        v = x / 1e6
        s = f"{v:,.0f}" if v >= 10 else f"{v:,.1f}".rstrip("0").rstrip(".")
        return f"${s} million" if lang == "en" else f"${s} millones"
    if x == 0:
        return "$0"
    if abs(x) >= 10:
        return f"${x:,.0f}"
    return f"${x:.2f}"  # under $10: cents, at two significant figures ($2.10, $0.27)


def money_range(lo: float, hi: float, lang: str) -> str:
    a, b = money(lo, lang), money(hi, lang)
    return f"{a} to {b}" if lang == "en" else f"{a} a {b}"


def count(n: int, lang: str) -> str:
    """D-401(e): never print a count from 1 to 10."""
    if n == 0:
        return "none" if lang == "en" else "ninguno"
    if n <= 10:
        return "1 to 10" if lang == "en" else "de 1 a 10"
    return f"{n:,}"


# ---------------------------------------------------------------- facts from the screen data
def facts(d: dict, meta: dict) -> dict:
    """Every number the sheet prints, computed from the screen's own data with fiscal_exact."""
    assess = fiscal.reference()["states"]["TX"]["assessment"]
    b = fx.box(fiscal_ranges._inputs(MW, None, assess, assess["source"]))
    county = next((u for u in d["units"] if u["type"] == "county"), None)
    f = {"site_rate": (d["site_rate"]["low"], d["site_rate"]["high"]) if d.get("site_rate") else None}
    if county:
        lo, hi, _, _ = fx.bounds(b, YEARS, assess, county["rate"], 0.0, 0)
        f["county_rev"] = (lo, hi)
        sch = [tuple(s) for s in d["agreements"].get("ch312_schedules") or []]
        f["precedent"] = fx.precedent_bounds(b, YEARS, assess, county["rate"], sch) if sch else None
    f["agreements"] = {k: d["agreements"]["by_program"].get(k, 0) for k in PROGRAMS}
    w = d.get("ercot_wires") or {}
    price = w.get("all_in_usd_per_kwh")
    f["tdus"] = []
    for t in w.get("tdus", []) if price else []:
        row = {"name": t["name"]}
        for k in ("own_distribution_upgrade", "ercot_transmission_upgrade"):
            p = t["per_100m_pct"][k]
            # percent of a 1,000 kWh all-in residential bill -> dollars a month
            row[k] = (p["low"] / 100 * KWH * price["low"] * CAPITAL / 1e8, p["high"] / 100 * KWH * price["high"] * CAPITAL / 1e8)
        f["tdus"].append(row)
    f["other_utilities"] = sum(1 for u in d["utilities"] if u["kind"] != "wires_only")
    return f


def claims(d: dict, meta: dict) -> list[str]:
    """Claim ids, in order, that the screen data supports for this county."""
    f = facts(d, meta)
    ids = ["decide", "choices", "no_test_miss", "no_test_pass"]
    if "county_rev" in f:
        ids.append("county_rev")
        ids.append("precedent" if f["precedent"] else "no_precedent")
    if f["site_rate"]:
        ids.append("site_rate")
    ids += [f"agreements_{k}" for k in PROGRAMS]
    for i, _ in enumerate(f["tdus"]):
        ids += [f"wires_{i}_own", f"wires_{i}_ercot"]
    if f["other_utilities"]:
        ids.append("other_utilities")
    ids += ["not_checked", "grade", "take_part", "who"]
    return ids


# ---------------------------------------------------------------- text
T = {
 "en": {
  "draft": "DRAFT for human review (D-402). Not published. A plain-language reviewer must read it first.",
  "testing": "First version, being tested with residents.",
  "title": "{county}, Texas: what a data center could mean here",
  "h": ["What's being decided", "The choices", "What didn't pass", "What passed",
        "What it could mean for households like yours", "What we did not check", "How sure is this?",
        "How to take part", "Who made this"],
  "decide": "This sheet is a general check of {county}. It is not about one plan, and no vote is listed here. "
            "If a data center asks for a tax break, each taxing unit decides on its own. For the county, that is the Commissioners Court. "
            "Texas law says the court must post its agenda at least 72 hours before a meeting.",
  "decide_src": "Source: Texas Government Code 551.043.",
  "choices": "Choice A: no data center. Nothing on this sheet changes. "
             "Choice B: one large data center, sized at 100 megawatts. A megawatt is a measure of how much power it uses.",
  "no_test_miss": "Nothing has failed, because no test has been run yet. We have not yet checked these numbers against real tax bills. That check is next.",
  "no_test_pass": "Nothing has passed yet, for the same reason.",
  "county_rev": "With no tax break, the county itself could collect {r} in property tax from the data center over 10 years.",
  "precedent": "Your county has given tax breaks before. With a break like one of those, the county could collect {r} over 10 years instead.",
  "no_precedent": "We found no past county tax break on the state's list.",
  "site_rate": "All the local taxes on a site add up to {lo} to {hi} for each $100 of value. It depends on where the site is.",
  "agreements_ch312": "Tax breaks from local governments (Chapter 312) on the state's list: {n}.",
  "agreements_ch313": "School tax deals under the old Chapter 313 program: {n}.",
  "agreements_ch380_381": "City or county money deals (Chapter 380 or 381): {n}.",
  "agreements_jeti": "School tax deals under the new JETI program: {n}.",
  "agreements_src": "Source: Texas Comptroller lists, read in December 2026.",
  "wires_own": "If {tdu} spends $100 million on new local power lines for a project, and homes pay their usual share, "
               "a home that uses 1,000 kilowatt-hours a month could pay about {r} more a month.",
  "wires_ercot": "If the cost is shared across the whole Texas grid instead, that home could pay about {r} more a month.",
  "wires_src": "Source: Public Utility Commission of Texas rate reports, December 2026; U.S. Energy Information Administration, 2024.",
  "other_utilities": "Some of your power comes from co-ops or city utilities ({n} of them). We can't tell yet what a data center would do to their bills, "
                     "because this check only covers the power line companies whose rates the state sets.",
  "not_checked": "We did not check: water use; power outages; drive times to the hospital; jobs; the cost of county services such as roads, schools and fire; "
                 "which taxing units cover a real site; tax deals that are not on state lists; what the data center itself pays for power lines; "
                 "or how it could change the price of power from your provider.",
  "grade": "{g} We call this grade SPECULATIVE. Each number is a range from our lowest guess to our highest guess. The guesses are in a public file.",
  "take_part": "Commissioners Court meetings are open to the public. Texas law lets you speak on each item on the agenda. "
               "Check your county's website for agendas first. You can also write to the county judge.",
  "take_part_src": "Source: Texas Government Code 551.007.",
  "who": "No one paid for this study. It uses only public data. It names no resident.",
  "signoff": "Plain-language review: [name]. Date: [date].",
  "money_unit": "",
 },
 "es": {
  "draft": "BORRADOR: traducción automática. No se publica. Antes deben revisarlo una persona certificada en traducción del inglés al español "
           "y una persona de la comunidad del condado (D-402).",
  "testing": "Primera versión, en prueba con residentes.",
  "title": "Condado de {county_es}, Texas: lo que un centro de datos podría significar aquí",
  "h": ["Qué se va a decidir", "Las opciones", "Lo que no pasó la prueba", "Lo que sí pasó",
        "Lo que podría significar para hogares como el suyo", "Lo que no revisamos", "¿Qué tan seguro es esto?",
        "Cómo participar", "Quién hizo esto"],
  "decide": "Esta hoja es una revisión general del condado de {county_es}. No trata de un plan. No hay una votación aquí. "
            "Si un centro de datos pide una rebaja de impuestos, cada unidad que cobra impuestos decide por su cuenta. "
            "En el condado, decide la Corte de Comisionados. La ley de Texas dice que la corte debe publicar su agenda al menos 72 horas antes de cada reunión.",
  "decide_src": "Fuente: Código de Gobierno de Texas, 551.043.",
  "choices": "Opción A: no hay centro de datos. Nada en esta hoja cambia. "
             "Opción B: un centro de datos grande, de 100 megavatios. Un megavatio mide cuánta luz usa.",
  "no_test_miss": "Nada ha fallado, porque aún no hay prueba. Aún no comparamos estos números con cobros reales de impuestos. Esa prueba es la que sigue.",
  "no_test_pass": "Nada ha pasado todavía, por la misma razón.",
  "county_rev": "Sin rebaja de impuestos, el condado podría cobrar {r} de impuesto a la propiedad del centro de datos en 10 años.",
  "precedent": "Su condado ya ha dado rebajas antes. Con una rebaja como esas, el condado podría cobrar {r} en 10 años.",
  "no_precedent": "No hallamos rebajas pasadas del condado en la lista del estado.",
  "site_rate": "Todos los impuestos locales de un terreno suman de {lo} a {hi} por cada $100 de valor. Depende de dónde esté el terreno.",
  "agreements_ch312": "Rebajas de gobiernos locales (Capítulo 312) en la lista del estado: {n}.",
  "agreements_ch313": "Acuerdos de impuestos escolares del viejo programa del Capítulo 313: {n}.",
  "agreements_ch380_381": "Acuerdos de dinero de la ciudad o del condado (Capítulo 380 o 381): {n}.",
  "agreements_jeti": "Acuerdos de impuestos escolares del nuevo programa JETI: {n}.",
  "agreements_src": "Fuente: listas del Contralor de Texas, leídas en diciembre de 2026.",
  "wires_own": "Si {tdu} gasta $100 millones en nuevas líneas de luz para un proyecto, y los hogares pagan su parte de siempre, "
               "un hogar que usa 1,000 kilovatios-hora al mes podría pagar unos {r} más al mes.",
  "wires_ercot": "Si el costo se reparte en toda la red de Texas, ese hogar podría pagar unos {r} más al mes.",
  "wires_src": "Fuente: informes de tarifas de la Comisión de Servicios Públicos de Texas, diciembre de 2026; Administración de Información Energética, 2024.",
  "other_utilities": "Parte de su luz viene de cooperativas o de empresas de la ciudad ({n}). Aún no podemos saber qué haría un centro de datos a sus cobros, "
                     "porque esta prueba solo ve a las empresas de líneas de luz cuyas tarifas fija el estado.",
  "not_checked": "No revisamos: el uso de agua; los apagones; el tiempo para llegar al hospital; los empleos; el costo de servicios del condado, como calles, escuelas y bomberos; "
                 "qué unidades de impuestos cubren un terreno real; acuerdos que no están en las listas del estado; lo que paga el propio centro de datos por las líneas de luz; "
                 "ni cómo podría cambiar el precio de la luz de su proveedor.",
  "grade": "{g} A esto le llamamos SPECULATIVE (especulativo). Cada número va de nuestra suposición más baja a la más alta. Las suposiciones están en un archivo público.",
  "take_part": "Las reuniones de la Corte de Comisionados son abiertas al público. La ley de Texas le deja hablar sobre cada punto de la agenda. "
               "Primero vea las agendas en el sitio web de su condado. También puede escribir al juez del condado.",
  "take_part_src": "Fuente: Código de Gobierno de Texas, 551.007.",
  "who": "Nadie pagó por este estudio. Solo usa datos públicos. No nombra a ningún residente.",
  "signoff": "Traducción: [nombre, credencial]. Revisión comunitaria: [nombre, condado]. Fecha: [fecha].",
 },
}


def _p(claim: str, text: str, names: list[str] = ()) -> str:
    t = html.escape(text)
    for n in names:  # proper names are marked so readability scoring can leave them out (spec §4)
        t = t.replace(html.escape(n), f'<span class="nm">{html.escape(n)}</span>')
    return f'<p data-claim="{claim}">{t}</p>'


def render(d: dict, meta: dict, lang: str) -> str:
    L, f = T[lang], facts(d, meta)
    county = d["name"]
    county_es = county.removesuffix(" County")
    rr = lambda r: money_range(r[0], r[1], lang)  # noqa: E731
    sec = [[] for _ in range(9)]
    sec[0] += [_p("decide", L["decide"].format(county=county, county_es=county_es), [county, county_es]),
               f'<p class="src">{L["decide_src"]}</p>']
    sec[1].append(_p("choices", L["choices"]))
    sec[2].append(_p("no_test_miss", L["no_test_miss"]))
    sec[3].append(_p("no_test_pass", L["no_test_pass"]))
    if "county_rev" in f:
        sec[4].append(_p("county_rev", L["county_rev"].format(r=rr(f["county_rev"]))))
        sec[4].append(_p("precedent", L["precedent"].format(r=rr(f["precedent"]))) if f["precedent"] else _p("no_precedent", L["no_precedent"]))
    if f["site_rate"]:
        lo, hi = (f"${sig2(v):.2f}" for v in f["site_rate"])
        sec[4].append(_p("site_rate", L["site_rate"].format(lo=lo, hi=hi)))
    for k in PROGRAMS:
        sec[4].append(_p(f"agreements_{k}", L[f"agreements_{k}"].format(n=count(f["agreements"][k], lang))))
    sec[4].append(f'<p class="src">{L["agreements_src"]}</p>')
    for i, t in enumerate(f["tdus"]):
        sec[4].append(_p(f"wires_{i}_own", L["wires_own"].format(tdu=t["name"], r=rr(t["own_distribution_upgrade"])), [t["name"]]))
        sec[4].append(_p(f"wires_{i}_ercot", L["wires_ercot"].format(r=rr(t["ercot_transmission_upgrade"]))))
    if f["tdus"]:
        sec[4].append(f'<p class="src">{L["wires_src"]}</p>')
    if f["other_utilities"]:
        sec[4].append(_p("other_utilities", L["other_utilities"].format(n=count(f["other_utilities"], lang))))
    sec[5].append(_p("not_checked", L["not_checked"]))
    sec[6].append(_p("grade", L["grade"].format(g=GRADE[lang])))
    sec[7] += [_p("take_part", L["take_part"]), f'<p class="src">{L["take_part_src"]}</p>']
    fixed = (f'<p class="fixed" lang="en">{html.escape(BUILT_BY)}</p><p class="fixed" lang="en">{html.escape(DISCLOSURE)}</p>'
             f'<p class="fixed">{html.escape(GLOSS[lang])}</p>')
    sec[8] += [fixed, _p("who", L["who"])]
    body = "".join(f'<section><h2>{i + 1}. {html.escape(h)}</h2>{"".join(s)}</section>' for i, (h, s) in enumerate(zip(L["h"], sec)))
    title = L["title"].format(county=county, county_es=county_es)
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>{html.escape(title)}</title>
<style>
 body {{ font: 17px/1.5 system-ui, sans-serif; max-width: 44em; margin: 1.5em auto; padding: 0 1em; color: #1b252e; }}
 .draft {{ border: 2px solid #b3261e; color: #b3261e; padding: .6em .8em; font-weight: 600; }}
 .testing {{ color: #555; }} h1 {{ font-size: 1.5em; line-height: 1.2; }} h2 {{ font-size: 1.1em; margin: 1.2em 0 .3em; }}
 .src, .signoff {{ font-size: .85em; color: #555; }} .fixed {{ font-style: italic; }}
 @media print {{ body {{ font-size: 11pt; margin: 0; }} h2 {{ break-after: avoid; }} }}
</style></head>
<body>
<p class="draft" role="note">{html.escape(L["draft"])}</p>
<p class="testing">{html.escape(L["testing"])}</p>
<h1>{html.escape(title)}</h1>
{body}
<p class="signoff">{html.escape(L["signoff"])}</p>
<p class="src">RuralSim · {d["fips5"]} · {html.escape(meta.get("built_utc", ""))} · D-128, D-129</p>
</body></html>
"""


# ---------------------------------------------------------------- readability screens (spec §4)
def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ']+", text)


def _sentences(text: str) -> int:
    return max(1, len(re.findall(r"[.!?](\s|$)", text)))


def _syl_en(w: str) -> int:
    w = w.lower().strip("'")
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", w)))


def _syl_es(w: str) -> int:
    # vowel groups, splitting strong-vowel pairs (a, e, o) and accented weak vowels (hiatus)
    w = w.lower()
    return max(1, len(re.findall(r"[íú]|[aeoáéó](?=[aeoáéó])|[aeiouáéóüy]+", w)))


def body_text(page: str) -> str:
    """The scored text: claim paragraphs only, proper names, sources and fixed lines left out."""
    paras = re.findall(r'<p data-claim="[^"]+">(.*?)</p>', page, re.S)
    t = " ".join(re.sub(r'<span class="nm">.*?</span>', "", p) for p in paras)
    return html.unescape(re.sub(r"<[^>]+>", "", t))


def fk_grade(text: str) -> float:
    w = _words(text)
    return 0.39 * len(w) / _sentences(text) + 11.8 * sum(map(_syl_en, w)) / len(w) - 15.59


def inflesz(text: str) -> float:
    """Szigriszt-Pazos perspicuity, read on the INFLESZ scale (>= 65: 'bastante fácil')."""
    w = _words(text)
    return 206.835 - 62.3 * sum(map(_syl_es, w)) / len(w) - len(w) / _sentences(text)


# ---------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--fips", action="append")
    ap.add_argument("--out", type=pathlib.Path, default=OUT)
    a = ap.parse_args(argv)
    meta = json.loads((SRC / "tx.json").read_text())["meta"]
    fipss = a.fips or sorted(p.stem for p in (SRC / "tx").glob("*.json"))
    (a.out / "tx").mkdir(parents=True, exist_ok=True)
    worst = {"en": 0.0, "es": 999.0}
    for f5 in fipss:
        d = json.loads((SRC / "tx" / f"{f5}.json").read_text())
        for lang in ("en", "es"):
            page = render(d, meta, lang)
            (a.out / "tx" / f"{f5}.{lang}.html").write_text(page)
            s = body_text(page)
            worst["en"] = max(worst["en"], fk_grade(s)) if lang == "en" else worst["en"]
            worst["es"] = min(worst["es"], inflesz(s)) if lang == "es" else worst["es"]
    print(f"{len(fipss)} counties x 2 languages -> {a.out} (drafts; not published). "
          f"Worst English grade {worst['en']:.1f}; worst Spanish INFLESZ {worst['es']:.0f}")


if __name__ == "__main__":
    main()
