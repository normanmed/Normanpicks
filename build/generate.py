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

# --- SEO / social defaults (W2) -------------------------------------------
# settings.seo is dashboard-owned and may be absent entirely; every read
# below is defensive so absent/empty values reproduce the pre-W2 output.
SEO = S.get("seo") if isinstance(S.get("seo"), dict) else {}
SEARCH_VERIFICATION = (S.get("searchVerification")
                       if isinstance(S.get("searchVerification"), dict) else {})


def _seo_str(key):
    return str(SEO.get(key) or "").strip()


def _resolve_media_url(raw):
    """Resolve an OG image value the same way build_article/build_article_page
    resolve a per-page ogImage: absolute URLs pass through, anything else is
    joined onto baseUrl."""
    v = str(raw or "").strip()
    if not v:
        return ""
    return v if v.startswith("http") else BASE + v


def default_og_image():
    """Default share image: settings.seo.defaultOgImage first, then the
    sweep spec's S-12 path settings.ogImage."""
    return _resolve_media_url(_seo_str("defaultOgImage") or S.get("ogImage") or "")


def _verification_token(raw):
    """A verification field holds a raw token, but the spec (S-18/S-19)
    allows pasting a full <meta ... content="..."> tag — extract the
    content value in that case (the dashboard's svExtract does the same
    normalisation on input; this is the generator-side safety net)."""
    v = str(raw or "").strip()
    if not v:
        return ""
    if "<" in v:
        m = re.search(r'content\s*=\s*"([^"]*)"', v) or re.search(r"content\s*=\s*'([^']*)'", v)
        if m:
            return m.group(1).strip()
    return v


def verification_meta_tags():
    out = ""
    g = _verification_token(SEARCH_VERIFICATION.get("google"))
    if g:
        out += f'<meta name="google-site-verification" content="{esc(g)}">'
    b = _verification_token(SEARCH_VERIFICATION.get("bing"))
    if b:
        out += f'<meta name="msvalidate.01" content="{esc(b)}">'
    return out



# --- Sweep Part 1 settings (S-08…S-53) ------------------------------------
TITLE_SUFFIX = str(S.get("titleSuffix") or "").strip()
FOOTER_TEXT = str(S.get("footerText") or "").strip()
FOOTER_NOTE = str(S.get("footerNote") or "").strip()
SOCIALS = S.get("socials") if isinstance(S.get("socials"), dict) else {}
RSS_URL = str(SOCIALS.get("rss") or "").strip() or "/feed.xml"
HOME_CFG = S.get("home") if isinstance(S.get("home"), dict) else {}
ENGAGEMENT_ON = S.get("engagementEnabled") is not False
NEWSLETTER_EP = str(S.get("newsletterEndpoint") or "").strip().rstrip("/")

ADSENSE_CFG = S.get("adsense") if isinstance(S.get("adsense"), dict) else {}
ADSENSE_ID = str(ADSENSE_CFG.get("publisherId") or "").strip()
ADSENSE_ID_OK = bool(re.fullmatch(r"ca-pub-\d{10,}", ADSENSE_ID))
ADSENSE_ON = bool(ADSENSE_CFG.get("enabled")) and ADSENSE_ID_OK
ADSENSE_MODE = str(ADSENSE_CFG.get("mode") or "auto").strip().lower()
ADSENSE_SLOTS = ADSENSE_CFG.get("slots") if isinstance(ADSENSE_CFG.get("slots"), dict) else {}
ADSENSE_HEAD = ""
if ADSENSE_ON:
    ADSENSE_HEAD = ('<script async src="https://pagead2.googlesyndication.com'
                    f'/pagead/js/adsbygoogle.js?client={ADSENSE_ID}" '
                    'crossorigin="anonymous"></script>\n')
ADSENSE_CSS = ""
if ADSENSE_ON:
    ADSENSE_CSS = ("<style>.adunit{margin:28px auto;max-width:760px;border:1px solid #ddd;"
                   "padding:10px 12px}.adunit .adcap{display:block;font-size:10px;"
                   "letter-spacing:2px;text-transform:uppercase;margin-bottom:6px}"
                   ".adunit ins.adsbygoogle{display:block}</style>")


def adsense_unit(slot_key):
    """Manual AdSense unit (S-36…S-39): only in manual mode, only when
    ads are on (valid publisher + enable toggle) and the slot is set."""
    if not ADSENSE_ON or ADSENSE_MODE != "manual":
        return ""
    slot = str(ADSENSE_SLOTS.get(slot_key) or "").strip()
    if not slot:
        return ""
    return (f'<div class="adunit adunit-{slot_key}"><span class="adcap">Advertisement</span>'
            f'<ins class="adsbygoogle" style="display:block" data-ad-client="{ADSENSE_ID}" '
            f'data-ad-slot="{esc(slot)}" data-ad-format="auto" '
            f'data-full-width-responsive="true"></ins>'
            f'<script>(adsbygoogle = window.adsbygoogle || []).push({{}});</script></div>')


