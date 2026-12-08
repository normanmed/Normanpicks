#!/usr/bin/env python3
"""NormanPicks static generator — Python stdlib only.

Reads ../data.json (single source of truth) and builds a truly multi-page
static site whose presentation faithfully ports the ASKKAIBAPRO demo's
design language (sharp borders, black bands, uppercase micro-labels, mono
meta, bordered cards) in the NormanPicks palette.

  python3 build/generate.py            -> deploy/          (published only)
  PREVIEW=1 python3 build/generate.py  -> deploy-preview/  (also renders
                                          drafts, each with a DRAFT banner)

No external assets, no trackers. One tiny inline script (mobile menu).
"""
import html
import json
import os
import re
import shutil
import sys
from datetime import date, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.environ.get("PREVIEW") == "1"
OUT = os.path.join(ROOT, "deploy-preview" if PREVIEW else "deploy")

with open(os.path.join(ROOT, "data.json"), encoding="utf-8") as f:
    DATA = json.load(f)

S = DATA["settings"]
BASE = S["baseUrl"].rstrip("/")
PRODUCTS = {p["id"]: p for p in DATA["products"]}
CATEGORIES = {c["slug"]: c for c in DATA["categories"]}

DRAFT_BANNER = ('<div class="draft-banner">Draft &mdash; Not Published &mdash; '
                'preview build only</div>')


def esc(x):
    return html.escape(str(x), quote=True)


def money(v):
    return "$" + format(float(v), ",.2f")


def slugify(text):
    t = text.lower()
    t = re.sub(r"[^a-z0-9\s-]", "", t)
    t = re.sub(r"[\s]+", "-", t).strip("-")
    return t


def fmt_date(iso):
    try:
        return datetime.strptime(str(iso)[:10], "%Y-%m-%d").strftime("%b %-d, %Y")
    except Exception:
        return esc(iso)


