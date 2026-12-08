#!/usr/bin/env python3
"""NormanPicks static generator — Python stdlib only.

Reads ../data.json (single source of truth) and builds a truly multi-page
static site whose presentation is aligned to the REAL Wirecutter's design
language (observed live at phone width, 2026-12-08): white ground,
near-black ink, bold sans headlines, serif body text, borderless ruled
rows, rounded corners, plain-text pick badges, and one accent — deal
crimson #B02A21, Wirecutter's accent. All content stays honest:
no fake prices, authors, lab claims or photos; price/buy areas render
only when real retailer data exists.

  python3 build/generate.py            -> deploy/          (published only)
  PREVIEW=1 python3 build/generate.py  -> deploy-preview/  (also renders
                                          drafts, each with a DRAFT banner)

No external assets, no trackers. Two tiny inline scripts (mobile menu +
the "Ask Norman" finder, a client-side search over a generated index).
"""
import html
import json
import os
import re
import shutil
import sys
import urllib.parse
from datetime import date, datetime, timezone
from email.utils import format_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.environ.get("PREVIEW") == "1"
OUT = os.path.join(ROOT, "deploy-preview" if PREVIEW else "deploy")

with open(os.path.join(ROOT, "data.json"), encoding="utf-8") as f:
    DATA = json.load(f)

S = DATA["settings"]
BASE = S["baseUrl"].rstrip("/")
PRODUCTS = {p["id"]: p for p in DATA["products"]}
CATEGORIES = {c["slug"]: c for c in DATA["categories"]}
SEARCH_INDEX = []  # filled by build_search_index() in main()

DRAFT_BANNER = ('<div class="draft-banner">Draft &mdash; Not Published &mdash; '
                'preview build only</div>')


def esc(x):
    return html.escape(str(x), quote=True)


def money(v):
    return "$" + format(float(v), ",.2f")


def money0(v):
    """Whole-dollar formatting when the amount is integral ($348, not $348.00)."""
    f = float(v)
    if f == int(f):
        return "$" + format(int(f), ",")
    return money(f)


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
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "facebook": '<path d="M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3z"/>',
    "twitter": '<path d="M22 4s-.7 2.1-2 3.4c1.6 10-9.4 17.3-18 11.6 2.2.1 4.4-.6 6-2C3 15.5.5 9.6 3 5c2.2 2.6 5.6 4.1 9 4-.9-4.2 4-6.6 7-3.8 1.1 0 3-1.2 3-1.2z"/>',
    "mail": '<rect x="2.5" y="5" width="19" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "moon": '<path d="M20.5 14.5A8.5 8.5 0 1 1 9.5 3.5a7 7 0 0 0 11 11Z"/>',
    "printer": '<path d="M6 9V3h12v6"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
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


def plate(kind, label, sub="", icon_name=None, ratio="ratio-16x10", cls="", icon_bound=None):
    """Designed image slot in Wirecutter's image areas — rounded, no
    external photos, no fake product imagery. icon_bound (px) is applied
    as an INLINE STYLE on .plate-ic so the bound cannot be lost to
    stylesheet cascade changes (structural fix for the featured icon)."""
    if kind == "brand":
        inner = f'<span class="plate-brand">{esc(label)}<span>.</span></span>'
    elif icon_name:
        style = ""
        if icon_bound:
            b = int(icon_bound)
            style = f' style="width:{b}px;height:{b}px;max-width:{b}px;max-height:{b}px"'
        inner = f'<span class="plate-ic"{style}>{icon(icon_name, "ic")}</span>'
    else:
        inner = f'<span class="plate-brand">{esc(label)}<span>.</span></span>'
    chip = f'<span class="plate-chip">{esc(sub)}</span>' if sub else ""
    extra = f' {cls}' if cls else ""
    return f'<div class="plate {ratio}{extra}" aria-hidden="true">{inner}{chip}</div>'


