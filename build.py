#!/usr/bin/env python3
"""Build the Wolfe Design Build website.

    python3 build.py            Build the live site into docs/ (GitHub Pages serves this folder).
                                Refuses to run while any sample home, blank, or open launch
                                question is left, so unfinished content cannot go live by accident.
    python3 build.py --staging  Build a test copy into docs/ for the github.io address:
                                no CNAME, and hidden from search engines
    python3 build.py --preview  Build a preview into _preview/ (Claude artifact preview)
    python3 build.py --staging --strict   Run the live build's checks without building the live site

Content lives in content/site.json and content/homes.json.
Shared CSS, JS, fonts and images live in static/ and are copied as-is.
Any value set to null in the content files renders as a yellow "needs content"
marker and is listed at the end of the build.

Photos: put JPGs at static/assets/img/homes/<home-slug>/<photo>.jpg and
static/assets/img/team/<name>.jpg. Until a file exists, a gray placeholder is shown.
The build stops if any photo still carries GPS location data (these are private homes).
Uses only the Python standard library, plus Pillow once there are photos to check.
"""
import base64
import hashlib
import html
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
PREVIEW = "--preview" in sys.argv
STAGING = "--staging" in sys.argv
STRICT = "--strict" in sys.argv
LIVE = not PREVIEW and not STAGING
OUT = ROOT / ("_preview" if PREVIEW else "docs")
STATIC = ROOT / "static"
IMG = STATIC / "assets" / "img"

SITE = json.loads((ROOT / "content" / "site.json").read_text(encoding="utf-8"))
HOMES_DATA = json.loads((ROOT / "content" / "homes.json").read_text(encoding="utf-8"))
HOMES = HOMES_DATA["homes"]
# Homes with photos get their own page. A home with none yet (planned) only gets a card.
SHOWN = [h for h in HOMES if h["photos"]]
TEAM_TONES = HOMES_DATA.get("team_palette", {})
TODAY = date.today()

NEEDS = []          # (page, note) for anything still missing
CURRENT = {"page": ""}

NAV = [
    ("homes.html", "Homes", "homes"),
    ("about.html", "About", "about"),
    ("faq.html", "FAQ", "faq"),
    ("contact.html", "Contact", "contact"),
]
STATUS_ORDER = ["For sale", "Sold", "Under construction", "Planned"]
WIDTHS = (800, 1400)   # smaller copies made at build time; the file in static/ is the large one

# The one inline script on the site. Its hash goes in the Content-Security-Policy,
# so this exact line may run and nothing else inline can.
INLINE_JS = "document.documentElement.classList.add('js')"
INLINE_JS_HASH = base64.b64encode(hashlib.sha256(INLINE_JS.encode("utf-8")).digest()).decode("ascii")


# ---------------------------------------------------------------- helpers

def e(value):
    return html.escape(str(value), quote=True)


def https_only(value, what):
    """Links and endpoints in the content files must be plain https addresses."""
    if value and not re.fullmatch(r"https://[A-Za-z0-9.-]+(/[^\s\"'<>]*)?", str(value)):
        sys.exit(f"{what} must be an https:// address, got: {value!r}")
    return value


https_only(SITE["url"], "site.json url")
FORM_ENDPOINT = https_only(SITE.get("form_endpoint"), "site.json form_endpoint") or ""
FORM_ORIGIN = "{0.scheme}://{0.netloc}".format(urlsplit(FORM_ENDPOINT)) if FORM_ENDPOINT else ""
https_only(SITE["about"].get("bdh_url"), "site.json about.bdh_url")
# The logo is inlined once per page as an SVG symbol, so it takes the text colour:
# dark on the light header, light in the dark footer and in dark mode.
_LOGO = (STATIC / "assets" / "brand" / "logo.svg").read_text(encoding="utf-8")
LOGO_VIEWBOX = re.search(r'viewBox="([^"]+)"', _LOGO).group(1)
_LOGO_PATH = re.search(r' d="([^"]+)"', _LOGO).group(1)
LOGO_SYMBOL = ('<svg class="svg-defs" aria-hidden="true" focusable="false">'
               f'<symbol id="wdb-logo" viewBox="{LOGO_VIEWBOX}">'
               f'<path fill="currentColor" fill-rule="evenodd" d="{_LOGO_PATH}"/></symbol></svg>')


def logo(cls="brand-logo"):
    return (f'<svg class="{cls}" viewBox="{LOGO_VIEWBOX}" role="img" aria-label="{e(SITE["name"])}">'
            '<use href="#wdb-logo"/></svg>')


# FormSubmit (the service the Motion Nineteen site uses) has its own names for these.
FORM_ACTION = FORM_ENDPOINT.replace("formsubmit.co/ajax/", "formsubmit.co/")
TRAP_FIELD = "_honey" if "formsubmit.co" in FORM_ENDPOINT else "_gotcha"
for _h in HOMES:
    https_only(_h.get("listing_url"), f'homes.json listing_url for {_h["slug"]}')


def content_security_policy():
    """Sent as a <meta> tag, because GitHub Pages cannot set response headers.
    Allows this site's own files, the one inline script above, and the form service.
    Everything else (other people's scripts, frames, plugins) is refused by the browser."""
    return "; ".join([
        "default-src 'none'",
        f"script-src 'self' 'sha256-{INLINE_JS_HASH}'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self'",
        f"connect-src 'self' {FORM_ORIGIN}".strip(),
        f"form-action 'self' {FORM_ORIGIN}".strip(),
        "base-uri 'none'",
        "object-src 'none'",
    ])