def insert_in_article_ad(html_body):
    """S-37: splice the in-article unit into the rendered guide body,
    after roughly the first third of its top-level blocks (blocks are
    newline-joined in build_article). No unit => body untouched."""
    unit = adsense_unit("inArticleId")
    if not unit or not html_body:
        return html_body
    lines = html_body.split("\n")
    if len(lines) < 3:
        return html_body
    cut = max(1, len(lines) // 3)
    return "\n".join(lines[:cut]) + "\n" + unit + "\n" + "\n".join(lines[cut:])


def splice_listing_ad(parts, after=4):
    unit = adsense_unit("listingsId")
    if not unit or len(parts) <= after:
        return "".join(parts)
    return "".join(parts[:after]) + unit + "".join(parts[after:])


def social_links_html():
    items = []
    for key, label in (("x", "X"), ("youtube", "YouTube"), ("instagram", "Instagram")):
        url = str(SOCIALS.get(key) or "").strip()
        if url:
            items.append(f'<li><a href="{esc(url)}" rel="noopener" target="_blank">{label}</a></li>')
    if not items:
        return ""
    if RSS_URL:
        items.append(f'<li><a href="{esc(RSS_URL)}">RSS Feed</a></li>')
    return ('<div class="footer-col"><h5>Follow</h5><ul>' + "".join(items) + "</ul></div>")


def twitter_site_tag():
    h = _seo_str("twitterHandle")
    if not h:
        return ""
    if not h.startswith("@"):
        h = "@" + h.lstrip("@")
    return f'<meta name="twitter:site" content="{esc(h)}">'


def closing_link_html(record):
    """W1: optional closing link card from a content record's
    closingLink {label, url, note, affiliate}. Renders only when BOTH
    label and url are non-empty; otherwise nothing."""
    cl = (record or {}).get("closingLink")
    if not isinstance(cl, dict):
        return ""
    label = str(cl.get("label") or "").strip()
    url = str(cl.get("url") or "").strip()
    if not label or not url:
        return ""
    rel = "sponsored nofollow noopener" if cl.get("affiliate") else "noopener"
    note = str(cl.get("note") or "").strip()
    note_html = f'<span class="closing-link-note">{esc(note)}</span>' if note else ""
    return (f'<div class="closing-link"><a href="{esc(url)}" target="_blank" '
            f'rel="{rel}">{esc(label)} &rarr;</a>{note_html}</div>')
PRODUCTS = {p["id"]: p for p in DATA["products"]}
CATEGORIES = {c["slug"]: c for c in DATA["categories"]}
# P-78: dashboard display order (category "order"); records without an
# order keep their data order after the ordered ones (stable sort).
CATS_ORDERED = sorted(DATA["categories"],
                      key=lambda c: (c.get("order") is None,
                                     c.get("order") if isinstance(c.get("order"), (int, float)) else 0))
AUTHORS = {a["slug"]: a for a in DATA.get("authors", [])}


def resolve_author(article):
    """An article's author field is an author slug when it matches a
    record in data.authors; otherwise it is a plain name string."""
    if not article:
        return None
    return AUTHORS.get(str(article.get("author") or ""))


def author_name(article):
    rec = resolve_author(article)
    return rec["name"] if rec else str((article or {}).get("author") or "")


def author_link_html(article):
    """Author name linked to /author/<slug>/ when resolvable, else the
    raw name as plain text (no link, no invented page)."""
    rec = resolve_author(article)
    if rec:
        return f'<a href="/author/{esc(rec["slug"])}/">{esc(rec["name"])}</a>'
    return esc(author_name(article))


def author_avatar_html(rec, big=False):
    """Avatar image when set, else an initials plate (same plate style
    as the article byline)."""
    av = (rec.get("avatar") or "").strip()
    cls = "author-avatar author-avatar-lg" if big else "author-avatar"
    if av:
        return f'<img class="{cls}" src="{esc(av)}" alt="{esc(rec["name"])}" loading="lazy">'
    return f'<span class="avatar-plate {cls}">{esc(initials(rec["name"]))}</span>'
def is_article(a):
    """Two content types: an item is an ARTICLE iff type == "article";
    everything else (including the 19 existing records) is a guide."""
    return (a or {}).get("type") == "article"


def cat_name(a):
    """Display name for a record's category (audit fix #3). The record's
    `category` field should already be the display name — the dashboard
    collect writes it from the slug — but if it ever holds the slug
    itself, resolve the real name from CATEGORIES so a slug can never
    be printed as a category name."""
    cat = (a or {}).get("category") or ""
    if cat:
        for c in CATEGORIES.values():
            if c["slug"] == cat:
                return c["name"]
    return cat


def content_product_ids(a):
    """Every product a content record references: its productIds plus
    any <product-card id="..."> tokens in its body (audit fix #11 —
    article cards reference products by token, not only by list)."""
    ids = list(a.get("productIds") or [])
    for m in re.finditer(r'<product-card[^>]*\bid="([^"]+)"', a.get("content") or ""):
        if m.group(1) not in ids:
            ids.append(m.group(1))
    return ids


# The disclosure line under the finder on every page (audit directive
# D2: dashboard-controlled via Settings -> Identity; the historical
# hardcoded text is the fallback when the setting is empty).
DISCLOSURE_LINE = (str(S.get("disclosureLine") or "").strip()
                   or "We research everything we recommend. When you buy "
                      "through links on our site, we may earn a commission.")


def item_url(a):
    return f"/articles/{a['slug']}/" if is_article(a) else f"/reviews/{a['slug']}/"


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
    "tv": '<rect x="3" y="7.5" width="18" height="12.5" rx="2"/><path d="m8.5 3 3.5 4.5L15.5 3"/>',
    "shopping-bag": '<path d="M6 2 3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4Z"/><path d="M3 6h18"/><path d="M16 10a4 4 0 0 1-8 0"/>',
    "library": '<path d="M4 4v16"/><path d="M8.5 5.5v14"/><path d="M12.5 5v14"/><path d="m16.8 5.2 3.4 13.5"/>',
    "perfume": '<rect x="8" y="11" width="8" height="9.5" rx="1.6"/><path d="M10.3 11V8.2h3.4V11"/><rect x="9.4" y="3.6" width="5.2" height="4.6" rx="1"/><path d="M10.6 15.4h2.8"/>',
    "car": '<path d="M3.2 15.4v-2.2c0-.9.5-1.6 1.3-2l2.7-.9 2.3-3.3a2 2 0 0 1 1.7-1h1.6c.7 0 1.3.3 1.7.9l2.2 3.1 2.7 1c.8.4 1.4 1.1 1.4 2v2.5"/><circle cx="7.2" cy="15.9" r="1.9"/><circle cx="16.8" cy="15.9" r="1.9"/><path d="M2.6 15.9h2.7M9.1 15.9h5.8M18.7 15.9h2.7"/>',
    "gem": '<path d="M7 4h10l3.5 5L12 20 3.5 9 7 4Z"/><path d="M3.5 9h17"/><path d="M9.5 9 12 20 14.5 9"/><path d="M7 4l2.5 5L12 4l2.5 5L17 4"/>',
    "download": '<path d="M12 3.5V14.5"/><path d="m6.8 9.8 5.2 5.2 5.2-5.2"/><path d="M4 19.5h16"/>',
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



# ---------------------------------------------------------------- commerce
# Digital products & subscriptions (Gumroad / Payhip / Patreon / Ko-fi /
# custom checkout links). data.commerce is SEPARATE from data.products
# (the affiliate research picks). Everything is off/empty by default:
# no shop section, no cards and no platform scripts render until the
# owner enables commerce AND adds an enabled product with a valid
# https checkout URL on the platform's own host.
COMMERCE = DATA.get("commerce") if isinstance(DATA.get("commerce"), dict) else {}
COMMERCE_HOSTS = {
    "gumroad": "gumroad.com",
    "payhip": "payhip.com",
    "patreon": "patreon.com",
    "kofi": "ko-fi.com",
}
COMMERCE_LABELS = {"gumroad": "Gumroad", "payhip": "Payhip",
                   "patreon": "Patreon", "kofi": "Ko-fi", "custom": "Checkout"}
COMMERCE_BUTTONS = {"gumroad": "Buy on Gumroad", "payhip": "Buy on Payhip",
                    "patreon": "Join on Patreon", "kofi": "Support on Ko-fi",
                    "custom": "Buy now"}
COMMERCE_DISCLOSURE = ("Checkout, payment, delivery and refunds are handled by "
                       "the platform named on the button. The price shown at "
                       "checkout is the authoritative price.")


def commerce_url_ok(platform, url):
    """https only; named platforms must be on their own host (or a
    subdomain of it, e.g. <creator>.gumroad.com); custom = any https."""
    v = str(url or "").strip()
    if not v:
        return False
    try:
        u = urllib.parse.urlparse(v)
        host = (u.hostname or "").lower()
        _port = u.port  # raises on a malformed port
    except Exception:
        return False
    if u.scheme != "https" or not host or u.username or u.password:
        return False
    root = COMMERCE_HOSTS.get(platform)
    if root:
        return host == root or host.endswith("." + root)
    return platform == "custom"


def _commerce_slug(prod):
    return str(prod.get("slug") or prod.get("id") or "").strip()


def commerce_products():
    """Renderable digital products: commerce enabled + product enabled
    + name + valid platform checkout URL. Featured first, stable."""
    if not COMMERCE.get("enabled"):
        return []
    out = []
    for prod in COMMERCE.get("products") or []:
        if not isinstance(prod, dict) or not prod.get("enabled"):
            continue
        platform = str(prod.get("platform") or "").strip().lower()
        if platform not in COMMERCE_LABELS:
            continue
        if not str(prod.get("name") or "").strip() or not _commerce_slug(prod):
            continue
        if not commerce_url_ok(platform, prod.get("url")):
            continue
        out.append(prod)
    return sorted(out, key=lambda x: 0 if x.get("featured") else 1)


def commerce_product_by_slug(slug):
    for prod in commerce_products():
        if slug in (_commerce_slug(prod), str(prod.get("id") or "")):
            return prod
    return None


def _commerce_image(prod):
    img = str(prod.get("image") or "").strip()
    if img.startswith("https://") or (img.startswith("/") and not img.startswith("//")):
        return img
    return ""


def commerce_card(prod):
    """One buy card in the site design. Gumroad/Payhip links carry the
    classes their overlay scripts hook onto; page() adds each platform
    script once, only on pages that actually render such a card."""
    platform = str(prod.get("platform") or "").strip().lower()
    url = str(prod.get("url") or "").strip()
    label = str(prod.get("buttonLabel") or "").strip() or COMMERCE_BUTTONS[platform]
    img = _commerce_image(prod)
    if img:
        media = (f'<div class="commerce-media"><img src="{esc(img)}" '
                 f'alt="{esc(prod["name"])}" loading="lazy"></div>')
    else:
        media = (f'<div class="commerce-media">'
                 f'{plate("icon", "", COMMERCE_LABELS[platform], icon_name="download", ratio="")}</div>')
    desc = str(prod.get("description") or "").strip()
    desc_html = f'<p class="commerce-desc">{esc(desc)}</p>' if desc else ""
    price = str(prod.get("price") or "").strip()
    price_html = f'<span class="commerce-price">{esc(price)}</span>' if price else ""
    featured = ('<span class="commerce-featured">Featured</span>'
                if prod.get("featured") else "")
    if platform == "gumroad":
        btn = (f'<a class="btn accent commerce-buy gumroad-button" href="{esc(url)}" '
               f'target="_blank" rel="noopener">{esc(label)}</a>')
    elif platform == "payhip":
        btn = (f'<a class="payhip-buy-button btn accent commerce-buy" data-theme="none" '
               f'href="{esc(url)}" target="_blank" rel="noopener">{esc(label)}</a>')
    else:
        btn = (f'<a class="btn accent commerce-buy" href="{esc(url)}" '
               f'target="_blank" rel="noopener">{esc(label)}</a>')
    return (f'<article class="commerce-card" data-commerce-platform="{esc(platform)}">'
            f'{media}<div class="commerce-body">'
            f'<p class="commerce-platform">{esc(COMMERCE_LABELS[platform])}{featured}</p>'
            f'<h3 class="commerce-name">{esc(prod["name"])}</h3>{desc_html}'
            f'<div class="commerce-foot">{price_html}{btn}</div>'
            f'<p class="commerce-note">{esc(COMMERCE_DISCLOSURE)}</p>'
            f'</div></article>')


def commerce_scripts_for(body):
    """Each platform's embed script exactly once, and only when the
    page body actually rendered a card for that platform."""
    out = ""
    if 'data-commerce-platform="gumroad"' in body:
        out += '<script src="https://gumroad.com/js/gumroad.js"></script>\n'
    if 'data-commerce-platform="payhip"' in body:
        out += '<script src="https://payhip.com/payhip.js"></script>\n'
    return out


def valid_store_url(platform, url):
    v = str(url or "").strip()
    return v if commerce_url_ok(platform, v) else ""


def kofi_url():
    return valid_store_url("kofi", S.get("kofiUrl"))


def patreon_url():
    return valid_store_url("patreon", COMMERCE.get("patreonUrl"))


def commerce_store_links_html():
    links = []
    for platform, key, label in (
            ("gumroad", "gumroadStoreUrl", "Our Gumroad store"),
            ("payhip", "payhipStoreUrl", "Our Payhip store"),
            ("patreon", "patreonUrl", "Join us on Patreon")):
        url = valid_store_url(platform, COMMERCE.get(key))
        if url:
            links.append(f'<a class="btn ghost" href="{esc(url)}" target="_blank" '
                         f'rel="noopener">{label}</a>')
    if kofi_url():
        links.append(f'<a class="btn ghost" href="{esc(kofi_url())}" target="_blank" '
                     f'rel="noopener">Support on Ko-fi</a>')
    if not links:
        return ""
    return ('<div class="commerce-stores"><h3>Our stores &amp; subscriptions</h3>'
            f'<div class="commerce-store-links">{"".join(links)}</div></div>')


def commerce_section_html():
    """The shop section for the existing /digital/ hub. Renders ONLY
    when commerce is enabled with >=1 valid enabled product; otherwise
    the hub is byte-for-byte the guides hub it already was."""
    prods = commerce_products()
    if not prods:
        return ""
    cards = "".join(commerce_card(x) for x in prods)
    return f"""<section class="block" id="shop"><div class="wrap">
<div class="section-head"><h2>Digital products &amp; subscriptions</h2></div>
<p class="lede">Our own digital products and memberships, sold through the platforms below.</p>
<div class="commerce-grid">{cards}</div>
{commerce_store_links_html()}
<p class="commerce-disclosure">{esc(COMMERCE_DISCLOSURE)}</p>
</div></section>"""


# ---------------------------------------------------------------- markdown
def _affiliate_link_html(slug, text=None):
    """Safety net for legacy [[go:]] / [[product:]] tokens: the /go/
    link for a registry affiliate — only when build_go would actually
    build that redirect page (active, has a URL, not marked broken)."""
    a = next((x for x in (DATA.get("affiliates") or []) if x.get("slug") == slug), None)
    if a and a.get("status") == "active" and a.get("url") and a.get("healthStatus") != "broken":
        label = text or a.get("name") or a.get("merchant") or slug
        return (f'<a href="/go/{slug}/" rel="sponsored nofollow noopener" '
                f'target="_blank">{label}</a>')
    return None


def _legacy_tokens(t):
    """Render legacy [[go:slug|text]] and [[product:slug]] tokens that
    may survive in older content (audit fix #2 — the dashboard no
    longer inserts them; the product card is the one insertion path).
    A token must never reach a reader as raw text: unresolvable tokens
    degrade to their plain label."""
    def go_repl(m):
        slug, text = m.group(1), (m.group(2) or "").strip()
        return _affiliate_link_html(slug, text or None) or text or slug.replace("-", " ")
    t = re.sub(r"\[\[go:([\w-]+)(?:\|([^\]]*))?\]\]", go_repl, t)

    def prod_repl(m):
        slug = m.group(1)
        pid = None
        if slug in PRODUCTS:
            pid = slug
        elif "prod-" + slug in PRODUCTS:
            pid = "prod-" + slug
        else:
            for p in DATA["products"]:
                if slugify(p["name"]) == slug:
                    pid = p["id"]
                    break
        if pid:
            return product_mini_card(pid)
        return _affiliate_link_html(slug) or slug.replace("-", " ")
    return re.sub(r"\[\[product:([\w-]+)\]\]", prod_repl, t)


def inline(text):
    # [[digital:slug]] -> buy card, or nothing when commerce/product is
    # off or invalid (never raw token text). Cards are placeholder-
    # protected so markdown formatting cannot mangle their HTML.
    _cards = []

    def _digital_repl(m):
        prod = commerce_product_by_slug(m.group(1))
        _cards.append(commerce_card(prod) if prod else "")
        return "\x00%d\x00" % (len(_cards) - 1)

    text = re.sub(r"\[\[digital:([\w-]+)\]\]", _digital_repl, str(text))
    t = _legacy_tokens(esc(text))
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<!\w)\*(.+?)\*(?!\w)", r"<em>\1</em>", t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"!\[([^\]]*)\]\((https?://[^)]+|/[^)]+)\)",
               r'<img src="\2" alt="\1" loading="lazy">', t)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a href="\2" rel="noopener">\1</a>', t)
    for _i, _card in enumerate(_cards):
        t = t.replace("\x00%d\x00" % _i, _card)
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
    and <product-card id="..." [retailer="..."]></product-card> blocks.
    The renderer is called as product_renderer(pid, retailer)."""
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
        dm = re.fullmatch(r'\[\[digital:([\w-]+)\]\]', b)
        if dm:
            prod = commerce_product_by_slug(dm.group(1))
            if prod:
                out.append(commerce_card(prod))
            continue
        m = re.fullmatch(r'<product-card\b([^>]*)></product-card>', b)
        if m and product_renderer:
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
            if attrs.get("id"):
                out.append(product_renderer(attrs["id"], attrs.get("retailer")))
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
    cats = [(esc(c.get("menu") or c["name"]), f"/categories/{c['slug']}/") for c in CATS_ORDERED[:4]]
    return ([("Home", "/"), ("Categories", "/categories/"), ("Books & Manga", "/books/"),
             ("Perfumes", "/perfumes/"), ("Cars", "/cars/"), ("Digital", "/digital/")] + cats +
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
if(mpb&&mpc){var mpbClosed=false;try{mpbClosed=localStorage.getItem('np-mpb-closed')==='1';}catch(e){}if(mpbClosed){mpb.style.display='none';}else{document.body.classList.add('mpb-on');}mpc.addEventListener('click',function(){mpb.style.display='none';document.body.classList.remove('mpb-on');try{localStorage.setItem('np-mpb-closed','1');}catch(e){}});}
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


def build_search_index(shown_articles, shown_editorial=None):
    """Finder index: only pages that actually exist in this build —
    published guides (plus drafts in preview), their products, ordinary
    articles (labelled ARTICLE, guides labelled GUIDE), and all
    categories and static pages."""
    idx = []
    by_id = {}
    for a in shown_articles:
        idx.append({"t": a["title"], "u": f"/reviews/{a['slug']}/", "k": "GUIDE",
                    "kw": " ".join([cat_name(a), a.get("subcategory", "")]
                                   + list(a.get("keywords", [])))})
        by_id[a["id"]] = a
    for a in (shown_editorial or []):
        idx.append({"t": a["title"], "u": f"/articles/{a['slug']}/", "k": "ARTICLE",
                    "kw": " ".join([cat_name(a), a.get("subcategory", "")]
                                   + list(a.get("keywords", [])))})
    prod_page = {}
    for a in shown_articles:
        for pid in content_product_ids(a):
            prod_page.setdefault(pid, f"{item_url(a)}#pick-{pid}")
    for a in (shown_editorial or []):
        for pid in content_product_ids(a):
            prod_page.setdefault(pid, item_url(a))
    for p in DATA["products"]:
        u = prod_page.get(p["id"])
        if u:
            idx.append({"t": p["name"], "u": u,
                        "k": "Product", "kw": p.get("brand", "")})
    for c in DATA["categories"]:
        idx.append({"t": c["name"], "u": f"/categories/{c['slug']}/", "k": "Category",
                    "kw": " ".join(c.get("subcategories", []))})
    idx.append({"t": "All Categories", "u": "/categories/", "k": "Index"})
    idx.append({"t": "Books, Manga & Comics Hub", "u": "/books/", "k": "Hub",
                "kw": "books manga comics light novels graphic novels reading shelf box sets"})
    idx.append({"t": "Perfumes & Fragrances Hub", "u": "/perfumes/", "k": "Hub",
                "kw": "perfume fragrance designer niche dupe inspired scent cologne gift sets authentic"})
    idx.append({"t": "Cars & Auto Parts Hub", "u": "/cars/", "k": "Hub",
                "kw": "cars auto parts ev hybrid tires wheels car care detailing garage news"})
    idx.append({"t": "Digital Products Hub", "u": "/digital/", "k": "Hub",
                "kw": "digital products software apps ai tools online courses ebooks downloads templates assets subscriptions licenses"})
    idx.append({"t": "Deals & Price Drops", "u": "/deals/", "k": "Deals"})
    idx.append({"t": "Brands We Cover", "u": "/brands/", "k": "Brands"})
    idx.append({"t": "How We Review", "u": "/how-we-review/", "k": "About"})
    idx.append({"t": "Support the Research", "u": "/supporters/", "k": "About"})
    idx.append({"t": "Advertise with NormanPicks", "u": "/advertise/", "k": "About",
                "kw": "advertising placements sponsored"})
    idx.append({"t": "Cookie Policy", "u": "/cookies/", "k": "About"})
    idx.append({"t": "Disclaimer", "u": "/disclaimer/", "k": "About"})
    idx.append({"t": "Copyright Notice", "u": "/copyright/", "k": "About"})
    return idx


# ------------------------------------------------------- reading settings
# Reader-side only (article + guide pages): an "Aa" control in the
# meta-bar. The CORE is text size (A- / A+ stepping through 4 steps);
# font (Serif/Sans) and line spacing (Compact/Comfortable) are small
# secondary rows; Reset restores defaults. State persists in
# localStorage 'np_reading' as {"s":0..3,"f":"serif|sans","l":"compact|comfort"}
# and is applied via data-read-* attributes on <html> (CSS vars in
# style.css). READING_APPLY_SCRIPT runs in <head> before the stylesheet
# paints so a returning reader never sees a flash of default type.
READING_APPLY_SCRIPT = ("<script>(function(){try{var r=JSON.parse(localStorage.getItem('np_reading')||'null');"
                        "if(r){var h=document.documentElement;"
                        "if(r.s!=null)h.setAttribute('data-read-size',r.s);"
                        "if(r.f)h.setAttribute('data-read-font',r.f);"
                        "if(r.l)h.setAttribute('data-read-lh',r.l);}}catch(e){}})();</script>")

READING_JS = """<script>(function(){
var btn=document.getElementById('readBtn'),panel=document.getElementById('readPanel');
if(!btn||!panel)return;
var KEY='np_reading',DEF={s:1,f:'serif',l:'comfort'},NAMES=['Small','Medium','Large','Extra large'];
var st={s:DEF.s,f:DEF.f,l:DEF.l};
try{var raw=localStorage.getItem(KEY);if(raw){var p=JSON.parse(raw);
  st={s:(p.s>=0&&p.s<=3)?p.s:DEF.s,f:p.f==='sans'?'sans':'serif',l:p.l==='compact'?'compact':'comfort'};}}catch(e){}
var root=document.documentElement;
var minus=document.getElementById('readMinus'),plus=document.getElementById('readPlus'),
    nameEl=document.getElementById('readSizeName');
function apply(){
  root.setAttribute('data-read-size',st.s);
  root.setAttribute('data-read-font',st.f);
  root.setAttribute('data-read-lh',st.l);
  if(nameEl)nameEl.textContent=NAMES[st.s];
  if(minus)minus.disabled=st.s<=0;
  if(plus)plus.disabled=st.s>=3;
  panel.querySelectorAll('[data-rfont]').forEach(function(b){
    b.setAttribute('aria-pressed',b.getAttribute('data-rfont')===st.f?'true':'false');});
  panel.querySelectorAll('[data-rlh]').forEach(function(b){
    b.setAttribute('aria-pressed',b.getAttribute('data-rlh')===st.l?'true':'false');});
}
function change(){apply();try{localStorage.setItem(KEY,JSON.stringify(st));}catch(e){}}
function close(){if(!panel.hidden){panel.hidden=true;btn.setAttribute('aria-expanded','false');}}
btn.addEventListener('click',function(e){e.stopPropagation();
  var open=panel.hidden;panel.hidden=!open;btn.setAttribute('aria-expanded',open?'true':'false');});
panel.addEventListener('click',function(e){e.stopPropagation();});
document.addEventListener('click',close);
document.addEventListener('keydown',function(e){if(e.key==='Escape'){close();}});
if(minus)minus.addEventListener('click',function(){if(st.s>0){st.s--;change();}});
if(plus)plus.addEventListener('click',function(){if(st.s<3){st.s++;change();}});
panel.querySelectorAll('[data-rfont]').forEach(function(b){
  b.addEventListener('click',function(){st.f=b.getAttribute('data-rfont');change();});});
panel.querySelectorAll('[data-rlh]').forEach(function(b){
  b.addEventListener('click',function(){st.l=b.getAttribute('data-rlh');change();});});
var reset=document.getElementById('readReset');
if(reset)reset.addEventListener('click',function(){
  st={s:DEF.s,f:DEF.f,l:DEF.l};
  try{localStorage.removeItem(KEY);}catch(e){}
  apply();});
apply();
})();</script>"""


def reading_ctl_html():
    """The 'Aa' reading-settings control for the meta-bar of article
    and guide pages (see READING_APPLY_SCRIPT / READING_JS)."""
    return """<div class="read-ctl">
<button class="read-btn" id="readBtn" aria-label="Reading settings" aria-haspopup="true" aria-expanded="false"><span aria-hidden="true">Aa</span></button>
<div class="read-panel" id="readPanel" role="group" aria-label="Reading settings" hidden>
<div class="rp-row rp-size-row">
<button class="rp-step" id="readMinus" aria-label="Decrease text size"><span class="rp-a-sm" aria-hidden="true">A</span>&minus;</button>
<span class="rp-size-name" id="readSizeName">Medium</span>
<button class="rp-step" id="readPlus" aria-label="Increase text size"><span class="rp-a-lg" aria-hidden="true">A</span>+</button>
</div>
<div class="rp-row"><span class="rp-label">Font</span><div class="rp-seg" role="group" aria-label="Font"><button data-rfont="serif" aria-pressed="true">Serif</button><button data-rfont="sans" aria-pressed="false">Sans</button></div></div>
<div class="rp-row"><span class="rp-label">Spacing</span><div class="rp-seg" role="group" aria-label="Line spacing"><button data-rlh="compact" aria-pressed="false">Compact</button><button data-rlh="comfort" aria-pressed="true">Comfortable</button></div></div>
<button class="rp-reset" id="readReset">Reset to defaults</button>
</div>
</div>"""


def page(title, desc, path, body, draft=False, noindex=False, head_extra="", og_image="", og_type="website", with_canonical=True, reading=False):
    # W2: title template (%title% / %site%) — empty/absent keeps titles
    # byte-identical; default description fallback; default OG image.
    _tmpl = _seo_str("titleTemplate")
    display_title = (_tmpl.replace("%title%", str(title)).replace("%site%", str(S["siteName"]))
                     if _tmpl else title)
    # S-08: title suffix — appended to non-homepage titles that do not
    # already end with the site name (homepage composes its own title).
    if TITLE_SUFFIX and path != "/":
        _base_title = str(title)
        if S["siteName"] not in _base_title and TITLE_SUFFIX not in display_title:
            display_title = display_title + " — " + TITLE_SUFFIX if not _tmpl else display_title
    if not str(desc or "").strip():
        desc = _seo_str("defaultDescription") or S.get("description") or desc
    if not og_image:
        og_image = default_og_image()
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
<script>(function(){{try{{var t=localStorage.getItem('np-theme');if(!t){{t=window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';}}document.documentElement.setAttribute('data-theme',t);}}catch(e){{document.documentElement.setAttribute('data-theme','light');}}}})();</script>{READING_APPLY_SCRIPT if reading else ""}
<link rel="alternate" type="application/rss+xml" title="{esc(S['siteName'])} Guides" href="{esc(RSS_URL)}">
<title>{esc(display_title)}</title>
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
{('<meta name="twitter:image" content="' + esc(og_image) + '">') if og_image else ""}{twitter_site_tag()}{verification_meta_tags()}
{ADSENSE_HEAD}{ADSENSE_CSS}{head_extra}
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
<div class="wrap"><p class="disclosure-line">{esc(DISCLOSURE_LINE)} <a href="/affiliate-disclosure/">Learn more</a></p></div>
"""
    footer = f"""<footer class="site-footer">
<div class="footer-main"><div class="wrap">
<div class="footer-brand">
<a class="wordmark" href="/">{wordmark()}</a>
<p class="footer-desc">{esc(FOOTER_TEXT) if FOOTER_TEXT else esc(S['siteName']) + " is an independent, reader-supported buying guide — we research the published record, show our work, and never let a sponsor move a pick."}</p>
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
<li><a href="/books/">Books &amp; Manga</a></li>
<li><a href="/perfumes/">Perfumes</a></li>
<li><a href="/cars/">Cars</a></li>
<li><a href="/digital/">Digital</a></li>
</ul></div>
<div class="footer-col"><h5>Standards</h5><ul>
<li><a href="/how-we-review/">How We Review</a></li>
<li><a href="/editorial-policy/">Editorial Policy</a></li>
<li><a href="/affiliate-disclosure/">Affiliate Disclosure</a></li>
<li><a href="/disclaimer/">Disclaimer</a></li>
<li><a href="/copyright/">Copyright</a></li>
<li><a href="/about/">About</a></li>
<li><a href="/supporters/">Support the Research</a></li>
</ul></div>
<div class="footer-col"><h5>Company</h5><ul>
<li><a href="/privacy-policy/">Privacy Policy</a></li>
<li><a href="/cookies/">Cookie Policy</a></li>
<li><a href="/terms/">Terms</a></li>
<li><a href="/advertise/">Advertise</a></li>
<li><a href="/contact/">Contact</a></li>
<li><a href="/deals/">Deals</a></li>
<li><a href="/brands/">Brands We Cover</a></li>
</ul></div>{social_links_html()}
</div>
<div class="footer-news">{newsletter_form_html("footer", with_script=True)}</div>
</div></div>
<div class="footer-bottom"><div class="wrap">
<p>&copy; {today.year} {esc(S['siteName'])}. All rights reserved.</p>{('<p class="footer-note">' + esc(FOOTER_NOTE) + '</p>') if FOOTER_NOTE else ""}
<p>{esc(S['affiliateDisclosure'])} <a href="/affiliate-disclosure/">Full disclosure</a></p>
</div></div>
</footer>
{_scripts()}{READING_JS if reading else ""}
</body>
</html>
"""
    _cs = commerce_scripts_for(body)
    if _cs:
        footer = footer.replace("</body>", _cs + "</body>")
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


def product_card(pid, retailer=None):
    """A pick section, Wirecutter-style: borderless, full-width plate,
    plain-text badge, 'Why we like it' / 'Flaws but not dealbreakers',
    quiet research scores with their basis, and a price link only when a
    retailer URL actually exists in the data. (The retailer argument is
    accepted for renderer-signature uniformity and ignored here — a pick
    section always shows every live retailer.)"""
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
        # S2: the score-basis/methodology note renders ONCE per guide
        # page (see SCORES_NOTE in build_article), not once per pick.
        scores_block = f'<div class="scores"><h4>Research scores</h4>{scores}</div>'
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


def live_retailers(p):
    """Retailers a reader can actually buy from: a URL exists and the
    item is in stock. (Same rule the pick sections use.)"""
    return [r for r in p.get("retailers", [])
            if r.get("url") and r.get("inStock", True)]


def retailer_price(r):
    """The retailer's usable price as a float, or None when the data
    carries no real price (missing, blank, non-numeric or zero)."""
    try:
        v = float(r.get("price"))
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def retailer_href(r):
    """The /go/ route when an active, healthy affiliate-registry entry
    points at the same URL (the deals rule); otherwise the retailer's
    own URL, unchanged."""
    url = (r.get("url") or "").rstrip("/")
    for a in DATA["affiliates"]:
        if (a.get("status") == "active" and a.get("url")
                and a.get("healthStatus") != "broken"
                and a["url"].rstrip("/") == url):
            return f"/go/{a['slug']}/"
    return r.get("url") or ""


def product_category_icon(pid):
    """The icon of the first guide category that features this product
    (for the mini card's designed plate), or None."""
    for a in DATA["articles"]:
        if pid in a.get("productIds", []):
            cat = CATEGORIES.get(a.get("categorySlug"))
            if cat:
                return cat.get("iconName", "book-open")
    return None


def excerpt_line(text, limit=120):
    """One-line excerpt: whitespace collapsed, cut at a word boundary."""
    t = " ".join(str(text or "").split())
    if len(t) <= limit:
        return t
    return t[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def product_mini_card(pid, retailer=None):
    """The compact in-content product card (the owner's spec: a SMALL
    card — product image, brand, name, one-line verdict, and a price
    block; that's it). Rendered wherever a <product-card> token is
    inserted into prose (articles, guide prose, pages) — pick sections
    keep the full product_card above.

    The buy block (store badge + price + the 'Buy now from here'
    button) comes from ONE retailer: the token's retailer="..."
    choice when it names a live retailer, else the first live
    retailer. The price FIGURE renders only when that retailer
    carries a real price — never invented; with no live retailer at
    all the card is image + name + verdict."""
    p = PRODUCTS.get(pid)
    if not p:
        return ""
    img = product_image(p)
    if img:
        media = (f'<div class="mc-media"><img src="{esc(img)}" '
                 f'alt="{esc(p["name"])}" loading="lazy"></div>')
    else:
        ic = product_category_icon(pid)
        if ic:
            media = (f'<div class="mc-media">'
                     f'{plate("icon", "", "", icon_name=ic, ratio="")}</div>')
        else:
            media = (f'<div class="mc-media">'
                     f'{plate("brand", initials(p["brand"]), "", ratio="")}</div>')
    brand_html = (f'<p class="mc-brand">{esc(p["brand"])}</p>'
                  if p.get("brand") else "")
    verdict = excerpt_line(p.get("verdict") or p.get("summary") or "")
    verdict_html = (f'<p class="mc-verdict">{esc(verdict)}</p>'
                    if verdict else "")
    buy = ""
    live = live_retailers(p)
    chosen = None
    if retailer:
        chosen = next((r for r in live
                       if r.get("storeName") == retailer), None)
    if chosen is None and live:
        chosen = live[0]
    if chosen is not None:
        price = retailer_price(chosen)
        rel = ("sponsored nofollow noopener"
               if chosen.get("isAffiliate", True)
               else "nofollow noopener")
        store = esc(chosen["storeName"])
        price_html = (f'<span class="mc-price">{money0(price)}</span>'
                      if price is not None else "")
        buy = (f'<div class="mc-buy">'
               f'<span class="mc-store">{icon("shopping-bag", "ic")}'
               f'{store}</span>'
               f'{price_html}'
               f'<a class="mc-view" href="{esc(retailer_href(chosen))}" '
               f'rel="{rel}" target="_blank">'
               f'Buy now from here</a></div>')
    return (f'<aside class="mini-card">{media}'
            f'<div class="mc-body">{brand_html}'
            f'<p class="mc-name">{esc(p["name"])}</p>{verdict_html}</div>'
            f'{buy}</aside>')


SCORES_NOTE = ('<p class="scores-note">Research scores are editorial scores based on published '
               'specifications, manufacturer data and verified owner feedback — not hands-on '
               'measurements. See <a href="/how-we-review/">How We Review</a>.</p>')


def article_cover(a):
    """P-42: the guide/article cover, falling back to its OG image."""
    return str(a.get("cover") or a.get("ogImage") or "").strip()


def guide_card(a):
    """A borderless, ruled guide row (Wirecutter's list style)."""
    cat = CATEGORIES.get(a["categorySlug"])
    ic = cat.get("iconName", "book-open") if cat else "book-open"
    draft_tag = state_tag(a)
    cov = article_cover(a)
    plate_html = (f'<img src="{esc(cov)}" alt="" loading="lazy" style="width:100%;height:100%;object-fit:cover">'
                  if cov else plate("icon", "", cat_name(a), icon_name=ic, ratio="ratio-4x3"))
    return f"""<article class="guide-row">
<a class="gr-plate" href="/reviews/{esc(a['slug'])}/">{plate_html}</a>
<div class="gr-body">
<p class="gr-meta">{esc(cat_name(a))} &middot; Updated {fmt_date(last_updated(a))} &middot; {a['readTimeMinutes']} min read &middot; By {author_link_html(a)}{draft_tag}</p>
<h3><a href="/reviews/{esc(a['slug'])}/">{esc(a['title'])}</a></h3>
<p class="gr-excerpt">{esc(a['excerpt'])}</p>
<a class="gr-more" href="/reviews/{esc(a['slug'])}/">Read the guide &rarr;</a>
</div>
</article>"""


def article_row(a):
    """A ruled article row (the guide-row's editorial sibling): category
    plate, serif dek, byline and date — no picks, no prices."""
    cat = CATEGORIES.get(a["categorySlug"])
    ic = cat.get("iconName", "book-open") if cat else "book-open"
    draft_tag = state_tag(a)
    dek = a.get("subtitle") or a.get("excerpt", "")
    cov = article_cover(a)
    plate_html = (f'<img src="{esc(cov)}" alt="" loading="lazy" style="width:100%;height:100%;object-fit:cover">'
                  if cov else plate("icon", "", cat_name(a), icon_name=ic, ratio="ratio-4x3"))
    return f"""<article class="guide-row article-row">
<a class="gr-plate" href="/articles/{esc(a['slug'])}/">{plate_html}</a>
<div class="gr-body">
<p class="gr-meta"><span class="kind-tag">Article</span> &middot; {esc(cat_name(a))} &middot; {fmt_date(a.get('publishAt') or last_updated(a))} &middot; {a['readTimeMinutes']} min read &middot; By {author_link_html(a)}{draft_tag}</p>
<h3><a href="/articles/{esc(a['slug'])}/">{esc(a['title'])}</a></h3>
<p class="gr-excerpt">{esc(dek)}</p>
<a class="gr-more" href="/articles/{esc(a['slug'])}/">Read the article &rarr;</a>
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
    """Honest per-type counts (audit fix #7): guides and articles are
    counted separately — "1 published guide · 1 published article" —
    never lumped together as guides."""
    def _bits(recs, word):
        g = sum(1 for a in recs if not is_article(a))
        e = len(recs) - g
        bits = []
        if g:
            bits.append(f"{g} {word} {'guide' if g == 1 else 'guides'}")
        if e:
            bits.append(f"{e} {word} {'article' if e == 1 else 'articles'}")
        return bits
    pubs = [a for a in DATA["articles"]
            if a["categorySlug"] == c["slug"] and a["status"] == "published"]
    if pubs:
        return " · ".join(_bits(pubs, "published"))
    if PREVIEW:
        wip = [a for a in DATA["articles"]
               if a["categorySlug"] == c["slug"] and a["status"] != "published"]
        if wip:
            return "In research — " + " · ".join(_bits(wip, "unpublished")) + " (preview)"
    return "In research"


def build_home(published, shown_articles, published_editorial=None):
    # --- featured guide slot (S-21: settings.home.heroId wins when it
    # resolves to a visible guide; stale/draft/deleted IDs are skipped)
    _by_id = {a["id"]: a for a in shown_articles}
    _hero = _by_id.get(str(HOME_CFG.get("heroId") or ""))
    feat = (_hero
            or next((a for a in published if a.get("featured")), None)
            or next((a for a in shown_articles if a.get("featured")), None)
            or (published[0] if published else (shown_articles[0] if shown_articles else None)))
    if feat:
        fcat = CATEGORIES.get(feat["categorySlug"])
        fic = fcat.get("iconName", "book-open") if fcat else "book-open"
        draft_tag = state_tag(feat)
        _fcov = article_cover(feat)
        _fplate = (f'<img src="{esc(_fcov)}" alt="" class="feat-img">'
                   if _fcov else plate("icon", "", "Lead Guide", icon_name=fic, ratio="ratio-16x9", icon_bound=64))
        featured = f"""<section class="featured"><div class="wrap"><div class="featured-grid">
<a class="feat-media" href="/reviews/{esc(feat['slug'])}/">{_fplate}</a>
<div class="featured-copy">
<div class="meta-row"><span class="eyebrow"><b>{esc(cat_name(feat))}</b><span class="dot">&bull;</span>{feat['readTimeMinutes']} min read</span>{draft_tag}</div>
<h2><a href="/reviews/{esc(feat['slug'])}/">{esc(feat['title'])}</a></h2>
<p class="excerpt">{esc(feat['excerpt'])}</p>
<div class="byline-strip"><div class="who"><b>By {author_link_html(feat)}</b><span>Research-Based Buying Guides</span></div>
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
    # --- latest articles (owner priority: articles before guides)
    latest_articles = ""
    if published_editorial:
        rows = "".join(article_row(a) for a in published_editorial[:4])
        latest_articles = f"""<section class="block home-block"><div class="wrap">
<div class="section-head"><h2>Latest articles</h2><a class="view-all" href="/articles/">All articles &rarr;</a></div>
<div class="guide-list home-rows">{rows}</div>
</div></section>"""
    # --- guides & picks: the curated Editor's picks merged with the
    # latest guides into ONE row section (the old "Beside the lead
    # guide" block and the separate "The latest" section are gone).
    def _curated(ids):
        out = []
        for _id in (ids or []):
            a = _by_id.get(str(_id))
            if a and a is not feat and a not in out:
                out.append(a)
        return out
    merged = []
    for a in _curated(HOME_CFG.get("picks")) + list(shown_articles):
        if a is not feat and a not in merged:
            merged.append(a)
        if len(merged) >= 4:
            break
    shown_deals = [d for d in DATA["deals"] if visible(d)]
    guides_html = ""
    if merged:
        grows = "".join(guide_card(a) for a in merged)
        guides_html = f"""<section class="block home-block"><div class="wrap">
<div class="section-head"><h2>Guides &amp; picks</h2><a class="view-all" href="/categories/">Browse categories &rarr;</a></div>
<div class="guide-list home-rows">{grows}</div>
</div></section>"""
    elif not published_editorial and not shown_deals:
        # Nothing published at all: ONE combined notice instead of
        # stacked empty states (S6).
        guides_html = f"""<section class="block home-block"><div class="wrap">
<div class="empty-state">{icon("book-open", "ic ic-32")}<strong>Nothing published yet \u2014 guides and deals are in research.</strong>
<p>Our first guides are being researched now, and deals appear only once a price drop has been checked. Nothing appears here until it is researched, checked and ready.</p></div>
</div></section>"""
    # --- daily deals: ONLY when at least one live deal exists; the
    # homepage carries no deals empty state any more.
    deals_section = ""
    if shown_deals:
        dcards = "".join(deal_card(d, shown_articles) for d in shown_deals[:3])
        deals_section = f"""<section class="block home-block"><div class="wrap">
<div class="section-head"><h2>Daily deals</h2><a class="view-all" href="/deals/">All deals &rarr;</a></div>
<div class="grid grid-3">{dcards}</div>
</div></section>"""
    # --- ONE compact categories strip: icon + name tiles only, max
    # 12 categories + an "All categories" tile. The per-category
    # sections that used to fill the homepage are deleted (category
    # pages keep everything).
    cat_tiles = "".join(
        f'<a class="home-cat" href="/categories/{esc(c["slug"])}/">{icon(c.get("iconName", "book-open"))}<span>{esc(c.get("menu") or c["name"])}</span></a>'
        for c in CATS_ORDERED[:12])
    cat_tiles += '<a class="home-cat home-cat-all" href="/categories/"><span>All categories &rarr;</span></a>'
    cats_section = f"""<section class="block home-block"><div class="wrap">
<div class="section-head"><h2>Categories</h2><a class="view-all" href="/categories/">View all &rarr;</a></div>
<div class="cat-strip">{cat_tiles}</div>
</div></section>"""
    # --- hubs line: one slim band with the three hub links.
    hub_links = "".join(
        f'<a class="home-hub" href="/{esc(h["path"])}/">{icon(h["empty_icon"])}<span>{esc(h["title"])}</span></a>'
        for h in HUBS)
    hubs_section = f"""<section class="block home-block"><div class="wrap">
<div class="hub-line">{hub_links}</div>
</div></section>"""
    body = f"""<section class="hero"><div class="wrap">
<span class="eyebrow"><b>{esc(S['siteName'])}</b><span class="dot">&bull;</span>Research-Based Buying Guides</span>
<h1>{esc(S['tagline'])}</h1>
<p class="hero-dek">{esc(S['description'])}</p>
</div>
</section>
{featured}
{latest_articles}
{guides_html}
{deals_section}
{cats_section}
{hubs_section}
<section class="block home-block"><div class="wrap">
<div class="method-line"><h2>How a NormanPicks guide is made</h2>
<p>Published record first, owner feedback at scale, scores with a stated basis.</p>
<a class="view-all" href="/how-we-review/">Full methodology &rarr;</a></div>
</div></section>
<section class="block home-block support-band"><div class="wrap">
<div><h2 style="margin-bottom:.3em">Support the research</h2>
<p style="color:var(--muted);max-width:560px;margin:0">Reader support buys products for hands-on testing, so guides can go beyond the published record. Support is optional, and it never influences a recommendation.</p>
<p style="margin-top:12px"><a class="read-link" href="/supporters/">About supporting {esc(S['siteName'])} &rarr;</a></p>
{(f'<p style="margin-top:10px"><a class="btn accent" href="{esc(kofi_url())}" rel="noopener" target="_blank">Support on Ko-fi</a></p>') if kofi_url() else ""}</div>
</div></section>
"""
    ws_ld = json.dumps({"@context": "https://schema.org", "@type": "WebSite",
                        "name": S["siteName"], "url": BASE + "/",
                        "description": S["description"]}, ensure_ascii=False)
    write("index.html", page(f"{S['siteName']} — {TITLE_SUFFIX}" if TITLE_SUFFIX else f"{S['siteName']} — {S['tagline']}", S["description"], "/", body,
                             head_extra=f'<script type="application/ld+json">{ws_ld}</script>'))


def light_head(crumbs, title, desc):
    """Light page head (no black band): grey uppercase breadcrumb, thick
    black rule above the headline, serif lede."""
    return (f'<div class="page-hero"><div class="wrap">'
            f'<p class="crumbs">{crumbs}</p>'
            f'<h1>{esc(title)}</h1>'
            f'<p class="lede">{esc(desc)}</p></div></div>')


def build_category(c, shown_articles, shown_editorial=None):
    arts = [a for a in shown_articles if a["categorySlug"] == c["slug"]]
    cat_articles = [a for a in (shown_editorial or []) if a["categorySlug"] == c["slug"]]
    articles_section = ""
    if cat_articles:
        arows = "".join(article_row(a) for a in cat_articles)
        articles_section = (f'<section class="block"><div class="section-head">'
                            f'<h2>Articles in {esc(c["name"])}</h2></div>'
                            f'<div class="guide-list">{arows}</div></section>')
    if arts:
        listing = ('<div class="guide-list">'
                   + splice_listing_ad([guide_card(a) for a in arts]) + "</div>")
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
    # A category with a featured hub carries a prominent entry band to
    # that hub (the hubs themselves are built by build_hub; the
    # category page keeps the full plain listing).
    hub_banner = ""
    banner = HUB_BANNERS.get(c["slug"])
    if banner:
        b_icon, b_title, b_text, b_url = banner
        hub_banner = (f'<div class="hub-banner">{icon(b_icon)}<div>'
                      f'<b>{b_title}</b>'
                      f'<span>{b_text}</span></div>'
                      f'<a class="btn" href="{b_url}">Visit the hub</a></div>')
    body = f"""{light_head(crumbs, c['name'], c['description'])}
<div class="wrap">
{hub_banner}
<p class="topics-line"><b>Covered topics</b>{topics}</p>
<section class="block"><div class="section-head"><h2>Guides</h2></div>{listing}</section>
{articles_section}
</div>"""
    write(f"categories/{c['slug']}/index.html",
          page(f"{c['name']} Buying Guides | {S['siteName']}", c["description"],
               f"/categories/{c['slug']}/", body))


def build_categories_index():
    rows = ""
    for c in CATS_ORDERED:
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


def build_articles_index(shown_editorial):
    """The /articles/ index: every shown ordinary article as a ruled
    article row — the same listing style the category pages use."""
    if shown_editorial:
        listing = ('<div class="guide-list">'
                   + "".join(article_row(a) for a in shown_editorial) + "</div>")
    else:
        listing = ('<div class="empty-state">' + icon("book-open", "ic ic-32") +
                   '<strong>No articles published yet.</strong>'
                   '<p>Our first articles are being written now. This page fills as '
                   'articles are edited, checked and published.</p></div>')
    has_draft = any(a["status"] != "published" for a in shown_editorial)
    crumbs = '<a href="/">Home</a><span class="sep">/</span>Articles'
    body = f"""{light_head(crumbs, "Articles",
               "Explainers, buying advice and background reading from the NormanPicks team — the reading around the guides.")}
<div class="wrap">
<section class="block">{listing}</section>
</div>"""
    write("articles/index.html",
          page(f"Articles | {S['siteName']}",
               "NormanPicks articles: explainers, buying advice and background reading.",
               "/articles/", body, draft=has_draft))


# ---------------------------------------------------------------- hubs
# Featured hubs, modelled on ShinobuTech's /anime/ hub. HUB RULE
# (implemented here and nowhere else): an item appears on a hub iff
# ALL of these hold —
#   1. its categorySlug matches the hub's category,
#   2. its hub flag for that hub is true (dashboard: the "Show in …
#      hub" switch in the editors, or the hub's manager section),
#   3. it is visible in this build (published; drafts only in preview).
# The featured slot shows the hub item flagged with the hub's featured
# flag (each dashboard hub manager keeps that flag on at most one
# item); with no flagged item it falls back to the most recently
# updated hub item. Shelves group hub items by subcategory; items with
# any other subcategory of the category appear in the full hub list
# only. On the Books hub, Light Novels shelve under Manga and Graphic
# Novels under Comics. On the Cars hub, the News & Features shelf
# lists articles before guides (articles are the owner's priority).
# The Perfumes hub adds audience shelves (For Him / For Her) grouping
# the same items by their `audience` field — men under For Him, women
# under For Her, unisex under both.
BOOKS_CAT = "books-manga-comics"
BOOKS_SHELVES = [("Books", ["Books"]),
                 ("Manga", ["Manga", "Light Novels"]),
                 ("Comics", ["Comics", "Graphic Novels"])]
PERFUMES_CAT = "perfumes-fragrances"
PERFUMES_SHELVES = [("Designer", ["Designer Fragrances"]),
                    ("Niche", ["Niche Fragrances"]),
                    ("Dupes & Inspired", ["Dupes & Inspired"])]
CARS_CAT = "cars-auto-parts"
CARS_SHELVES = [("News & Features", ["Car News"]),
                ("Spare Parts", ["Spare Parts"]),
                ("Entertainment", ["In-Car Entertainment"]),
                ("Road Trip", ["Road Trip & Travel"])]
DIGITAL_CAT = "digital-products"
DIGITAL_SHELVES = [("Software & Apps", ["Software & Apps"]),
                   ("AI Tools", ["AI Tools"]),
                   ("Courses & Learning", ["Online Courses"]),
                   ("Templates & Downloads", ["Templates & Assets", "Ebooks & Downloads"])]
# Perfumes audience shelves: a second grouping over the same hub
# items, by the item's `audience` field (default "unisex"). A men's
# item shelves under For Him, a women's item under For Her, and a
# unisex item under BOTH.
PERFUMES_AUDIENCE_SHELVES = [("For Him", ["men", "unisex"]),
                             ("For Her", ["women", "unisex"])]

HUBS = [
    {"key": "books", "cat": BOOKS_CAT, "flag": "hubBooks",
     "feat": "hubFeatured", "path": "books",
     "title": "Books, Manga & Comics",
     "meta": "The NormanPicks hub for books, manga and comics: featured guides, shelf by shelf — box sets, collected editions and the reading shelf.",
     "shelves": BOOKS_SHELVES, "articles_first": set(),
     "articles_strip": True, "intro_note": "",
     "empty_icon": "library",
     "empty_title": "The reading shelf is being built.",
     "empty_text": "Our first books, manga and comics guides are being researched now — on publisher data, edition contents and verified reader feedback. Nothing appears here until it is researched, checked and published."},
    {"key": "perfumes", "cat": PERFUMES_CAT, "flag": "hubPerfumes",
     "feat": "hubPerfumesFeatured", "path": "perfumes",
     "title": "Perfumes & Fragrances",
     "meta": "The NormanPicks hub for perfumes and fragrances: designer and niche scents, legitimate inspired-by alternatives and gift sets — authentic products only, never counterfeits.",
     "shelves": PERFUMES_SHELVES, "articles_first": set(),
     "audience_shelves": PERFUMES_AUDIENCE_SHELVES,
     "articles_strip": True,
     "intro_note": "Every product we link here is authentic — designer and niche originals, and inspired-by creations sold honestly under their own brand names. We never link counterfeits.",
     "empty_icon": "perfume",
     "empty_title": "The fragrance shelf is being built.",
     "empty_text": "Our first perfume and fragrance guides are being researched now — on notes, longevity, projection and verified wearer feedback, and only authentic products are ever linked. Nothing appears here until it is researched, checked and published."},
    {"key": "cars", "cat": CARS_CAT, "flag": "hubCars",
     "feat": "hubCarsFeatured", "path": "cars",
     "title": "Cars & Auto Parts",
     "meta": "The NormanPicks hub for cars and auto parts: news and features first, then spare parts, in-car entertainment and road trip gear — researched on manufacturer data and verified owner feedback.",
     "shelves": CARS_SHELVES, "articles_first": {"News & Features"},
     "articles_strip": False, "intro_note": "",
     "empty_icon": "car",
     "empty_title": "The garage is being built.",
     "empty_text": "Our first car news, parts and accessories guides are being researched now — on manufacturer data, specifications and verified owner feedback. Nothing appears here until it is researched, checked and published."},
    {"key": "digital", "cat": DIGITAL_CAT, "flag": "hubDigital",
     "feat": "hubDigitalFeatured", "path": "digital",
     "title": "Digital Products",
     "meta": "The NormanPicks hub for digital products: software and apps, AI tools, online courses, ebooks, templates and subscriptions — legitimate licenses from legitimate sellers only.",
     "shelves": DIGITAL_SHELVES, "articles_first": set(),
     "articles_strip": True,
     "intro_note": "Every product we link here is a legitimate license from a legitimate seller — no cracked or pirated software, and no license keys from resellers of dubious origin.",
     "empty_icon": "download",
     "empty_title": "The download shelf is being built.",
     "empty_text": "Our first digital product guides are being researched now — on published features, licensing terms, system requirements and verified user feedback, and only legitimate licenses from legitimate sellers are ever linked. Nothing appears here until it is researched, checked and published."},
]

# Category-page entry bands for the hub categories (see build_category).
HUB_BANNERS = {
    BOOKS_CAT: ("library", "The Books, Manga &amp; Comics Hub",
                "Our featured section for the reading shelf — the featured guide, "
                "shelves for Books, Manga and Comics, and the latest articles.",
                "/books/"),
    PERFUMES_CAT: ("perfume", "The Perfumes &amp; Fragrances Hub",
                   "Our featured section for fragrance — the featured pick, "
                   "shelves for Designer, Niche and Dupes &amp; Inspired, and the latest articles.",
                   "/perfumes/"),
    CARS_CAT: ("car", "The Cars &amp; Auto Parts Hub",
               "Our featured section for drivers — news and features first, "
               "then spare parts, in-car entertainment and road trip gear, shelf by shelf.",
               "/cars/"),
    DIGITAL_CAT: ("download", "The Digital Products Hub",
                  "Our featured section for software and downloads — the featured pick, "
                  "shelves for Software &amp; Apps, AI Tools, courses and templates, and the latest articles.",
                  "/digital/"),
}


def hub_items(cfg, shown_articles, shown_editorial):
    items = [a for a in list(shown_articles) + list(shown_editorial or [])
             if a.get("categorySlug") == cfg["cat"] and a.get(cfg["flag"])]
    return sorted(items, key=lambda a: last_updated(a), reverse=True)


def hub_row(a):
    return article_row(a) if is_article(a) else guide_card(a)


def hub_featured_html(a):
    """The hub's featured slot: the homepage featured-grid pattern,
    branched for guides (/reviews/) and articles (/articles/)."""
    cat = CATEGORIES.get(a["categorySlug"])
    ic = cat.get("iconName", "book-open") if cat else "book-open"
    cov = article_cover(a)
    plate_html = (f'<img src="{esc(cov)}" alt="" style="width:100%;height:100%;object-fit:cover">'
                  if cov else plate("icon", "", "Featured in the Hub", icon_name=ic,
                                    ratio="ratio-4x3", icon_bound=64))
    url = item_url(a)
    cta = "Read the article" if is_article(a) else "Read the guide"
    return f"""<section class="featured"><div class="wrap"><div class="featured-grid">
<a href="{url}">{plate_html}</a>
<div class="featured-copy">
<div class="meta-row"><span class="eyebrow"><b>Featured</b><span class="dot">&bull;</span>{esc(a.get('subcategory') or cat_name(a))}</span>{state_tag(a)}</div>
<h2><a href="{url}">{esc(a['title'])}</a></h2>
<p class="excerpt">{esc(a['excerpt'])}</p>
<div class="byline-strip"><div class="who"><b>By {author_link_html(a)}</b><span>{a['readTimeMinutes']} min read &middot; Updated {fmt_date(last_updated(a))}</span></div>
<a class="btn" href="{url}">{cta}</a></div>
</div></div></div></section>"""


def build_hub(cfg, shown_articles, shown_editorial=None):
    cat = CATEGORIES.get(cfg["cat"])
    cat_name_disp = cat["name"] if cat else cfg["title"]
    items = hub_items(cfg, shown_articles, shown_editorial)
    feat = next((a for a in items if a.get(cfg["feat"])), None) or (items[0] if items else None)
    shelf_lists = []
    for name, subs in cfg["shelves"]:
        shelf = [a for a in items if (a.get("subcategory") or "") in subs]
        if name in cfg["articles_first"]:
            shelf = sorted(shelf, key=lambda a: 0 if is_article(a) else 1)
        shelf_lists.append((name, shelf))
    for name, auds in cfg.get("audience_shelves") or []:
        shelf = [a for a in items if (a.get("audience") or "unisex") in auds]
        shelf_lists.append((name, shelf))
    chips = "".join(f'<a href="#shelf-{slugify(name)}">{esc(name)}</a>'
                    for name, shelf in shelf_lists if shelf)
    shop = commerce_section_html() if cfg["key"] == "digital" else ""
    if shop:
        chips += '<a href="#shop">Shop</a>' 
    note = f'\n<p class="lede">{esc(cfg["intro_note"])}</p>' if cfg["intro_note"] else ""
    hero = f"""<div class="hub-hero"><div class="wrap">
<p class="crumbs"><a href="/">Home</a><span class="sep">/</span><a href="/categories/{cfg['cat']}/">{esc(cat_name_disp)}</a><span class="sep">/</span>The Hub</p>
<span class="eyebrow"><b>{esc(S['siteName'])}</b><span class="dot">&bull;</span>Featured Section</span>
<h1>{esc(cfg['title'])}</h1>
<p class="lede">{esc(cat['description']) if cat else ''}</p>{note}
<div class="hub-chips">{chips}<a href="/categories/{cfg['cat']}/">Full category &rarr;</a></div>
</div></div>"""
    parts = [hero]
    if shop:
        parts.append(shop)
    if feat:
        parts.append(hub_featured_html(feat))
    if items:
        for name, shelf in shelf_lists:
            if not shelf:
                continue
            rows = "".join(hub_row(a) for a in shelf)
            parts.append(f"""<section class="block"><div class="wrap">
<div class="section-head"><h2 id="shelf-{slugify(name)}">{esc(name)}</h2><a class="view-all" href="/categories/{cfg['cat']}/">All {esc(cat_name_disp)} &rarr;</a></div>
<div class="guide-list">{rows}</div>
</div></section>""")
        if cfg["articles_strip"]:
            editorial = [a for a in items if is_article(a)]
            if editorial:
                rows = "".join(article_row(a) for a in editorial[:4])
                parts.append(f"""<section class="block"><div class="wrap">
<div class="section-head"><h2>Latest articles</h2><a class="view-all" href="/articles/">All articles &rarr;</a></div>
<div class="guide-list">{rows}</div>
</div></section>""")
        rows = "".join(hub_row(a) for a in items)
        parts.append(f"""<section class="block"><div class="wrap">
<div class="section-head"><h2>Everything in the hub</h2></div>
<div class="guide-list">{rows}</div>
</div></section>""")
    else:
        parts.append(f"""<div class="wrap"><section class="block">
<div class="empty-state">{icon(cfg['empty_icon'], 'ic ic-32')}<strong>{esc(cfg['empty_title'])}</strong>
<p>{esc(cfg['empty_text'])}</p></div>
</section></div>""")
    has_draft = any(a["status"] != "published" for a in items)
    write(f"{cfg['path']}/index.html",
          page(f"{cfg['title']} Hub | {S['siteName']}",
               cfg["meta"],
               f"/{cfg['path']}/", "\n".join(parts), draft=has_draft))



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


REACTION_EMOJIS = ["👍", "❤️", "🔥", "🤔", "👏"]  # same five as ShinobuTech


def reactions_html(a):
    """Reaction row (modelled on ShinobuTech's): five emoji buttons with
    counts from the article record's optional "reactions" object (emoji
    -> count, zero defaults) as the static baseline; when the Worker
    endpoint is set the live counts are fetched from <base>/reactions
    on page load and votes POST to <base>/react. While the endpoint is
    empty the buttons render with their counts but disabled — no vote
    is ever faked."""
    endpoint = (S.get("commentsEndpoint") or "").strip()
    counts = a.get("reactions") or {}
    dis = "" if endpoint else " disabled"
    title = "" if endpoint else ' title="Reactions open soon"'
    btns = "".join(
        f'<button type="button" class="rbtn" data-emoji="{e}" '
        f'aria-label="React {e}"{dis}{title}>'
        f'<span class="remo">{e}</span>'
        f'<span class="rcount">{int(counts.get(e, 0) or 0)}</span></button>'
        for e in REACTION_EMOJIS)
    note = "" if endpoint else ('<p class="react-note">Reactions open soon — '
                                 'voting switches on with comment posting.</p>')
    return (f'<div class="reactions"><span class="react-label">React to this page</span>'
            f'<div class="react-row">{btns}</div>{note}'
            f'<p class="react-err" hidden>Your reaction could not be recorded — '
            f'please try again.</p></div>')


def comment_form_html(a):
    """Comment form posting to the live-systems Worker (settings.
    commentsEndpoint is the Worker BASE URL; the form POSTs JSON to
    <base>/comment). While the endpoint is empty the form renders
    DISABLED with an honest opens-soon notice — no fake submission, no
    fake success message. Wire payload = the Worker contract exactly:
    {slug, name, email, body, parentId, company_website} — the Worker
    stores it as pending; the dashboard maps slug -> articleSlug when
    an approved comment is written into data.json."""
    endpoint = (S.get("commentsEndpoint") or "").strip()
    dis = "" if endpoint else " disabled"
    slug = esc(a["slug"])
    if endpoint:
        note = ""
    else:
        note = ('<p class="form-note">Comment posting opens soon — this form '
                'switches on as soon as the submission endpoint is configured. '
                'Until then it is disabled on purpose: nothing you type here is '
                'sent anywhere.</p>')
    return f"""{note}
<form class="comment-form" data-slug="{slug}" novalidate>
<div class="form-row"><label for="cm-name-{slug}">Name</label><input id="cm-name-{slug}" name="name" type="text" autocomplete="name" maxlength="60" required{dis}></div>
<div class="form-row"><label for="cm-email-{slug}">Email</label><input id="cm-email-{slug}" name="email" type="email" autocomplete="email" required{dis}><p class="field-note">Your email is never published.</p></div>
<div class="form-row"><label for="cm-body-{slug}">Comment</label><textarea id="cm-body-{slug}" name="body" rows="4" maxlength="1000" required{dis}></textarea></div>
<div class="hp-field" aria-hidden="true"><label>Company website<input type="text" name="company_website" tabindex="-1" autocomplete="off"{dis}></label></div>
<input type="hidden" name="slug" value="{slug}">
<input type="hidden" name="parentId" value="">
<p class="replying-to" hidden>Replying to <b class="replying-name"></b> <button type="button" class="reply-cancel">Cancel reply</button></p>
<p class="form-actions"><button class="btn accent" type="submit"{dis}>Post comment</button></p>
<p class="cm-ok" hidden>Thanks — your comment is awaiting moderation.</p>
<p class="cm-err" hidden>Could not post your comment — please check the fields and try again.</p>
</form>"""


ENGAGE_JS = """<script>
(function(){
  var sec=document.querySelector('.engage'); if(!sec) return;
  var EP='__ENDPOINT__'.replace(/\\/+$/,''), slug=sec.getAttribute('data-slug');
  function post(path,payload){
    return fetch(EP+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
      .then(function(r){ if(!r.ok) throw new Error('post'); return r.json().catch(function(){return {};}); });
  }
  function setCounts(counts){
    if(!counts) return;
    sec.querySelectorAll('.rbtn').forEach(function(b){
      var v=counts[b.getAttribute('data-emoji')];
      if(v!=null) b.querySelector('.rcount').textContent=String(v);
    });
  }
  /* --- reactions: live counts from the Worker on load, then votes --- */
  fetch(EP+'/reactions?slug='+encodeURIComponent(slug))
    .then(function(r){ return r.ok?r.json():null; })
    .then(function(j){ if(j&&j.counts) setCounts(j.counts); })
    .catch(function(){});
  var rerr=sec.querySelector('.react-err');
  sec.querySelectorAll('.rbtn').forEach(function(b){
    b.addEventListener('click',function(){
      var e=b.getAttribute('data-emoji');
      if(rerr) rerr.hidden=true;
      post('/react',{slug:slug,emoji:e})
      .then(function(j){
        if(j&&j.counts){ setCounts(j.counts); return; }
        var c=b.querySelector('.rcount');
        c.textContent=String((parseInt(c.textContent,10)||0)+1);
      })
      .catch(function(){ if(rerr) rerr.hidden=false; });
    });
  });
  /* --- comment form + reply targeting --- */
  var f=sec.querySelector('.comment-form'); if(!f) return;
  var parent=f.querySelector('input[name=parentId]'),
      rnote=f.querySelector('.replying-to'),
      rname=f.querySelector('.replying-name'),
      ok=f.querySelector('.cm-ok'), err=f.querySelector('.cm-err');
  sec.querySelectorAll('.reply-btn').forEach(function(b){
    b.addEventListener('click',function(){
      parent.value=b.getAttribute('data-parent')||'';
      if(rname) rname.textContent=b.getAttribute('data-name')||'';
      if(rnote) rnote.hidden=false;
      f.scrollIntoView({behavior:'smooth',block:'center'});
      var bd=f.querySelector('textarea[name=body]'); if(bd) bd.focus();
    });
  });
  var cancel=f.querySelector('.reply-cancel');
  if(cancel) cancel.addEventListener('click',function(){ parent.value=''; if(rnote) rnote.hidden=true; });
  f.addEventListener('submit',function(ev){
    ev.preventDefault();
    if(err) err.hidden=true; if(ok) ok.hidden=true;
    var btn=f.querySelector('button[type=submit]');
    btn.disabled=true; var old=btn.textContent; btn.textContent='Posting\\u2026';
    post('/comment',{slug:slug,parentId:parent.value||'',
        name:f.querySelector('input[name=name]').value.trim(),
        email:f.querySelector('input[name=email]').value.trim(),
        body:f.querySelector('textarea[name=body]').value.trim(),
        company_website:f.querySelector('input[name=company_website]').value})
    .then(function(){
      f.reset(); parent.value=''; if(rnote) rnote.hidden=true;
      btn.disabled=false; btn.textContent=old; if(ok) ok.hidden=false;
    })
    .catch(function(){ btn.disabled=false; btn.textContent=old; if(err) err.hidden=false; });
  });
})();
</script>"""


def engagement_script(a):
    """Client behaviour for reactions + the comment form. Emitted only
    when settings.commentsEndpoint is set — while it is empty the form
    and buttons are disabled and no script is needed."""
    endpoint = (S.get("commentsEndpoint") or "").strip()
    if not endpoint:
        return ""
    return ENGAGE_JS.replace("__ENDPOINT__", endpoint)


def article_comments(a):
    if not ENGAGEMENT_ON:
        return ""
    """The full reader engagement block: reactions + threaded comments
    + the comment form. Comment records keep the dashboard's exact
    shape (data.comments: id, name, email, articleSlug, status, body,
    createdAt, verifiedSupporter, officialReply/officialReplyAt, and an
    optional parentId for replies). Only status == "approved" records
    for this page's slug render — pending/rejected never do — threaded
    ONE level deep: top-level comments (no parentId, or a parentId that
    does not resolve to another approved top-level comment) with their
    replies indented under them. Emails are never published; official
    replies (officialReply on the record) carry the staff badge, and
    verified supporters — the record's verifiedSupporter flag or a name
    match against data.supporters verified entries — carry theirs."""
    endpoint = (S.get("commentsEndpoint") or "").strip()
    allc = DATA.get("comments") or []
    cs = [x for x in allc
          if x.get("articleSlug") == a["slug"] and x.get("status") == "approved"]
    cs = sorted(cs, key=lambda y: str(y.get("createdAt", "")))
    top_ids = {x.get("id") for x in cs if not x.get("parentId")}
    # a record whose parentId points at an approved top-level comment is
    # a reply; anything else approved renders at top level.
    tops = [x for x in cs if not (x.get("parentId") and x.get("parentId") in top_ids)]
    replies = {}
    for x in cs:
        pid = x.get("parentId")
        if pid and pid in top_ids:
            replies.setdefault(pid, []).append(x)
    sup_verified = {(x.get("name") or "").strip().lower()
                    for x in DATA.get("supporters", []) if x.get("verified")}

    def comment_item(x, is_reply=False):
        is_verified = (x.get("verifiedSupporter")
                       or (x.get("name") or "").strip().lower() in sup_verified)
        badge = (' <span class="verified-badge">Verified supporter</span>'
                 if is_verified else "")
        reply = ""
        if x.get("officialReply"):
            reply = (f'<div class="official-reply"><span class="or-badge">'
                     f'{esc(S["siteName"])} — Article author</span>'
                     f'<p>{esc(x["officialReply"])}</p></div>')
        reply_btn = ""
        if endpoint and not is_reply:
            reply_btn = (f'<p class="comment-actions"><button type="button" class="reply-btn" '
                         f'data-parent="{esc(x.get("id", ""))}" '
                         f'data-name="{esc(x.get("name", ""))}">Reply</button></p>')
        cls = "comment is-reply" if is_reply else "comment"
        return (f'<div class="{cls}"><p class="comment-meta"><b>{esc(x.get("name", ""))}</b>'
                f'{badge}<span>{fmt_date(x.get("createdAt", ""))}</span></p>'
                f'<p class="comment-body">{esc(x.get("body", ""))}</p>{reply}{reply_btn}</div>')

    items = ""
    for x in tops:
        items += comment_item(x)
        reps = replies.get(x.get("id"), [])
        if reps:
            items += ('<div class="comment-replies">'
                      + "".join(comment_item(r, is_reply=True) for r in reps) + "</div>")
    if not items:
        items = '<p class="comments-note">No comments yet — be the first.</p>'
    return (f'<section class="engage" data-slug="{esc(a["slug"])}">'
            f'{reactions_html(a)}'
            f'<div class="comments"><h2>Comments</h2>'
            f'<p class="comments-note">Comments are moderated before appearing. '
            f'Your email is never published.</p>{items}'
            f'<h3 class="comment-form-head">Leave a comment</h3>'
            f'{comment_form_html(a)}</div>'
            f'{engagement_script(a)}</section>')


def guide_support_block():
    """Quiet end-of-guide reader-support section (ruled, in-flow — never
    a popup, banner or floating element). The Ko-fi button renders only
    when a Ko-fi URL is set in settings; otherwise the block links to
    the supporters page instead of showing a dead button."""
    if kofi_url():
        cta = (f'<p><a class="btn accent" href="{esc(kofi_url())}" rel="noopener" '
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

    def section_md(heading, body, renderer=product_mini_card):
        # In-prose <product-card> tokens render the compact mini card;
        # pick blocks pass product_card explicitly so pick sections keep
        # their full Wirecutter rendering.
        text = (f"## {heading}\n\n{body}" if heading else body)
        return md(text, toc_map=toc_map, product_renderer=renderer)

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
                    parts.append(section_md(sections[i][0], sections[i][1],
                                            renderer=product_card))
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
                                 + md(text, toc_map=toc_map, product_renderer=product_mini_card))
                    toc_entries.append(("what-to-look-forward-to", "What to look forward to"))
                elif i is not None:
                    parts.append('<h2 id="what-to-look-forward-to">What to look forward to</h2>'
                                 + md(sections[i][1], toc_map=toc_map,
                                      product_renderer=product_mini_card))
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
                # A leftover section whose whole body is one product-card
                # tag is an unmatched pick section — keep its full card;
                # anything else is prose and gets the mini card.
                solo = re.fullmatch(r'<product-card\b[^>]*></product-card>',
                                    b.strip())
                parts.append(section_md(h, b, renderer=product_card)
                             if solo else section_md(h, b))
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
        # Per-section rendering: a section whose whole body is one
        # product-card tag is a pick section (full card); every other
        # section is prose (mini card for inserted tokens).
        legacy_parts = []
        for h, b in parse_sections(content):
            text = (f"## {h}\n\n{b}" if h else b)
            solo = re.fullmatch(r'<product-card\b[^>]*></product-card>',
                                b.strip())
            legacy_parts.append(md(text, toc_map=toc_map,
                                   product_renderer=(product_card if solo
                                                     else product_mini_card)))
        content_html = (verdict_box + "\n".join(legacy_parts)
                        + generated_comparison(a) + faq_html)
        toc_entries = [(t["id"], t["title"]) for t in a.get("tableOfContents", [])]

    body_content = insert_in_article_ad(content_html)
    # S2: the research-score basis/methodology note appears exactly ONCE
    # per guide — right after the picks-at-a-glance box when there is
    # one, otherwise at the top of the article body.
    if any(PRODUCTS.get(pid, {}).get("researchScores") for pid in a.get("productIds", [])):
        if SCORES_NOTE not in body_content:
            if verdict_box and verdict_box in body_content:
                body_content = body_content.replace(verdict_box, verdict_box + SCORES_NOTE, 1)
            else:
                body_content = SCORES_NOTE + body_content
    toc_items = "".join(
        f'<li><a href="#{esc(tid)}">{esc(ttl)}</a></li>' for tid, ttl in toc_entries)
    toc = (f'<details class="toc-bar"><summary>Sections in this article {icon("chevron-down")}</summary>'
           f'<ul>{toc_items}</ul></details>') if toc_items else ""

    # S9: no Quick Picks sidebar widget (the at-a-glance box does that
    # job; the mobile pick bar below is separate and stays).
    # S7: the sidebar support widget is now just a simple text link.
    sidebar = f"""<aside class="article-side">
<p class="side-support"><a href="/supporters/">Support {esc(S['siteName'])} &rarr;</a></p>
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
              f'<a href="/categories/{esc(a["categorySlug"])}/">{esc(cat_name(a))}</a>'
              f'<span class="sep">/</span>{esc(a["subcategory"])}')
    # mobile pick bar (article pages only)
    mobile_bar = ""
    if top_pick:
        mobile_bar = (f'<div class="mobile-pick-bar" id="mobilePickBar">'
                      f'<span class="mpb-label">Our pick: <b>{esc(top_pick["name"])}</b></span>'
                      f'<a href="#pick-{esc(top_pick["id"])}">View pick</a>'
                      f'<button id="mobilePickClose" aria-label="Dismiss pick bar">{icon("x")}</button></div>')
    # related guides: same category first, else latest shown (guides
    # only — ordinary articles live under /articles/, not /reviews/)
    shown = [x for x in DATA["articles"]
             if visible(x) and x["id"] != a["id"] and not is_article(x)]
    same_cat = [x for x in shown if x["categorySlug"] == a["categorySlug"]]
    rel = same_cat or shown
    related = ""
    if rel:
        rows = "".join(guide_card(x) for x in rel[:3])
        if same_cat:
            more_link = (f'<a class="view-all" href="/categories/{esc(a["categorySlug"])}/">'
                         f'More in {esc(cat_name(a))} &rarr;</a>')
        else:
            more_link = '<a class="view-all" href="/categories/">Browse categories &rarr;</a>'
        related = (f'<section class="related"><div class="section-head"><h2>More guides</h2>'
                   f'{more_link}</div>'
                   f'<div class="guide-list">{rows}</div></section>')
    # JSON-LD Article — no aggregateRating, no fake metrics, no datePublished.
    # Author: the resolved author record as a Person (name only, nothing
    # invented) when the slug resolves; otherwise the raw byline string.
    _rec = resolve_author(a)
    _author_ld = ({"@type": "Person", "name": _rec["name"]} if _rec
                  else {"@type": "Organization", "name": a["author"]})
    _ld = {"@context": "https://schema.org", "@type": "Article",
           "headline": a["title"], "description": a.get("seoDescription", a["excerpt"]),
           "datePublished": a.get("publishAt") or a.get("updatedAt") or updated,
           "dateModified": updated,
           "author": _author_ld,
           "publisher": {"@type": "Organization", "name": S["siteName"], "url": BASE + "/"},
           "mainEntityOfPage": canon}
    _img = _resolve_media_url(a.get("ogImage") or a.get("cover") or "")
    if _img:
        _ld["image"] = _img
    art_ld = json.dumps(_ld, ensure_ascii=False)
    bc_ld = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList",
                        "itemListElement": [
                            {"@type": "ListItem", "position": 1, "name": "Home",
                             "item": BASE + "/"},
                            {"@type": "ListItem", "position": 2, "name": cat_name(a),
                             "item": BASE + f"/categories/{a['categorySlug']}/"},
                            {"@type": "ListItem", "position": 3, "name": a["title"],
                             "item": canon}]}, ensure_ascii=False)
    faq_ld = ""
    faq_sec = next((b for h, b in parse_sections(a["content"])
                    if h == "Frequently Asked Questions"), "")
    if faq_sec:
        qa = [{"@type": "Question", "name": q,
               "acceptedAnswer": {"@type": "Answer",
                                  "text": re.sub(r"\[\[digital:[\w-]+\]\]", "",
                                                 " ".join(paras)).strip()}}
              for q, paras in parse_faq(faq_sec)]
        if qa:
            faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage",
                                 "mainEntity": qa}, ensure_ascii=False)
    head_extra = f'<script type="application/ld+json">{art_ld}</script>'
    head_extra += f'\n<script type="application/ld+json">{bc_ld}</script>'
    if faq_ld:
        head_extra += f'\n<script type="application/ld+json">{faq_ld}</script>' 
    og_image = _resolve_media_url(a.get("ogImage") or a.get("cover") or "")
    glance_html = "" if blocks else ""
    body = f"""<header class="article-head">
<p class="crumbs">{crumbs}</p>
<h1>{esc(a['title'])}</h1>
<p class="dek">{esc(a['subtitle'])}</p>
<div class="meta-bar">
<div class="who"><span class="avatar-plate">{esc(initials(author_name(a)))}</span><div><b>By {author_link_html(a)}</b><span>Last updated {fmt_date(updated)} &middot; {a['readTimeMinutes']} min read</span></div></div>
{share}
{reading_ctl_html()}
</div>
</header>
<div class="article-hero">{plate("icon", "", cat_name(a), icon_name=cic, ratio="ratio-16x9")}</div>
<div class="article-layout">
<main class="article-main">
<p class="article-disclosure">We may earn a commission when you buy through links on this page — at no extra cost to you. <a href="/affiliate-disclosure/">Full disclosure</a></p>
{toc}
{"" if blocks else ""}
<div class="article-body">
{body_content}
</div>
{guide_support_block()}
{closing_link_html(a)}{adsense_unit("articleEndId")}{article_comments(a)}
</main>
{sidebar}
</div>
{related}
{mobile_bar}"""
    write(f"reviews/{a['slug']}/index.html",
          page(a["seoTitle"] or a["title"], a["seoDescription"] or a["excerpt"], f"/reviews/{a['slug']}/", body,
               draft=(a["status"] != "published"),
               head_extra=head_extra, og_type="article",
               og_image=og_image, reading=True))


def build_article_page(a):
    """B1: an ordinary ARTICLE at /articles/<slug>/ — breadcrumb
    (Home / Articles / <Category>), headline, serif dek, byline + date
    + share row, hero plate, a TOC generated from the content's ##
    headings, the serif body, a keywords row, related guides AND
    related articles (same category first), then comments + reactions.
    No picks, no prices, no buy buttons — editorial only."""
    updated = last_updated(a)
    cat = CATEGORIES.get(a["categorySlug"])
    cic = cat.get("iconName", "book-open") if cat else "book-open"
    # TOC generated from the Markdown content headings (heading anchor
    # ids only — the owner removed the visible "Sections in this
    # article" bar from ordinary articles on 2026-12-08; guides keep
    # theirs in guide_page above).
    toc_entries = []
    for ln in (a.get("content") or "").split("\n"):
        if ln.startswith("## "):
            t = ln[3:].strip()
            toc_entries.append((slugify(t), t))
    toc_map = {t: i for i, t in toc_entries}
    toc = ""
    body_content = insert_in_article_ad(md(a.get("content") or "", toc_map=toc_map,
                                           product_renderer=product_mini_card))
    canon = BASE + f"/articles/{a['slug']}/"
    q_url = urllib.parse.quote(canon, safe="")
    q_title = urllib.parse.quote(a["title"], safe="")
    share = f"""<div class="share-row">
<a class="share-btn" href="https://www.facebook.com/sharer/sharer.php?u={q_url}" target="_blank" rel="noopener" aria-label="Share on Facebook">{icon("facebook")}</a>
<a class="share-btn" href="https://twitter.com/intent/tweet?url={q_url}&amp;text={q_title}" target="_blank" rel="noopener" aria-label="Share on X">{icon("twitter")}</a>
<a class="share-btn" href="mailto:?subject={q_title}&amp;body={q_url}" aria-label="Share by email">{icon("mail")}</a>
<button class="share-btn" onclick="window.print()" aria-label="Print this article">{icon("printer")}</button>
</div>"""
    crumbs = (f'<a href="/">Home</a><span class="sep">/</span>'
              f'<a href="/articles/">Articles</a>'
              f'<span class="sep">/</span>'
              f'<a href="/categories/{esc(a["categorySlug"])}/">{esc(cat_name(a))}</a>')
    kw = ""
    if a.get("keywords"):
        chips = "".join(f'<span class="kw-chip">{esc(k)}</span>' for k in a["keywords"])
        kw = f'<p class="keywords-row"><b>Keywords</b>{chips}</p>'
    # related: guides AND articles, same category first, then others;
    # self excluded.
    others = [x for x in DATA["articles"] if visible(x) and x["id"] != a["id"]]
    ordered = ([x for x in others if x["categorySlug"] == a["categorySlug"]]
               + [x for x in others if x["categorySlug"] != a["categorySlug"]])
    rel_guides = [x for x in ordered if not is_article(x)][:3]
    rel_articles = [x for x in ordered if is_article(x)][:3]
    related = ""
    if rel_guides or rel_articles:
        parts = ""
        if rel_guides:
            parts += ('<div class="guide-list">'
                      + "".join(guide_card(x) for x in rel_guides) + "</div>")
        if rel_articles:
            parts += ('<div class="guide-list">'
                      + "".join(article_row(x) for x in rel_articles) + "</div>")
        related = (f'<section class="related"><div class="section-head">'
                   f'<h2>Related reading</h2></div>{parts}</section>')
    _rec = resolve_author(a)
    _author_ld = ({"@type": "Person", "name": _rec["name"]} if _rec
                  else {"@type": "Organization", "name": a["author"]})
    _ld = {"@context": "https://schema.org", "@type": "Article",
           "headline": a["title"],
           "description": a.get("seoDescription", a["excerpt"]),
           "datePublished": a.get("publishAt") or a.get("updatedAt") or updated,
           "dateModified": updated,
           "author": _author_ld,
           "publisher": {"@type": "Organization", "name": S["siteName"], "url": BASE + "/"},
           "mainEntityOfPage": canon}
    _img = _resolve_media_url(a.get("ogImage") or a.get("cover") or "")
    if _img:
        _ld["image"] = _img
    art_ld = json.dumps(_ld, ensure_ascii=False)
    bc_ld = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList",
                        "itemListElement": [
                            {"@type": "ListItem", "position": 1, "name": "Home",
                             "item": BASE + "/"},
                            {"@type": "ListItem", "position": 2, "name": cat_name(a),
                             "item": BASE + f"/categories/{a['categorySlug']}/"},
                            {"@type": "ListItem", "position": 3, "name": a["title"],
                             "item": canon}]}, ensure_ascii=False)
    head_extra = (f'<script type="application/ld+json">{art_ld}</script>'
                  f'\n<script type="application/ld+json">{bc_ld}</script>')
    og_image = _resolve_media_url(a.get("ogImage") or a.get("cover") or "")
    dek = a.get("subtitle") or a.get("excerpt", "")
    sidebar = f"""<aside class="article-side">
<p class="side-support"><a href="/supporters/">Support {esc(S['siteName'])} &rarr;</a></p>
</aside>"""
    body = f"""<header class="article-head">
<p class="crumbs">{crumbs}</p>
<h1>{esc(a['title'])}</h1>
<p class="dek">{esc(dek)}</p>
<div class="meta-bar">
<div class="who"><span class="avatar-plate">{esc(initials(author_name(a)))}</span><div><b>By {author_link_html(a)}</b><span>Last updated {fmt_date(updated)} &middot; {a['readTimeMinutes']} min read</span></div></div>
{share}
{reading_ctl_html()}
</div>
</header>
<div class="article-hero">{plate("icon", "", cat_name(a), icon_name=cic, ratio="ratio-16x9")}</div>
<div class="article-layout">
<main class="article-main">
{toc}
<div class="article-body">
{body_content}
</div>
{kw}
{closing_link_html(a)}{adsense_unit("articleEndId")}{article_comments(a)}
</main>
{sidebar}
</div>
{related}"""
    write(f"articles/{a['slug']}/index.html",
          page(a["seoTitle"] or a["title"], a["seoDescription"] or a["excerpt"],
               f"/articles/{a['slug']}/", body,
               draft=(a["status"] != "published"),
               head_extra=head_extra, og_type="article",
               og_image=og_image, reading=True))


def build_deals(shown_deals, shown_articles):
    if shown_deals:
        cards = ('<div class="grid grid-3">'
                 + splice_listing_ad([deal_card(d, shown_articles) for d in shown_deals]) + "</div>")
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
<p style="margin:0 0 6px"><a href="/brands/{esc(b['slug'])}/">Products &amp; guides &rarr;</a></p>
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


def build_brand_page(b, shown_articles):
    """S19: one page per brand — its products (products store the brand
    as a name string, matched against the brand record's name) and the
    guides featuring those products."""
    prods = [p for p in DATA["products"] if p.get("brand") == b["name"]]
    prod_ids = {p["id"] for p in prods}
    guides = [a for a in shown_articles if prod_ids & set(a.get("productIds", []))]
    meta_bits = []
    if b.get("country"):
        meta_bits.append(esc(b["country"]))
    if b.get("foundedYear"):
        meta_bits.append(f"Founded {b['foundedYear']}")
    if b.get("website"):
        meta_bits.append(f'<a href="{esc(b["website"])}" rel="noopener" target="_blank">Visit website &rarr;</a>')
    if prods:
        rows = ""
        for p in prods:
            art = article_for_product(p["id"], shown_articles)
            if art:
                pname = (f'<a href="/reviews/{esc(art["slug"])}/#pick-{esc(p["id"])}">'
                         f'{esc(p["name"])}</a>')
            else:
                pname = esc(p["name"])
            rows += (f'<div class="brand-product">'
                     f'{plate("brand", initials(p["brand"]), f"Model {p["model"]}", ratio="ratio-4x3")}'
                     f'<div><h3>{pname}</h3><p>{esc(p["summary"])}</p></div></div>')
        products_html = f'<div class="brand-products">{rows}</div>'
    else:
        products_html = ('<div class="empty-state">' + icon("tag", "ic ic-32") +
                         '<strong>No products from this brand in our guides yet.</strong>'
                         '<p>Coverage is editorial — a brand appears here through the products '
                         'our research picks, never by payment.</p></div>')
    if guides:
        guides_html = ('<div class="guide-list">'
                       + "".join(guide_card(a) for a in guides) + "</div>")
    elif prods:
        guides_html = ('<p class="topics-line">Guides featuring these products are '
                       'still in research.</p>')
    else:
        guides_html = ""
    crumbs = (f'<a href="/">Home</a><span class="sep">/</span>'
              f'<a href="/brands/">Brands</a><span class="sep">/</span>{esc(b["name"])}')
    body = f"""{light_head(crumbs, b['name'], b['description'])}
<div class="wrap">
<p class="topics-line">{" &middot; ".join(meta_bits)}</p>
<section class="block"><div class="section-head"><h2>Products in our guides</h2></div>{products_html}</section>
{f'<section class="block"><div class="section-head"><h2>Guides featuring {esc(b["name"])}</h2></div>{guides_html}</section>' if guides_html else ""}
</div>"""
    write(f"brands/{b['slug']}/index.html",
          page(f"{b['name']} | Brands | {S['siteName']}", b["description"],
               f"/brands/{b['slug']}/", body))


def build_author_page(rec, shown_articles):
    """S11c: /author/<slug>/ — name, role, bio and avatar (or initials
    plate), plus that author's guides (same visibility rules as every
    other listing: published only in the production build)."""
    arts = [a for a in shown_articles if a.get("author") == rec["slug"]]
    if arts:
        listing = ('<div class="guide-list">'
                   + "".join(guide_card(a) for a in arts) + "</div>")
    else:
        listing = ('<div class="empty-state">' + icon("book-open", "ic ic-32") +
                   '<strong>No guides published yet.</strong>'
                   '<p>Guides by this author are in research now and appear here '
                   'once they are published.</p></div>')
    bio = f'<p class="author-bio">{esc(rec["bio"])}</p>' if (rec.get("bio") or "").strip() else ""
    role = f'<p class="author-role">{esc(rec["role"])}</p>' if (rec.get("role") or "").strip() else ""
    tagline = f'<p class="author-role">{esc(rec["tagline"])}</p>' if (rec.get("tagline") or "").strip() else ""
    _soc = rec.get("socials") or {}
    soc_links = "".join(
        f'<p class="author-role"><a href="{esc(_soc[k])}" rel="noopener" target="_blank">{lbl}</a></p>'
        for k, lbl in (("x", "X"), ("youtube", "YouTube"), ("instagram", "Instagram"), ("web", "Website"))
        if str(_soc.get(k) or "").strip())
    crumbs = (f'<a href="/">Home</a><span class="sep">/</span>'
              f'<a href="/team/">Team</a><span class="sep">/</span>{esc(rec["name"])}')
    desc = (rec.get("bio") or "").strip() or f"{rec['name']} — {rec.get('role', 'Author')} at {S['siteName']}."
    body = f"""{light_head(crumbs, rec['name'], desc)}
<div class="wrap">
<div class="author-head">{author_avatar_html(rec, big=True)}<div>{role}{tagline}{bio}{soc_links}</div></div>
<section class="block"><div class="section-head"><h2>Guides by {esc(rec['name'])}</h2></div>{listing}</section>
</div>"""
    write(f"author/{rec['slug']}/index.html",
          page(f"{rec['name']} | {S['siteName']}", desc,
               f"/author/{rec['slug']}/", body))


def build_team(shown_articles):
    """S11c: /team/ — every author with role, bio and avatar/initials."""
    if DATA.get("authors"):
        rows = ""
        for rec in [r for r in DATA["authors"] if r.get("showTeam") is not False]:
            n = sum(1 for a in shown_articles if a.get("author") == rec["slug"])
            role = f'<p class="author-role">{esc(rec["role"])}</p>' if (rec.get("role") or "").strip() else ""
            bio = f'<p class="author-bio">{esc(rec["bio"])}</p>' if (rec.get("bio") or "").strip() else ""
            count = f'<p class="cs-state">{n} published {"guide" if n == 1 else "guides"}</p>' if not PREVIEW else f'<p class="cs-state">{n} {"guide" if n == 1 else "guides"} in this build</p>'
            rows += (f'<div class="team-row">{author_avatar_html(rec)}<div>'
                     f'<h3><a href="/author/{esc(rec["slug"])}/">{esc(rec["name"])}</a></h3>'
                     f'{role}{bio}{count}</div></div>')
        listing = f'<div class="team-list">{rows}</div>'
    else:
        listing = ('<div class="empty-state">' + icon("users", "ic ic-32") +
                   '<strong>No team members listed yet.</strong>'
                   '<p>Author profiles appear here as they are added.</p></div>')
    crumbs = '<a href="/">Home</a><span class="sep">/</span>Team'
    body = f"""{light_head(crumbs, "Team",
               "The people behind NormanPicks guides — who researches and writes what you read.")}
<div class="wrap">
<section class="block">{listing}</section>
</div>"""
    write("team/index.html",
          page(f"Team | {S['siteName']}",
               "The NormanPicks team — authors and their guides.",
               "/team/", body))


CONTACT_JS = """<script>
(function(){
  var f=document.querySelector('.contact-form'); if(!f) return;
  var EP=f.getAttribute('data-endpoint').replace(/\\/+$/,'');
  var ok=f.querySelector('.cf-ok'), err=f.querySelector('.cf-err');
  f.addEventListener('submit',function(ev){
    ev.preventDefault();
    if(err) err.hidden=true; if(ok) ok.hidden=true;
    var btn=f.querySelector('button[type=submit]');
    btn.disabled=true; var old=btn.textContent; btn.textContent='Sending\\u2026';
    fetch(EP+'/contact',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
        name:f.querySelector('input[name=name]').value.trim(),
        email:f.querySelector('input[name=email]').value.trim(),
        subject:f.querySelector('input[name=subject]').value.trim(),
        body:f.querySelector('textarea[name=message]').value.trim(),
        company_website:f.querySelector('input[name=company_website]').value})})
    .then(function(r){ if(!r.ok) throw new Error('post'); f.reset();
      btn.disabled=false; btn.textContent=old; if(ok) ok.hidden=false; })
    .catch(function(){ btn.disabled=false; btn.textContent=old; if(err) err.hidden=false; });
  });
})();
</script>"""


def contact_form_html():
    """S12: real contact form, wired to the live-systems Worker
    (settings.contactFormEndpoint is the Worker BASE URL; the form
    POSTs JSON {name, email, subject, body, company_website} to
    <base>/contact — the Worker contract exactly). While no endpoint
    is configured the form renders DISABLED with an honest note — no
    fake submit, no success message. The honeypot field
    (company_website) is hidden from humans off-screen."""
    endpoint = (S.get("contactFormEndpoint") or "").strip()
    dis = "" if endpoint else " disabled"
    if endpoint:
        note = ""
    else:
        note = ('<p class="form-note">This form is not active yet — it switches on as soon as '
                'a form endpoint is configured. Until then, please reach us through the '
                'other contact options on this page.</p>')
    script = CONTACT_JS if endpoint else ""
    return f"""{note}