# ---------------------------------------------------------------- markdown
def inline(text):
    t = esc(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<!\w)\*(.+?)\*(?!\w)", r"<em>\1</em>", t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"!\[([^\]]*)\]\((https?://[^)]+|/[^)]+)\)",
               r'<img src="\2" alt="\1" loading="lazy">', t)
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


def parse_faq(faq_md):
    """Parse FAQ markdown into [(question, [paragraph, ...]), ...]."""
    blocks = re.split(r"\n\s*\n", faq_md.strip())
    items = []
    q, paras = None, []
    def flush():
        if q is not None:
            items.append((q, paras))
    for block in blocks:
        b = block.strip()
        if b.startswith("### "):
            flush()
            q, paras = b[4:].strip(), []
        elif q is not None and b:
            paras.append(" ".join(ln.strip() for ln in b.split("\n")))
    flush()
    return items


def render_faq(faq_md):
    """Render the FAQ markdown section as native <details> accordions."""
    items = []
    for q, paras in parse_faq(faq_md):
        body = "".join(f"<p>{inline(p)}</p>" for p in paras)
        items.append(f'<details class="faq-item"><summary>{inline(q)}</summary>'
                     f'<div class="faq-body">{body}</div></details>')
    return "\n".join(items)


# ---------------------------------------------------------------- chrome
def nav_links():
    """Mobile-menu links: the four lead categories come from data.json
    (dashboard-editable), the structural links are fixed."""
    cats = [(esc(c["name"]), f"/categories/{c['slug']}/") for c in DATA["categories"][:4]]
    return ([("Home", "/"), ("Categories", "/categories/")] + cats +
            [("Deals", "/deals/"), ("Brands", "/brands/"),
             ("How We Review", "/how-we-review/"), ("Support", "/supporters/")])


def _scripts():
    """The site's only JS: mobile drawer + the 'Ask Norman' finder.
    Without JS the finder form simply submits to /categories/."""
    js = """<script>
(function(){
var tt=document.getElementById('themeToggle');
if(tt){var syncT=function(){tt.setAttribute('aria-pressed',document.documentElement.getAttribute('data-theme')==='dark'?'true':'false');};syncT();tt.addEventListener('click',function(){var cur=document.documentElement.getAttribute('data-theme')==='dark'?'light':'dark';document.documentElement.setAttribute('data-theme',cur);try{localStorage.setItem('np-theme',cur);}catch(e){}syncT();});}
var mpb=document.getElementById('mobilePickBar'),mpc=document.getElementById('mobilePickClose');
if(mpb&&mpc){try{if(sessionStorage.getItem('np-mpb-closed')==='1'){mpb.style.display='none';}}catch(e){}mpc.addEventListener('click',function(){mpb.style.display='none';try{sessionStorage.setItem('np-mpb-closed','1');}catch(e){}});}
var b=document.getElementById('menuBtn'),m=document.getElementById('mobileMenu');
if(b&&m){b.addEventListener('click',function(){var o=m.classList.toggle('open');b.setAttribute('aria-expanded',o?'true':'false');});}
var form=document.getElementById('finderForm'),inp=document.getElementById('finderInput'),box=document.getElementById('finderResults');
if(!form||!inp||!box)return;
var IDX=__INDEX__;
function escHtml(s){return s.replace(/&/g,'&amp;').replace(/</g,'&lt;');}
function render(){
  var q=inp.value.trim().toLowerCase();
  if(q.length<2){box.hidden=true;box.innerHTML='';return;}
  var words=q.split(/\\s+/);
  var hits=IDX.filter(function(e){
    var h=(e.t+' '+(e.kw||'')).toLowerCase();
    if(h.indexOf(q)>-1)return true;
    return words.every(function(w){return h.indexOf(w)>-1;});
  }).slice(0,8);
  if(!hits.length){
    box.innerHTML='<a class="fr-row" href="/categories/"><span class="fr-title">No matches — browse all categories</span><span class="fr-kind">Index</span></a>';
    box.hidden=false;return;
  }
  box.innerHTML=hits.map(function(e){return '<a class="fr-row" href="'+e.u+'"><span class="fr-title">'+escHtml(e.t)+'</span><span class="fr-kind">'+escHtml(e.k)+'</span></a>';}).join('');
  box.hidden=false;
}
inp.addEventListener('input',render);
inp.addEventListener('focus',render);
document.addEventListener('click',function(e){if(!form.contains(e.target)){box.hidden=true;}});
inp.addEventListener('keydown',function(e){if(e.key==='Escape'){box.hidden=true;}});
form.addEventListener('submit',function(e){var first=box.querySelector('a');if(first&&!box.hidden){e.preventDefault();window.location.href=first.getAttribute('href');}});
})();
</script>"""
    return js.replace("__INDEX__", json.dumps(SEARCH_INDEX))


def build_search_index(shown_articles):
    """Finder index: only pages that actually exist in this build —
    published guides (plus drafts in preview), their products, and all
    categories and static pages."""
    idx = []
    by_id = {}
    for a in shown_articles:
        idx.append({"t": a["title"], "u": f"/reviews/{a['slug']}/", "k": "Guide",
                    "kw": " ".join([a.get("category", ""), a.get("subcategory", "")]
                                   + list(a.get("keywords", [])))})
        by_id[a["id"]] = a
    art_by_product = {}
    for a in shown_articles:
        for pid in a.get("productIds", []):
            art_by_product.setdefault(pid, a)
    for p in DATA["products"]:
        a = art_by_product.get(p["id"])
        if a:
            idx.append({"t": p["name"], "u": f"/reviews/{a['slug']}/#pick-{p['id']}",
                        "k": "Product", "kw": p.get("brand", "")})
    for c in DATA["categories"]:
        idx.append({"t": c["name"], "u": f"/categories/{c['slug']}/", "k": "Category",
                    "kw": " ".join(c.get("subcategories", []))})
    idx.append({"t": "All Categories", "u": "/categories/", "k": "Index"})
    idx.append({"t": "Deals & Price Drops", "u": "/deals/", "k": "Deals"})
    idx.append({"t": "Brands We Cover", "u": "/brands/", "k": "Brands"})
    idx.append({"t": "How We Review", "u": "/how-we-review/", "k": "About"})
    idx.append({"t": "Support the Research", "u": "/supporters/", "k": "About"})
    return idx


def page(title, desc, path, body, draft=False, noindex=False, head_extra="", og_image="", og_type="website", with_canonical=True):
    canonical = BASE + path
    robots = '<meta name="robots" content="noindex">' if (noindex or PREVIEW) else ""
    today = date.today()
    mnav = "".join(f'<a href="{href}">{label}</a>' for label, href in nav_links())
    head = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#141517" media="(prefers-color-scheme: dark)">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<script>(function(){{try{{var t=localStorage.getItem('np-theme');if(!t){{t=window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';}}document.documentElement.setAttribute('data-theme',t);}}catch(e){{document.documentElement.setAttribute('data-theme','light');}}}})();</script>
<link rel="alternate" type="application/rss+xml" title="{esc(S['siteName'])} Guides" href="/feed.xml">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
{('<link rel="canonical" href="' + esc(canonical) + '">') if with_canonical else ""}
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:type" content="{esc(og_type)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:site_name" content="{esc(S['siteName'])}">
{('<meta property="og:image" content="' + esc(og_image) + '">') if og_image else ""}
<meta name="twitter:card" content="{'summary_large_image' if og_image else 'summary'}">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
{('<meta name="twitter:image" content="' + esc(og_image) + '">') if og_image else ""}
{head_extra}
{robots}
<link rel="stylesheet" href="/style.css">
</head>
<body>
"""
    header = f"""<header class="site-header">
<div class="masthead"><div class="wrap">
<div class="mast-left"><button class="menu-btn" id="menuBtn" aria-label="Open menu" aria-expanded="false">{icon("menu")}</button></div>
<a class="wordmark" href="/">{wordmark()}</a>
<div class="mast-right"><button class="theme-toggle" id="themeToggle" aria-label="Toggle dark mode" aria-pressed="false">{icon("sun", "ic ic-sun")}{icon("moon", "ic ic-moon")}</button><a class="btn small" href="/deals/">Deals</a></div>
</div></div>
<div class="mobile-menu" id="mobileMenu"><div class="wrap">{mnav}</div></div>
</header>
<div class="finder-zone"><div class="wrap">
<form class="finder" id="finderForm" action="/categories/" method="get" role="search">
{icon("search")}
<input id="finderInput" type="search" name="q" autocomplete="off"
  placeholder="Ask Norman — search guides and products"
  aria-label="Search guides, products and categories">
<div class="finder-results" id="finderResults" hidden></div>
</form>
</div></div>
<div class="wrap"><p class="disclosure-line">We research everything we recommend. When you buy through links on our site, we may earn a commission. <a href="/affiliate-disclosure/">Learn more</a></p></div>
"""
    footer = f"""<footer class="site-footer">
<div class="footer-main"><div class="wrap">
<div class="footer-brand">
<a class="wordmark" href="/">{wordmark()}</a>
<p class="footer-desc">{esc(S['siteName'])} is an independent, reader-supported buying guide — we research the published record, show our work, and never let a sponsor move a pick.</p>
</div>
<div class="footer-trust">
<span class="ft-item">{icon("shield-check")}<span><b>Research-based &amp; independent</b><span class="ft-tail"> — every score states its basis</span></span></span>
<span class="ft-item">{icon("book-open")}<span><b>No lab claims</b><span class="ft-tail"> — we never present research as hands-on measurement</span></span></span>
<span class="ft-item">{icon("award")}<span><b>Reader supported</b><span class="ft-tail"> — support never influences a recommendation</span></span></span>
</div>
<div class="footer-cols">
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
</div>
</div></div>
<div class="footer-bottom"><div class="wrap">
<p>&copy; {today.year} {esc(S['siteName'])}. All rights reserved.</p>
<p>{esc(S['affiliateDisclosure'])} <a href="/affiliate-disclosure/">Full disclosure</a></p>
</div></div>
</footer>
{_scripts()}
</body>
</html>
"""
    return head + header + (DRAFT_BANNER if draft else "") + body + footer


def wordmark():
    """Header/footer wordmark driven by settings.siteName (the styled
    two-tone split is kept for the default name)."""
    n = S["siteName"]
    if n == "NormanPicks":
        return "Norman<span>Picks</span>"
    return esc(n)


def write(rel, content):
    dest = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8") as f:
        f.write(content)


# ---------------------------------------------------------------- pieces
def badge_html(text):
    """Wirecutter-style pick badge: plain small grey sans text — no chip,
    no banner, no fill."""
    return f'<span class="pick-badge">{esc(text)}</span>'


def product_image(p):
    """A product image renders only when it is a real, owned/licensed
    image (dashboard media library path or a direct URL). Stock-photo
    placeholder URLs stored in the sample data never render."""
    img = (p.get("image") or "").strip()
    if not img or "images.unsplash.com" in img:
        return ""
    return img


def product_card(pid):
    """A pick section, Wirecutter-style: borderless, full-width plate,
    plain-text badge, 'Why we like it' / 'Flaws but not dealbreakers',
    quiet research scores with their basis, and a price link only when a
    retailer URL actually exists in the data."""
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
        scores_block = (f'<div class="scores"><h4>Research scores</h4>{scores}'
                        f'<p class="scores-note">Research scores are editorial scores based on published '
                        f'specifications, manufacturer data and verified owner feedback — not hands-on '
                        f'measurements. See <a href="/how-we-review/">How We Review</a>.</p></div>')
    specs = "".join(
        f'<div class="spec-row"><dt>{esc(s["name"])}</dt><dd>{esc(s["value"])}</dd></div>'
        for s in p["specs"])
    specs_block = f'<div class="specs"><h4>Specifications</h4><dl>{specs}</dl></div>' if specs else ""
    prices = ""
    live_retailers = [r for r in p.get("retailers", [])
                      if r.get("url") and r.get("inStock", True)]
    def rel_of(r):
        return ("sponsored nofollow noopener" if r.get("isAffiliate", True)
                else "nofollow noopener")
    def price_line(r):
        was = ""
        if r.get("originalPrice") and float(r["originalPrice"]) > float(r["price"]):
            was = f' <s class="was-price">{money0(r["originalPrice"])}</s>'
        return (f'<p class="pick-price"><a href="{esc(r["url"])}" rel="{rel_of(r)}" '
                f'target="_blank">{money0(r["price"])} from {esc(r["storeName"])} &rarr;</a>{was}</p>')
    if live_retailers:
        prices = "".join(price_line(r) for r in live_retailers)
        r0 = live_retailers[0]
        prices += (f'<p><a class="btn accent buy-btn" href="{esc(r0["url"])}" '
                   f'rel="{rel_of(r0)}" target="_blank">'
                   f'Check price at {esc(r0["storeName"])} — {money0(r0["price"])}</a></p>')
        if p.get("priceCheckedAt"):
            prices += (f'<p class="price-checked">Prices last checked '
                       f'{fmt_date(p["priceCheckedAt"])}.</p>')
    pimg = product_image(p)
    if pimg:
        plate_html = (f'<div class="pick-plate"><img class="pick-photo" src="{esc(pimg)}" '
                      f'alt="{esc(p["name"])}" loading="lazy"></div>')
    else:
        plate_html = (f'<div class="pick-plate">'
                      f'{plate("brand", initials(p["brand"]), f"Model {p["model"]}", ratio="ratio-16x9")}</div>')
    return f"""<article class="pick" id="pick-{esc(p['id'])}">
{plate_html}
{badge_html(p.get('awardBadge', 'Pick'))}
<h3 class="pick-name">{esc(p['name'])}</h3>
<p class="pick-summary">{esc(p['summary'])}</p>
{prices}
{scores_block}
<div class="pick-lists">
<div class="pros"><h4>Why we like it</h4><ul>{pros}</ul></div>
<div class="cons"><h4>Flaws but not dealbreakers</h4><ul>{cons}</ul></div>
</div>
{specs_block}
<p class="pick-verdict"><strong>Our verdict</strong>{esc(p['verdict'])}</p>
</article>"""


def guide_card(a):
    """A borderless, ruled guide row (Wirecutter's list style)."""
    cat = CATEGORIES.get(a["categorySlug"])
    ic = cat.get("iconName", "book-open") if cat else "book-open"
    draft_tag = state_tag(a)
    return f"""<article class="guide-row">
<a class="gr-plate" href="/reviews/{esc(a['slug'])}/">{plate("icon", "", a['category'], icon_name=ic, ratio="ratio-4x3")}</a>
<div class="gr-body">
<p class="gr-meta">{esc(a['category'])} &middot; Updated {fmt_date(last_updated(a))} &middot; {a['readTimeMinutes']} min read{draft_tag}</p>
<h3><a href="/reviews/{esc(a['slug'])}/">{esc(a['title'])}</a></h3>
<p class="gr-excerpt">{esc(a['excerpt'])}</p>
<a class="gr-more" href="/reviews/{esc(a['slug'])}/">Read the guide &rarr;</a>
</div>
</article>"""


def article_for_product(pid, shown_articles):
    for a in shown_articles:
        if pid in a.get("productIds", []):
            return a
    return None


def deal_product(d):
    """The product a deal belongs to. An explicit productId (stored by
    the dashboard deal editor) wins; then the legacy id convention
    (deal-x -> prod-x); if that misses (ids drift), fall back to the
    strongest name-token overlap with the deal's productName."""
    if d.get("productId") and d["productId"] in PRODUCTS:
        return PRODUCTS[d["productId"]]
    pid = "prod-" + d["id"].replace("deal-", "", 1)
    if pid in PRODUCTS:
        return PRODUCTS[pid]
    name = (d.get("productName") or "").lower()
    toks = set(re.findall(r"[a-z0-9]+", name))
    best, best_ov = None, 0
    for p in PRODUCTS.values():
        ov = len(toks & set(re.findall(r"[a-z0-9]+", p["name"].lower())))
        if ov > best_ov:
            best, best_ov = p, ov
    return best if best_ov >= 3 else None


def deal_card(d, shown_articles):
    draft_tag = state_tag(d)
    badge = "Staff Pick" if d.get("staffPick") else d["category"]
    low = ' <span class="low-tag">Historical low</span>' if d.get("isHistoricalLow") else ""
    dp = deal_product(d)
    pid = dp["id"] if dp else ""
    art = article_for_product(pid, shown_articles) if pid else None
    heading = d.get("title") or d["productName"]
    if art:
        name = (f'<a href="/reviews/{esc(art["slug"])}/#pick-{esc(pid)}">'
                f'{esc(heading)}</a>')
    else:
        name = f'<span class="deal-name-plain">{esc(heading)}</span>'
    save_amt = float(d["originalPrice"]) - float(d["salePrice"])
    save = ""
    if save_amt > 0:
        pct = round(save_amt / float(d["originalPrice"]) * 100) if float(d["originalPrice"]) else 0
        save = f'<span class="save">Save {money0(round(save_amt))} ({pct}%)</span>' if pct else f'<span class="save">Save {money0(round(save_amt))}</span>'
    cta = ""
    aff = next((x for x in DATA["affiliates"]
                if x.get("slug") == d.get("affiliateSlug") and x.get("status") == "active"
                and x.get("url") and x.get("healthStatus") != "broken"), None)
    if aff:
        cta = (f'<a class="deal-cta" href="/go/{esc(aff["slug"])}/" rel="sponsored nofollow noopener">'
               f'See this deal at {esc(d["store"])} &rarr;</a>')
    elif art:
        cta = (f'<a class="deal-cta" href="/reviews/{esc(art["slug"])}/">'
               f'From our {esc(d["category"])} guide &rarr;</a>')
    return f"""<article class="deal-card">
{plate("brand", initials(d['brand']), d['brand'], ratio="ratio-4x3")}
<span class="deal-badge">{esc(badge)}{low}</span>
<h3>{name}</h3>
<p class="dc-desc">{esc(d['description'])}</p>
<div>{draft_tag}</div>
<div class="dc-foot">
<div class="price-row"><span class="now">{money0(d['salePrice'])}</span><span class="was">{money0(d['originalPrice'])}</span>{save}</div>
{cta}
<p class="deal-meta">{esc(d['store'])} &middot; {esc(d['category'])} &middot; Price recorded {fmt_date(d['verifiedAt'])}</p>
</div>
</article>"""


def visible(item):
    # published shows in both builds; researching / in-review / draft /
    # scheduled show ONLY in the preview build.
    return item["status"] == "published" or PREVIEW


STATE_LABELS = {"researching": "Researching", "in-review": "In Review",
                "draft": "Draft", "scheduled": "Scheduled"}


def state_tag(item):
    """State tag for any non-published item shown in preview (extends the
    old draft-only tag). Scheduled items show their publishAt date."""
    st = item.get("status")
    if not st or st == "published":
        return ""
    label = STATE_LABELS.get(st, st.replace("-", " ").title())
    if st == "scheduled" and item.get("publishAt"):
        label = f"Scheduled — {fmt_date(item['publishAt'])}"
    return f' <span class="draft-tag state-tag">{esc(label)}</span>'


def last_updated(a):
    dates = [u.get("date", "") for u in a.get("updates", []) if u.get("date")]
    return max(dates) if dates else a.get("updatedAt", "")


def score_strip(p):
    """C1: compact research-score strip — up to 3 mini labelled bars."""
    scores = p.get("researchScores", [])[:3]
    if not scores:
        return ""
    rows = ""
    for sc in scores:
        pct = max(0.0, min(100.0, float(sc["score"]) / float(sc["maxScore"]) * 100))
        rows += (f'<span class="mini-score"><span class="ms-label">{esc(sc["category"])}</span>'
                 f'<span class="mini-track"><span class="mini-fill" style="display:block;width:{pct:.0f}%"></span></span>'
                 f'<span class="ms-val">{sc["score"]:g} / {sc["maxScore"]:g}</span></span>')
    return f'<span class="glance-scores">{rows}</span>' 


# ---------------------------------------------------------------- pages
def cat_state_text(c):
    published_n = sum(1 for a in DATA["articles"]
                      if a["categorySlug"] == c["slug"] and a["status"] == "published")
    wip_n = sum(1 for a in DATA["articles"]
                if a["categorySlug"] == c["slug"] and a["status"] != "published")
    if published_n:
        return f"{published_n} published {'guide' if published_n == 1 else 'guides'}"
    if PREVIEW and wip_n:
        return f"In research — {wip_n} unpublished {'guide' if wip_n == 1 else 'guides'} (preview)"
    return "In research"


def build_home(published, shown_articles):
    # --- hero icon strip: first 8 categories as compact icon cells
    art_cells = "".join(
        f'<a href="/categories/{esc(c["slug"])}/">{icon(c.get("iconName", "book-open"))}{esc(c["name"])}</a>'
        for c in DATA["categories"][:8])
    # --- featured guide slot
    feat = (next((a for a in published if a.get("featured")), None)
            or next((a for a in shown_articles if a.get("featured")), None)
            or (published[0] if published else (shown_articles[0] if shown_articles else None)))
    if feat:
        fcat = CATEGORIES.get(feat["categorySlug"])
        fic = fcat.get("iconName", "book-open") if fcat else "book-open"
        draft_tag = state_tag(feat)
        featured = f"""<section class="featured"><div class="wrap"><div class="featured-grid">
<a href="/reviews/{esc(feat['slug'])}/">{plate("icon", "", "Lead Guide", icon_name=fic, ratio="ratio-4x3", icon_bound=64)}</a>
<div class="featured-copy">
<div class="meta-row"><span class="eyebrow"><b>{esc(feat['category'])}</b><span class="dot">&bull;</span>{feat['readTimeMinutes']} min read</span>{draft_tag}</div>
<h2><a href="/reviews/{esc(feat['slug'])}/">{esc(feat['title'])}</a></h2>
<p class="excerpt">{esc(feat['excerpt'])}</p>
<div class="byline-strip"><div class="who"><b>By {esc(feat['author'])}</b><span>Research-Based Buying Guides</span></div>
<a class="btn" href="/reviews/{esc(feat['slug'])}/">Read the guide</a></div>
</div></div></div></section>"""
    else:
        featured = f"""<section class="featured"><div class="wrap"><div class="featured-grid">
{plate("icon", "", "Featured Guide", icon_name="shield-check", ratio="ratio-4x3", cls="plate-empty", icon_bound=64)}
<div class="featured-copy">
<div class="meta-row"><span class="eyebrow"><b>Featured Guide</b><span class="dot">&bull;</span>In Research</span></div>
<h2>Nothing featured yet.</h2>
<p class="excerpt">This spot is earned, not filled — it stays empty until a finished guide deserves it.</p>
<div class="byline-strip"><div class="who"><b>{esc(S['siteName'])} Research Team</b><span>Published Record First, Always</span></div>
<a class="btn" href="/how-we-review/">How we review</a></div>
</div></div></div></section>"""
    # --- the latest
    if shown_articles:
        latest = ('<div class="guide-list">'
                  + "".join(guide_card(a) for a in shown_articles[:5]) + "</div>")
    else:
        latest = ('<div class="empty-state">' + icon("book-open", "ic ic-32") +
                  '<strong>No guides published yet.</strong>'
                  '<p>Our first guides are in research now. Nothing appears here until it is '
                  'researched, checked and ready.</p></div>')
    # --- daily deals strip
    shown_deals = [d for d in DATA["deals"] if visible(d)]
    if shown_deals:
        deals_html = ('<div class="grid grid-3">'
                      + "".join(deal_card(d, shown_articles) for d in shown_deals[:3]) + "</div>")
    else:
        deals_html = f"""<div class="deals-note"><div>
<h3>Checked price drops on products from our guides</h3>
<p>We only list a deal once its price has been checked against the retailer's own listing. No checked drops right now — this section fills the moment a real one is verified.</p>
</div><a class="btn" href="/deals/">Explore deals</a></div>"""
    # --- category sections (Wirecutter homepage pattern)
    cat_sections = ""
    for c in DATA["categories"]:
        subs = " &middot; ".join(
            f'<a href="/categories/{esc(c["slug"])}/">{esc(x)}</a>' for x in c["subcategories"][:5])
        cat_sections += f"""<div class="cat-section">
<h3><a href="/categories/{esc(c['slug'])}/">{esc(c['name'])}</a></h3>
<p class="cs-desc">{esc(card_desc(c['description']))}</p>
<p class="cs-subs">{subs}</p>
<p class="cs-state">{esc(cat_state_text(c))}</p>
<a class="cs-all" href="/categories/{esc(c['slug'])}/">See all in {esc(c['name'])} &rarr;</a>
</div>"""
    brand_plates = "".join(
        f'<a class="bp" href="/brands/">{esc(b["name"])}<span>.</span></a>' for b in DATA["brands"])
    body = f"""<section class="hero"><div class="wrap">
<span class="eyebrow"><b>{esc(S['siteName'])}</b><span class="dot">&bull;</span>Research-Based Buying Guides</span>
<h1>{esc(S['tagline'])}</h1>
<p class="hero-dek">{esc(S['description'])}</p>
</div>
<div class="hero-art"><div class="wrap">{art_cells}</div></div>
</section>
{featured}
<section class="block"><div class="wrap">
<div class="section-head"><h2>The latest</h2><a class="view-all" href="/categories/">All guides &rarr;</a></div>
{latest}
</div></section>
<section class="block"><div class="wrap">
<div class="section-head"><h2>Daily deals</h2><a class="view-all" href="/deals/">All deals &rarr;</a></div>
{deals_html}
</div></section>
<section class="block"><div class="wrap">
<div class="section-head"><h2>Categories</h2><a class="view-all" href="/categories/">View all &rarr;</a></div>
<div class="cat-sections">{cat_sections}</div>
</div></section>
<section class="block"><div class="wrap">
<div class="section-head"><h2>How a NormanPicks guide is made</h2><a class="view-all" href="/how-we-review/">Full methodology &rarr;</a></div>
<div class="method-grid">
<div class="method-card"><div class="num">01</div>{icon("book-open", "ic ic-28")}<h3>Published record first</h3><p>Official specifications, manufacturer data and independent published reviews, cross-checked against each other.</p></div>
<div class="method-card"><div class="num">02</div>{icon("users", "ic ic-28")}<h3>Owner feedback at scale</h3><p>Large samples of verified-purchase reviews, read for recurring strengths and recurring faults.</p></div>
<div class="method-card"><div class="num">03</div>{icon("scale", "ic ic-28")}<h3>Scores with a stated basis</h3><p>Every research score says what it rests on. We never present research as laboratory testing.</p></div>
</div>
</div></section>
<section class="block support-band"><div class="wrap">
<div><h2 style="margin-bottom:.3em">Support the research</h2>
<p style="color:var(--muted);max-width:560px;margin:0">Reader support buys products for hands-on testing, so guides can go beyond the published record. Support is optional, and it never influences a recommendation.</p>
<p style="margin-top:12px"><a class="read-link" href="/supporters/">About supporting {esc(S['siteName'])} &rarr;</a></p>
{(f'<p style="margin-top:10px"><a class="btn accent" href="{esc(S["kofiUrl"])}" rel="noopener" target="_blank">Support on Ko-fi</a></p>') if S.get("kofiUrl") else ""}</div>
<div><span class="eyebrow">Brands we cover</span><div class="brand-plates">{brand_plates}</div></div>
</div></section>
"""
    ws_ld = json.dumps({"@context": "https://schema.org", "@type": "WebSite",
                        "name": S["siteName"], "url": BASE + "/",
                        "description": S["description"]}, ensure_ascii=False)
    write("index.html", page(f"{S['siteName']} — {S['tagline']}", S["description"], "/", body,
                             head_extra=f'<script type="application/ld+json">{ws_ld}</script>'))


def light_head(crumbs, title, desc):
    """Light page head (no black band): grey uppercase breadcrumb, thick
    black rule above the headline, serif lede."""
    return (f'<div class="page-hero"><div class="wrap">'
            f'<p class="crumbs">{crumbs}</p>'
            f'<h1>{esc(title)}</h1>'
            f'<p class="lede">{esc(desc)}</p></div></div>')


def build_category(c, shown_articles):
    arts = [a for a in shown_articles if a["categorySlug"] == c["slug"]]
    if arts:
        listing = ('<div class="guide-list">'
                   + "".join(guide_card(a) for a in arts) + "</div>")
    else:
        listing = ('<div class="empty-state">' + icon(c.get("iconName", "book-open"), "ic ic-32") +
                   '<strong>Nothing published here yet.</strong>'
                   '<p>No guides have been published in this category yet. The first guides here are '
                   'being researched now — on official specifications, manufacturer data and verified '
                   'owner feedback, the way every NormanPicks guide is made. This page fills as guides '
                   'are researched, checked and published — never before, and with no dates promised '
                   'that we cannot keep.</p></div>')
    topics = " &middot; ".join(esc(x) for x in c["subcategories"])
    crumbs = (f'<a href="/">Home</a><span class="sep">/</span>'
              f'<a href="/categories/">Categories</a><span class="sep">/</span>{esc(c["name"])}')
    body = f"""{light_head(crumbs, c['name'], c['description'])}
<div class="wrap">
<p class="topics-line"><b>Covered topics</b>{topics}</p>
<section class="block"><div class="section-head"><h2>Guides</h2></div>{listing}</section>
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
    crumbs = '<a href="/">Home</a><span class="sep">/</span>Categories'
    body = f"""{light_head(crumbs, "Categories",
               "Every area NormanPicks covers, with the honest state of its guides. A category in research means the work has not finished yet — not that it has been forgotten.")}
<div class="wrap">
<div class="cat-index" style="margin:14px 0 46px">{rows}</div>
</div>"""
    q_script = """<script>(function(){var q=new URLSearchParams(location.search).get('q');if(!q)return;q=q.trim().toLowerCase();if(!q)return;var rows=document.querySelectorAll('.cat-row');var n=0;rows.forEach(function(r){var hit=r.textContent.toLowerCase().indexOf(q)>-1;r.style.display=hit?'':'none';if(hit)n++;});var h=document.querySelector('.page-hero .lede');if(h){h.textContent=n?('Showing categories matching \''+q+'\' — '+n+' of '+rows.length+'.'):'No categories match that search — showing all categories.';if(!n){rows.forEach(function(r){r.style.display='';});}}})();</script>"""
    body = body + q_script
    il_ld = json.dumps({"@context": "https://schema.org", "@type": "ItemList",
                        "itemListElement": [
                            {"@type": "ListItem", "position": i + 1, "name": c["name"],
                             "url": BASE + f"/categories/{c['slug']}/"}
                            for i, c in enumerate(DATA["categories"])]}, ensure_ascii=False)
    write("categories/index.html",
          page(f"Categories | {S['siteName']}",
               "All NormanPicks buying-guide categories, with the honest state of each.",
               "/categories/", body,
               head_extra=f'<script type="application/ld+json">{il_ld}</script>'))


def generated_comparison(a):
    """Plain, ruled comparison table from product data (Wirecutter's
    quantitative-table style), used only when the article has 2+ products
    and no comparison table of its own in content."""
    prods = [PRODUCTS[pid] for pid in a.get("productIds", []) if pid in PRODUCTS]
    if len(prods) < 2 or "|" in a["content"]:
        return ""
    head = "".join(f'<th class="c">{esc(p["name"])}</th>' for p in prods)
    rows = ['<tr><th>Editorial rating</th>' + "".join(
        f'<td class="c"><strong>{p["rating"]:g} / 5</strong></td>' for p in prods) + "</tr>"]
    cats = []
    for p in prods:
        for s in p.get("researchScores", []):
            if s["category"] not in cats:
                cats.append(s["category"])
    for cat in cats[:5]:
        vals = []
        for p in prods:
            s = next((x for x in p.get("researchScores", []) if x["category"] == cat), None)
            vals.append((float(s["score"]) / float(s["maxScore"])) if s else None)
        best = max([v for v in vals if v is not None], default=None)
        cells = ""
        for p, v in zip(prods, vals):
            s = next((x for x in p.get("researchScores", []) if x["category"] == cat), None)
            if not s:
                cells += '<td class="c">&mdash;</td>'
            elif v == best:
                cells += f'<td class="c"><strong>{format(s["score"], "g")} / {format(s["maxScore"], "g")}</strong></td>'
            else:
                cells += f'<td class="c">{format(s["score"], "g")} / {format(s["maxScore"], "g")}</td>'
        rows.append(f"<tr><th>Research: {esc(cat)}</th>{cells}</tr>")
    rows.append('<tr><th>Our verdict</th>' + "".join(
        f'<td>{esc(p["verdict"])}</td>' for p in prods) + "</tr>")
    toc_id = next((t["id"] for t in a.get("tableOfContents", []) if "comparison" in t["id"]), "comparison")
    return (f'<h2 id="{esc(toc_id)}">Side-by-Side Comparison</h2>'
            f'<p>Research scores and published specifications for this guide\'s picks, side by side. '
            f'Scores state their basis in each pick\'s review above.</p>'
            f'<div class="table-wrap"><table><thead><tr><th></th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def parse_sections(content):
    """Split markdown into ordered (heading, body) sections on ## lines.
    The preamble (before the first ##) gets heading ""."""
    sections = []
    heading, buf = "", []
    for ln in content.split("\n"):
        if ln.startswith("## "):
            sections.append((heading, "\n".join(buf).strip()))
            heading, buf = ln[3:].strip(), []
        else:
            buf.append(ln)
    sections.append((heading, "\n".join(buf).strip()))
    return sections


def article_comments(a):
    """Approved comments from data.json, rendered statically. Emails are
    never published; official replies carry the author badge. New
    submissions arrive via the Phase 3 Worker — display is wired now."""
    allc = DATA.get("comments") or []
    cs = [x for x in allc
          if x.get("articleSlug") == a["slug"] and x.get("status") == "approved"]
    if not cs:
        return ""
    sup_verified = {(x.get("name") or "").strip().lower()
                    for x in DATA.get("supporters", []) if x.get("verified")}
    items = ""
    for x in sorted(cs, key=lambda y: str(y.get("createdAt", ""))):
        is_verified = (x.get("verifiedSupporter")
                       or (x.get("name") or "").strip().lower() in sup_verified)
        badge = (' <span class="verified-badge">Verified supporter</span>'
                 if is_verified else "")
        reply = ""
        if x.get("officialReply"):
            reply = (f'<div class="official-reply"><span class="or-badge">'
                     f'{esc(S["siteName"])} — Article author</span>'
                     f'<p>{esc(x["officialReply"])}</p></div>')
        items += (f'<div class="comment"><p class="comment-meta"><b>{esc(x.get("name", ""))}</b>'
                  f'{badge}<span>{fmt_date(x.get("createdAt", ""))}</span></p>'
                  f'<p class="comment-body">{esc(x.get("body", ""))}</p>{reply}</div>')
    return (f'<section class="comments"><h2>Comments</h2>'
            f'<p class="comments-note">Comments are moderated before they appear, '
            f'and email addresses are never published.</p>{items}</section>')


def guide_support_block():
    """Quiet end-of-guide reader-support section (ruled, in-flow — never
    a popup, banner or floating element). The Ko-fi button renders only
    when a Ko-fi URL is set in settings; otherwise the block links to
    the supporters page instead of showing a dead button."""
    if S.get("kofiUrl"):
        cta = (f'<p><a class="btn accent" href="{esc(S["kofiUrl"])}" rel="noopener" '
               f'target="_blank">Support on Ko-fi</a></p>')
    else:
        cta = (f'<p><a class="read-link" href="/supporters/">About supporting '
               f'{esc(S["siteName"])} &rarr;</a></p>')
    return (f'<section class="guide-support"><h2>Support reader-funded research</h2>'
            f'<p>{esc(S["siteName"])} is reader-supported. Support buys products for '
            f'real hands-on testing, so guides can go beyond the published record. '
            f'Support is optional — and it never influences a recommendation. Ever.</p>'
            f'{cta}</section>')


def build_article(a):
    toc_map = {t["title"]: t["id"] for t in a.get("tableOfContents", [])}
    updated = last_updated(a)
    cat = CATEGORIES.get(a["categorySlug"])
    cic = cat.get("iconName", "book-open") if cat else "book-open"

    # --- picks at a glance (verdict block), with C1 score strips
    vb_rows = ""
    for pid in a.get("productIds", []):
        p = PRODUCTS.get(pid)
        if not p:
            continue
        vb_rows += (f'<div class="glance-row">{badge_html(p.get("awardBadge", "Pick"))}'
                    f'<a class="glance-name" href="#pick-{esc(pid)}">{esc(p["name"])}</a>'
                    f'<a class="glance-link" href="#pick-{esc(pid)}">See the pick &rarr;</a>'
                    f'{score_strip(p)}</div>')
    top_pick = PRODUCTS.get(a["productIds"][0]) if a.get("productIds") else None
    verdict_line = ""
    if top_pick:
        verdict_line = (f'<p class="glance-verdict"><strong>Our verdict:</strong> '
                        f'{esc(top_pick["verdict"])}</p>')
    verdict_box = (f'<div class="glance"><h2 id="our-picks-at-a-glance">Our picks at a glance</h2>'
                   f'{vb_rows}{verdict_line}'
                   f'<p class="glance-method">How these picks were researched: '
                   f'<a href="/how-we-review/">How We Review</a></p></div>'
                   ) if vb_rows else ""

    def faq_block_html(faq_md, faq_heading):
        fid = toc_map.get(faq_heading, "frequently-asked-questions")
        return f'<h2 id="{esc(fid)}">Frequently Asked Questions</h2>' + render_faq(faq_md)

    def section_md(heading, body):
        text = (f"## {heading}\n\n{body}" if heading else body)
        return md(text, toc_map=toc_map, product_renderer=product_card)

    blocks = a.get("blocks") or []
    toc_entries = []  # (id, title) in rendered order
    if blocks:
        sections = parse_sections(a["content"])
        used = set()  # indexes into sections
        def find_section(pred):
            for i, (h, b) in enumerate(sections):
                if i not in used and pred(h, b):
                    return i
            return None
        parts = []
        published_deal_pids = set()
        for d in DATA["deals"]:
            if d.get("status") == "published":
                published_deal_pids.add("prod-" + d["id"].replace("deal-", "", 1))
        for blk in blocks:
            bt = blk.get("type")
            if bt == "verdict":
                if verdict_box:
                    parts.append(verdict_box)
                    toc_entries.append(("our-picks-at-a-glance", "Our picks at a glance"))
            elif bt == "prose":
                h = blk.get("heading", "")
                i = find_section(lambda hh, bb, h=h: hh == h)
                if i is not None:
                    used.add(i)
                    parts.append(section_md(sections[i][0], sections[i][1]))
                    if h:
                        toc_entries.append((toc_map.get(h, slugify(h)), h))
            elif bt == "pick":
                pid = blk.get("productId", "")
                tag = f'<product-card id="{pid}"></product-card>'
                i = find_section(lambda hh, bb, tag=tag: tag in bb)
                if i is not None:
                    used.add(i)
                    parts.append(section_md(sections[i][0], sections[i][1]))
                    h = sections[i][0]
                    if h:
                        toc_entries.append((toc_map.get(h, slugify(h)), h))
                    if pid in published_deal_pids:
                        parts.append('<p class="deal-chip"><a href="/deals/">'
                                     'Price drop on this pick — see the deal</a></p>')
            elif bt == "comparison":
                i = find_section(lambda hh, bb: "comparison" in hh.lower())
                gen = generated_comparison(a)
                if i is not None and not a.get("comparisonAuto"):
                    used.add(i)
                    parts.append(section_md(sections[i][0], sections[i][1]))
                elif gen:
                    parts.append(gen)
                if i is not None and not (a.get("comparisonAuto") and gen):
                    toc_entries.append((toc_map.get(sections[i][0], slugify(sections[i][0])),
                                        sections[i][0]))
                elif gen:
                    toc_entries.append((toc_map.get("Comparison", "comparison"),
                                        "Side-by-Side Comparison"))
                if i is not None and a.get("comparisonAuto") and gen:
                    used.add(i)
            elif bt == "faq":
                i = find_section(lambda hh, bb: hh == "Frequently Asked Questions")
                if i is not None:
                    used.add(i)
                    parts.append(faq_block_html(sections[i][1], sections[i][0]))
                    toc_entries.append((toc_map.get("Frequently Asked Questions",
                                                    "frequently-asked-questions"),
                                        "Frequently Asked Questions"))
            elif bt == "look-forward":
                text = (blk.get("text") or "").strip()
                i = find_section(lambda hh, bb: hh == "What to look forward to")
                if i is not None:
                    used.add(i)
                if text:
                    parts.append('<h2 id="what-to-look-forward-to">What to look forward to</h2>'
                                 + md(text, toc_map=toc_map, product_renderer=product_card))
                    toc_entries.append(("what-to-look-forward-to", "What to look forward to"))
                elif i is not None:
                    parts.append('<h2 id="what-to-look-forward-to">What to look forward to</h2>'
                                 + md(sections[i][1], toc_map=toc_map,
                                      product_renderer=product_card))
                    toc_entries.append(("what-to-look-forward-to", "What to look forward to"))
            elif bt == "updates":
                if a.get("updates"):
                    items = "".join(
                        f'<li><strong>{fmt_date(u.get("date", ""))}</strong> — {esc(u.get("note", ""))}</li>'
                        for u in a["updates"])
                    parts.append(f'<h2 id="update-history">Update history</h2>'
                                 f'<ul class="update-list">{items}</ul>')
                    toc_entries.append(("update-history", "Update history"))
        # safety: sections not covered by any block, in original order
        for i, (h, b) in enumerate(sections):
            if i in used or (not h and not b):
                continue
            if h == "Frequently Asked Questions":
                parts.append(faq_block_html(b, h))
                toc_entries.append((toc_map.get(h, "frequently-asked-questions"), h))
            else:
                parts.append(section_md(h, b))
                if h:
                    toc_entries.append((toc_map.get(h, slugify(h)), h))
        content_html = "\n".join(parts)
    else:
        # legacy rendering (no blocks in data)
        content = a["content"]
        faq_html = ""
        m = re.search(r"\n## (Frequently Asked Questions)\s*\n", content)
        if m:
            faq_md = content[m.end():]
            content = content[:m.start()]
            faq_id = toc_map.get("Frequently Asked Questions", "frequently-asked-questions")
            faq_html = f'<h2 id="{esc(faq_id)}">Frequently Asked Questions</h2>' + render_faq(faq_md)
        content_html = (verdict_box + md(content, toc_map=toc_map, product_renderer=product_card)
                        + generated_comparison(a) + faq_html)
        toc_entries = [(t["id"], t["title"]) for t in a.get("tableOfContents", [])]

    if blocks:
        body_content = content_html
    else:
        body_content = content_html
    toc_items = "".join(
        f'<li><a href="#{esc(tid)}">{esc(ttl)}</a></li>' for tid, ttl in toc_entries)
    toc = (f'<details class="toc-bar"><summary>Sections in this article {icon("chevron-down")}</summary>'
           f'<ul>{toc_items}</ul></details>') if toc_items else ""

    # sidebar quick picks
    qp = ""
    for pid in a.get("productIds", []):
        p = PRODUCTS.get(pid)
        if not p:
            continue
        qp += (f'<a class="qp-row" href="#pick-{esc(pid)}">{badge_html(p.get("awardBadge", "Pick"))}'
               f'<span class="qp-name">{esc(p["name"])}</span><br>'
               f'<span class="qp-link">See the pick &rarr;</span></a>')
    if S.get("kofiUrl"):
        kofi_btn = (f'<a class="btn accent" href="{esc(S["kofiUrl"])}" rel="noopener" '
                    f'target="_blank">Support on Ko-fi</a>')
    else:
        kofi_btn = '<a class="btn accent" href="/supporters/">About supporting us</a>'
    sidebar = f"""<aside class="article-side">
<div class="side-widget"><h3>{icon("shield-check")} Quick Picks</h3>{qp}</div>
<div class="side-widget fill"><h3>{icon("coffee")} Support the Research</h3>
<p>{esc(S['siteName'])} is reader-supported. Support buys products for hands-on testing — and it never influences a recommendation. Ever.</p>
{kofi_btn}</div>
</aside>"""
    canon = BASE + f"/reviews/{a['slug']}/"
    q_url = urllib.parse.quote(canon, safe="")
    q_title = urllib.parse.quote(a["title"], safe="")
    share = f"""<div class="share-row">
<a class="share-btn" href="https://www.facebook.com/sharer/sharer.php?u={q_url}" target="_blank" rel="noopener" aria-label="Share on Facebook">{icon("facebook")}</a>
<a class="share-btn" href="https://twitter.com/intent/tweet?url={q_url}&amp;text={q_title}" target="_blank" rel="noopener" aria-label="Share on X">{icon("twitter")}</a>
<a class="share-btn" href="mailto:?subject={q_title}&amp;body={q_url}" aria-label="Share by email">{icon("mail")}</a>
<button class="share-btn" onclick="window.print()" aria-label="Print this guide">{icon("printer")}</button>
</div>"""
    crumbs = (f'<a href="/">Guides</a><span class="sep">/</span>'
              f'<a href="/categories/{esc(a["categorySlug"])}/">{esc(a["category"])}</a>'
              f'<span class="sep">/</span>{esc(a["subcategory"])}')
    # mobile pick bar (article pages only)
    mobile_bar = ""
    if top_pick:
        mobile_bar = (f'<div class="mobile-pick-bar" id="mobilePickBar">'
                      f'<span class="mpb-label">Our pick: <b>{esc(top_pick["name"])}</b></span>'
                      f'<a href="#pick-{esc(top_pick["id"])}">View pick</a>'
                      f'<button id="mobilePickClose" aria-label="Dismiss pick bar">{icon("x")}</button></div>')
    # related guides: same category first, else latest shown
    shown = [x for x in DATA["articles"] if visible(x) and x["id"] != a["id"]]
    same_cat = [x for x in shown if x["categorySlug"] == a["categorySlug"]]
    rel = same_cat or shown
    related = ""
    if rel:
        rows = "".join(guide_card(x) for x in rel[:3])
        if same_cat:
            more_link = (f'<a class="view-all" href="/categories/{esc(a["categorySlug"])}/">'
                         f'More in {esc(a["category"])} &rarr;</a>')
        else:
            more_link = '<a class="view-all" href="/categories/">Browse categories &rarr;</a>'
        related = (f'<section class="related"><div class="section-head"><h2>More guides</h2>'
                   f'{more_link}</div>'
                   f'<div class="guide-list">{rows}</div></section>')
    # JSON-LD Article — no aggregateRating, no fake metrics, no datePublished
    art_ld = json.dumps({"@context": "https://schema.org", "@type": "Article",
                         "headline": a["title"], "description": a.get("seoDescription", a["excerpt"]),
                         "dateModified": updated,
                         "author": {"@type": "Organization", "name": a["author"]},
                         "mainEntityOfPage": canon}, ensure_ascii=False)
    bc_ld = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList",
                        "itemListElement": [
                            {"@type": "ListItem", "position": 1, "name": "Home",
                             "item": BASE + "/"},
                            {"@type": "ListItem", "position": 2, "name": a["category"],
                             "item": BASE + f"/categories/{a['categorySlug']}/"},
                            {"@type": "ListItem", "position": 3, "name": a["title"],
                             "item": canon}]}, ensure_ascii=False)
    faq_ld = ""
    faq_sec = next((b for h, b in parse_sections(a["content"])
                    if h == "Frequently Asked Questions"), "")
    if faq_sec:
        qa = [{"@type": "Question", "name": q,
               "acceptedAnswer": {"@type": "Answer", "text": " ".join(paras)}}
              for q, paras in parse_faq(faq_sec)]
        if qa:
            faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage",
                                 "mainEntity": qa}, ensure_ascii=False)
    head_extra = f'<script type="application/ld+json">{art_ld}</script>'
    head_extra += f'\n<script type="application/ld+json">{bc_ld}</script>'
    if faq_ld:
        head_extra += f'\n<script type="application/ld+json">{faq_ld}</script>' 
    og_image = a.get("ogImage") or ""
    if og_image and not og_image.startswith("http"):
        og_image = BASE + og_image
    glance_html = "" if blocks else ""
    body = f"""<header class="article-head">
<p class="crumbs">{crumbs}</p>
<h1>{esc(a['title'])}</h1>
<p class="dek">{esc(a['subtitle'])}</p>
<div class="meta-bar">
<div class="who"><span class="avatar-plate">{esc(initials(a['author']))}</span><div><b>By {esc(a['author'])}</b><span>Last updated {fmt_date(updated)} &middot; {a['readTimeMinutes']} min read</span></div></div>
{share}
</div>
</header>
<div class="article-hero">{plate("icon", "", a['category'], icon_name=cic, ratio="ratio-16x9")}</div>
<div class="article-layout">
<main class="article-main">
<p class="article-disclosure">{esc(S['affiliateDisclosure'])} <a href="/affiliate-disclosure/">Full disclosure</a></p>
{toc}
{"" if blocks else ""}
<div class="article-body">
{body_content}
</div>
{guide_support_block()}
{article_comments(a)}
</main>
{sidebar}
</div>
{related}
{mobile_bar}"""
    write(f"reviews/{a['slug']}/index.html",
          page(a["seoTitle"] or a["title"], a["seoDescription"] or a["excerpt"], f"/reviews/{a['slug']}/", body,
               draft=(a["status"] != "published"),
               head_extra=head_extra, og_type="article",
               og_image=og_image))