def license_html():
    """The license number, plus the licensee's name if license_name is set in site.json.
    HAR 16-77-83 asks for the name as licensed (or a trade name filed with the
    Contractors License Board) next to the number. The family chose to show the number
    only (Nov 2026), knowing that."""
    if not SITE.get("license"):
        return tbd("Add license number")
    name = f', {e(SITE["license_name"])}' if SITE.get("license_name") else ""
    return f'{e(SITE["license"])}{name}'


def photo_by(h):
    """Photographer credit for homes whose photos carry one."""
    return f" Photo: {e(h['photo_credit'])}." if h.get("photo_credit") else ""


def name_html(h):
    """A home's name, tagged when it is a made-up sample."""
    return e(h["name"]) + (' <span class="tbd tbd-tag">Sample</span>' if h.get("sample") else "")


def slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def tbd(note, block=False):
    NEEDS.append((CURRENT["page"], note))
    tag = "p" if block else "span"
    return f'<{tag} class="tbd">{e(note)}</{tag}>'


def val(value, note):
    return e(value) if value not in (None, "", []) else tbd(note)


def home_by_slug(slug):
    return next(h for h in HOMES if h["slug"] == slug)


def location(h):
    return h["area"] if h["community"] == h["area"] else f'{h["community"]}, {h["area"]}'


def status_line(h):
    year = h.get("year")
    if h["status"] == "Sold":
        return f"Completed {year}, sold" if year else "Sold"
    if h["status"] == "Under construction":
        return f"Under construction, finishing {year}" if year else "Under construction"
    if h.get("renderings"):
        return f'{h["status"]}, rendering shown'
    return h["status"]


def image_size(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


def photo(rel, alt, tone, ratio=None, root="", label="", eager=False, cls="",
          sizes="(min-width: 900px) 50vw, 100vw"):
    """An <img> if static/assets/img/<rel> exists, otherwise a toned placeholder.
    Real photos are offered to the browser in three widths, so phones get the small one."""
    style = f"aspect-ratio:{ratio};" if ratio else ""
    src = IMG / rel
    classes = f"photo {cls}".strip()
    if src.exists():
        size = image_size(src)
        dims = f' width="{size[0]}" height="{size[1]}"' if size else ""
        url = f"{root}assets/img/{rel}"
        stem = url[: -len(src.suffix)]
        smaller = [w for w in WIDTHS if size and w < size[0]]
        srcset = ""
        if smaller:
            entries = [f"{stem}-{w}{src.suffix} {w}w" for w in smaller] + [f"{url} {size[0]}w"]
            srcset = f' srcset="{", ".join(entries)}" sizes="{sizes}"'
            url = f"{stem}-{smaller[-1]}{src.suffix}"
        speed = 'loading="eager" fetchpriority="high"' if eager else 'loading="lazy"'
        return (f'<img class="{classes}" src="{url}"{srcset} alt="{e(alt)}"{dims} '
                f'{speed} decoding="async" style="{style}">')
    NEEDS.append((CURRENT["page"], f"Add photos to static/assets/img/{Path(rel).parent.as_posix()}/"))
    tag = f'<span class="ph-label">{e(label)}</span>' if label else ""
    return (f'<div class="{classes} ph" role="img" aria-label="{e(alt)}" '
            f'style="{style}--tone:{tone}">{tag}</div>')


def home_photo(h, photo_id, root, ratio=None, label=True, eager=False, cls="", sizes=None):
    if not h["photos"]:
        # Nothing to show yet (a planned home): a plain panel, not a missing photo.
        style = f"aspect-ratio:{ratio};" if ratio else ""
        tag = f'<span class="ph-label">{e(h["status"])}</span>' if label else ""
        return (f'<div class="{("photo ph " + cls).strip()}" role="img" aria-label="{e(h["name"])}, {e(h["status"].lower())}" '
                f'style="{style}--tone:{h["palette"][0]}">{tag}</div>')
    idx = h["photos"].index(photo_id) if photo_id in h["photos"] else 0
    tone = h["palette"][idx % len(h["palette"])]
    alt = (h.get("alts") or {}).get(photo_id) or f'{h["name"]}, photo {idx + 1}'
    more = {"sizes": sizes} if sizes else {}
    return photo(f'homes/{h["slug"]}/{photo_id}.jpg', alt, tone,
                 ratio, root, f"Photo {photo_id}" if label else "", eager, cls, **more)


def team_photo(key, alt, root, ratio="3/2"):
    return photo(f"team/{key}.jpg", alt, TEAM_TONES.get(key, "#9AA3A4"), ratio, root, "Team photo")


def json_ld(data):
    text = json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/")
    return f'<script type="application/ld+json">{text}</script>'


def business_schema():
    data = {
        "@context": "https://schema.org",
        "@type": "GeneralContractor",
        "name": SITE["name"],
        "legalName": SITE["legal_name"],
        "url": SITE["url"] + "/",
        "email": SITE["email"],
        "telephone": SITE["phone"],
        "description": SITE["home"]["description"],
        "image": SITE["url"] + "/assets/brand/share.jpg",
        "address": {"@type": "PostalAddress", "addressLocality": SITE["city"],
                    "addressRegion": SITE["region"], "addressCountry": "US"},
        "areaServed": [{"@type": "Place", "name": a["name"] + ", Hawaii"} for a in SITE["areas"]],
    }
    return data


def breadcrumb_schema(items):
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": name, "item": SITE["url"] + "/" + path}
            for i, (name, path) in enumerate(items)
        ],
    }


# ---------------------------------------------------------------- page chrome