<form class="contact-form" data-endpoint="{esc(endpoint)}" novalidate>
<div class="form-row"><label for="cf-name">Name</label><input id="cf-name" name="name" type="text" autocomplete="name"{dis}></div>
<div class="form-row"><label for="cf-email">Email</label><input id="cf-email" name="email" type="email" autocomplete="email"{dis}></div>
<div class="form-row"><label for="cf-subject">Subject</label><input id="cf-subject" name="subject" type="text"{dis}></div>
<div class="form-row"><label for="cf-message">Message</label><textarea id="cf-message" name="message" rows="6"{dis}></textarea></div>
<div class="hp-field" aria-hidden="true"><label>Company website<input type="text" name="company_website" tabindex="-1" autocomplete="off"{dis}></label></div>
<p class="form-actions"><button class="btn accent" type="submit"{dis}>Send message</button></p>
<p class="cf-ok" hidden>Thanks — your message is on its way. We read everything.</p>
<p class="cf-err" hidden>Could not send your message — please check the fields and try again.</p>
</form>{script}"""


NL_JS = """<script>
(function(){
  var EP='__ENDPOINT__'.replace(/\\/+$/,'');
  document.querySelectorAll('.nl-form').forEach(function(f){
    f.addEventListener('submit',function(ev){
      ev.preventDefault();
      var ok=f.querySelector('.nl-ok'), err=f.querySelector('.nl-err');
      if(err) err.hidden=true; if(ok) ok.hidden=true;
      var btn=f.querySelector('button[type=submit]');
      btn.disabled=true; var old=btn.textContent; btn.textContent='Joining\\u2026';
      fetch(EP+'/subscribe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
          email:f.querySelector('input[name=email]').value.trim(),
          company_website:f.querySelector('input[name=company_website]').value})})
      .then(function(r){ if(!r.ok) throw new Error('post'); f.reset();
        btn.disabled=false; btn.textContent=old; if(ok) ok.hidden=false; })
      .catch(function(){ btn.disabled=false; btn.textContent=old; if(err) err.hidden=false; });
    });
  });
})();
</script>"""


def newsletter_form_html(uid, with_script=False):
    """Quiet newsletter signup (footer of every page + the Supporters
    page). settings.newsletterEndpoint is the live-systems Worker BASE
    URL; the form POSTs JSON {email, company_website} to
    <base>/subscribe. While the endpoint is empty the form renders in
    its honest inactive state — disabled, with an opens-soon note and
    no submission script. The binding script is emitted once per page
    (with the footer instance) and binds every .nl-form on the page."""
    endpoint = NEWSLETTER_EP
    dis = "" if endpoint else " disabled"
    if endpoint:
        note = '<p class="nl-note">New guides and checked deals, straight to your inbox. No spam.</p>'
    else:
        note = ('<p class="nl-note">Newsletter signup opens soon — it switches on as soon as '
                'the subscription endpoint is configured. Nothing you type here is sent anywhere until then.</p>')
    script = NL_JS.replace("__ENDPOINT__", endpoint) if (endpoint and with_script) else ""
    return f"""<form class="nl-form" novalidate>