def build_deals(shown_deals, shown_articles):
    if shown_deals:
        cards = ('<div class="grid grid-3">'
                 + "".join(deal_card(d, shown_articles) for d in shown_deals) + "</div>")
    else:
        cards = ('<div class="empty-state">' + icon("flame", "ic ic-32") +
                 '<strong>No verified deals right now.</strong>'
                 '<p>We only list a deal once its price has been checked. This page fills '
                 'when a real price drop is verified — and empties when it ends.</p></div>')
    has_draft = any(d["status"] != "published" for d in shown_deals)
    crumbs = '<a href="/">Home</a><span class="sep">/</span>Deals'
    body = f"""{light_head(crumbs, "Deals & Price Drops",
               "Price drops on products from our guides, checked against the retailer's own listing before they appear here. Prices change fast; the retailer's price always wins.")}
<div class="wrap"><p class="deals-disclosure">{esc(S['affiliateDisclosure'])} <a href="/affiliate-disclosure/">Full disclosure</a></p><section class="block">{cards}</section></div>"""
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
<p class="brand-meta">{esc(b['country'])}{f" &middot; Founded {b['foundedYear']}" if b.get('foundedYear') else ""}</p>
<p>{esc(b['description'])}</p>
<p style="margin:0"><a href="{esc(b['website'])}" rel="noopener" target="_blank">Visit website &rarr;</a></p></div>"""
    body = f"""<div class="wrap">