def header(root, active):
    current = ' aria-current="page"'
    links = "".join(
        f'<li><a href="{root}{href}"{current if key == active else ""}>{label}</a></li>'
        for href, label, key in NAV
    )
    return f"""<header class="site-header">
<div class="wrap header-inner">
<a class="brand" href="{root}index.html">{logo()}</a>
<button class="nav-toggle" type="button" aria-expanded="false" aria-controls="site-nav">
<svg aria-hidden="true" width="18" height="12" viewBox="0 0 18 12"><path d="M0 1h18M0 6h18M0 11h18" stroke="currentColor" stroke-width="1.6" fill="none"/></svg>Menu</button>
<div class="site-nav" id="site-nav">
<nav aria-label="Main"><ul>{links}</ul></nav>
<div class="header-actions">
<a class="header-phone" href="tel:{SITE['phone']}">{e(SITE['phone_display'])}</a>
<a class="btn btn-primary btn-sm" href="{root}contact.html">{e(SITE['cta_label'])}</a>
</div>
</div>
</div>
</header>"""


def footer(root):
    explore = "".join(f'<li><a href="{root}{href}">{label}</a></li>' for href, label, _ in NAV)
    areas = "".join(f"<li>{e(a['name'])}</li>" for a in SITE["areas"])
    license_text = license_html()
    return f"""<footer class="site-footer">
<div class="wrap">
<div class="footer-top cols">
<div class="footer-brand">
<a class="brand" href="{root}index.html">{logo("brand-logo brand-logo-footer")}</a>
<p>{e(SITE['footer_blurb'])}</p>
</div>
<div class="footer-cols">
<div><h2 class="footer-h">Explore</h2><ul><li><a href="{root}index.html">Home</a></li>{explore}</ul></div>
<div><h2 class="footer-h">Contact</h2><ul>
<li><a href="mailto:{SITE['email']}">{e(SITE['email'])}</a></li>
<li><a href="tel:{SITE['phone']}">{e(SITE['phone_display'])}</a></li>
<li>{e(SITE['city'])}, Hawaiʻi</li></ul></div>
<div><h2 class="footer-h">Where we build</h2><ul>{areas}</ul></div>
</div>
</div>
<div class="footer-bottom">
<span>© {TODAY.year} {e(SITE['legal_name'])} · <a href="{root}privacy.html">Privacy</a></span>
<span>Contractor license {license_text}</span>
</div>
</div>
</footer>"""


def crumbs(root, items):
    parts = []
    for label, href in items:
        if href:
            parts.append(f'<li><a href="{root}{href}">{e(label)}</a></li>')
        else:
            parts.append(f'<li aria-current="page">{e(label)}</li>')
    return f'<nav class="crumbs" aria-label="Breadcrumb"><ol>{"".join(parts)}</ol></nav>'


def page_head(root, title, lead, trail):
    return f"""<section class="page-head"><div class="wrap">
{crumbs(root, trail)}
<h1 class="h-page">{e(title)}</h1>
<p class="lead">{e(lead)}</p>
</div></section>"""


def cta(root):
    c = SITE["home"]
    return f"""<section class="cta"><div class="wrap cta-inner cols">
<h2 class="h-cta">{e(c['cta_title'])}</h2>
<div class="cta-body">
<p>{e(c['cta_text'])}</p>
<div class="actions">
<a class="btn btn-primary" href="{root}contact.html">{e(SITE['cta_label'])}</a>
<a class="text-link" href="mailto:{SITE['email']}">{e(SITE['email'])}</a>
</div>
</div>
</div></section>"""


def layout(path, title, description, body, active=None, schema=(), og_image=None):
    depth = path.count("/")
    root = "../" * depth
    canonical = SITE["url"] + "/" + ("" if path == "index.html" else path)
    if PREVIEW and path == "index.html":
        title = SITE["name"]
    preview_meta = '<meta name="claude:viewport-fit-sides" content="cover">\n' if PREVIEW else ""
    if STAGING or (LIVE and path == "404.html"):
        preview_meta += '<meta name="robots" content="noindex, nofollow">\n'
    elif LIVE:
        preview_meta += '<meta name="robots" content="index, follow, max-image-preview:large">\n'
    # The picture shown when the link is texted or shared. Must be a full address.
    og_image = og_image or f"{SITE['url']}/assets/brand/share.jpg"
    og_img = f'<meta property="og:image" content="{og_image}">\n'
    schemas = "\n".join(json_ld(s) for s in schema)
    if PREVIEW:
        # The artifact preview has its own security policy and only allows Google-hosted fonts.
        security = icons = ""
        fonts = ('<link rel="preconnect" href="https://fonts.googleapis.com">\n'
                 '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
                 '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?'
                 'family=Albert+Sans:wght@400;500;600;700&amp;family=Castoro&amp;display=swap">')
    else:
        security = (f'<meta http-equiv="Content-Security-Policy" content="{content_security_policy()}">\n'
                    '<meta name="referrer" content="strict-origin-when-cross-origin">\n')
        # Castoro only sets the names of homes, so only pages that show one preload it.
        serif = (f'<link rel="preload" href="{root}assets/fonts/castoro-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>\n'
                 if any(k in body for k in ("chooser-name", "home-card-name", "home-h1")) else "")
        fonts = (f'<link rel="preload" href="{root}assets/fonts/albert-sans-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>\n'
                 f'{serif}<link rel="stylesheet" href="{root}assets/css/fonts.css">')
        icons = (f'<link rel="icon" href="{root}favicon.ico" sizes="48x48">\n'
                 f'<link rel="icon" href="{root}icon-192.png" type="image/png" sizes="192x192">\n'
                 f'<link rel="apple-touch-icon" href="{root}apple-touch-icon.png">\n')
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
{security}<title>{e(title)}</title>
{preview_meta}<meta name="description" content="{e(description)}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{e(SITE['name'])}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">
<meta property="og:url" content="{canonical}">
{og_img}<meta name="twitter:card" content="summary_large_image">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#1E2326">
<meta name="wdb-mode" content="{'preview' if PREVIEW else 'live'}">
{icons}{fonts}
<link rel="stylesheet" href="{root}assets/css/site.css">
<script>{INLINE_JS}</script>
{schemas}
</head>
<body>
{LOGO_SYMBOL}
<a class="skip-link" href="#main">Skip to content</a>
{header(root, active)}
<main id="main">
{body}
</main>
{footer(root)}
<script src="{root}assets/js/site.js" defer></script>
</body>
</html>
"""


# ---------------------------------------------------------------- pages

def page_home():
    root = ""
    c = SITE["home"]
    hero_home = home_by_slug(c["hero_photo"]["home"])
    # The line under the hero buttons is a claim, so it only ever comes from a real home's status.
    for_sale = [h for h in SHOWN if h["status"] == "For sale" and not h.get("sample")]
    now = ""
    if for_sale:
        b = for_sale[0]
        now = (f'<p class="now"><span class="now-dot" aria-hidden="true"></span>'
               f'<span>For sale now: <a href="homes/{b["slug"]}.html">{e(b["name"])}</a>, {e(b["area"])}</span></p>')

    items, first_preview = [], ""
    for i, h in enumerate(SHOWN):
        href = f'homes/{h["slug"]}.html'
        preview = f"""<figure class="pv">