<label class="nl-label" for="nl-email-{uid}">{esc(S['siteName'])} by email</label>
<div class="nl-row"><input id="nl-email-{uid}" name="email" type="email" autocomplete="email" placeholder="you@example.com" required{dis}><button class="btn accent" type="submit"{dis}>Subscribe</button></div>
<div class="hp-field" aria-hidden="true"><label>Company website<input type="text" name="company_website" tabindex="-1" autocomplete="off"{dis}></label></div>
{note}
<p class="nl-ok" hidden>You're on the list — welcome.</p>
<p class="nl-err" hidden>That email could not be subscribed — please check it and try again.</p>
</form>{script}"""


def build_supporters():
    p = DATA["pages"]["supporters"]
    content_html = md(p["body"], product_renderer=product_mini_card)
    support_btns = ""
    if patreon_url():
        support_btns += (f'<p><a class="btn accent" href="{esc(patreon_url())}" '
                         f'rel="noopener" target="_blank">Join on Patreon</a></p>')
    if kofi_url():
        support_btns += (f'<p><a class="btn accent" href="{esc(kofi_url())}" '
                         f'rel="noopener" target="_blank">Support on Ko-fi</a></p>')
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
{support_btns}
<div class="nl-box"><h3>Get new guides by email</h3>
{newsletter_form_html("supporters")}</div>
{wall}
</div></div>"""
    write("supporters/index.html", page(f"{p['title']} | {S['siteName']}", p["seoDescription"],
                                        "/supporters/", body))


