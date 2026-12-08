#!/usr/bin/env python3
"""NormanPicks static generator — Python stdlib only.

Reads ../data.json (single source of truth) and builds a truly multi-page
static site.

  python3 build/generate.py            -> deploy/          (published only)
  PREVIEW=1 python3 build/generate.py  -> deploy-preview/  (also renders
                                          drafts, each with a DRAFT banner)

No external assets, no trackers, no JavaScript frameworks.
"""
import html
import json
import os
import re
import shutil
import sys
from datetime import date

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
        out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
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


# ---------------------------------------------------------------- chrome
def page(title, desc, path, body, draft=False, noindex=False):
    canonical = BASE + path
    robots = '<meta name="robots" content="noindex">' if (noindex or PREVIEW) else ""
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
    header = f"""<header class="site-header"><div class="wrap header-in">
<a class="logo" href="/">{esc(S['siteName'][:4])}<span>{esc(S['siteName'][4:])}</span><span class="logo-tag">{esc(S['tagline'])}</span></a>
<nav class="main-nav">
<a href="/categories/">Categories</a>
<a href="/deals/">Deals</a>
<a href="/brands/">Brands</a>
<a href="/how-we-review/">How We Review</a>
<a href="/supporters/">Support</a>
</nav></div></header>
"""
    footer = f"""<footer class="site-footer"><div class="wrap">
<nav class="footer-nav">
<a href="/about/">About</a>
<a href="/how-we-review/">How We Review</a>
<a href="/editorial-policy/">Editorial Policy</a>
<a href="/affiliate-disclosure/">Affiliate Disclosure</a>
<a href="/privacy-policy/">Privacy Policy</a>
<a href="/terms/">Terms</a>
<a href="/contact/">Contact</a>
</nav>
<p class="footer-disc">{esc(S['affiliateDisclosure'])}</p>
<p class="footer-copy">&copy; {date.today().year} {esc(S['siteName'])} &mdash; {esc(S['tagline'])}</p>
</div></footer>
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
def product_card(pid):
    p = PRODUCTS.get(pid)
    if not p:
        return ""
    pros = "".join(f"<li>{esc(x)}</li>" for x in p["pros"])
    cons = "".join(f"<li>{esc(x)}</li>" for x in p["cons"])
    specs = "".join(f"<tr><th>{esc(s['name'])}</th><td>{esc(s['value'])}</td></tr>" for s in p["specs"])
    scores = "".join(
        f"<tr><td>{esc(s['category'])}</td><td><strong>{s['score']:g} / {s['maxScore']:g}</strong></td><td>{esc(s['basis'])}</td></tr>"
        for s in p.get("researchScores", []))
    retailers = ""
    for r in p["retailers"]:
        price = money(r["price"])
        if r.get("url"):
            name = f'<a href="{esc(r["url"])}" rel="sponsored nofollow noopener" target="_blank">{esc(r["storeName"])}</a>'
        else:
            name = esc(r["storeName"])
        retailers += f"<li><span>{name}</span><span>{price}</span></li>"
    return f"""<article class="product-card">