def short_desc(text, limit=150):
    """First sentence of a description (cards only; full text stays on the
    category's own page). Falls back to a clean word-boundary trim."""
    t = " ".join(str(text).split())
    m = re.match(r"^(.*?[.!?])(\s|$)", t)
    if m and len(m.group(1)) >= 40:
        return m.group(1)
    if len(t) <= limit:
        return t
    return t[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "&hellip;"


def card_desc(text, limit=90):
    """Card/index one-liner: the description cut BEFORE its ', compared on'
    clause (every category description repeats that methodological clause,
    which made the cards tall and copy-pasted). Without the clause, trim to
    ~limit chars at a word boundary. Full text stays on the category page."""
    t = " ".join(str(text).split())
    low = t.lower()
    cuts = [i for i in (low.find(", compared on"), low.find(" — compared on")) if i > 0]
    idx = min(cuts) if cuts else -1
    if idx > 0:
        head = t[:idx].rstrip(" ,;:")
        return head if head.endswith((".", "!", "?")) else head + "."
    if len(t) <= limit:
        return t
    return t[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


# ---------------------------------------------------------------- icons
# Hand-drawn lucide-style stroke icons (24x24, stroke currentColor).
_ICON_PATHS = {
    "headphones": '<path d="M4 18v-4a8 8 0 0 1 16 0v4"/><rect x="3" y="15" width="4" height="6" rx="2"/><rect x="17" y="15" width="4" height="6" rx="2"/>',
    "chef-hat": '<path d="M7 12.6C5.2 11.9 4 10.2 4 8.3A4.3 4.3 0 0 1 8.2 4c1-.6 2.3-1 3.8-1s2.8.4 3.8 1A4.3 4.3 0 0 1 20 8.3c0 1.9-1.2 3.6-3 4.3V17a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1v-4.4Z"/><path d="M7 21h10"/>',
    "briefcase": '<rect x="3" y="8" width="18" height="12" rx="2"/><path d="M9 8V5a3 3 0 0 1 6 0v3"/><path d="M3 13h18"/>',
    "bed-double": '<path d="M3 18v-7"/><path d="M3 14h18v4"/><path d="M21 14v-1.6A2.4 2.4 0 0 0 18.6 10H11v4"/><circle cx="7" cy="11" r="1.7"/>',
    "washing-machine": '<rect x="4" y="2.5" width="16" height="19" rx="2"/><circle cx="12" cy="13.5" r="4.3"/><path d="M9.5 13.5a2.6 2.6 0 0 0 2.5 2.6 2.6 2.6 0 0 0 2.5-2.6"/><path d="M7.2 5.6h.01M10.6 5.6h3.6"/>',
    "sofa": '<path d="M5.5 11V8a3 3 0 0 1 3-3h7a3 3 0 0 1 3 3v3"/><path d="M3.5 12.5a1.8 1.8 0 0 1 3.6 0v1.2h9.8v-1.2a1.8 1.8 0 0 1 3.6 0V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-4.5Z"/><path d="M6 19v1.5M18 19v1.5"/>',
    "sparkles": '<path d="M11 4.5 12.6 9 17 10.6 12.6 12.2 11 16.7 9.4 12.2 5 10.6 9.4 9 11 4.5Z"/><path d="M18.5 15.2l.8 2.1 2.1.8-2.1.8-.8 2.1-.8-2.1-2.1-.8 2.1-.8.8-2.1Z"/>',
    "bath": '<path d="M3.5 12h17v1.6a5.4 5.4 0 0 1-5.4 5.4H8.9a5.4 5.4 0 0 1-5.4-5.4V12Z"/><path d="M6 12V6.2A2.2 2.2 0 0 1 10.4 5"/><path d="M6.8 19 5.6 21M17.2 19l1.2 2"/>',
    "heart-pulse": '<path d="M12 20.3C7.1 16.4 3.8 13.2 3.8 9.7A4.5 4.5 0 0 1 12 6.8a4.5 4.5 0 0 1 8.2 2.9c0 3.5-3.3 6.7-8.2 10.6Z"/><path d="M4.5 12h3.7l1.4-2.8 2.8 4.8 1.4-2h5.7"/>',
    "shirt": '<path d="M8.6 3.6 3.2 6.1l1.7 3.9 2.1-.9v10.4h10V9.1l2.1.9 1.7-3.9-5.4-2.5a3.4 3.4 0 0 1-6.8 0Z"/>',
    "sprout": '<path d="M7 20.5h10"/><path d="M12 20.5V11"/><path d="M12 11a4.2 4.2 0 0 0-4.2-4.2H3.2v.6A4.6 4.6 0 0 0 7.8 12H12Z"/><path d="M12 7.5A4.2 4.2 0 0 1 16.2 3.3h4.6v.6A4.6 4.6 0 0 1 16.2 8.5H12Z"/>',
    "luggage": '<rect x="5" y="8" width="14" height="12.5" rx="2"/><path d="M9.5 8V5a3 3 0 0 1 6 0v3"/><path d="M9.5 12v5M14.5 12v5"/>',
    "paw-print": '<circle cx="5.6" cy="10" r="1.7"/><circle cx="9.3" cy="5.8" r="1.7"/><circle cx="14.7" cy="5.8" r="1.7"/><circle cx="18.4" cy="10" r="1.7"/><path d="M12 11.2c2.9 0 5.6 2.4 5.6 5 0 1.8-1.4 2.9-3.1 2.5a7.4 7.4 0 0 0-3 0c-1.7.4-3.1-.7-3.1-2.5 0-2.6 2.7-5 5.6-5Z"/>',
    "baby": '<circle cx="12" cy="11" r="7"/><path d="M12 4c-.2 1.8.8 2.7 2.4 2.9"/><path d="M9.3 10.6h.01M14.7 10.6h.01"/><path d="M9.6 13.6a3.4 3.4 0 0 0 4.8 0"/>',
    "wrench": '<path d="M14.9 6.1a4.6 4.6 0 0 0-6.2 6.2L3 18l3 3 5.7-5.7a4.6 4.6 0 0 0 6.2-6.2L14.2 13l-3.1-3.1 3.8-3.8Z"/>',
    "gift": '<rect x="3.5" y="8" width="17" height="4"/><path d="M5 12v8.5h14V12"/><path d="M12 8v12.5"/><path d="M12 8a2.6 2.6 0 1 1 2.6-2.6C14.6 6.9 12 8 12 8Zm0 0a2.6 2.6 0 1 0-2.6-2.6C9.4 6.9 12 8 12 8Z"/>',
    "shield-check": '<path d="M12 3l7 2.8v5.4c0 4.4-2.9 8-7 9.8-4.1-1.8-7-5.4-7-9.8V5.8L12 3Z"/><path d="M9.2 11.6l2 2 3.8-4"/>',
    "arrow-right": '<path d="M4 12h15M13.5 6l6 6-6 6"/>',
    "check": '<path d="M4.5 12.5l5 5L19.5 7"/>',
    "x": '<path d="M5 5l14 14M19 5L5 19"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "flame": '<path d="M12 3.2c.9 3-2.4 4.7-2.4 7.3a2.4 2.4 0 0 0 4.8 0c0-.8-.3-1.4-.7-2.1 1.9 1 3.1 2.9 3.1 5A4.9 4.9 0 0 1 7.1 13.4C7.1 8.6 11 6.4 12 3.2Z"/>',
    "coffee": '<path d="M4 9.5h12.5V14a5 5 0 0 1-5 5h-2.5a5 5 0 0 1-5-5V9.5Z"/><path d="M16.5 10.8h1.2a2.6 2.6 0 0 1 0 5.2h-1.4"/><path d="M7.2 3.8c0 1.1-.9 1.3-.9 2.4M11 3.8c0 1.1-.9 1.3-.9 2.4"/>',
    "book-open": '<path d="M12 6.5C10.5 5 8.2 4.2 4.5 4.2v13.6c3.7 0 6 .8 7.5 2.3 1.5-1.5 3.8-2.3 7.5-2.3V4.2c-3.7 0-6 .8-7.5 2.3Z"/><path d="M12 6.5v13.6"/>',
    "scale": '<path d="M12 3.5v17"/><path d="M5 7h14"/><path d="M7 7l-2.4 5.4a2.9 2.9 0 0 0 4.8 0L7 7Z"/><path d="M17 7l-2.4 5.4a2.9 2.9 0 0 0 4.8 0L17 7Z"/><path d="M8.5 20.5h7"/>',
    "users": '<circle cx="9" cy="8.5" r="3.5"/><path d="M3.5 20c.6-3.2 2.8-4.8 5.5-4.8s4.9 1.6 5.5 4.8"/><path d="M15.5 5.4a3.5 3.5 0 0 1 0 6.2M17.8 15.6c1.5.7 2.4 2.1 2.7 4.4"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="16" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "award": '<circle cx="12" cy="9.5" r="5.5"/><path d="M8.8 14 7.5 21l4.5-2.4L16.5 21 15.2 14"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20.5 20.5 16.7 16.7"/>',
    "tag": '<path d="M3.5 12.5v-9h9L21 12l-8.5 8.5L3.5 12.5Z"/><path d="M7.5 7.5h.01"/>',
}


def icon(name, cls="ic"):
    paths = _ICON_PATHS.get(name)
    if not paths:
        return ""
    return (f'<span class="{cls}" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
            f'stroke-linejoin="round">{paths}</svg></span>')


def star_icon():
    return ('<span class="ic" aria-hidden="true"><svg viewBox="0 0 24 24" fill="currentColor">'
            '<path d="M12 3l2.7 5.6 6.1.8-4.5 4.3 1.1 6.1L12 17l-5.4 2.8 1.1-6.1L3.2 9.4l6.1-.8L12 3Z"/>'
            '</svg></span>')


def initials(name):
    parts = [w for w in re.split(r"[\s]+", str(name)) if w]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return str(name)[:2].upper()


def plate(kind, label, sub="", icon_name=None, ratio="ratio-16x10"):
    """Designed image slot in the demo's image areas — no external photos."""
    if kind == "brand":
        inner = f'<span class="plate-brand">{esc(label)}<span>.</span></span>'
    elif icon_name:
        inner = f'<span class="plate-ic">{icon(icon_name, "ic")}</span>'
    else:
        inner = f'<span class="plate-brand">{esc(label)}<span>.</span></span>'
    chip = f'<span class="plate-chip">{esc(sub)}</span>' if sub else ""
    return f'<div class="plate {ratio}" aria-hidden="true">{inner}{chip}</div>'


# ---------------------------------------------------------------- markdown
def inline(text):
    t = esc(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<!\w)\*(.+?)\*(?!\w)", r"<em>\1</em>", t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a href="\2" rel="noopener">\1</a>', t)
    return t


def render_table(lines):
    rows = []
    for ln in lines:
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        rows.append(cells)
    if len(rows) >= 2 and re.fullmatch(r"[:\-\s]+", rows[1][0] or "-"):
        head, body = rows[0], rows[2:]
    else:
        head, body = None, rows
    out = ['<div class="table-wrap"><table>']
    if head:
        out.append("<thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead>")
    out.append("<tbody>")
    for r in body:
        cells = "".join(
            (f"<th>{inline(c)}</th>" if i == 0 else f"<td>{inline(c)}</td>")
            for i, c in enumerate(r))
        out.append(f"<tr>{cells}</tr>")
    out.append("</tbody></table></div>")
    return "\n".join(out)


def md(text, toc_map=None, product_renderer=None):
    """Minimal markdown: ##/### headings, paragraphs, lists, tables, hr,
    and <product-card id="..."></product-card> blocks."""
    toc_map = toc_map or {}
    blocks = re.split(r"\n\s*\n", text.strip())
    out = []
    for block in blocks:
        b = block.strip()
        if not b:
            continue
        if b == "---":
            out.append("<hr>")
            continue
        m = re.fullmatch(r'<product-card id="([^"]+)"></product-card>', b)
        if m and product_renderer:
            out.append(product_renderer(m.group(1)))
            continue
        lines = b.split("\n")
        if all(ln.lstrip().startswith("|") for ln in lines if ln.strip()):
            out.append(render_table([ln for ln in lines if ln.strip()]))
            continue
        if b.startswith("### "):
            t = b[4:].strip()
            out.append(f'<h3 id="{slugify(t)}">{inline(t)}</h3>')
            continue
        if b.startswith("## "):
            t = b[3:].strip()
            hid = toc_map.get(t, slugify(t))
            out.append(f'<h2 id="{hid}">{inline(t)}</h2>')
            continue
        if all(re.match(r"^\s*-\s+", ln) for ln in lines if ln.strip()):
            items = "".join(f"<li>{inline(re.sub(r'^\s*-\s+', '', ln))}</li>" for ln in lines if ln.strip())
            out.append(f"<ul>{items}</ul>")
            continue
        if all(re.match(r"^\s*\d+\.\s+", ln) for ln in lines if ln.strip()):
            items = "".join(f"<li>{inline(re.sub(r'^\s*\d+\.\s+', '', ln))}</li>" for ln in lines if ln.strip())
            out.append(f"<ol>{items}</ol>")
            continue
        out.append(f"<p>{inline(' '.join(ln.strip() for ln in lines))}</p>")
    return "\n".join(out)


def render_faq(faq_md):
    """Render the FAQ markdown section as native <details> accordions."""
    blocks = re.split(r"\n\s*\n", faq_md.strip())
    items = []
    q, paras = None, []
    def flush():
        if q is not None:
            body = "".join(f"<p>{inline(p)}</p>" for p in paras)
            items.append(f'<details class="faq-item"><summary>{inline(q)}</summary>'
                         f'<div class="faq-body">{body}</div></details>')
    for block in blocks:
        b = block.strip()
        if b.startswith("### "):
            flush()
            q, paras = b[4:].strip(), []
        elif q is not None and b:
            paras.append(" ".join(ln.strip() for ln in b.split("\n")))
    flush()
    return "\n".join(items)


# ---------------------------------------------------------------- chrome
NAV_LINKS = [("Home", "/"), ("Categories", "/categories/"), ("Tech &amp; Audio", "/categories/tech-audio/"),
             ("Kitchen &amp; Dining", "/categories/kitchen-appliances/"),
             ("Home &amp; Office", "/categories/home-office/"),
             ("Sleep &amp; Bedding", "/categories/sleep-bedding/"),
             ("Deals", "/deals/"), ("Brands", "/brands/"),
             ("How We Review", "/how-we-review/"), ("Support", "/supporters/")]


def page(title, desc, path, body, draft=False, noindex=False):
    canonical = BASE + path
    robots = '<meta name="robots" content="noindex">' if (noindex or PREVIEW) else ""
    today = date.today()
    try:
        date_str = today.strftime("%A, %B %-d, %Y")
    except ValueError:
        date_str = today.strftime("%A, %B %d, %Y")
    nav = "".join(f'<a href="{href}">{label}</a>' for label, href in NAV_LINKS)
    mnav = "".join(f'<a href="{href}">{label}</a>' for label, href in NAV_LINKS)
    head = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:site_name" content="{esc(S['siteName'])}">
{robots}
<link rel="stylesheet" href="/style.css">
</head>
<body>
"""
    header = f"""<header class="site-header">
<div class="utility-bar"><div class="wrap">
<div class="u-left"><span class="u-date">{esc(date_str)}</span><span class="sep">|</span><span>United States Edition (USD $)</span><span class="sep">|</span><span><span class="pulse"></span>&nbsp; Research-Based Guides</span></div>
<a href="/supporters/">{icon("coffee")} Support the Research</a>
</div></div>
<div class="masthead"><div class="wrap">
<a class="wordmark" href="/">Norman<span>Picks</span></a>
<div class="mast-actions">
<a class="btn ghost small hide-sm" href="/how-we-review/">How We Review</a>
<a class="btn small" href="/deals/">{icon("tag")} Deals</a>
<button class="menu-btn" id="menuBtn" aria-label="Open menu" aria-expanded="false">{icon("menu")}</button>
</div></div></div>
<nav class="main-nav"><div class="wrap">{nav}</div></nav>
<div class="mobile-menu" id="mobileMenu"><div class="wrap">{mnav}</div></div>
</header>
"""
    footer = f"""<footer class="site-footer">
<div class="footer-trust"><div class="wrap">
<div class="ft-item">{icon("shield-check")}<div><h4>Research-Based &amp; Independent</h4><p>Every guide is built from official specifications, manufacturer data and verified owner feedback — cross-checked, with the basis of every score stated.</p></div></div>
<div class="ft-item">{icon("book-open")}<div><h4>No Lab Claims We Can't Back</h4><p>We do not operate a testing laboratory and never present research as hands-on measurement. When reader support buys a product for testing, the guide says so.</p></div></div>
<div class="ft-item">{icon("award")}<div><h4>Reader Supported</h4><p>Support is optional and never influences a recommendation. Commissions do not change our picks, our scores, or their order.</p></div></div>
</div></div>
<div class="footer-main"><div class="wrap">
<div class="footer-brand">
<a class="wordmark" href="/">Norman<span>Picks</span></a>
<p>{esc(S['description'])}</p>
<div class="fb-meta">Research-Based Buying Guides<br>United States Edition &middot; USD</div>
</div>
<div class="footer-col"><h5>Categories</h5><ul>
<li><a href="/categories/tech-audio/">Tech &amp; Audio</a></li>
<li><a href="/categories/kitchen-appliances/">Kitchen &amp; Dining</a></li>
<li><a href="/categories/home-office/">Home &amp; Office</a></li>
<li><a href="/categories/sleep-bedding/">Sleep &amp; Bedding</a></li>
<li><a href="/categories/">All Categories</a></li>
</ul></div>
<div class="footer-col"><h5>Standards</h5><ul>
<li><a href="/how-we-review/">How We Review</a></li>
<li><a href="/editorial-policy/">Editorial Policy</a></li>
<li><a href="/affiliate-disclosure/">Affiliate Disclosure</a></li>
<li><a href="/about/">About</a></li>
<li><a href="/supporters/">Support the Research</a></li>
</ul></div>
<div class="footer-col"><h5>Company</h5><ul>
<li><a href="/privacy-policy/">Privacy Policy</a></li>
<li><a href="/terms/">Terms</a></li>
<li><a href="/contact/">Contact</a></li>
<li><a href="/deals/">Deals</a></li>
<li><a href="/brands/">Brands We Cover</a></li>
</ul></div>
</div></div>
<div class="footer-bottom"><div class="wrap">
<p>&copy; {today.year} {esc(S['siteName'])}. All rights reserved.</p>
<p>Supported by readers — we may earn a commission when you buy through links on our site.</p>
</div></div>
</footer>
<script>document.getElementById('menuBtn').addEventListener('click',function(){{var m=document.getElementById('mobileMenu');var open=m.classList.toggle('open');this.setAttribute('aria-expanded',open);}});</script>
</body>
</html>
"""
    return head + header + (DRAFT_BANNER if draft else "") + body + footer


def write(rel, content):
    dest = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8") as f:
        f.write(content)


# ---------------------------------------------------------------- pieces
def badge_html(text):
    return f'<span class="badge">{icon("award")}{esc(text)}</span>'


def product_card(pid):
    p = PRODUCTS.get(pid)
    if not p:
        return ""
    pros = "".join(f'<li>{icon("check")}<span>{esc(x)}</span></li>' for x in p["pros"])
    cons = "".join(f'<li>{icon("x")}<span>{esc(x)}</span></li>' for x in p["cons"])
    scores = ""
    for s in p.get("researchScores", []):
        pct = max(0.0, min(100.0, float(s["score"]) / float(s["maxScore"]) * 100))
        scores += (f'<div class="score-row"><div class="sr-top"><span class="sr-name">{esc(s["category"])}</span>'
                   f'<span class="sr-val">{s["score"]:g} / {s["maxScore"]:g}</span></div>'
                   f'<div class="score-track"><div class="score-fill" style="width:{pct:.0f}%"></div></div>'
                   f'<p class="score-basis">Basis: {esc(s["basis"])}</p></div>')
    scores_block = ""
    if scores:
        scores_block = (f'<div class="score-block"><div class="sb-title">Research scores — what they rest on</div>'
                        f'{scores}<p class="score-note">Research scores are editorial scores based on published '
                        f'specifications, manufacturer data and verified owner feedback — not hands-on '
                        f'measurements. See <a href="/how-we-review/">How We Review</a>.</p></div>')
    specs = "".join(
        f'<div class="spec-row"><dt>{esc(s["name"])}</dt><dd>{esc(s["value"])}</dd></div>'
        for s in p["specs"])
    specs_block = f'<div class="spec-list"><div class="sb-title">Specifications</div><dl>{specs}</dl></div>' if specs else ""
    buy = ""
    live_retailers = [r for r in p["retailers"] if r.get("url")]
    if live_retailers:
        btns = "".join(
            f'<a class="btn" href="{esc(r["url"])}" rel="sponsored nofollow noopener" target="_blank">'
            f'Buy on {esc(r["storeName"])} <span class="price">{money(r["price"])}</span></a>'
            for r in live_retailers)
        buy = f'<div class="buy-row">{btns}</div>'
    return f"""<article class="product-card" id="pick-{esc(p['id'])}">
<div class="pc-banner">{badge_html(p.get('awardBadge', 'Pick'))}<span class="pc-rating">{star_icon()} Editorial rating: {p['rating']:g} / 5</span></div>
<div class="pc-grid">
<div>
{plate("brand", initials(p['brand']), f"Model {p['model']}", ratio="ratio-4x3")}
<p class="plate-caption">Model: {esc(p['model'])}</p>
</div>
<div class="pc-info">
<div class="pc-brandrow"><span class="eyebrow"><b>{esc(p['brand'])}</b></span><span class="rating-line">{star_icon()} {p['rating']:g} / 5 editorial rating</span></div>
<h3 class="pc-name">{esc(p['name'])}</h3>
<p class="pc-summary">{esc(p['summary'])}</p>
{scores_block}
<div class="proscons">
<div class="pros"><h4>{icon("check")} What we like</h4><ul>{pros}</ul></div>
<div class="cons"><h4>{icon("x")} What we don't</h4><ul>{cons}</ul></div>
</div>
{specs_block}
{buy}
</div>
</div>
<div class="pc-verdict"><strong>Our verdict</strong><p>{esc(p['verdict'])}</p></div>
</article>"""


def guide_card(a):
    cat = CATEGORIES.get(a["categorySlug"])
    ic = cat.get("iconName", "book-open") if cat else "book-open"
    draft_tag = ' <span class="draft-tag">Draft</span>' if a["status"] == "draft" else ""
    return f"""<article class="guide-card">
{plate("icon", "", a['category'], icon_name=ic)}
<div class="gc-body">
<span class="eyebrow"><b>{esc(a['category'])}</b><span class="dot">&bull;</span>{a['readTimeMinutes']} min read</span>{draft_tag}
<h3><a href="/reviews/{esc(a['slug'])}/">{esc(a['title'])}</a></h3>
<p class="excerpt">{esc(a['excerpt'])}</p>
</div>
<div class="gc-foot"><span>Updated {fmt_date(a['updatedAt'])}</span><a href="/reviews/{esc(a['slug'])}/">Read Guide {icon("arrow-right")}</a></div>
</article>"""


def article_for_product(pid, shown_articles):
    for a in shown_articles:
        if pid in a.get("productIds", []):
            return a
    return None


def deal_card(d, shown_articles):
    draft_tag = ' <span class="draft-tag">Draft</span>' if d["status"] == "draft" else ""
    staff = ' <span class="staff-tag">Staff pick</span>' if d.get("staffPick") else ""
    low = ' <span class="low-tag">All-Time Low</span>' if d.get("isHistoricalLow") else ""
    cta = ""
    aff = next((x for x in DATA["affiliates"]
                if x.get("slug") == d.get("affiliateSlug") and x.get("status") == "active" and x.get("url")), None)
    if aff:
        cta = f'<a class="btn" style="width:100%;justify-content:center;margin-top:12px" href="/go/{esc(aff["slug"])}/" rel="sponsored nofollow noopener">See Deal at {esc(d["store"])}</a>'
    else:
        pid = "prod-" + d["id"].replace("deal-", "", 1)
        art = article_for_product(pid, shown_articles)
        if art:
            cta = f'<a class="read-link" style="margin-top:12px" href="/reviews/{esc(art["slug"])}/">From our {esc(d["category"])} guide {icon("arrow-right")}</a>'
    return f"""<article class="deal-card">
<div class="dc-top"><span class="drop-tag">Save {d['discountPercentage']}% &middot; Price Drop</span><span>{low}</span></div>
{plate("brand", initials(d['brand']), d['brand'])}
<h3>{esc(d['title'])}</h3>
<p class="dc-desc">{esc(d['description'])}</p>
<div>{draft_tag}{staff}</div>
<div class="dc-foot">
<div class="price-row"><span><span class="now">{money(d['salePrice'])}</span><span class="was">{money(d['originalPrice'])}</span></span><span class="store">{esc(d['store'])}</span></div>
{cta}
<p class="deal-meta">{esc(d['store'])} &middot; {esc(d['category'])} &middot; Price recorded {fmt_date(d['verifiedAt'])}</p>
</div>
</article>"""


def visible(item):
    return item["status"] == "published" or PREVIEW


# ---------------------------------------------------------------- pages
def cat_state_text(c):
    published_n = sum(1 for a in DATA["articles"]
                      if a["categorySlug"] == c["slug"] and a["status"] == "published")
    draft_n = sum(1 for a in DATA["articles"]
                  if a["categorySlug"] == c["slug"] and a["status"] == "draft")
    if published_n:
        return f"{published_n} published {'guide' if published_n == 1 else 'guides'}"
    if PREVIEW and draft_n:
        return f"In research — {draft_n} draft {'guide' if draft_n == 1 else 'guides'} (preview)"
    return "Guides in research"


def build_home(published, shown_articles):
    # --- hero art strip: first 8 categories as icon cells
    art_cells = "".join(
        f'<a href="/categories/{esc(c["slug"])}/">{icon(c.get("iconName", "book-open"))}{esc(c["name"])}</a>'
        for c in DATA["categories"][:8])
    # --- featured guide (demo's 7/5 hero composition)
    feat = published[0] if published else (shown_articles[0] if shown_articles else None)
    if feat:
        fcat = CATEGORIES.get(feat["categorySlug"])
        fic = fcat.get("iconName", "book-open") if fcat else "book-open"
        draft_tag = ' <span class="draft-tag">Draft</span>' if feat["status"] == "draft" else ""
        featured = f"""<section class="featured"><div class="wrap"><div class="featured-grid">
<a href="/reviews/{esc(feat['slug'])}/">{plate("icon", "", "Lead Guide", icon_name=fic)}</a>
<div class="featured-copy">
<div class="meta-row"><span class="eyebrow"><b>{esc(feat['category'])}</b><span class="dot">&bull;</span>{feat['readTimeMinutes']} min read<span class="dot">&bull;</span>Research-Based</span>{draft_tag}</div>
<h2><a href="/reviews/{esc(feat['slug'])}/">{esc(feat['title'])}</a></h2>
<p class="excerpt">{esc(feat['excerpt'])}</p>
<div class="byline-strip"><div class="who"><b>By {esc(feat['author'])}</b><span>Research-Based Buying Guides</span></div>
<a class="btn" href="/reviews/{esc(feat['slug'])}/">Read Full Guide {icon("arrow-right")}</a></div>
</div></div></div></section>"""
    else:
        featured = f"""<section class="featured"><div class="wrap"><div class="featured-grid">
{plate("icon", "", "First Guides In Research", icon_name="shield-check")}
<div class="featured-copy">
<div class="meta-row"><span class="eyebrow"><b>Featured Guide</b><span class="dot">&bull;</span>In Research</span></div>
<h2>Our first guides are being researched now.</h2>
<p class="excerpt">Nothing is featured here until a guide is researched, cross-checked and ready. We would rather show you an empty shelf than a filled one we cannot stand behind.</p>
<div class="byline-strip"><div class="who"><b>{esc(S['siteName'])} Research Team</b><span>Published Record First, Always</span></div>
<a class="btn" href="/how-we-review/">How We Review {icon("arrow-right")}</a></div>
</div></div></div></section>"""
    # --- categories
    tiles = ""
    for c in DATA["categories"]:
        tiles += f"""<div class="cat-tile">
<div class="ct-top"><span class="cat-ic">{icon(c.get("iconName", "book-open"))}</span><h3><a href="/categories/{esc(c['slug'])}/">{esc(c['name'])}</a></h3></div>
<p>{esc(card_desc(c['description']))}</p>
<p class="ct-state">{esc(cat_state_text(c))}</p></div>"""
    # --- latest guides
    if shown_articles:
        guides = '<div class="grid grid-3">' + "".join(guide_card(a) for a in shown_articles[:3]) + "</div>"
    else:
        guides = ('<div class="empty-state">' + icon("book-open", "ic ic-32") +
                  '<strong>No guides published yet.</strong>'
                  '<p>Our first guides are in research now. Nothing appears here until it is '
                  'researched, checked and ready.</p></div>')
    # --- top picks band
    minis = ""
    for p in DATA["products"][:3]:
        art = article_for_product(p["id"], shown_articles)
        link = (f'<a class="read-link" href="/reviews/{esc(art["slug"])}/#pick-{esc(p["id"])}">Read Guide {icon("arrow-right")}</a>'
                if art else '<span class="read-link" style="color:var(--faint)">Guide in research</span>')
        minis += f"""<div class="pick-mini">
<div class="pm-top">{badge_html(p.get('awardBadge', 'Pick'))}<span class="pm-brand">{esc(p['brand'])}</span></div>
{plate("brand", initials(p['brand']), p['model'], ratio="ratio-4x3")}
<h3>{esc(p['name'])}</h3>
<p>{esc(p['summary'])}</p>
<div class="pm-foot"><span class="rating-line">{star_icon()} {p['rating']:g} / 5</span>{link}</div>
</div>"""
    # --- deals section
    shown_deals = [d for d in DATA["deals"] if visible(d)]
    if shown_deals:
        deals_html = '<div class="grid grid-3">' + "".join(deal_card(d, shown_articles) for d in shown_deals[:3]) + "</div>"
    else:
        deals_html = f"""<div class="deals-callout"><div>
<span class="band-chip" style="background:var(--ink);color:#fff;border-color:var(--ink)">{icon("flame")} Checked Deal Tracker</span>
<h3>Checked price drops on products from our guides</h3>
<p>We only list a deal once its price has been checked against the retailer's own listing. No checked drops right now — this section fills the moment a real one is verified.</p>
</div><a class="btn" href="/deals/">Explore Deals</a></div>"""
    brand_plates = "".join(
        f'<a class="bp" href="/brands/">{esc(b["name"])}<span>.</span></a>' for b in DATA["brands"])
    n_cats = len(DATA["categories"])
    body = f"""<section class="mission"><div class="wrap">
<div>
<span class="eyebrow"><b>{esc(S['siteName'])}</b><span class="dot">&bull;</span>Research-Based Buying Guides</span>
<h1>{esc(S['tagline'])}</h1>
<p class="lede">{esc(S['description'])}</p>
</div>
<div class="mission-side">
<div class="trust-chip">{icon("shield-check")} {n_cats} Categories &middot; Every Score States Its Basis</div>
<a class="btn" href="/how-we-review/">Our Methods {icon("arrow-right")}</a>
</div>
</div></section>
<div class="hero-art"><div class="wrap">{art_cells}</div></div>
{featured}
<section class="block"><div class="wrap">
<div class="section-head"><h2>Categories</h2><a class="view-all" href="/categories/">View All {icon("arrow-right")}</a></div>
<div class="grid">{tiles}</div>
</div></section>
<section class="block"><div class="wrap">
<div class="section-head"><h2>Latest Guides</h2><a class="view-all" href="/categories/">View All Guides {icon("arrow-right")}</a></div>
{guides}
</div></section>
<section class="block picks-band"><div class="wrap">
<div class="section-head"><h2>Top Picks Right Now</h2></div>
<div class="grid grid-3">{minis}</div>
</div></section>
<section class="block"><div class="wrap">
<div class="section-head"><h2>Latest Deals</h2><a class="view-all" href="/deals/">All Deals {icon("arrow-right")}</a></div>
{deals_html}
</div></section>
<section class="block method-band"><div class="wrap">
<div class="section-head"><h2>How a NormanPicks Guide Is Made</h2><a class="view-all" href="/how-we-review/">Full Methodology {icon("arrow-right")}</a></div>
<div class="method-grid">
<div class="method-card"><div class="num">01</div>{icon("book-open", "ic ic-28")}<h3>Published record first</h3><p>Official specifications, manufacturer data and independent published reviews, cross-checked against each other.</p></div>
<div class="method-card"><div class="num">02</div>{icon("users", "ic ic-28")}<h3>Owner feedback at scale</h3><p>Large samples of verified-purchase reviews, read for recurring strengths and recurring faults.</p></div>
<div class="method-card"><div class="num">03</div>{icon("scale", "ic ic-28")}<h3>Scores with a stated basis</h3><p>Every research score says what it rests on. We never present research as laboratory testing.</p></div>
</div>
</div></section>
<section class="block support-band"><div class="wrap">
<div><h2 style="margin-bottom:.3em">Support the research</h2>
<p style="color:var(--muted);max-width:560px;margin:0">Reader support buys products for hands-on testing, so guides can go beyond the published record. Support is optional, and it never influences a recommendation.</p>
<p style="margin-top:12px"><a class="read-link" href="/supporters/">About supporting NormanPicks {icon("arrow-right")}</a></p></div>
<div><span class="eyebrow">Brands we cover</span><div class="brand-plates">{brand_plates}</div></div>
</div></section>
"""
    write("index.html", page(f"{S['siteName']} — {S['tagline']}", S["description"], "/", body))


def band_head(eyebrow, title, desc, chip=""):
    chip_html = f'<div style="margin-bottom:14px"><span class="band-chip">{chip}</span></div>' if chip else ""
    return (f'<div class="band-head"><div class="wrap">{chip_html}'
            f'<span class="eyebrow">{esc(eyebrow)}</span><h1>{esc(title)}</h1>'
            f'<p>{esc(desc)}</p></div></div>')


def build_category(c, shown_articles):
    arts = [a for a in shown_articles if a["categorySlug"] == c["slug"]]
    if arts:
        listing = '<div class="grid grid-3">' + "".join(guide_card(a) for a in arts) + "</div>"
    else:
        listing = ('<div class="empty-state">' + icon(c.get("iconName", "book-open"), "ic ic-32") +
                   '<strong>Guides in research.</strong>'
                   '<p>No guides have been published in this category yet. The first guides here are '
                   'being researched now — on official specifications, manufacturer data and verified '
                   'owner feedback, the way every NormanPicks guide is made. This page fills as guides '
                   'are researched, checked and published — never before, and with no dates promised '
                   'that we cannot keep.</p></div>')
    topics = " &middot; ".join(esc(x) for x in c["subcategories"])
    body = f"""{band_head("NormanPicks Buying Guides", c['name'], c['description'])}
<div class="crumb-bar"><div class="wrap"><a href="/">Home</a><span>/</span><a href="/categories/">Categories</a><span>/</span><span class="cur">{esc(c['name'])}</span></div></div>
<div class="wrap">
<p class="breadcrumb" style="padding-top:22px"><span class="eyebrow">Covered topics</span></p>
<p class="topics" style="color:var(--muted);font-size:.92rem;margin-top:2px">{topics}</p>
<section class="block" style="border-bottom:none;padding-top:26px"><div class="section-head"><h2>Guides</h2></div>{listing}</section>
</div>"""
    write(f"categories/{c['slug']}/index.html",
          page(f"{c['name']} Buying Guides | {S['siteName']}", c["description"],
               f"/categories/{c['slug']}/", body))


def build_categories_index():
    rows = ""
    for c in DATA["categories"]:
        subs = " &middot; ".join(esc(x) for x in c["subcategories"][:5])
        rows += f"""<a class="cat-row" href="/categories/{esc(c['slug'])}/">
<span class="cat-ic">{icon(c.get("iconName", "book-open"))}</span>
<span class="cr-main"><span class="cr-name">{esc(c['name'])}</span><span class="cr-subs">{subs}</span></span>
<span class="cr-state">{esc(cat_state_text(c))}</span>
<span class="cr-arrow">{icon("arrow-right")}</span></a>"""
    body = f"""<div class="wrap">
<div class="page-head"><span class="eyebrow"><b>Index</b><span class="dot">&bull;</span>Every Area We Cover</span>
<h1 style="margin-top:.3em">Categories</h1>
<p style="color:var(--muted);max-width:640px">A compact index of every NormanPicks category and the honest state of its guides. A category in research means the work has not finished yet — not that it has been forgotten. See <a href="/how-we-review/">How We Review</a>.</p></div>
<div class="cat-index" style="margin:18px 0 50px">{rows}</div>
</div>"""
    write("categories/index.html",
          page(f"Categories | {S['siteName']}",
               "All NormanPicks buying-guide categories, with the honest state of each.",
               "/categories/", body))


def generated_comparison(a):
    """Side-by-side spec/score table from product data, used only when the
    article has 2+ products and no comparison table of its own in content."""
    prods = [PRODUCTS[pid] for pid in a.get("productIds", []) if pid in PRODUCTS]
    if len(prods) < 2 or "|" in a["content"]:
        return ""
    head = "".join(
        f'<th style="text-align:center">{badge_html(p.get("awardBadge", "Pick"))}<br>'
        f'<span style="font-family:inherit;text-transform:none;letter-spacing:0;font-size:.92rem">{esc(p["name"])}</span></th>'
        for p in prods)
    rows = [f'<tr><th>Product</th>' + "".join(
        f'<td>{plate("brand", initials(p["brand"]), p["model"], ratio="ratio-4x3")}</td>' for p in prods) + "</tr>"]
    rows.append('<tr><th>Editorial rating</th>' + "".join(
        f'<td style="text-align:center"><strong>{p["rating"]:g} / 5</strong></td>' for p in prods) + "</tr>")
    cats = []
    for p in prods:
        for s in p.get("researchScores", []):
            if s["category"] not in cats:
                cats.append(s["category"])
    for cat in cats[:5]:
        cells = ""
        for p in prods:
            s = next((x for x in p.get("researchScores", []) if x["category"] == cat), None)
            cells += f'<td style="text-align:center">{("<strong>" + format(s["score"], "g") + " / " + format(s["maxScore"], "g") + "</strong>") if s else "&mdash;"}</td>'
        rows.append(f"<tr><th>Research: {esc(cat)}</th>{cells}</tr>")
    rows.append('<tr><th>Our verdict</th>' + "".join(
        f'<td>{esc(p["verdict"])}</td>' for p in prods) + "</tr>")
    toc_id = next((t["id"] for t in a.get("tableOfContents", []) if "comparison" in t["id"]), "comparison")
    return (f'<h2 id="{esc(toc_id)}">Side-by-Side Comparison</h2>'
            f'<p>Research scores and published specifications for this guide\'s picks, side by side. '
            f'Scores state their basis in each pick\'s review above.</p>'
            f'<div class="table-wrap"><table><thead><tr><th></th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def build_article(a):
    toc_map = {t["title"]: t["id"] for t in a.get("tableOfContents", [])}
    toc_items = "".join(
        f'<li><a href="#{esc(t["id"])}">{esc(t["title"])}</a></li>' for t in a.get("tableOfContents", []))
    toc = f'<nav class="toc"><h3>In this guide</h3><ul>{toc_items}</ul></nav>' if toc_items else ""

    # split FAQ section out of the markdown for accordion rendering
    content = a["content"]
    faq_html = ""
    m = re.search(r"\n## (Frequently Asked Questions)\s*\n", content)
    if m:
        faq_md = content[m.end():]
        content = content[:m.start()]
        faq_id = toc_map.get("Frequently Asked Questions", "frequently-asked-questions")
        faq_html = f'<h2 id="{esc(faq_id)}">Frequently Asked Questions</h2>' + render_faq(faq_md)
    content_html = md(content, toc_map=toc_map, product_renderer=product_card)
    content_html += generated_comparison(a)
    content_html += faq_html

    cat = CATEGORIES.get(a["categorySlug"])
    cic = cat.get("iconName", "book-open") if cat else "book-open"
    # verdict box: picks at a glance
    vb_rows = ""
    for pid in a.get("productIds", []):
        p = PRODUCTS.get(pid)
        if not p:
            continue
        vb_rows += (f'<div class="vb-row">{badge_html(p.get("awardBadge", "Pick"))}'
                    f'<span class="vb-name">{esc(p["name"])}</span>'
                    f'<span class="rating-line">{star_icon()} {p["rating"]:g} / 5</span>'
                    f'<a class="read-link vb-link" href="#pick-{esc(pid)}">See the pick {icon("arrow-right")}</a></div>')
    verdict_box = (f'<div class="verdict-box"><div class="vb-head">{icon("shield-check")} Our picks at a glance</div>'
                   f'{vb_rows}</div>') if vb_rows else ""
    # sidebar quick picks
    qp = ""
    for pid in a.get("productIds", []):
        p = PRODUCTS.get(pid)
        if not p:
            continue
        qp += (f'<div class="qp-item"><div class="qp-top">{badge_html(p.get("awardBadge", "Pick"))}'
               f'<span class="rating-line" style="color:#fff">{star_icon()} {p["rating"]:g} / 5</span></div>'
               f'<div class="qp-name">{esc(p["name"])}</div>'
               f'<a class="qp-btn" href="#pick-{esc(pid)}">See the Pick</a></div>')
    kofi_url = S.get("kofiUrl") or "/supporters/"
    sidebar = f"""<aside class="article-side">
<div class="side-widget dark"><div class="sw-head">{icon("shield-check")}<h3>Quick Picks</h3></div>
<div class="sw-body">{qp}</div></div>
<div class="side-widget"><div class="sw-head">{icon("coffee")}<h3>Support the Research</h3></div>
<div class="sw-body"><p>NormanPicks is reader-supported. Support buys products for hands-on testing — and it never influences a recommendation. Ever.</p>
<a class="btn green" href="{esc(kofi_url)}" rel="noopener">Support on Ko-fi</a></div></div>
</aside>"""
    body = f"""<div class="crumb-bar"><div class="wrap"><a href="/">Home</a><span>/</span><a href="/categories/{esc(a['categorySlug'])}/">{esc(a['category'])}</a><span>/</span><span class="cur">{esc(a['title'])}</span></div></div>
<header class="article-head">
<div class="chip-row"><span class="chip">{esc(a['category'])}</span><span class="chip outline">{icon("shield-check")} Research-Based Guide</span></div>
<h1>{esc(a['title'])}</h1>
<p class="subtitle">{esc(a['subtitle'])}</p>
<div class="meta-bar">
<div class="who"><span class="avatar-plate">{esc(initials(a['author']))}</span><div><b>{esc(a['author'])}</b><span>Research-Based Buying Guides</span></div></div>
<div class="when"><span>{icon("calendar")} Updated {fmt_date(a['updatedAt'])}</span><span>{icon("clock")} {a['readTimeMinutes']} min read</span></div>
</div>
</header>
<div class="article-hero">{plate("icon", "", a['category'], icon_name=cic, ratio="ratio-16x9")}</div>
<div class="article-layout" style="margin-top:28px">
<main class="article-main">
<div class="disclosure">{esc(S['affiliateDisclosure'])}</div>
{toc}
{verdict_box}
<div class="article-body">
{content_html}
</div>
</main>
{sidebar}
</div>"""
    write(f"reviews/{a['slug']}/index.html",
          page(a["seoTitle"], a["seoDescription"], f"/reviews/{a['slug']}/", body,
               draft=(a["status"] == "draft")))


def build_deals(shown_deals, shown_articles):
    if shown_deals:
        cards = '<div class="grid grid-3">' + "".join(deal_card(d, shown_articles) for d in shown_deals) + "</div>"
    else:
        cards = ('<div class="empty-state">' + icon("flame", "ic ic-32") +
                 '<strong>No verified deals right now.</strong>'
                 '<p>We only list a deal once its price has been checked. This page fills '
                 'when a real price drop is verified — and empties when it ends.</p></div>')
    has_draft = any(d["status"] == "draft" for d in shown_deals)
    body = f"""{band_head("NormanPicks Deal Tracker", "Deals & Price Drops",
               "Price drops on products from our guides, checked against the retailer's own listing before they appear here. Prices change fast; the retailer's price always wins.",
               chip=icon("flame") + " Checked Price Tracker")}
<div class="wrap"><section class="block" style="border-bottom:none">{cards}</section></div>"""
    write("deals/index.html",
          page(f"Deals | {S['siteName']}",
               "Checked price drops on products from NormanPicks guides.",
               "/deals/", body, draft=has_draft))


def build_brands():
    cards = ""
    for b in DATA["brands"]:
        cards += f"""<div class="brand-plate">
<div class="bp-mark">{esc(b['name'])}<span>.</span></div>
<h3>{esc(b['name'])}</h3>
<p class="brand-meta">{esc(b['country'])} &middot; Founded {b['foundedYear']}</p>
<p>{esc(b['description'])}</p>
<p style="margin:0"><a href="{esc(b['website'])}" rel="noopener" target="_blank">Visit website {icon("arrow-right")}</a></p></div>"""
    body = f"""<div class="wrap">
<div class="page-head"><span class="eyebrow"><b>Coverage</b><span class="dot">&bull;</span>Editorial, Never Paid</span>
<h1 style="margin-top:.3em">Brands We Cover</h1>
<p style="color:var(--muted);max-width:640px">The makers behind the products in our guides. Coverage is editorial: a brand cannot pay to be listed, and listing is not an endorsement of everything a brand sells.</p></div>
<section class="block" style="border-bottom:none;padding-top:24px"><div class="brand-grid">{cards}</div></section>
</div>"""
    write("brands/index.html",
          page(f"Brands We Cover | {S['siteName']}",
               "The brands behind the products in NormanPicks guides.",
               "/brands/", body))


def build_supporters():
    p = DATA["pages"]["supporters"]
    content_html = md(p["body"])
    kofi = ""
    if S.get("kofiUrl"):
        kofi = f'<p><a class="btn green" href="{esc(S["kofiUrl"])}" rel="noopener" target="_blank">Support on Ko-fi</a></p>'
    if DATA["supporters"]:
        wall_items = "".join(f"<li>{esc(x['name'])}</li>" for x in DATA["supporters"])
        wall = f'<div class="wall"><h3>Supporter wall</h3><ul>{wall_items}</ul></div>'
    else:
        wall = ('<div class="wall"><h3>Supporter wall</h3>'
                '<p style="color:var(--muted)">No supporters yet. The wall is ready — the first '
                'name here will be the first person who helped buy a product for hands-on testing.</p></div>')
    body = f"""<div class="wrap narrow">
<div class="page-head"><h1>{esc(p['title'])}</h1></div>
<div class="page-body article-body">
{content_html}
<p class="support-line">Support never influences our recommendations. Ever.</p>
{kofi}
{wall}
</div></div>"""
    write("supporters/index.html", page(f"{p['title']} | {S['siteName']}", p["seoDescription"],
                                        "/supporters/", body))


def build_policy(slug):
    p = DATA["pages"][slug]
    extra = ""
    if slug == "contact" and S.get("contactEmail"):
        extra = f'<p>You can also email us at <a href="mailto:{esc(S["contactEmail"])}">{esc(S["contactEmail"])}</a>.</p>'
    body = f"""<div class="wrap narrow">
<div class="page-head"><h1>{esc(p['title'])}</h1></div>
<div class="page-body article-body">
{md(p['body'])}
{extra}
</div></div>"""
    write(f"{slug}/index.html", page(f"{p['title']} | {S['siteName']}", p["seoDescription"],
                                     f"/{slug}/", body))


def build_go(affiliates):
    for a in affiliates:
        if a.get("status") != "active" or not a.get("url"):
            continue
        url = esc(a["url"])
        body = f"""<div class="wrap narrow"><div class="notfound">
<h1 style="font-size:2rem">One moment…</h1>
<p>You are being redirected to the retailer. If nothing happens, <a href="{url}" rel="sponsored nofollow noopener" target="_blank">continue to the retailer</a>.</p>
<p class="deal-meta">This is an affiliate link; NormanPicks may earn a commission at no extra cost to you.</p>
</div></div>"""
        doc = page(f"Redirecting… | {S['siteName']}", "Affiliate redirect.", f"/go/{a['slug']}/",
                   body, noindex=True)
        doc = doc.replace("</head>", f'<meta http-equiv="refresh" content="0; url={url}">\n</head>')
        write(f"go/{a['slug']}/index.html", doc)


def build_sitemap(published_articles):
    urls = ["/", "/categories/", "/deals/", "/brands/", "/supporters/"]
    urls += [f"/categories/{c['slug']}/" for c in DATA["categories"]]
    urls += [f"/{slug}/" for slug in
             ["how-we-review", "editorial-policy", "affiliate-disclosure", "about",
              "privacy-policy", "terms", "contact"]]
    urls += [f"/reviews/{a['slug']}/" for a in published_articles]
    items = "".join(f"  <url><loc>{BASE}{u}</loc></url>\n" for u in urls)
    write("sitemap.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n'
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + items + "</urlset>\n")
    write("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {BASE}/sitemap.xml\n")


def build_404():
    body = """<div class="wrap"><div class="notfound">
<h1>404</h1>
<p>This page does not exist — or it has not been published yet.</p>
<p><a class="btn" href="/">Back to the homepage</a></p>
</div></div>"""
    write("404.html", page(f"Page Not Found | {S['siteName']}",
                           "The page you requested could not be found.", "/404.html",
                           body, noindex=True))


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    with open(os.path.join(ROOT, "build", "style.css"), encoding="utf-8") as f:
        css = f.read()
    with open(os.path.join(OUT, "style.css"), "w", encoding="utf-8") as f:
        f.write(css)

    # Admin dashboard (single self-contained page, copied through verbatim).
    # It carries its own noindex meta and is never added to the sitemap.
    dash_src = os.path.join(ROOT, "build", "dashboard.html")
    if os.path.isfile(dash_src):
        with open(dash_src, encoding="utf-8") as f:
            dash = f.read()
        write("uramon/index.html", dash)

    published = [a for a in DATA["articles"] if a["status"] == "published"]
    shown_articles = [a for a in DATA["articles"] if visible(a)]
    shown_deals = [d for d in DATA["deals"] if visible(d)]

    build_home(published, shown_articles)
    build_categories_index()
    for c in DATA["categories"]:
        build_category(c, shown_articles)
    for a in shown_articles:
        build_article(a)
    build_deals(shown_deals, shown_articles)
    build_brands()
    build_supporters()
    for slug in ["how-we-review", "editorial-policy", "affiliate-disclosure", "about",
                 "privacy-policy", "terms", "contact"]:
        build_policy(slug)
    build_go(DATA["affiliates"])
    build_sitemap(published)
    build_404()
    mode = "PREVIEW (drafts rendered with banner)" if PREVIEW else "default (published only)"
    print(f"Built {os.path.relpath(OUT, ROOT)}/ — {mode}: "
          f"{len(shown_articles)} article page(s), {len(shown_deals)} deal(s) shown, "
          f"{len(DATA['categories'])} categories.")


if __name__ == "__main__":
    sys.exit(main())