# ---------------------------------------------------------------- advertise
# Hybrid page (harvested from ShinobuTech's /advertise/, adapted): copy is
# dashboard-managed in data.json's top-level "advertise" object (ST's shape:
# hero_title, hero_intro, contact_intro, why[], formats[], steps[], faq[]),
# placements/specs are fixed display specs below, and the try-your-ad
# preview tool is fully client-side — file, image URL or text creative are
# fitted into a mock NormanPicks page frame and never leave the browser.
# HONESTY: no audience/traffic/reach numbers anywhere, and no rate card —
# advertising is not currently sold; the page invites enquiries only.
AD_SLOTS = [
    ("category", "Category banner", "970 × 250",
     "Across the top of a category page, above its guides."),
    ("leaderboard", "Homepage leaderboard", "728 × 90",
     "The classic strip on the homepage, below the masthead area."),
    ("inguide", "In-guide placement", "336 × 280",
     "Inside a buying guide, between pick sections — beside the research "
     "a reader is using to decide."),
    ("deals", "Deals page placement", "300 × 250",
     "On the deals page, alongside checked price drops."),
    ("sidebar", "Guide sidebar", "300 × 600",
     "The tall rail beside a guide. It stays in view while readers scroll."),
]

AD_TOOL_JS = """<script>
(function(){
var SLOTS={category:[970,250],leaderboard:[728,90],inguide:[336,280],deals:[300,250],sidebar:[300,600]};
var cur='inguide';
var btns=document.querySelectorAll('.slotbtn'),zones=document.querySelectorAll('.adzone'),
    fi=document.getElementById('adFile'),urlIn=document.getElementById('adUrl'),
    headIn=document.getElementById('adHeadline'),textIn=document.getElementById('adText');
function zone(){return document.querySelector('.adzone[data-zone="'+cur+'"]');}
function arm(){zones.forEach(function(z){var on=z.dataset.zone===cur;z.classList.toggle('active',on);
  var lab=z.querySelector('.zlab');if(lab)lab.textContent=(on?'Selected \\u00b7 click to drop a creative file, or use the fields above \\u00b7 ':'')+z.dataset.dim;});}
function clearZone(z){z.querySelectorAll('img,.adtext').forEach(function(n){n.remove();});
  var lab=z.querySelector('.zlab');if(lab)lab.style.display='';}
function setImage(src){var z=zone();if(!z)return;clearZone(z);
  var img=document.createElement('img');img.src=src;img.alt='Your creative preview';
  z.appendChild(img);var lab=z.querySelector('.zlab');if(lab)lab.style.display='none';}
function setText(){var z=zone();if(!z)return;var h=headIn.value.trim(),t=textIn.value.trim();
  if(!h&&!t)return;clearZone(z);var d=document.createElement('div');d.className='adtext';
  if(h){var s=document.createElement('strong');s.textContent=h;d.appendChild(s);}
  if(t){var p=document.createElement('span');p.textContent=t;d.appendChild(p);}
  var tag=document.createElement('em');tag.textContent='Ad';d.appendChild(tag);z.appendChild(d);
  var lab=z.querySelector('.zlab');if(lab)lab.style.display='none';}
btns.forEach(function(b){b.addEventListener('click',function(){
  btns.forEach(function(x){x.classList.remove('on')});b.classList.add('on');cur=b.dataset.slot;arm();});});
zones.forEach(function(z){z.addEventListener('click',function(){if(z.dataset.zone===cur)fi.click();});});
if(fi){fi.addEventListener('change',function(){var f=fi.files&&fi.files[0];if(!f)return;
  var r=new FileReader();r.onload=function(){setImage(r.result);};r.readAsDataURL(f);fi.value='';});}
if(urlIn){urlIn.addEventListener('change',function(){var v=urlIn.value.trim();if(v)setImage(v);});}
if(headIn){headIn.addEventListener('input',setText);}
if(textIn){textIn.addEventListener('input',setText);}
arm();
})();
</script>"""