<a class="pv-media" href="{href}" tabindex="-1" aria-hidden="true">{home_photo(h, h["photos"][0], root, "4/3")}</a>
<figcaption class="pv-caption">
<span class="pv-name">{name_html(h)}</span>
<span class="pv-meta">{e(location(h))}. {e(status_line(h))}.</span>
<span class="pv-summary">{e(h["summary"])}</span>
<a class="text-link" href="{href}">View home</a>
</figcaption>
</figure>"""
        if i == 0:
            first_preview = preview
        items.append(f"""<li>
<a class="chooser-item{' is-active' if i == 0 else ''}" href="{href}" data-chooser-item>
<span class="chooser-thumb">{home_photo(h, h["photos"][0], root, "1/1", label=False, sizes="120px")}</span>
<span class="chooser-text"><span class="chooser-name">{name_html(h)}</span>
<span class="chooser-meta"><span>{e(location(h))}</span><span class="status status-{slugify(h['status'])}">{e(h['status'])}</span></span></span>
<svg class="chooser-arrow" aria-hidden="true" width="22" height="14" viewBox="0 0 22 14"><path d="M0 7h20M14 1l6 6-6 6" stroke="currentColor" stroke-width="1.6" fill="none"/></svg>
</a>
<template>{preview}</template>
</li>""")

    areas = "".join(
        f'<div class="area"><h3>{e(a["name"])}</h3><ul>{"".join(f"<li>{e(p)}</li>" for p in a["places"])}</ul></div>'
        for a in SITE["areas"]
    )
    approach = "".join(f"<p>{e(p)}</p>" for p in c["approach_text"])
    ap = c["approach_photo"]

    body = f"""<section class="hero"><div class="wrap hero-grid cols">
<div class="hero-copy">
<h1 class="h-display">{e(c['hero_title'])}</h1>
<p class="lead">{e(c['hero_text'])}</p>
<div class="actions">
<a class="btn btn-primary" href="homes.html">Browse our homes</a>
<a class="btn btn-ghost" href="about.html">Meet the team</a>
</div>
{now}
</div>
<figure class="hero-media">
<a href="homes/{hero_home['slug']}.html" aria-label="{e(hero_home['name'])}">{home_photo(hero_home, c['hero_photo']['photo'], root, "5/4", eager=True)}</a>
<figcaption>{e(hero_home['name'])}, {e(hero_home['area'])}.{photo_by(hero_home)}</figcaption>
</figure>
</div></section>

<section class="chooser band-dark" data-chooser aria-labelledby="chooser-title"><div class="wrap">
<div class="chooser-head cols">
<h2 class="h-section" id="chooser-title">{e(c['chooser_title'])}</h2>
<p>{e(c['chooser_text'])}</p>
<a class="text-link" href="homes.html">View all homes</a>
</div>
<div class="chooser-body cols">
<ul class="chooser-list">{"".join(items)}</ul>
<div class="chooser-preview" data-chooser-preview>{first_preview}</div>
</div>
</div></section>

<section class="section"><div class="wrap split cols">
<div class="split-main">
<h2 class="h-section">{e(c['approach_title'])}</h2>
<div class="prose">{approach}</div>
</div>
<figure class="split-side">{team_photo(ap['team'], ap['caption'], root, "4/5")}
<figcaption>{e(ap['caption'])}. <a href="about.html">Meet the team</a></figcaption></figure>
</div></section>

<section class="areas"><div class="wrap areas-inner cols">
<div class="areas-intro"><h2 class="h-section">{e(c['areas_title'])}</h2><p>{e(c['areas_text'])}</p></div>
<div class="areas-list">{areas}</div>
</div></section>