<div class="pc-head">
<div class="pc-plate" aria-hidden="true">{esc(p['brand'][0])}</div>
<div>
<span class="pc-badge">{esc(p.get('awardBadge', 'Pick'))}</span>
<div class="pc-name">{esc(p['name'])}</div>
<div class="pc-sub">{esc(p['brand'])} &middot; Model {esc(p['model'])}</div>
</div>
<div class="pc-price"><span class="now">{money(p['currentPrice'])}</span><span class="was">{money(p['msrp'])}</span><span class="rating">Editorial rating: {p['rating']:g} / 5</span></div>
</div>
<div class="pc-body">
<p class="pc-summary">{esc(p['summary'])}</p>
<div class="proscons">
<div class="pros"><h4>What we like</h4><ul>{pros}</ul></div>
<div class="cons"><h4>What we don't</h4><ul>{cons}</ul></div>
</div>
<h4>Specifications</h4>
<div class="table-wrap"><table><tbody>{specs}</tbody></table></div>
<h4>Research scores</h4>
<div class="table-wrap"><table><thead><tr><th>Area</th><th>Research score</th><th>Basis</th></tr></thead><tbody>{scores}</tbody></table></div>
<p class="score-note">Research scores are editorial scores based on published specifications, manufacturer data and verified owner feedback — not hands-on measurements. See <a href="/how-we-review/">How We Review</a>.</p>
<h4>Where it sells (sample prices)</h4>
<ul class="retailers">{retailers}</ul>
<div class="verdict"><strong>Our verdict</strong>{esc(p['verdict'])}</div>
</div>
</article>"""


def guide_card(a):
    draft_tag = ' <span class="draft-tag">Draft</span>' if a["status"] == "draft" else ""
    return f"""<article class="guide-card">
<span class="cat-label">{esc(a['category'])}</span>{draft_tag}
<h3><a href="/reviews/{esc(a['slug'])}/">{esc(a['title'])}</a></h3>
<p>{esc(a['excerpt'])}</p>
<p class="deal-meta">{esc(a['author'])} &middot; {a['readTimeMinutes']} min read</p>
</article>"""


def deal_card(d):
    draft_tag = ' <span class="draft-tag">Draft</span>' if d["status"] == "draft" else ""
    staff = ' <span class="staff-tag">Staff pick</span>' if d.get("staffPick") else ""
    return f"""<article class="deal-card">
<span class="drop-tag">&minus;{d['discountPercentage']}%</span>{draft_tag}{staff}
<h3>{esc(d['title'])}</h3>
<p>{esc(d['description'])}</p>
<div class="price-row"><span class="now">{money(d['salePrice'])}</span><span class="was">{money(d['originalPrice'])}</span></div>
<p class="deal-meta">{esc(d['store'])} &middot; {esc(d['category'])} &middot; Price recorded {esc(d['verifiedAt'])}</p>
</article>"""


def visible(item):
    return item["status"] == "published" or PREVIEW


# ---------------------------------------------------------------- pages
def build_home(published, shown_articles):
    tiles = ""
    for c in DATA["categories"]:
        chips = "".join(f'<span class="chip">{esc(x)}</span>' for x in c["subcategories"])
        tiles += f"""<div class="tile"><h3><a href="/categories/{esc(c['slug'])}/">{esc(c['name'])}</a></h3><p>{esc(c['description'])}</p><div class="chips">{chips}</div></div>"""
    if shown_articles:
        cards = "".join(guide_card(a) for a in shown_articles)
        guides = f'<div class="grid">{cards}</div>'
    else:
        guides = ('<div class="empty-state"><strong>No guides published yet.</strong><br>'
                  'Our first guides are in research now. Nothing appears here until it is '
                  'researched, checked and ready — we would rather show you an empty shelf '
                  'than a filled one we cannot stand behind.</div>')
    brand_names = " &middot; ".join(
        f'<a href="/brands/">{esc(b["name"])}</a>' for b in DATA["brands"])
    body = f"""<section class="hero"><div class="wrap">