def build_advertise():
    adv = DATA.get("advertise") or {}
    def _a(key, default=""):
        v = adv.get(key)
        return v if v not in (None, "") else default
    why = "".join(
        f'<div class="method-card"><div class="num">0{i + 1}</div>'
        f'<h3>{esc(w.get("t") or "")}</h3><p>{esc(w.get("b") or "")}</p></div>'
        for i, w in enumerate(adv.get("why") or []))
    formats = "".join(
        f'<div class="method-card"><h3>{esc(w.get("t") or "")}</h3>'
        f'<p>{esc(w.get("b") or "")}</p></div>'
        for w in (adv.get("formats") or []))
    steps = "".join(
        f'<div class="method-card"><div class="num">0{i + 1}</div>'
        f'<h3>{esc(s.get("t") or "")}</h3><p>{esc(s.get("b") or "")}</p></div>'
        for i, s in enumerate(adv.get("steps") or []))
    faq = "".join(
        f'<details class="faq-item"><summary>{esc(f.get("q") or "")}</summary>'
        f'<div class="faq-body"><p>{esc(f.get("a") or "")}</p></div></details>'
        for f in (adv.get("faq") or []))
    spaces = "".join(
        f'<div class="space-card"><div class="space-draw" '
        f'style="height:{max(34, min(110, int(dim.split(chr(215))[1]) // 4))}px">{esc(dim)}</div>'
        f'<h3>{esc(name)}</h3><p>{esc(desc)}</p></div>'
        for _k, name, dim, desc in AD_SLOTS)
    slot_btns = "".join(
        f'<button type="button" class="slotbtn{" on" if k == "inguide" else ""}" '
        f'data-slot="{k}">{esc(name)} &middot; {esc(dim)}</button>'
        for k, name, dim, _d in AD_SLOTS)
    body = f"""<div class="wrap">
<div class="page-head"><h1>{esc(_a('hero_title', 'Advertise with us'))}</h1>
<p class="lede">{esc(_a('hero_intro'))}</p>
<p><a class="btn ghost" href="#try">Try your ad &darr;</a> <a class="btn" href="/contact/">Register interest</a></p></div>
<section class="block adv-block"><h2>Why advertise with us</h2>
<div class="method-grid">{why}</div></section>
<section class="block adv-block"><h2>Placements and sizes</h2>
<p class="adv-note">Five defined placements, drawn to scale. Advertising is not currently sold — these are the specs we are preparing, shown so you can judge the fit and preview a creative.</p>
<div class="space-grid">{spaces}</div></section>
<section class="block adv-block" id="try"><h2>Try your ad — in a NormanPicks page frame</h2>
<p class="adv-note">Pick a placement, then click the highlighted zone to drop in a creative file, paste an image URL, or type a headline and a line of copy. The preview is fitted into a mock of a NormanPicks guide page exactly as the placement is defined. <strong>Everything happens in your browser</strong> — no file, URL or text is uploaded, stored or sent anywhere.</p>
<div class="slotbtns">{slot_btns}</div>
<div class="ad-fields">
<label>Image URL <input id="adUrl" type="url" placeholder="https://example.com/your-creative.jpg"></label>
<label>Headline <input id="adHeadline" type="text" maxlength="90" placeholder="Your headline"></label>
<label>Copy <input id="adText" type="text" maxlength="160" placeholder="One honest line of copy"></label>
</div>
<input type="file" id="adFile" accept="image/*" hidden>
<div class="admock">
<div class="mmast"><span class="mword">Norman<span>Picks</span></span><span class="mnav"><i></i><i></i><i></i></span></div>
<div class="adzone" data-zone="category" data-dim="970 × 250" style="aspect-ratio:970/250"><span class="zlab">970 × 250</span></div>
<div class="adzone" data-zone="leaderboard" data-dim="728 × 90" style="aspect-ratio:728/90"><span class="zlab">728 × 90</span></div>
<div class="mrow"><div class="mcol">
<div class="mhero"><i></i></div>
<div class="adzone" data-zone="inguide" data-dim="336 × 280" style="aspect-ratio:336/280"><span class="zlab">336 × 280</span></div>
<div class="mcard"><i></i><i></i><i></i></div>
<div class="adzone" data-zone="deals" data-dim="300 × 250" style="aspect-ratio:300/250"><span class="zlab">300 × 250</span></div>
</div><div class="mcol mside">
<div class="adzone" data-zone="sidebar" data-dim="300 × 600" style="aspect-ratio:300/600"><span class="zlab">300 × 600</span></div>
</div></div>
</div></section>
<section class="block adv-block"><h2>Formats</h2>
<div class="method-grid">{formats}</div></section>
<section class="block adv-block"><h2>How an enquiry works</h2>
<div class="method-grid">{steps}</div></section>
<section class="block adv-block"><h2>Questions</h2>
<div class="adv-faq">{faq}</div></section>
<section class="block adv-block" id="contact"><h2>Start a conversation</h2>
<p class="adv-note">{esc(_a('contact_intro'))}</p>
<p><a class="btn" href="/contact/">Contact us</a></p></section>
</div>
{AD_TOOL_JS}"""
    write("advertise/index.html",
          page(f"Advertise | {S['siteName']}",
               "Advertise with NormanPicks: the placements we are preparing for a US research-based buying guide, their sizes, and a try-your-ad preview tool. Advertising is not currently sold and no audience figures are published.",
               "/advertise/", body))