{cta(root)}"""
    og = None
    return layout("index.html", c["seo_title"], c["description"], body, None,
                  [business_schema()], og)


def page_homes():
    root = ""
    p = SITE["homes_page"]
    statuses = [s for s in STATUS_ORDER if any(h["status"] == s for h in HOMES)]
    areas = list(dict.fromkeys(h["area"] for h in HOMES))

    def group(key, label, values):
        btns = [f'<button type="button" class="filter-btn" data-filter="{key}" data-value="all" aria-pressed="true">All</button>']
        btns += [f'<button type="button" class="filter-btn" data-filter="{key}" data-value="{slugify(v)}" aria-pressed="false">{e(v)}</button>'
                 for v in values]
        return (f'<div class="filter-group" role="group" aria-labelledby="f-{key}">'
                f'<span class="filter-label" id="f-{key}">{label}</span>{"".join(btns)}</div>')

    cards = []
    for h in HOMES:
        # A home with nothing to show yet (planned) gets a card but no page of its own.
        lead = h["photos"][0] if h["photos"] else None
        inner = f"""<div class="home-card-media">{home_photo(h, lead, root, "3/2", sizes="(min-width: 900px) 33vw, 100vw")}</div>
<h2 class="home-card-name">{name_html(h)}</h2>
<p class="home-card-meta"><span>{e(location(h))}</span><span class="status status-{slugify(h['status'])}">{e(status_line(h))}</span></p>
<p class="home-card-summary">{e(h['summary'])}</p>"""
        wrap = (f'<a href="homes/{h["slug"]}.html">\n{inner}\n</a>' if lead
                else f'<div class="home-card-static">\n{inner}\n</div>')
        cards.append(f'<li class="home-card" data-home-card data-status="{slugify(h["status"])}" '
                     f'data-area="{slugify(h["area"])}">\n{wrap}\n</li>')
    count = len(HOMES)
    body = f"""{page_head(root, p['title'], p['lead'], [("Home", "index.html"), (p['title'], None)])}
<section class="homes-index"><div class="wrap">
<div class="filters" data-filters>
{group("status", "Status", statuses) if len(statuses) > 1 else ""}
{group("area", "Area", areas) if len(areas) > 1 else ""}
<p class="filter-count" data-filter-count aria-live="polite">Showing {count} {"home" if count == 1 else "homes"}</p>
</div>
<ul class="home-grid">{"".join(cards)}</ul>
<div class="filter-empty" data-filter-empty hidden>
<p>No homes match those filters.</p>
<button type="button" class="btn btn-ghost" data-filter-reset>Show all homes</button>
</div>
</div></section>
{cta(root)}"""
    schema = [breadcrumb_schema([("Home", ""), ("Homes", "homes.html")])]
    return layout("homes.html", p["seo_title"], p["description"], body, "homes", schema)


GALLERY_PATTERN = ["a", "b", "c", "c", "c", "d", "d", "b", "a", "c", "c", "c", "e"]


def page_house(h, prev_h, next_h):
    root = "../"
    year_label = {"Under construction": "Expected completion",
                  "Planned": "Planned completion"}.get(h["status"], "Year completed")
    ask = ""
    if h["status"] == "For sale":
        listing = (f'<a class="text-link" href="{e(h["listing_url"])}" rel="noopener noreferrer">View the listing</a>'
                   if h.get("listing_url") else "")
        ask = f'<p class="home-ask"><a class="btn btn-primary" href="{root}contact.html">Ask about this home</a>{listing}</p>'
    sqft = f'{h["sqft"]:,} sq ft' if h.get("sqft") else None
    baths = h.get("bathrooms")
    baths = (str(int(baths)) if float(baths).is_integer() else str(baths)) if baths else None
    # A planned home leaves out facts nobody knows yet, instead of flagging them as missing.
    planned = h["status"] == "Planned"
    def fact(label, value, prompt):
        return None if planned and value in (None, "") else (label, val(value, prompt))
    rows = [r for r in [
        ("Location", e(location(h))),
        ("Status", e(h["status"])),
        fact(year_label, h.get("year"), "Add year"),
        fact("Living area", sqft, "Add square feet"),
        fact("Bedrooms", h.get("bedrooms"), "Add bedrooms"),
        fact("Bathrooms", baths, "Add bathrooms"),
        fact("Lot", h.get("lot"), "Add lot size"),
        fact("Scope", h.get("scope"), "Add scope"),
        fact("Interiors", h.get("interiors"), "Add interior designer"),
    ] if r]
    facts = "".join(f'<div class="fact"><dt>{k}</dt><dd>{v}</dd></div>' for k, v in rows)

    story = "".join(f"<p>{e(s)}</p>" for s in (h.get("story") or []) if s)
    if h.get("story_prompt"):
        story += tbd(h["story_prompt"], block=True)
    if not story and planned:
        story = f"<p>{e(h['summary'])}</p>"
    if h.get("details"):
        details = '<ul class="details">' + "".join(f"<li>{e(d)}</li>" for d in h["details"]) + "</ul>"
    elif planned:
        details = ""
    else:
        details = tbd(h.get("details_prompt", "Add details"), block=True)
    details_block = f'<h2 class="h-sub">Details</h2>\n{details}' if details else ""
    hero_note = ('<figcaption>Rendering. The finished home may differ.</figcaption>'
                 if h.get("renderings") else "")

    sample = ('<p class="tbd sample-note">Sample home for layout only. '
              'Replace with a real Wolfe Design Build project before launch.</p>') if h.get("sample") else ""

    n = len(h["photos"])
    by = f' by {e(h["photo_credit"])}' if h.get("photo_credit") else ""
    # A home can set its own tile shapes ("layout") to suit portrait and landscape photos.
    pattern = h.get("layout") or GALLERY_PATTERN
    if h.get("layout") and len(pattern) != n:
        sys.exit(f'homes.json: {h["slug"]} has {n} photos but {len(pattern)} layout entries')
    tiles = []
    for i, pid in enumerate(h["photos"]):
        kind = pattern[i % len(pattern)]
        tiles.append(f"""<li class="g g-{kind}">