<p class="tagline">{esc(S['tagline'])}</p>
<h1>Buying guides you can check, not just trust.</h1>
<p class="lede">{esc(S['description'])}</p>
<p><a class="btn" href="/categories/">Browse categories</a><a class="btn ghost" href="/how-we-review/">How we review</a></p>
</div></section>
<section class="block" id="categories"><div class="wrap">
<div class="section-head"><h2>Categories</h2></div>
<div class="grid">{tiles}</div>
</div></section>
<section class="block"><div class="wrap">
<div class="section-head"><h2>Latest guides</h2></div>
{guides}
</div></section>
<section class="block strip"><div class="wrap">
<h2>How a NormanPicks guide is made</h2>
<div class="cols">
<div><h3>Published record first</h3><p>Official specifications, manufacturer data and independent published reviews, cross-checked against each other.</p></div>
<div><h3>Owner feedback at scale</h3><p>Large samples of verified-purchase reviews, read for recurring strengths and recurring faults.</p></div>
<div><h3>Scores with a stated basis</h3><p>Every research score says what it rests on. We never present research as laboratory testing.</p></div>
</div>
<p><a href="/how-we-review/">Read the full methodology &rarr;</a></p>
</div></section>
<section class="block"><div class="wrap">
<h2>Support the research</h2>
<p>Reader support buys products for hands-on testing, so guides can go beyond the published record. Support is optional, and it never influences a recommendation.</p>
<p><a href="/supporters/">About supporting NormanPicks &rarr;</a></p>
<p class="deal-meta">Brands we cover: {brand_names}</p>
</div></section>
"""
    write("index.html", page(f"{S['siteName']} — {S['tagline']}", S["description"], "/", body))


def build_category(c, shown_articles):
    arts = [a for a in shown_articles if a["categorySlug"] == c["slug"]]
    if arts:
        listing = '<div class="grid">' + "".join(guide_card(a) for a in arts) + "</div>"
    else:
        listing = ('<div class="empty-state"><strong>Guides in research.</strong><br>'
                   'No guides have been published in this category yet. The first guides '
                   'here are being researched now — on official specifications, manufacturer '
                   'data and verified owner feedback, the way every NormanPicks guide is made '
                   '(see <a href="/how-we-review/">How We Review</a>). This page fills as '
                   'guides are researched, checked and published — never before, and with no '
                   'dates promised that we cannot keep.</div>')
    chips = "".join(f'<span class="chip">{esc(x)}</span>' for x in c["subcategories"])
    body = f"""<div class="wrap">
<p class="breadcrumb"><a href="/">Home</a> &rsaquo; {esc(c['name'])}</p>
<div class="page-head"><h1>{esc(c['name'])}</h1>
<p class="lede" style="color:var(--muted);font-size:1.1rem">{esc(c['description'])}</p>
<div class="chips">{chips}</div></div>
<section class="block" style="border-bottom:none"><h2>Guides</h2>{listing}</section>
</div>"""
    write(f"categories/{c['slug']}/index.html",
          page(f"{c['name']} Buying Guides | {S['siteName']}", c["description"],
               f"/categories/{c['slug']}/", body))


def build_categories_index():
    tiles = ""
    for c in DATA["categories"]:
        published_n = sum(1 for a in DATA["articles"]
                          if a["categorySlug"] == c["slug"] and a["status"] == "published")
        draft_n = sum(1 for a in DATA["articles"]
                      if a["categorySlug"] == c["slug"] and a["status"] == "draft")
        if published_n:
            state = f"{published_n} published {'guide' if published_n == 1 else 'guides'}"
        elif PREVIEW and draft_n:
            state = (f"Guides in research — {draft_n} draft "
                     f"{'guide' if draft_n == 1 else 'guides'} in progress (preview only)")
        else:
            state = "Guides in research — nothing published yet"
        chips = "".join(f'<span class="chip">{esc(x)}</span>' for x in c["subcategories"])
        tiles += f"""<div class="tile"><h3><a href="/categories/{esc(c['slug'])}/">{esc(c['name'])}</a></h3><p>{esc(c['description'])}</p><div class="chips">{chips}</div><p class="deal-meta" style="margin-top:12px">{esc(state)}</p></div>"""
    body = f"""<div class="wrap">
