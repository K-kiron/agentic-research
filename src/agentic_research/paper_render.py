"""Render the same evidence-bound article for print, browsers and Markdown."""

from decimal import Decimal
from html import escape
from math import isfinite
from urllib.parse import quote, urlsplit

from . import paper_claims
from .experiment_contract import measurement_parameters
from .manuscript import _prose
from .paper_evidence import SECTIONS, locate_quote


_METHODS = {"paired_bootstrap": "Paired bootstrap", "paired_t": "Paired t test",
            "sign": "Exact sign test", "mcnemar": "Exact McNemar test"}
_DECISIONS = {"supported": "Supported", "not_supported": "Not supported", "inconclusive": "Inconclusive"}
_TEAL, _RUST, _INK = "#00685e", "#a0381a", "#172f44"


def _number(x, boundary=None):
    if not isfinite(x):
        raise ValueError("Nonfinite figure data")
    display = f"{x:.6g}" if x else "0"
    # A rounded endpoint must not appear to meet a threshold that it missed.
    if boundary is not None and display == f"{boundary:.6g}" and float(display) != x:
        return str(x)
    return display


def _text(x, y, value, *, anchor="middle", size=14, color=_INK):
    return (f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="{anchor}" font-size="{size}" '
            f'fill="{color}">{escape(value)}</text>')


def _line(x, y, end_x, end_y, color="#d5e0e5", width=1):
    return (f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{end_x:.2f}" y2="{end_y:.2f}" '
            f'stroke="{color}" stroke-width="{width}"/>')


def _svg(title, description, height, items):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 {height}" role="img" '
            f'aria-label="{escape(title)}" font-family="Arial, sans-serif"><title>{escape(title)}</title>'
            f'<desc>{escape(description)}</desc><rect width="640" height="{height}" fill="#fff"/>'
            + "".join(items) + "</svg>")


def _scale(values, start, end):
    lo, hi = min(0, *values), max(0, *values)
    if lo == hi:
        lo, hi = -1, 1

    def position(value):
        return start + (value - lo) / (hi - lo) * (end - start)

    return position, [lo, *(lo + (hi - lo) * (i / 4) for i in (1, 2, 3)), hi]