<button type="button" class="gallery-btn" data-gallery-item aria-label="View photo {i + 1} of {n}">{home_photo(h, pid, root, sizes="(min-width: 900px) 50vw, 100vw")}</button>
<template>{home_photo(h, pid, root, "3/2", sizes="100vw")}</template>
</li>""")

    # Previous/next links: none with one home, a single "next" with two.
    pager_links = []
    if prev_h is not h and prev_h is not next_h:
        pager_links.append(f'<a class="pager-link prev" href="{prev_h["slug"]}.html"><span class="pager-label">Previous home</span>'
                           f'<span class="pager-name">{e(prev_h["name"])}</span></a>')
    if next_h is not h:
        pager_links.append(f'<a class="pager-link next" href="{next_h["slug"]}.html"><span class="pager-label">Next home</span>'
                           f'<span class="pager-name">{e(next_h["name"])}</span></a>')
    pager = (f'<nav class="pager" aria-label="More homes"><div class="wrap pager-inner">{"".join(pager_links)}</div></nav>'
             if pager_links else "")

    body = f"""<section class="home-head"><div class="wrap">
{crumbs(root, [("Home", "index.html"), ("Homes", "homes.html"), (h["name"], None)])}
<div class="home-title">
<h1 class="home-h1">{e(h['name'])}</h1>
<p class="home-where"><span>{e(location(h))}</span><span class="status status-{slugify(h['status'])}">{e(status_line(h))}</span></p>
</div>
{sample}{ask}
</div></section>
<div class="wrap"><figure class="home-hero">{home_photo(h, h['photos'][0], root, "16/9", eager=True, sizes="100vw")}{hero_note}</figure></div>

<section class="home-body"><div class="wrap home-body-grid cols">
<div class="home-story">
<h2 class="h-sub">About this home</h2>
<div class="prose">{story}</div>
{details_block}
</div>
<aside class="facts" aria-label="Home facts"><dl>{facts}</dl></aside>
</div></section>

<section class="gallery-sec"><div class="wrap">
<div class="gallery-head"><h2 class="h-section">Photos</h2><p>{n} photos{by}. Select one to view it larger.</p></div>
<ul class="gallery" data-gallery>{"".join(tiles)}</ul>
</div></section>

<dialog class="lightbox" data-lightbox aria-label="Photo viewer">
<div class="lb-inner">
<div class="lb-bar"><span data-lb-count>1 of {n}</span><button type="button" class="lb-btn" data-lb-close>Close</button></div>
<div class="lb-media" data-lb-media></div>
<div class="lb-bar"><button type="button" class="lb-btn" data-lb-prev>Previous</button><button type="button" class="lb-btn" data-lb-next>Next</button></div>
</div>
</dialog>

{pager}
{cta(root)}"""
    if n < 2:   # one image: the hero is enough, so no gallery or photo viewer
        body = re.sub(r'<section class="gallery-sec">.*?</dialog>\n', '', body, flags=re.S)
    title = f'{h["name"]}, {location(h)} | Wolfe Design Build'
    desc = h["summary"]
    schema = [breadcrumb_schema([("Home", ""), ("Homes", "homes.html"), (h["name"], f'homes/{h["slug"]}.html')])]
    share = f"{SITE['url']}/assets/img/homes/{h['slug']}/{h['photos'][0]}-1400.jpg"
    return layout(f'homes/{h["slug"]}.html', title, desc, body, "homes", schema, og_image=share)


def page_faq():
    root = ""
    p = SITE["faq"]
    faq_items, faq_schema = [], []
    for q in p["items"]:
        answer = f"<p>{e(q['a'])}</p>" if q.get("a") else tbd(q.get("prompt", "Add an answer"), block=True)
        faq_items.append(f'<details><summary>{e(q["q"])}</summary><div class="faq-a">{answer}</div></details>')
        if q.get("a"):
            faq_schema.append({"@type": "Question", "name": q["q"],
                               "acceptedAnswer": {"@type": "Answer", "text": q["a"]}})
    body = f"""{page_head(root, p['title'], p['lead'], [("Home", "index.html"), (p['title'], None)])}
<section class="section faq-page"><div class="wrap faq-wrap cols">
<h2 class="h-section">{e(p['list_title'])}</h2>
<div class="faq">{"".join(faq_items)}</div>
</div></section>
{cta(root)}"""
    schema = [breadcrumb_schema([("Home", ""), ("FAQ", "faq.html")])]
    if faq_schema:
        schema.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": faq_schema})
    return layout("faq.html", p["seo_title"], p["description"], body, "faq", schema)


def page_about():
    root = ""
    a = SITE["about"]
    story = "".join(f"<p>{e(s)}</p>" for s in (a.get("story") or [])) or tbd(a["story_prompt"], block=True)
    sp = a["story_photo"]
    bp = a["bdh_photo"]
    pairs = []
    for pair in a["team"]:
        people = "".join(
            f'<div class="person"><h3>{e(m["name"])}</h3><p class="role">{e(m["role"])}</p>'
            f'{"<p>" + e(m["bio"]) + "</p>" if m.get("bio") else tbd(a["bio_prompt"], block=True)}</div>'
            for m in pair["people"]
        )
        pairs.append(f"""<article class="team-pair">
<figure>{team_photo(pair['photo'], pair['caption'], root, "4/5")}</figure>
<div class="team-people">{people}</div>
</article>""")
    bdh = "".join(f"<p>{e(t)}</p>" for t in a["bdh_text"])
    bdh_link = (f'<a class="text-link" href="{e(a["bdh_url"])}" rel="noopener noreferrer">Visit Birkeland Design House</a>'
                if a.get("bdh_url") else "")
    body = f"""{page_head(root, a['title'], a['lead'], [("Home", "index.html"), (a['title'], None)])}