def build_policy(slug):
    p = DATA["pages"][slug]
    extra = ""
    if slug == "contact" and S.get("contactEmail"):
        extra = f'<p>You can also email us at <a href="mailto:{esc(S["contactEmail"])}">{esc(S["contactEmail"])}</a>.</p>'
    if slug == "contact":
        extra += contact_form_html()
    body = f"""<div class="wrap narrow">
<div class="page-head"><h1>{esc(p['title'])}</h1></div>
<div class="page-body article-body">
{md(p['body'], product_renderer=product_mini_card)}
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
        _price = a.get("price")
        _price_line = ""
        if _price not in (None, ""):
            try:
                _price_line = f'<p class="deal-meta">Price: {esc(a.get("currency") or "USD")} {float(_price):g}</p>'
            except (TypeError, ValueError):
                _price_line = f'<p class="deal-meta">Price: {esc(a.get("currency") or "USD")} {esc(_price)}</p>'
        if a.get("merchant"):
            _price_line += f'<p class="deal-meta">{esc(a["merchant"])}</p>'
        if vpn_on and vpn_mode == "site":
            body = f"""<div class="wrap narrow"><div class="notfound">
<h1 style="font-size:2rem">Continue to the retailer</h1>
<p><a class="btn accent" href="{url}" rel="sponsored nofollow noopener" target="_blank">Continue to the retailer</a></p>
<p class="deal-meta">This is an affiliate link; {esc(S['siteName'])} may earn a commission at no extra cost to you.</p>
{_price_line}</div></div>"""
            doc = page(f"Continue… | {S['siteName']}", "Affiliate link.", f"/go/{a['slug']}/",
                       body, noindex=True)
        elif vpn_on:
            body = f"""<div class="wrap narrow"><div class="notfound">