def _pairs(values, label):
    y, ticks = _scale(values, 209, 41)
    items = [_text(86, 19, label, anchor="start"), _text(355, 258, "Pair index in assigned order")]
    for tick in ticks:
        items.extend([_line(86, y(tick), 624, y(tick)), _text(78, y(tick)+4, f"{tick:.3g}", anchor="end")])
    items.append(_line(86, y(0), 624, y(0), _INK, 1.4))
    n = len(values)
    for i, value in enumerate(values):
        x = 86 + 538 * (i+0.5) / n
        center = y(value)
        items.append(_line(x, y(0), x, center, _TEAL if value >= 0 else _RUST, 2))
        if value > 0:
            items.append(f'<circle cx="{x:.2f}" cy="{center:.2f}" r="3.7" fill="{_TEAL}"/>')
        elif value < 0:
            items.append(f'<path d="M{x:.2f} {center-4:.2f}l4 4 -4 4 -4 -4z" fill="{_RUST}"/>')
        else:
            items.append(f'<rect x="{x-3:.2f}" y="{center-3:.2f}" width="6" height="6" fill="{_INK}"/>')
        if i == 0 or (i+1) % ((n+11)//12) == 0:
            items.append(_text(x, 234, str(i+1)))
    description = label + " by pair in assigned order. " + ", ".join(map(_number, values))
    return _svg("Held-out paired differences", description, 267, items)


def _intervals(rows, target, label, exact):
    # Include the threshold and point estimates even for wide margins or undefined intervals.
    values = [target, 1] if exact else [target]
    for _, _, point, ci in rows:
        if point is not None:
            values.extend([point, *(ci or [])])
    x, ticks = _scale(values, 144, 586)
    bottom = 48 + 50 * len(rows)
    items = [_text(144, 20, label, anchor="start")]
    for tick in ticks:
        items.extend([_line(x(tick), 34, x(tick), bottom), _text(x(tick), bottom+19, f"{tick:.3g}")])
    items.append(_line(x(target), 34, x(target), bottom, _RUST, 2))
    descriptions = []
    for i, (name, test, point, ci) in enumerate(rows):
        y = 63 + 50*i
        color = _TEAL if not i else _INK
        items.append(_text(14, y-3, name, anchor="start", color=color))
        items.append(_text(14, y+14, _level(test) + " CI", size=13, anchor="start"))
        if ci:
            left, right = map(x, ci)
            items.extend([_line(left, y, right, y, color, 4), _line(left, y-7, left, y+7, color, 2),
                          _line(right, y-7, right, y+7, color, 2)])
        else:
            items.append(_text(160, y-12, "Interval undefined", anchor="start"))
        if point is not None:
            items.append(f'<circle cx="{x(point):.2f}" cy="{y}" r="6" fill="{color}" stroke="white" stroke-width="1.5"/>')
        value = _number(point, target) if point is not None else "undefined"
        descriptions.append(f"{name} estimate {value}, {_level(test)} CI {_bounds(ci, target)}.")
    descriptions.append(f"Reference value {_number(target, target)}.")
    return _svg(label, " ".join(descriptions), bottom+30, items)


def _level(test):
    return f"{1-test.get('alpha', 0.05):.0%}"


def _bounds(ci, target):
    return f"[{_number(ci[0], target)}, {_number(ci[1], target)}]" if ci else "undefined"


def _method(test):
    key = test.get("test", "paired_bootstrap")
    label = _METHODS[key]
    if key == "paired_bootstrap":
        label += f" ({test.get('resamples', 2000):,} draws, seed {test.get('seed', 42)})"
    return label + f", α = {_number(test.get('alpha', 0.05))}"


def _results(evidence, *, legacy):
    receipt, plan = evidence["receipt"], evidence["plan"]
    summary = receipt["summary"]
    primary = summary.get("primary", summary)
    rows = [("Primary", primary)]
    if "sensitivity" in summary:
        rows.append(("Sensitivity", summary["sensitivity"]))
    exact = primary.get("estimand") == "conditional_win_probability"
    # A positive interaction, error or loss contrast need not be a model improvement.
    quantity = "improvement" if legacy or exact else "paired difference"
    unit = plan["unit"]
    target = 0.5 if exact else plan["threshold"]
    reference = _number(target, target)
    effect = _number(summary["effect"], target) + " " + unit
    n = summary["n"]
    interval = primary.get("win_ci" if exact else "ci")
    if exact:
        point = primary["win_rate"]
        text = (f"Of {n} held-out pairs, the candidate won {primary['wins']}, lost {primary['losses']} "
                f"and tied {primary['ties']}.")
        text += (" All pairs tied, leaving conditional win probability undefined." if point is None else
                 f" The win probability among non-ties was {_number(point)}.")
    else:
        point = primary["effect"]
        text = f"The estimated mean {quantity} across {n} held-out pairs was {effect}."
    if interval:
        text += f" The primary {_level(primary)} confidence interval was {_bounds(interval, target)}."
    lower = plan["direction"] == "lower"
    label = quantity.capitalize() + (f" ({unit})" if len(unit) <= 26 else "")
    sign = -1 if lower else 1
    values = [float(sign * (Decimal(str(row["candidate"])) - Decimal(str(row["baseline"]))))
              for row in evidence["pairs"]]
    if len(values) != n or not 8 <= n <= 64:
        raise ValueError("Unexpected number of sealed observations")
    difference = "baseline minus candidate" if lower else "candidate minus baseline"
    cap = f"Each point shows {difference} in {unit}. "
    if legacy or exact:
        cap += "Circles favor the candidate, diamonds favor the baseline and squares denote ties."
    else:
        cap += "Circles denote positive differences, diamonds negative differences and squares ties."
    reference_label = f"{reference} {unit}" + (" of improvement" if legacy else "")
    if exact:
        reference_label = f"{reference} win probability among non-ties"
    axis = "Conditional win probability" if exact else "Mean " + label[0].lower() + label[1:]
    series = [(name, test, point, test.get("win_ci" if exact else "ci")) for name, test in rows]
    images = [("pairs.svg", _pairs(values, label), cap),
              ("intervals.svg", _intervals(series, target, axis, exact),
               f"Point estimates and confidence intervals. The vertical reference line marks {reference_label}.")]
    table = [["Analysis", "Method", "Estimate", "Confidence interval", "Two-sided p", "Decision"]]
    for name, test, estimate, ci in series:
        p = test.get("p_value")
        p_label = "—" if p is None else _number(p, test["alpha"]) if p else "Below machine precision"
        table.append([name, _method(test), "Undefined" if estimate is None else _number(estimate, target),
                      _level(test) + " " + _bounds(ci, target), p_label, _DECISIONS[test["verdict"]]])
    details = (f"Mean {plan['metric']} was {_number(summary['baseline'])} for the baseline and "
               f"{_number(summary['candidate'])} for the candidate ({unit}).")
    if exact:
        details += (f" The descriptive mean improvement was {effect}. The table estimates the candidate’s "
                    f"win probability among the {primary['effective_n']} non-ties against a null value of 0.5.")
    elif legacy:
        details += f" The table reports mean improvement in {unit} against a threshold of {reference}."
    else:
        details = (f"Registered metric — {plan['metric']}. The mean baseline value was "
                   f"{_number(summary['baseline'])} {unit}. The mean candidate value was "
                   f"{_number(summary['candidate'])} {unit}. The table reports the mean paired difference "
                   f"({difference}) against a threshold of {reference} {unit}.")
    if any(test.get("reason") == "zero_variance" for _, test in rows):
        details += " Constant differences preclude a paired t interval and p value."
    if any(test.get("test", "paired_bootstrap") == "paired_bootstrap" for _, test in rows):
        details += " Bootstrap decisions use percentile intervals without a p value."
    if receipt["mode"] == "retrospective":
        details += (" The sensitivity interval was reconstructed retrospectively from the archived draw count."
                    " The original decision is the primary decision in the table.")
    elif receipt["mode"] == "registered":
        details += " Both analyses were registered before measurement."
    if len(rows) > 1:
        details += (" Both calculations use the same observations. "
                    + ("Disagreement yields an inconclusive assessment." if summary["rule"] == "require_agreement"
                       else "Only the primary test determines the decision."))
    details += " Overall assessment of the target — " + _DECISIONS[summary["verdict"]].lower() + "."
    return text, table, details, images


_STYLE = """
:root{color:#172f44;background:#eef3f6;font:18px/1.6 Georgia,Cambria,serif}
*{box-sizing:border-box}
body{max-width:53rem;margin:2rem auto;background:white;padding:3rem 4.5rem;overflow-wrap:anywhere}
article{border-top:4px solid #00685e}
h1,h2,h3,figure,table{line-height:1.28}
h1{font-size:2.1rem;margin:1rem 0}
h2{font-size:1.3rem;border-bottom:1px solid #cad6dd;padding-bottom:.18rem;margin:1.5rem 0 .45rem}
h3{font-size:1rem;margin:1rem 0 .35rem}
p{margin:0 0 .65em}
a,h2{color:#005d56}
a{text-underline-offset:.12em}
.small,figure,table,.cite{font-family:Arial,sans-serif;font-size:.84rem}
.cite{white-space:nowrap;text-decoration:none;font-weight:bold}
.abstract{background:#f2f7f7;padding:.75rem 1rem;border-left:3px solid #00685e}
.abstract h2{margin:0 0 .4rem;border:0}
.abstract p:last-child{margin:0}
figure{margin:1.3rem 0}
svg{display:block;width:100%;height:auto}
figcaption,caption{text-align:left;line-height:1.42;margin:.5rem 0}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;line-height:1.42}
th,td{border-bottom:1px solid #b2c4ca;text-align:left;vertical-align:top;padding:.5em .4em}
thead th{border-top:2px solid #172f44;background:#eef5f4}
blockquote{font:inherit;margin:.2rem 0 .8rem;padding:0 1rem;border-left:2px solid #75aaa7}
@media screen and (max-width:760px){
 body{margin:0;padding:1rem}
 h1{font-size:1.65rem}
 .scroll{overflow-x:auto}
 table,svg{min-width:580px}
}
@page{size:A4;margin:19mm 20mm}
@media print{
 :root{font-size:10.5pt;background:white;line-height:1.45}
 body{margin:0;padding:0;max-width:none}
 h1,h2,h3,caption{break-after:avoid}
 table,figure,.reference{break-inside:avoid}
 p{orphans:3;widows:3}
}
"""


def _url(raw):
    if not raw or "\\" in raw or any(ord(c) < 33 or ord(c) == 127 for c in raw):
        return ""
    try:
        link = urlsplit(raw)
        if link.scheme not in ("http", "https") or not link.hostname or link.username is not None:
            return ""
    except ValueError:
        return ""
    return quote(raw, safe="/:?#&=+-%,_~")


def _reference(page, md, source, quotation):
    identifier = source["id"]
    label = f"[{identifier}]"
    href = _url(source["url"])
    title = escape(source["title"])
    plain = _prose(source["title"])
    if href:
        title = f'<a href="{escape(href)}" rel="noreferrer">{title}</a>'
        plain = f"[{plain}]({href})"
    page.append(f'<div class="reference" id="ref-{escape(identifier)}"><p><strong>{escape(label)}</strong> '
                f'{title} · {escape(source["kind"])}</p>')
    md.append(f'**{_prose(label)}** {plain} · {_prose(source["kind"])}')
    if quotation:
        page.append(f'<blockquote><q>{escape(quotation)}</q></blockquote>')
        md.append(f'> “{_prose(quotation)}”')
    if source["kind"] == "full text":
        trace = f"arXiv {source['paper_id']} · Extracted article SHA-256 · {source['sha256']}"
        page.append(f"<p>{escape(trace)}</p>")
        md.append(_prose(trace))
    elif origin := source.get("discovery"):
        location = locate_quote(source, quotation)
        scope = "Partial extraction" if origin["status"] == "partial" else "Archived extraction"
        trace = (f"arXiv {origin['paper_id']} · {scope} · Unicode offset {location['offset']} · "
                 f"SHA-256 · {origin['sha256']}")
        page.append(f"<p>{escape(trace)}</p>")
        md.append(_prose(trace))
    page.append("</div>")


def _table(page, md, rows):
    title = "Table 1. Inference from the sealed pairs"
    page.append(f'<div class="scroll"><table><caption><strong>{title}</strong></caption>')
    lines = []
    for i, row in enumerate(rows):
        if not i:
            page.append('<thead><tr>' + ''.join(f'<th scope="col">{escape(x)}</th>' for x in row)
                        + '</tr></thead><tbody>')
        else:
            page.append(f'<tr><th scope="row">{escape(row[0])}</th>'
                        + ''.join(f'<td>{escape(x)}</td>' for x in row[1:]) + '</tr>')
        lines.append("| " + " | ".join(map(_prose, row)) + " |")
    lines.insert(1, "|" + " --- |" * len(rows[0]))
    page.append('</tbody></table></div>')
    md.extend([f"**{title}**", "\n".join(lines)])


_CLAIM_STYLE = """
a.sentence{color:inherit;text-decoration:none}
a.sentence:is(:target,:hover,:focus-visible),.evidence details:target{background:#def2eb}
.guide{color:#005d56}
.evidence details{border-top:1px solid #cad6dd;padding:.7rem 0;scroll-margin-top:1rem}
.evidence summary{cursor:pointer;font-size:.95rem}
.evidence summary strong{color:#005d56}
.evidence li{margin:.5rem 0}
.evidence a:first-child{font-weight:bold}
@media print{.guide,.evidence{display:none}a.sentence{background:none!important}}
"""


def _linked_text(text, units):
    chunks, start = [], 0
    for unit in units:
        key, pos = unit["id"], unit["start"]
        chunks.append(escape(text[start:pos]))
        chunks.append(f'<a class="sentence" id="sentence-{key}" href="#claim-{key}" '
                      f'title="View evidence for {key}">{escape(unit["text"])}</a>')
        start = pos + len(unit["text"])
    return "".join(chunks) + escape(text[start:])


def _claim_evidence(page, md, rows):
    note = ("These judgments concern the cited passages and the sealed study. "
            "A qualified claim includes an interpretation or limitation. "
            "Article offsets count Unicode characters from zero in the extracted text.")
    page.append(f'<section class="small evidence"><h2>Claim evidence</h2><p>{note}</p>')
    md.extend(["## Claim evidence", note])
    for row in rows:
        key = row["id"]
        where = row["section"].replace("_", " ").capitalize()
        if row["paragraph"]:
            where += f' · paragraph {row["paragraph"]}'
        label = f"{key} · {where}"
        page.append(f'<details id="claim-{key}"><summary><strong>{label}</strong><br>'
                    f'{escape(row["text"])}</summary><ol>')
        md.append("### " + label)
        for claim in row["claims"]:
            status = claim["verdict"].capitalize()
            page.append(f'<li><p><strong>{status}</strong> — {escape(claim["text"])}</p>')
            md.append(f'**{status}** — {_prose(claim["text"])}')
            for link in claim["links"]:
                ref = escape(link["ref"])
                anchor = link["id"] if ref in ("P", "R") else link["ref"]
                source = f'[{anchor}] · {link["kind"]}'
                if link["offset"] is not None:
                    source += f' · arXiv {link["paper_id"]} · offset {link["offset"]}'
                page.append(f'<p><a href="#ref-{ref}">{escape(source)}</a></p>')
                md.append(_prose(source))
                if link["id"] not in ("P", "R"):
                    page.append(f'<blockquote><q>{escape(link["quote"])}</q></blockquote>')
                    md.append(f'> “{_prose(link["quote"])}”')
            page.append("</li>")
        page.append(f'</ol><a href="#sentence-{key}">Return to {key}</a></details>')
    page.append("</section>")


def render(draft, evidence, claim_rows=None, *, legacy=False):
    """Return a self-contained article plus a Markdown version with relative figure links."""
    sentence, rows, detail, images = _results(evidence, legacy=legacy)
    anchors = {}
    if claim_rows is not None:
        paper_claims.validate(draft, evidence, claim_rows, complete=True)
        for row in claim_rows:
            anchors.setdefault((row["section"], row["paragraph"]), []).append(row)
    style = _STYLE + (_CLAIM_STYLE if anchors else "")
    title = _linked_text(draft["title"], anchors.get(("title", 0), ()))
    page = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            'style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
            f'<title>{escape(draft["title"])}</title><style>{style}</style></head><body><article><h1>{title}</h1>']
    if anchors:
        page.append('<p class="small guide">Select a sentence to find its sources in '
                    '<a href="#claim-U1">Claim evidence</a>. Expand an entry to inspect the passages.</p>')
    md = ["# " + _prose(draft["title"])]

    def paragraph(text, refs=(), units=()):
        links = ''.join(f' <a class="cite" href="#ref-{escape(ref)}">[{escape(ref)}]</a>' for ref in refs)
        page.append(f"<p>{_linked_text(text, units)}{links}</p>")
        md.append(_prose(text) + ''.join(" " + _prose(f"[{ref}]") for ref in refs))

    def heading(text):
        page.append(f"<h2>{escape(text)}</h2>")
        md.append("## " + _prose(text))

    for key in SECTIONS:
        page.append(f'<section class="{key}">')
        heading(key.replace("_", " ").capitalize())
        for index, part in enumerate(draft["sections"][key], 1):
            paragraph(part["text"], part["refs"], anchors.get((key, index), ()))
        if key == "abstract":
            paragraph(sentence, ["R"])
        if key == "results":
            _table(page, md, rows)
            paragraph(detail, ["P", "R"])
            for i, (name, image, caption) in enumerate(images, 1):
                page.append(f'<figure><div class="scroll">{image}</div>'
                            f'<figcaption><strong>Figure {i}.</strong> {escape(caption)}</figcaption></figure>')
                md.extend([f"![Figure {i}]({name})", f"**Figure {i}.** {_prose(caption)}"])
        page.append("</section>")
    page.append('<section class="small">')
    heading("References")
    paragraph("Excerpts below reproduce the archived sources. A quotation from a reading note refers to the note itself.")
    for source in evidence["sources"]:
        quotation = draft["quotes"].get(source["id"])
        if source["kind"] in ("model", "dataset"):
            _reference(page, md, source, source["excerpt"])
        elif quotation:
            _reference(page, md, source, quotation)
    heading("Evidence and reproducibility")
    paragraph("Research question as recorded — “" + evidence["question"] + "”", ["P"])
    analysis = evidence["plan"].get("analysis")
    if analysis:
        paragraph("Sampling unit as recorded in the protocol — " + analysis["unit"])
    settings = measurement_parameters(evidence["plan"]["parameters"])
    settings = [f"{key} = {value}" for key, value in sorted(settings.items())
                if key not in ("card_id", "experiment_task")]
    if settings:
        paragraph("Approved measurement settings — " + " · ".join(settings), ["P"])
    for text in evidence["constraints"]:
        paragraph(text)
    for marker, name, field in [("P", "Approved protocol", "protocol_sha256"),
                                ("R", "Sealed observation output", "observations_sha256")]:
        subtitle = f"[{marker}] {name} · SHA-256"
        page.append(f'<h3 id="ref-{marker}">{subtitle}</h3>')
        md.append("### " + _prose(subtitle))
        paragraph(evidence["receipt"][field])
    if anchors:
        page.append("</section>")
        _claim_evidence(page, md, claim_rows)
    page.append(("" if anchors else "</section>") + "</article></body></html>")
    return {"paper.html": "\n".join(page), "paper.md": "\n\n".join(md) + "\n",
            **{name: svg for name, svg, _ in images}}