<section class="section story"><div class="wrap split cols">
<div class="split-main"><h2 class="h-section">{e(a['story_title'])}</h2><div class="prose">{story}</div></div>
<figure class="split-side">{home_photo(home_by_slug(sp['home']), sp['photo'], root, "4/5")}<figcaption>{e(home_by_slug(sp['home'])['name'])}.{photo_by(home_by_slug(sp['home']))}</figcaption></figure>
</div></section>

<section class="team"><div class="wrap">
<h2 class="h-section team-title">{e(a['team_title'])}</h2>
<div class="team-grid">{"".join(pairs)}</div>
</div></section>

<section class="section band-mist"><div class="wrap split reverse cols">
<div class="split-main"><h2 class="h-section">{e(a['bdh_title'])}</h2><div class="prose">{bdh}</div>{bdh_link}</div>
<figure class="split-side">{home_photo(home_by_slug(bp['home']), bp['photo'], root, "4/5")}<figcaption>{e(home_by_slug(bp['home'])['name'])}.{photo_by(home_by_slug(bp['home']))}</figcaption></figure>
</div></section>
{cta(root)}"""
    schema = [breadcrumb_schema([("Home", ""), ("About", "about.html")])]
    return layout("about.html", a["seo_title"], a["description"], body, "about", schema)


def page_contact():
    root = ""
    c = SITE["contact"]
    if not FORM_ENDPOINT:
        NEEDS.append(("contact.html", "Connect the contact form (FormSubmit, same as the Motion Nineteen site)"))
    action = f' action="{e(FORM_ACTION)}"' if FORM_ACTION else ""
    body = f"""{page_head(root, c['title'], c['lead'], [("Home", "index.html"), ("Contact", None)])}
<section class="contact"><div class="wrap contact-grid cols">
<form class="contact-form" data-contact-form method="post"{action} accept-charset="UTF-8" data-endpoint="{e(FORM_ENDPOINT)}" data-email="{e(SITE['email'])}">
<div class="field"><label for="f-name">Name</label><input id="f-name" name="name" type="text" autocomplete="name" maxlength="100" required></div>
<div class="field"><label for="f-email">Email</label><input id="f-email" name="email" type="email" autocomplete="email" maxlength="254" required></div>
<div class="field"><label for="f-phone">Phone <span class="hint">(optional)</span></label><input id="f-phone" name="phone" type="tel" autocomplete="tel" maxlength="40"></div>
<div class="field"><label for="f-lot">Where is your lot? <span class="hint">(optional)</span></label><input id="f-lot" name="lot" type="text" maxlength="150"></div>
<div class="field full"><label for="f-msg">Message</label><textarea id="f-msg" name="message" rows="6" maxlength="5000" required></textarea></div>
<div class="hp" aria-hidden="true"><label for="f-company">Leave this field empty</label><input id="f-company" name="{TRAP_FIELD}" type="text" tabindex="-1" autocomplete="off"></div>
<div class="form-actions"><button class="btn btn-primary" type="submit">Send message</button></div>
<p class="small form-note">We only use your details to reply to you. <a href="privacy.html">Privacy</a></p>
<p class="form-status" data-form-status role="status" hidden></p>
</form>
<aside class="contact-aside">
<div class="contact-block"><h2>Email</h2><a href="mailto:{SITE['email']}">{e(SITE['email'])}</a></div>
<div class="contact-block"><h2>Phone</h2><a href="tel:{SITE['phone']}">{e(SITE['phone_display'])}</a></div>
<div class="contact-block"><h2>Location</h2><p>{e(c['location'])}</p></div>
</aside>
</div></section>"""
    schema = [business_schema(), breadcrumb_schema([("Home", ""), ("Contact", "contact.html")])]
    return layout("contact.html", c["seo_title"], c["description"], body, "contact", schema)


def page_privacy():
    root = ""
    p = SITE["privacy"]
    mail = f'<a href="mailto:{SITE["email"]}">{e(SITE["email"])}</a>'
    parts = []
    for s in p["sections"]:
        parts.append(f'<h2>{e(s["h"])}</h2>')
        parts.extend(f'<p>{e(x).replace("{email}", mail)}</p>' for x in s["p"])
    body = f"""{page_head(root, p['title'], p['lead'], [("Home", "index.html"), (p['title'], None)])}
<section class="section privacy-sec"><div class="wrap"><div class="prose privacy-body">{"".join(parts)}
<p class="small">Last updated {e(p['updated'])}.</p></div></div></section>"""
    schema = [breadcrumb_schema([("Home", ""), ("Privacy", "privacy.html")])]
    return layout("privacy.html", p["seo_title"], p["description"], body, "privacy", schema)


def page_404():
    root = ""
    body = f"""<section class="page-head notfound"><div class="wrap">
<h1 class="h-page">Page not found</h1>
<p class="lead">That page has moved or never existed. Try one of these instead.</p>
<div class="actions"><a class="btn btn-primary" href="{root}homes.html">Browse our homes</a>
<a class="btn btn-ghost" href="{root}index.html">Go to the home page</a></div>
</div></section>"""
    return layout("404.html", "Page not found | Wolfe Design Build", "Page not found.", body)


# ---------------------------------------------------------------- build

def write(path, text):
    target = OUT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def strip_for_artifact(doc):
    """The artifact host wraps its main page in its own document, so drop ours."""
    head = re.search(r"<head>(.*?)</head>", doc, re.S).group(1)
    body = re.search(r"<body>(.*)</body>", doc, re.S).group(1)
    head = re.sub(r'<meta charset[^>]*>\s*|<meta name="viewport"[^>]*>\s*', "", head)
    return head.strip() + "\n" + body.strip() + "\n"


def redirect_page(target):
    """A stub at an old address that sends visitors and search engines to the new page."""
    robots = '<meta name="robots" content="noindex, nofollow">\n' if STAGING else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>This page has moved | {e(SITE['name'])}</title>
{robots}<link rel="canonical" href="{SITE['url']}/{target}">
<meta http-equiv="refresh" content="0; url={target}">
</head>
<body>
<p>This page has moved. <a href="{target}">Continue to the new page.</a></p>
</body>
</html>
"""