<h1 style="font-size:2rem">One moment…</h1>
<p>You are being redirected to the retailer. If nothing happens, <a href="{url}" rel="sponsored nofollow noopener" target="_blank">continue to the retailer</a>.</p>
<p class="deal-meta">This is an affiliate link; {esc(S['siteName'])} may earn a commission at no extra cost to you.</p>
{_price_line}</div></div>"""
            doc = page(f"Redirecting… | {S['siteName']}", "Affiliate redirect.", f"/go/{a['slug']}/",
                       body, noindex=True)
            doc = doc.replace("</head>", f'<meta http-equiv="refresh" content="3; url={url}">\n</head>')
        else:
            body = f"""<div class="wrap narrow"><div class="notfound">
<h1 style="font-size:2rem">One moment…</h1>
<p>You are being redirected to the retailer. If nothing happens, <a href="{url}" rel="sponsored nofollow noopener" target="_blank">continue to the retailer</a>.</p>
<p class="deal-meta">This is an affiliate link; {esc(S['siteName'])} may earn a commission at no extra cost to you.</p>
{_price_line}</div></div>"""
            doc = page(f"Redirecting… | {S['siteName']}", "Affiliate redirect.", f"/go/{a['slug']}/",
                       body, noindex=True)
            doc = doc.replace("</head>", f'<meta http-equiv="refresh" content="0; url={url}">\n</head>')
        write(f"go/{a['slug']}/index.html", doc)


def build_sitemap(published_articles, published_editorial=None):
    urls = ["/", "/categories/", "/articles/", "/books/", "/perfumes/", "/cars/", "/digital/", "/deals/", "/brands/", "/supporters/"]
    urls += [f"/brands/{b['slug']}/" for b in DATA["brands"]]
    if DATA.get("authors"):
        urls.append("/team/")
        urls += [f"/author/{au['slug']}/" for au in DATA["authors"]]
    urls += [f"/categories/{c['slug']}/" for c in DATA["categories"]]
    urls += ["/advertise/"]
    urls += [f"/{slug}/" for slug in
             ["how-we-review", "editorial-policy", "affiliate-disclosure", "about",
              "privacy-policy", "terms", "cookies", "disclaimer", "copyright", "contact"]]
    items = "".join(f"  <url><loc>{BASE}{u}</loc></url>\n" for u in urls)
    for a in published_articles:
        lm = f"<lastmod>{esc(last_updated(a))}</lastmod>" if last_updated(a) else ""
        items += f"  <url><loc>{BASE}/reviews/{a['slug']}/</loc>{lm}</url>\n"
    for a in (published_editorial or []):
        lm = f"<lastmod>{esc(last_updated(a))}</lastmod>" if last_updated(a) else ""
        items += f"  <url><loc>{BASE}/articles/{a['slug']}/</loc>{lm}</url>\n"
    write("sitemap.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n'
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + items + "</urlset>\n")
    write("robots.txt", f"User-agent: *\nAllow: /\nDisallow: /uramon/\n\nSitemap: {BASE}/sitemap.xml\n")


def build_feed(published_articles, published_editorial=None):
    items = ""
    for a in list(published_articles) + list(published_editorial or []):
        link = BASE + item_url(a)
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
    latest = max([last_updated(a) for a in
                  list(published_articles) + list(published_editorial or [])
                  if last_updated(a)], default="")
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

    published = [a for a in DATA["articles"]
                 if a["status"] == "published" and not is_article(a)]
    published_editorial = [a for a in DATA["articles"]
                           if a["status"] == "published" and is_article(a)]
    shown_articles = [a for a in DATA["articles"] if visible(a) and not is_article(a)]
    shown_editorial = [a for a in DATA["articles"] if visible(a) and is_article(a)]
    shown_deals = [d for d in DATA["deals"] if visible(d)]
    SEARCH_INDEX = build_search_index(shown_articles, shown_editorial)

    build_home(published, shown_articles, published_editorial)
    build_categories_index()
    build_articles_index(shown_editorial)
    for hub_cfg in HUBS:
        build_hub(hub_cfg, shown_articles, shown_editorial)
    for c in DATA["categories"]:
        build_category(c, shown_articles, shown_editorial)
    for a in shown_articles:
        build_article(a)
    for a in shown_editorial:
        build_article_page(a)
    build_deals(shown_deals, shown_articles)
    build_brands()
    for b in DATA["brands"]:
        build_brand_page(b, shown_articles)
    for rec in DATA.get("authors", []):
        build_author_page(rec, shown_articles)
    build_team(shown_articles)
    build_supporters()
    for slug in ["how-we-review", "editorial-policy", "affiliate-disclosure", "about",
                 "privacy-policy", "terms", "cookies", "disclaimer", "copyright", "contact"]:
        build_policy(slug)
    build_advertise()
    build_go(DATA["affiliates"])
    if ADSENSE_ID_OK:
        write("ads.txt", f"google.com, pub-{ADSENSE_ID[len('ca-pub-'):]}, DIRECT, f08c47fec0942fa0\n")
    build_sitemap(published, published_editorial)
    build_feed(published, published_editorial)
    build_404()
    mode = "PREVIEW (drafts rendered with banner)" if PREVIEW else "default (published only)"
    print(f"Built {os.path.relpath(OUT, ROOT)}/ — {mode}: "
          f"{len(shown_articles)} article page(s), {len(shown_deals)} deal(s) shown, "
          f"{len(DATA['categories'])} categories.")


if __name__ == "__main__":
    sys.exit(main())