<div class="page-head"><h1>Categories</h1>
<p style="color:var(--muted);font-size:1.1rem">Every area NormanPicks covers. Categories open as their first guides are researched and published — an empty category here means the research has not finished yet, not that it has been forgotten. See <a href="/how-we-review/">How We Review</a>.</p></div>
<section class="block" style="border-bottom:none"><div class="grid">{tiles}</div></section>
</div>"""
    write("categories/index.html",
          page(f"Categories | {S['siteName']}",
               "All NormanPicks buying-guide categories, with the honest state of each.",
               "/categories/", body))


def build_article(a):
    toc_map = {t["title"]: t["id"] for t in a.get("tableOfContents", [])}
    toc_items = "".join(
        f'<li><a href="#{esc(t["id"])}">{esc(t["title"])}</a></li>' for t in a.get("tableOfContents", []))
    toc = f'<nav class="toc"><h3>In this guide</h3><ul>{toc_items}</ul></nav>' if toc_items else ""
    content_html = md(a["content"], toc_map=toc_map, product_renderer=product_card)
    cat = CATEGORIES.get(a["categorySlug"])
    cat_link = f'<a href="/categories/{esc(a["categorySlug"])}/">{esc(a["category"])}</a>' if cat else esc(a["category"])
    body = f"""<div class="wrap narrow">
<p class="breadcrumb"><a href="/">Home</a> &rsaquo; {cat_link} &rsaquo; {esc(a['title'])}</p>
<div class="article-head">
<span class="cat-label">{esc(a['category'])} &middot; {esc(a['subcategory'])}</span>
<h1>{esc(a['title'])}</h1>
<p class="subtitle">{esc(a['subtitle'])}</p>
<p class="meta">By <strong>{esc(a['author'])}</strong> &middot; {a['readTimeMinutes']} min read &middot; Research-based guide</p>
</div>
<div class="disclosure">{esc(S['affiliateDisclosure'])}</div>
{toc}
<div class="article-body">
{content_html}
</div>
</div>"""
    write(f"reviews/{a['slug']}/index.html",
          page(a["seoTitle"], a["seoDescription"], f"/reviews/{a['slug']}/", body,
               draft=(a["status"] == "draft")))


def build_deals(shown_deals):
    if shown_deals:
        cards = '<div class="grid">' + "".join(deal_card(d) for d in shown_deals) + "</div>"
    else:
        cards = ('<div class="empty-state"><strong>No verified deals right now.</strong><br>'
                 'We only list a deal once its price has been checked. This page fills '
                 'when a real price drop is verified — and empties when it ends.</div>')
    has_draft = any(d["status"] == "draft" for d in shown_deals)
    body = f"""<div class="wrap">
<div class="page-head"><h1>Deals</h1>
<p style="color:var(--muted);font-size:1.1rem">Price drops on products from our guides, checked before they are listed. Prices change fast; the retailer's price always wins.</p></div>
<section class="block" style="border-bottom:none">{cards}</section>
</div>"""
    write("deals/index.html",
          page(f"Deals | {S['siteName']}",
               "Checked price drops on products from NormanPicks guides.",
               "/deals/", body, draft=has_draft))


def build_brands():
    cards = ""
    for b in DATA["brands"]:
        cards += f"""<div class="brand-card"><h3>{esc(b['name'])}</h3>
<p class="brand-meta">{esc(b['country'])} &middot; Founded {b['foundedYear']}</p>
<p>{esc(b['description'])}</p>
<p><a href="{esc(b['website'])}" rel="noopener" target="_blank">Visit website &rarr;</a></p></div>"""
    body = f"""<div class="wrap">
<div class="page-head"><h1>Brands We Cover</h1>
<p style="color:var(--muted);font-size:1.1rem">The makers behind the products in our guides. Coverage is editorial: a brand cannot pay to be listed, and listing is not an endorsement of everything a brand sells.</p></div>
<section class="block" style="border-bottom:none"><div class="grid">{cards}</div></section>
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
        kofi = f'<p><a class="btn" href="{esc(S["kofiUrl"])}" rel="noopener" target="_blank">Support on Ko-fi</a></p>'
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
    build_deals(shown_deals)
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