<div class="page-head"><h1>Brands We Cover</h1>
<p style="font-family:var(--serif);color:var(--ink-soft);max-width:640px;font-size:1.05rem">The makers behind the products in our guides. Coverage is editorial: a brand cannot pay to be listed, and listing is not an endorsement of everything a brand sells.</p></div>
<section class="block" style="padding-top:10px"><div class="brand-grid">{cards}</div></section>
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
        kofi = f'<p><a class="btn accent" href="{esc(S["kofiUrl"])}" rel="noopener" target="_blank">Support on Ko-fi</a></p>'
    if DATA["supporters"]:
        def wall_item(x):
            bits = [f"<b>{esc(x['name'])}</b>"]
            if x.get("tier"):
                bits.append(f'<span class="wall-tier">{esc(x["tier"])}</span>')
            if x.get("verified"):
                bits.append('<span class="verified-badge">Verified supporter</span>')
            if x.get("date"):
                bits.append(f'<span class="wall-date">{fmt_date(x["date"])}</span>')
            return "<li>" + " ".join(bits) + "</li>"
        wall_items = "".join(wall_item(x) for x in DATA["supporters"])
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
    """Affiliate redirect pages. settings.vpnProtection drives the
    redirect behaviour statically: disabled -> instant redirect;
    enabled + click-level -> short 3-second interstitial before the
    redirect; enabled + full-site mode -> no automatic redirect at all,
    the visitor continues manually (full-site enforcement itself is a
    Phase 3 edge layer). The setting is never described on the page as
    an active VPN check — no fake claims."""
    vpn = S.get("vpnProtection") or {}
    vpn_on = bool(vpn.get("enabled"))
    vpn_mode = vpn.get("mode") if vpn.get("mode") in ("clicks", "site") else "clicks"
    for a in affiliates:
        if (a.get("status") != "active" or not a.get("url")
                or a.get("healthStatus") == "broken"):
            continue
        url = esc(a["url"])
        if vpn_on and vpn_mode == "site":
            body = f"""<div class="wrap narrow"><div class="notfound">
<h1 style="font-size:2rem">Continue to the retailer</h1>
<p><a class="btn accent" href="{url}" rel="sponsored nofollow noopener" target="_blank">Continue to the retailer</a></p>
<p class="deal-meta">This is an affiliate link; {esc(S['siteName'])} may earn a commission at no extra cost to you.</p>
</div></div>"""
            doc = page(f"Continue… | {S['siteName']}", "Affiliate link.", f"/go/{a['slug']}/",
                       body, noindex=True)
        elif vpn_on:
            body = f"""<div class="wrap narrow"><div class="notfound">
<h1 style="font-size:2rem">One moment…</h1>
<p>You are being redirected to the retailer. If nothing happens, <a href="{url}" rel="sponsored nofollow noopener" target="_blank">continue to the retailer</a>.</p>
<p class="deal-meta">This is an affiliate link; {esc(S['siteName'])} may earn a commission at no extra cost to you.</p>
</div></div>"""
            doc = page(f"Redirecting… | {S['siteName']}", "Affiliate redirect.", f"/go/{a['slug']}/",
                       body, noindex=True)
            doc = doc.replace("</head>", f'<meta http-equiv="refresh" content="3; url={url}">\n</head>')
        else:
            body = f"""<div class="wrap narrow"><div class="notfound">
<h1 style="font-size:2rem">One moment…</h1>
<p>You are being redirected to the retailer. If nothing happens, <a href="{url}" rel="sponsored nofollow noopener" target="_blank">continue to the retailer</a>.</p>
<p class="deal-meta">This is an affiliate link; {esc(S['siteName'])} may earn a commission at no extra cost to you.</p>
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
    items = "".join(f"  <url><loc>{BASE}{u}</loc></url>\n" for u in urls)
    for a in published_articles:
        lm = f"<lastmod>{esc(last_updated(a))}</lastmod>" if last_updated(a) else ""
        items += f"  <url><loc>{BASE}/reviews/{a['slug']}/</loc>{lm}</url>\n"
    write("sitemap.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n'
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + items + "</urlset>\n")
    write("robots.txt", f"User-agent: *\nAllow: /\nDisallow: /uramon/\n\nSitemap: {BASE}/sitemap.xml\n")


def build_feed(published_articles):
    items = ""
    for a in published_articles:
        link = f"{BASE}/reviews/{a['slug']}/"
        try:
            dt = datetime.strptime(str(a["updatedAt"])[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            pub = format_datetime(dt)
        except Exception:
            pub = ""
        items += ("  <item>\n"
                  f"   <title>{esc(a['title'])}</title>\n"
                  f"   <link>{esc(link)}</link>\n"
                  f"   <guid isPermaLink=\"true\">{esc(link)}</guid>\n"
                  + (f"   <pubDate>{pub}</pubDate>\n" if pub else "")
                  + f"   <description>{esc(a['excerpt'])}</description>\n"
                  "  </item>\n")
    latest = max([last_updated(a) for a in published_articles if last_updated(a)],
                 default="")
    lbd = ""
    if latest:
        try:
            lbd = (" <lastBuildDate>" + format_datetime(
                datetime.strptime(latest[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            ) + "</lastBuildDate>\n")
        except Exception:
            lbd = ""
    write("feed.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n'
          '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>\n'
          f" <title>{esc(S['siteName'])} Guides</title>\n"
          f" <link>{BASE}/</link>\n"
          f' <atom:link href="{BASE}/feed.xml" rel="self" type="application/rss+xml"/>\n'
          f" <description>{esc(S['description'])}</description>\n"
          + lbd
          + items + "</channel></rss>\n")


def build_404():
    body = """<div class="wrap"><div class="notfound">