# Addresses from the old Squarespace site that have no page of the same name here.
# (/about and /contact already work: GitHub Pages serves about.html at /about.)
OLD_ADDRESSES = {"team-1.html": "about.html"}


def photo_problems():
    """These are private homes, so no published photo may carry GPS coordinates."""
    kinds = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}
    files = sorted(p for p in IMG.rglob("*") if p.suffix.lower() in kinds) if IMG.exists() else []
    if not files:
        return []
    try:
        from PIL import Image
    except ImportError:
        return ["Photos were found, but Pillow is not installed, so they could not be checked "
                "for GPS location data. Run: pip install pillow"]
    problems = []
    for p in files:
        try:
            with Image.open(p) as im:
                has_gps = bool(im.getexif().get_ifd(0x8825))
        except Exception:
            problems.append(f"Could not read {p.relative_to(ROOT)}")
            continue
        if has_gps:
            problems.append(f"{p.relative_to(ROOT)} carries GPS location data. Strip it before publishing.")
    return problems


def make_smaller_photos():
    """Write the 800 and 1400 pixel copies of each photo into the output folder.
    Fresh saves: pixels, colour profile and the photographer's copyright notice.
    Never camera or location data."""
    out_img = OUT / "assets" / "img"
    files = sorted(p for p in out_img.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg")) if out_img.exists() else []
    if not files:
        return
    from PIL import Image
    for p in files:
        with Image.open(p) as im:
            icc = im.info.get("icc_profile")
            extra = {"icc_profile": icc} if icc else {}
            src_exif, keep = im.getexif(), Image.Exif()
            for tag in (0x8298, 0x013B):          # Copyright, Artist
                if src_exif.get(tag):
                    keep[tag] = src_exif.get(tag)
            if len(keep):
                extra["exif"] = keep.tobytes()
            rgb = im.convert("RGB")
            for w in WIDTHS:
                if w < rgb.width:
                    small = rgb.resize((w, round(rgb.height * w / rgb.width)), Image.LANCZOS)
                    small.save(p.with_name(f"{p.stem}-{w}{p.suffix}"), "JPEG", quality=80,
                               optimize=True, progressive=True, **extra)


def main():
    problems = photo_problems()
    if problems:
        sys.exit("Photo check failed. Nothing was built.\n  " + "\n  ".join(problems))

    pages = {}
    def add(path, render):
        CURRENT["page"] = path
        pages[path] = render()

    add("index.html", page_home)
    add("homes.html", page_homes)
    for i, h in enumerate(SHOWN):
        prev_h, next_h = SHOWN[i - 1], SHOWN[(i + 1) % len(SHOWN)]
        add(f'homes/{h["slug"]}.html', lambda h=h, p=prev_h, n=next_h: page_house(h, p, n))
    add("about.html", page_about)
    add("faq.html", page_faq)
    add("contact.html", page_contact)
    add("privacy.html", page_privacy)
    add("404.html", page_404)

    # Report what is unfinished before touching the output folder, so a refused
    # live build leaves the last good build in place.
    needs = {}
    for page, note in NEEDS:
        needs.setdefault(note, [])
        if page not in needs[note]:
            needs[note].append(page)
    if needs:
        print(f"{len(needs)} things still need real content:")
        for note, where in needs.items():
            spot = where[0] if len(where) == 1 else f"{len(where)} pages"
            print(f"  [{spot}] {note}")
    samples = [h["name"] for h in HOMES if h.get("sample")]
    if samples:
        print("\nSample homes to replace before launch: " + ", ".join(samples))
    blockers = SITE.get("launch_blockers") or []
    if blockers:
        print(f"\n{len(blockers)} open questions to settle before launch:")
        for b in blockers:
            print(f"  - {b}")
    if (LIVE or STRICT) and (needs or samples or blockers):
        sys.exit("\nNot ready for launch, so the live site was not built. "
                 "Use --staging for the test copy.")

    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(STATIC, OUT)
    make_smaller_photos()

    for path, doc in pages.items():
        write(path, strip_for_artifact(doc) if PREVIEW and path == "index.html" else doc)
    if not PREVIEW:
        for old, new in OLD_ADDRESSES.items():
            write(old, redirect_page(new))

    urls = [p for p in pages if p != "404.html"]
    sitemap = "".join(
        f"<url><loc>{SITE['url']}/{'' if p == 'index.html' else p}</loc><lastmod>{TODAY.isoformat()}</lastmod></url>\n"
        for p in urls
    )
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n'
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + sitemap + "</urlset>\n")
    if STAGING:
        write("robots.txt", "User-agent: *\nDisallow: /\n")
    else:
        write("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {SITE['url']}/sitemap.xml\n")
    if not PREVIEW:
        if not STAGING:
            write("CNAME", SITE["url"].split("://", 1)[1] + "\n")
        write(".nojekyll", "")

    mode = "preview" if PREVIEW else "test copy, hidden from search engines" if STAGING else "LIVE"
    print(f"\nBuilt {len(pages)} pages into {OUT.relative_to(ROOT)}/ ({mode})")


if __name__ == "__main__":
    main()