<h1>404</h1>
<p>This page does not exist — or it has not been published yet.</p>
<p><a class="btn" href="/">Back to the homepage</a></p>
</div></div>"""
    write("404.html", page(f"Page Not Found | {S['siteName']}",
                           "The page you requested could not be found.", "/404.html",
                           body, noindex=True, with_canonical=False))


def main():
    global SEARCH_INDEX
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    with open(os.path.join(ROOT, "build", "style.css"), encoding="utf-8") as f:
        css = f.read()
    with open(os.path.join(OUT, "style.css"), "w", encoding="utf-8") as f:
        f.write(css)
    write("favicon.svg",
          '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
          '<rect width="64" height="64" rx="14" fill="#B02A21"/>'
          '<text x="32" y="44" font-family="Georgia, serif" font-size="36" '
          'fill="#ffffff" text-anchor="middle">N</text></svg>\n')
    # Owner-uploaded media (dashboard Media library, repo media/ folder)
    # must ship with the static build or /media/... references 404.
    media_src = os.path.join(ROOT, "media")
    if os.path.isdir(media_src):
        shutil.copytree(media_src, os.path.join(OUT, "media"), dirs_exist_ok=True)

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
    SEARCH_INDEX = build_search_index(shown_articles)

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
    build_feed(published)
    build_404()
    mode = "PREVIEW (drafts rendered with banner)" if PREVIEW else "default (published only)"
    print(f"Built {os.path.relpath(OUT, ROOT)}/ — {mode}: "
          f"{len(shown_articles)} article page(s), {len(shown_deals)} deal(s) shown, "
          f"{len(DATA['categories'])} categories.")


if __name__ == "__main__":
    sys.exit(main())
