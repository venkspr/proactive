#!/usr/bin/env python3
"""Build Proactive Painting static site from Wayback Machine cache."""

import json
import re
import html
import sys
import time
import urllib.request
from pathlib import Path
from html.parser import HTMLParser
from typing import Optional, List, Dict, Any

SKIP_FETCH = "--no-fetch" in sys.argv

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
CACHE = ROOT / "data" / "cache"
ARCHIVE_TS = "20240101000000"
ARCHIVE_BASE = f"https://web.archive.org/web/{ARCHIVE_TS}id_/https://proactivepainting.net"

PHONE = "(408) 516-7750"
PHONE_TEL = "+14085167750"
EMAIL = "info@proactivepainting.net"
CSLB = "1042658"
SITE_URL = "https://proactivepainting.net"
BUSINESS_NAME = "Proactive Painting"
DEFAULT_KEYWORDS = (
    "San Jose Painting Contractor, San Jose Painting Company, San Jose Commercial Painting, "
    "Palo Alto Painting Contractor, Palo Alto Painting Company, Palo Alto Commercial Painting, "
    "Los Gatos Painting Contractor, Los Gatos Painting Company, Los Gatos Commercial Painting"
)
OG_IMAGE = f"{SITE_URL}/wp-content/uploads/sites/336/2023/05/logo_1.jpg"
LOCAL_IMAGE = f"{SITE_URL}/wp-content/themes/rpai6/images/rich-card.png"

PAINTING_SERVICES = [
    ("commercial-painting", "Commercial Painting"),
    ("deck-painting", "Deck Painting"),
    ("deck-staining", "Deck Staining"),
    ("exterior-painting", "Exterior Painting"),
    ("fence-painters", "Fence Painters"),
    ("house-painting", "House Painting"),
    ("industrial-painting", "Industrial Painting"),
    ("interior-painting", "Interior Painting"),
    ("kitchen-cabinet-painting", "Kitchen Cabinet Painting"),
    ("painting-company", "Painting Company"),
    ("painting-estimates", "Painting Estimates"),
    ("spray-applied-exterior-painting", "Spray-Applied Exterior Painting"),
]

OTHER_SERVICES = [
    ("drywall-installation", "Drywall Installation"),
    ("drywall-repair-services", "Drywall Repair Services"),
    ("epoxy-flooring", "Epoxy Flooring"),
    ("power-washing-services", "Power Washing Services"),
    ("pressure-washing-services", "Pressure Washing Services"),
    ("stucco-repair", "Stucco Repair"),
    ("wallpaper-removal-services", "Wallpaper Removal Services"),
]

CITIES = [
    ("san-jose", "San Jose"),
    ("palo-alto", "Palo Alto"),
    ("los-gatos", "Los Gatos"),
]

SERVICE_SLUGS = [s[0] for s in PAINTING_SERVICES] + [s[0] for s in OTHER_SERVICES]

CONTENT_PAGES = [
    "/",
    "/home/",
    "/about-us/",
    "/about-us/blog/",
    "/about-us/reviews/",
    "/contact-us/",
    "/faq/",
    "/gallery/",
    "/reviews/",
    "/payment/",
    "/blog/",
    "/service-areas/",
    "/painting/",
    "/painting/service-areas/",
    "/other-services/",
    "/policy/cookie-policy/",
    "/policy/privacy-policy/",
    "/policy/terms-of-service/",
    "/welcome-to-our-blog/",
] + [f"/painting/{s}/" for s, _ in PAINTING_SERVICES] + [
    f"/other-services/{s}/" for s, _ in OTHER_SERVICES
] + [f"/service_type/{s}/" for s in SERVICE_SLUGS] + [
    f"/areas-of-service/{city}-{service}/"
    for city, _ in CITIES
    for service in SERVICE_SLUGS
]


class MainContentExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_main = False
        self.main_depth = 0
        self.skip_depth = 0
        self.skip_tags = {"script", "style", "noscript", "form"}
        self.blocks = []
        self.current = None
        self.list_items = []
        self.in_list = False

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.in_main = True
            self.main_depth = 1
            return
        if not self.in_main:
            return
        if tag in self.skip_tags:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in ("h1", "h2", "h3", "h4"):
            self._flush()
            self.current = {"type": tag, "text": ""}
        elif tag == "p":
            self._flush()
            self.current = {"type": "p", "text": ""}
        elif tag in ("ul", "ol"):
            self._flush()
            self.in_list = True
            self.list_items = []
        elif tag == "li" and self.in_list:
            self.current = {"type": "li", "text": ""}

    def handle_endtag(self, tag):
        if tag == "main" and self.in_main:
            self._flush()
            self.in_main = False
            return
        if not self.in_main:
            return
        if tag in self.skip_tags and self.skip_depth:
            self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if tag in ("h1", "h2", "h3", "h4", "p", "li"):
            if self.current:
                text = self.current["text"].strip()
                if text:
                    if tag == "li":
                        self.list_items.append(text)
                    else:
                        self.blocks.append(self.current)
                self.current = None
        elif tag in ("ul", "ol") and self.in_list:
            if self.list_items:
                self.blocks.append({"type": "ul", "items": self.list_items[:]})
            self.list_items = []
            self.in_list = False

    def handle_data(self, data):
        if not self.in_main or self.skip_depth or not self.current:
            return
        self.current["text"] += data

    def _flush(self):
        if self.in_list and self.list_items:
            self.blocks.append({"type": "ul", "items": self.list_items[:]})
            self.list_items = []
            self.in_list = False


def fetch_page(path: str) -> str:
    import subprocess

    CACHE.mkdir(parents=True, exist_ok=True)
    safe = path.strip("/").replace("/", "_") or "root"
    cache_file = CACHE / f"{safe}.html"
    if cache_file.exists() and cache_file.stat().st_size > 500:
        return cache_file.read_text(encoding="utf-8", errors="replace")
    if SKIP_FETCH:
        return ""
    url = ARCHIVE_BASE + path
    for attempt in range(3):
        try:
            result = subprocess.run(
                ["curl", "-sL", "-A", "Mozilla/5.0", "--max-time", "90", url],
                capture_output=True,
                text=True,
                timeout=100,
            )
            if result.returncode == 0 and len(result.stdout) > 500:
                cache_file.write_text(result.stdout, encoding="utf-8")
                time.sleep(1.5)
                return result.stdout
        except Exception as e:
            print(f"  attempt {attempt + 1} failed for {path}: {e}")
        time.sleep(3 * (attempt + 1))
    print(f"  WARN: failed to fetch {path}")
    return ""


def extract_page(html_text: str) -> dict:
    title_m = re.search(r"<title>([^<]+)</title>", html_text, re.I)
    desc_m = re.search(r'<meta name="description" content="([^"]*)"', html_text, re.I)
    kw_m = re.search(r'<meta name="keywords" content="([^"]*)"', html_text, re.I)
    canon_m = re.search(r'<link rel="canonical" href="([^"]*)"', html_text, re.I)
    ld_m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html_text, re.S | re.I)

    title = html.unescape(title_m.group(1).strip()) if title_m else BUSINESS_NAME
    description = html.unescape(desc_m.group(1).strip()) if desc_m else ""
    keywords = html.unescape(kw_m.group(1).strip()) if kw_m else DEFAULT_KEYWORDS
    canonical = canon_m.group(1).strip() if canon_m else ""

    json_ld = None
    if ld_m:
        try:
            json_ld = json.loads(ld_m.group(1))
        except json.JSONDecodeError:
            json_ld = None

    extractor = MainContentExtractor()
    extractor.feed(html_text)
    blocks = extractor.blocks

    if not blocks:
        for m in re.finditer(r"<p[^>]*>(.*?)</p>", html_text, re.S | re.I):
            text = re.sub(r"<[^>]+>", "", m.group(1))
            text = html.unescape(re.sub(r"\s+", " ", text)).strip()
            if len(text) > 40:
                blocks.append({"type": "p", "text": text})

    return {
        "title": title,
        "description": description,
        "keywords": keywords,
        "canonical": canonical,
        "json_ld": json_ld,
        "blocks": blocks,
    }


def canonical_for_path(path: str, cached_canonical: str = "") -> str:
    if cached_canonical:
        return cached_canonical
    if path in ("/", "/home/"):
        return f"{SITE_URL}/"
    return f"{SITE_URL}{path}"


def keywords_for_path(path: str, cached_keywords: str = "") -> str:
    if cached_keywords:
        return cached_keywords
    if path.startswith("/areas-of-service/"):
        slug = path.strip("/").split("/")[-1]
        for city_slug, city_name in CITIES:
            if slug.startswith(city_slug + "-"):
                service = slug_to_title(slug[len(city_slug) + 1 :])
                return (
                    f"{city_name} {service}, {city_name} Painting Contractor, "
                    f"{city_name} Painting Company, {DEFAULT_KEYWORDS}"
                )
    return DEFAULT_KEYWORDS


def local_business_schema() -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "LocalBusiness",
        "@id": f"{SITE_URL}/#localbusiness",
        "name": BUSINESS_NAME,
        "description": "Painting Contractor, Painting Company and Commercial Painting",
        "image": LOCAL_IMAGE,
        "url": SITE_URL,
        "logo": OG_IMAGE,
        "email": EMAIL,
        "telephone": PHONE_TEL,
        "priceRange": "$$",
        "areaServed": [
            {"@type": "City", "name": "San Jose"},
            {"@type": "City", "name": "Palo Alto"},
            {"@type": "City", "name": "Los Gatos"},
        ],
        "paymentAccepted": (
            "Visa, Mastercard, American Express, Discover, Cash, Check, Debit, "
            "Crypto, Zelle, Venmo, CashApp"
        ),
        "address": {
            "@type": "PostalAddress",
            "addressLocality": "San Jose",
            "addressRegion": "CA",
            "postalCode": "95110-2828",
            "addressCountry": "US",
        },
        "geo": {
            "@type": "GeoCoordinates",
            "latitude": 37.3382,
            "longitude": -121.8863,
        },
        "sameAs": [
            "https://www.facebook.com/proactivepaintingsv/",
            "https://www.instagram.com/proactivepaintingsv/",
        ],
        "contactPoint": [
            {
                "@type": "ContactPoint",
                "telephone": PHONE_TEL,
                "contactType": "customer service",
                "areaServed": "US",
                "availableLanguage": "English",
            }
        ],
        "openingHoursSpecification": [
            {"@type": "OpeningHoursSpecification", "dayOfWeek": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"], "opens": "08:00", "closes": "17:00"},
            {"@type": "OpeningHoursSpecification", "dayOfWeek": ["Saturday", "Sunday"], "opens": "By Appointment", "closes": "By Appointment"},
        ],
    }


def breadcrumb_schema(path: str, title: str) -> dict:
    parts = [p for p in path.strip("/").split("/") if p]
    crumbs = [{"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE_URL}/"}]
    acc = SITE_URL
    labels = {"about-us": "About", "painting": "Painting", "other-services": "Other Services",
              "areas-of-service": "Service Areas", "service-areas": "Service Areas",
              "contact-us": "Contact", "policy": "Policy", "faq": "FAQ", "gallery": "Gallery"}
    for i, part in enumerate(parts, 2):
        acc += f"/{part}"
        name = labels.get(part, slug_to_title(part))
        if i == len(parts) + 1:
            name = title.split("|")[0].strip()
        crumbs.append({"@type": "ListItem", "position": i, "name": name, "item": acc + "/"})
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": crumbs}


def web_page_schema(path: str, title: str, description: str) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "@id": canonical_for_path(path) + "#webpage",
        "url": canonical_for_path(path),
        "name": title,
        "description": description,
        "isPartOf": {"@id": f"{SITE_URL}/#website"},
        "about": {"@id": f"{SITE_URL}/#localbusiness"},
        "inLanguage": "en-US",
    }


def website_schema() -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "@id": f"{SITE_URL}/#website",
        "url": SITE_URL,
        "name": BUSINESS_NAME,
        "description": "Professional painting contractor serving San Jose, Palo Alto, and Los Gatos.",
        "publisher": {"@id": f"{SITE_URL}/#localbusiness"},
        "inLanguage": "en-US",
    }


def service_schema(path: str, title: str, description: str) -> dict:
    svc_name = title.split("|")[0].strip()
    return {
        "@context": "https://schema.org",
        "@type": "Service",
        "name": svc_name,
        "description": description,
        "provider": {"@id": f"{SITE_URL}/#localbusiness"},
        "areaServed": ["San Jose", "Palo Alto", "Los Gatos"],
        "url": canonical_for_path(path),
    }


def faq_schema(blocks: list) -> Optional[dict]:
    items = []
    q = None
    for b in blocks:
        if b["type"] == "h3":
            q = b["text"]
        elif b["type"] == "p" and q:
            items.append({
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": b["text"]},
            })
            q = None
    if not items:
        return None
    return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": items}


def build_json_ld(path: str, title: str, description: str, cached_ld: Optional[dict], blocks: list) -> list:
    schemas = [website_schema(), local_business_schema(), web_page_schema(path, title, description)]
    if path not in ("/", "/home/"):
        schemas.append(breadcrumb_schema(path, title))
    if path.startswith(("/painting/", "/other-services/", "/areas-of-service/", "/service_type/")):
        schemas.append(service_schema(path, title, description))
    if path == "/faq/":
        faq = faq_schema(blocks)
        if faq:
            schemas.append(faq)
    if cached_ld and cached_ld.get("@type") == "LocalBusiness":
        pass  # already included via local_business_schema()
    return schemas


def seo_head(path: str, title: str, description: str, keywords: str, canonical: str, schemas: list) -> str:
    og_title = html.escape(title)
    og_desc = html.escape(description or title)
    canon = html.escape(canonical)
    kw = html.escape(keywords)
    ld_scripts = "\n".join(
        f'  <script type="application/ld+json">{json.dumps(s, ensure_ascii=False)}</script>'
        for s in schemas
    )
    return f"""  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(title)}</title>
  <meta name="description" content="{og_desc}">
  <meta name="keywords" content="{kw}">
  <meta name="robots" content="index, follow, max-image-preview:large">
  <meta name="author" content="{BUSINESS_NAME}">
  <meta name="geo.region" content="US-CA">
  <meta name="geo.placename" content="San Jose">
  <meta name="city" content="San Jose">
  <link rel="canonical" href="{canon}">
  <link rel="alternate" hreflang="en-us" href="{canon}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="{BUSINESS_NAME}">
  <meta property="og:title" content="{og_title}">
  <meta property="og:description" content="{og_desc}">
  <meta property="og:url" content="{canon}">
  <meta property="og:image" content="{OG_IMAGE}">
  <meta property="og:locale" content="en_US">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{og_title}">
  <meta name="twitter:description" content="{og_desc}">
  <meta name="twitter:image" content="{OG_IMAGE}">
  <meta name="theme-color" content="#1a5276">
  <link rel="sitemap" type="application/xml" title="Sitemap" href="{SITE_URL}/sitemap.xml">
{ld_scripts}"""


def rel_path(from_path: str, to_path: str) -> str:
    """Compute relative URL from one site path to another."""
    if to_path.startswith(("http", "tel:", "mailto:")):
        return to_path
    from_depth = len([p for p in from_path.strip("/").split("/") if p])
    prefix = "../" * from_depth if from_depth else ""
    target = to_path.strip("/")
    if not target:
        return prefix or "./"
    # Asset files should not get a trailing slash
    if re.search(r"\.[a-zA-Z0-9]+$", target):
        return f"{prefix}{target}"
    return f"{prefix}{target}/"


def render_blocks(blocks: list) -> str:
    out = []
    for b in blocks:
        if b["type"] in ("h1", "h2", "h3", "h4"):
            out.append(f'<{b["type"]}>{html.escape(b["text"])}</{b["type"]}>')
        elif b["type"] == "p":
            text = b["text"]
            text = re.sub(
                r"\(408\)\s*516-7750",
                f'<a href="tel:{PHONE_TEL}">{PHONE}</a>',
                text,
            )
            out.append(f"<p>{html.escape(text, quote=False)}</p>".replace(
                f'<a href="tel:{PHONE_TEL}">{PHONE}</a>',
                f'<a href="tel:{PHONE_TEL}">{PHONE}</a>',
            ))
            # re-escape then unescape phone link
            para = html.escape(b["text"])
            para = para.replace(
                "(408) 516-7750",
                f'<a href="tel:{PHONE_TEL}">{PHONE}</a>',
            ).replace("(408) 516-7750", f'<a href="tel:{PHONE_TEL}">{PHONE}</a>')
            out[-1] = f"<p>{para}</p>"
        elif b["type"] == "ul":
            items = "".join(f"<li>{html.escape(i)}</li>" for i in b["items"])
            out.append(f"<ul>{items}</ul>")
    return "\n".join(out)


def nav_html(current_path: str) -> str:
    def link(path, label, children=None, child_prefix=""):
        is_active = current_path.rstrip("/") == path.rstrip("/") or (
            child_prefix and current_path.startswith(child_prefix)
        )
        active = " active" if is_active else ""
        if children:
            sub = "".join(
                f'<li><a href="{rel_path(current_path, child_prefix + c[0] + "/")}">{c[1]}</a></li>'
                for c in children
            )
            return (
                f'<li class="has-dropdown{active}">'
                f'<a href="{rel_path(current_path, path)}">{label}</a>'
                f'<ul class="dropdown">{sub}</ul></li>'
            )
        if is_active:
            return f'<li class="active"><a href="{rel_path(current_path, path)}">{label}</a></li>'
        return f'<li><a href="{rel_path(current_path, path)}">{label}</a></li>'

    items = [
        link("/home/", "Home"),
        link("/about-us/", "About"),
        link("/painting/", "Painting", PAINTING_SERVICES, "/painting/"),
        link("/other-services/", "Other Services", OTHER_SERVICES, "/other-services/"),
        link("/faq/", "FAQ"),
        link("/gallery/", "Gallery"),
        link("/contact-us/", "Contact"),
        link("/service-areas/", "Service Areas"),
    ]
    return "\n".join(items)


def ensure_h1(body: str, title: str) -> str:
    """Ensure each page has a single H1 for SEO."""
    if re.search(r"<h1[\s>]", body, re.I):
        return body
    h1_text = html.escape(title.split("|")[0].strip())
    if re.search(r"<h2[\s>]", body, re.I):
        return re.sub(r"<h2([^>]*)>", r"<h1\1>", body, count=1).replace("</h2>", "</h1>", 1)
    return f"<h1>{h1_text}</h1>\n{body}"


def page_template(
    path: str,
    title: str,
    description: str,
    body: str,
    hero: bool = False,
    extra: str = "",
    keywords: str = "",
    canonical: str = "",
    json_ld: Optional[dict] = None,
    blocks: Optional[list] = None,
) -> str:
    kw = keywords or keywords_for_path(path)
    canon = canonical or canonical_for_path(path)
    schemas = build_json_ld(path, title, description, json_ld, blocks or [])
    head = seo_head(path, title, description, kw, canon, schemas)
    if not hero:
        body = ensure_h1(body, title)
    hero_section = ""
    if hero:
        hero_section = """
    <section class="hero">
      <div class="hero-overlay"></div>
      <div class="hero-content">
        <h1>Proactive Painting</h1>
        <p>San Jose Painting Contractor, Painting Company and Commercial Painting</p>
        <p class="hero-location">Serving San Jose, Palo Alto, Los Gatos and surrounding areas</p>
        <div class="hero-actions">
          <a class="btn btn-primary" href="tel:+14085167750">Call Us Now</a>
          <a class="btn btn-secondary" href="{contact}">Get a Free Estimate</a>
        </div>
      </div>
    </section>""".format(contact=rel_path(path, "/contact-us/"))

    return f"""<!DOCTYPE html>
<html lang="en-US">
<head>
{head}
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Catamaran:wght@400;600;700&family=Fjalla+One&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="{rel_path(path, '/css/style.css')}">
  <link rel="icon" href="{rel_path(path, '/images/logo.jpg')}" type="image/jpeg">
  <link rel="apple-touch-icon" href="{rel_path(path, '/images/logo.jpg')}">
</head>
<body itemscope itemtype="https://schema.org/WebPage">
  <header class="site-header" role="banner">
    <div class="header-top">
      <div class="container header-inner">
        <a class="logo" href="{rel_path(path, '/home/')}">
          <img src="{rel_path(path, '/images/logo.jpg')}" alt="Proactive Painting Logo">
        </a>
        <div class="header-info">
          <span class="company-name">Proactive Painting</span>
          <span class="company-tagline">San Jose Painting Contractor</span>
        </div>
        <a class="header-phone hide-mobile" href="tel:{PHONE_TEL}">Call: {PHONE}</a>
        <button class="menu-toggle" aria-label="Toggle menu" aria-expanded="false">&#9776;</button>
      </div>
    </div>
    <nav class="main-nav" role="navigation" aria-label="Main navigation">
      <div class="container">
        <ul class="nav-list">
          {nav_html(path)}
        </ul>
      </div>
    </nav>
  </header>

  {hero_section}

  <main class="container content" role="main">
    {body}
  </main>

  {extra}

  <section class="cta-banner">
    <div class="container">
      <h2>Contact Us For A Free Estimate</h2>
      <p>When you choose Proactive Painting, you're choosing quality, integrity, and reliability.</p>
      <a class="btn btn-primary" href="tel:{PHONE_TEL}">Call {PHONE}</a>
      <a class="btn btn-secondary" href="{rel_path(path, '/contact-us/')}">Message Us</a>
    </div>
  </section>

  <footer class="site-footer" role="contentinfo">
    <div class="container footer-grid">
      <div>
        <strong>Proactive Painting</strong>
        <p>CSLB #{CSLB}</p>
        <p>San Jose, CA</p>
        <p><a href="tel:{PHONE_TEL}">{PHONE}</a></p>
        <p><a href="mailto:{EMAIL}">{EMAIL}</a></p>
      </div>
      <div>
        <strong>Services</strong>
        <ul>
          <li><a href="{rel_path(path, '/painting/')}">Painting</a></li>
          <li><a href="{rel_path(path, '/other-services/')}">Other Services</a></li>
          <li><a href="{rel_path(path, '/service-areas/')}">Service Areas</a></li>
        </ul>
      </div>
      <div>
        <strong>Company</strong>
        <ul>
          <li><a href="{rel_path(path, '/about-us/')}">About Us</a></li>
          <li><a href="{rel_path(path, '/gallery/')}">Gallery</a></li>
          <li><a href="{rel_path(path, '/faq/')}">FAQ</a></li>
          <li><a href="{rel_path(path, '/contact-us/')}">Contact</a></li>
        </ul>
      </div>
      <div>
        <strong>Legal</strong>
        <ul>
          <li><a href="{rel_path(path, '/policy/privacy-policy/')}">Privacy Policy</a></li>
          <li><a href="{rel_path(path, '/policy/cookie-policy/')}">Cookie Policy</a></li>
          <li><a href="{rel_path(path, '/policy/terms-of-service/')}">Terms of Service</a></li>
        </ul>
      </div>
    </div>
    <div class="footer-bottom">
      <p>&copy; Proactive Painting. All rights reserved.</p>
    </div>
  </footer>

  <div class="mobile-sticky-cta">
    <a href="tel:{PHONE_TEL}">Call Us</a>
    <a href="{rel_path(path, '/contact-us/')}">Message Us</a>
  </div>

  <script src="{rel_path(path, '/js/main.js')}"></script>
</body>
</html>"""


def slug_to_title(slug: str) -> str:
    return slug.replace("-", " ").title()


def generate_fallback(path: str) -> dict:
    """Generate content when archive fetch fails."""
    parts = [p for p in path.strip("/").split("/") if p]

    if path.startswith("/areas-of-service/"):
        slug = parts[-1]
        city_slug = None
        service_slug = None
        for c_slug, c_name in CITIES:
            if slug.startswith(c_slug + "-"):
                city_slug = c_slug
                city_name = c_name
                service_slug = slug[len(c_slug) + 1 :]
                break
        svc_name = slug_to_title(service_slug or slug)
        title = f"{svc_name} {city_name} | Proactive Painting"
        blocks = [
            {"type": "h2", "text": f"{svc_name} in {city_name}"},
            {
                "type": "p",
                "text": f"Proactive Painting is {city_name}'s trusted provider of {svc_name.lower()} services. "
                f"Our licensed, insured team delivers exceptional results for residential and commercial clients throughout the Bay Area.",
            },
            {
                "type": "p",
                "text": f"Whether you need assistance with a simple or complex project, our painters can do it all. "
                f"Get in touch with us now at (408) 516-7750 to set up a consultation.",
            },
            {"type": "h3", "text": f"Why Choose Proactive Painting in {city_name}?"},
            {
                "type": "p",
                "text": "We are renowned for our workmanship, fast service times, and customer-oriented approach. "
                "Courteous and considerate, dependable and professional, we are the go-to team for all your painting needs.",
            },
            {"type": "h3", "text": "Comprehensive Services"},
            {
                "type": "ul",
                "items": [
                    "Interior and exterior painting",
                    "Commercial and residential projects",
                    "Drywall repair and installation",
                    "Epoxy flooring and specialty coatings",
                    "Free estimates and consultations",
                ],
            },
            {"type": "h3", "text": f"{city_name}'s Leading Painting Contractors"},
            {
                "type": "p",
                "text": f"Contact Proactive Painting today at (408) 516-7750 for exceptional {svc_name.lower()} in {city_name}.",
            },
        ]
        return {"title": title, "description": f"Professional {svc_name.lower()} in {city_name}. Call (408) 516-7750.", "blocks": blocks}

    if path.startswith("/painting/") and len(parts) == 2:
        svc = slug_to_title(parts[1])
        title = f"{svc} | Proactive Painting"
        blocks = [
            {"type": "h2", "text": svc},
            {
                "type": "p",
                "text": f"Proactive Painting is a local industry leader in {svc.lower()}. We offer an extensive array of "
                f"painting services to residential and commercial clients throughout San Jose, Palo Alto, and Los Gatos.",
            },
            {"type": "p", "text": "To request a quote, get in touch with us now at (408) 516-7750."},
            {"type": "h3", "text": f"Commitment-Free {svc} Consultations"},
            {
                "type": "p",
                "text": "Schedule an appointment at your earliest convenience, and we will try our best to accommodate your availability. "
                "Once we've discussed your project, we will outline everything so that we are sure to be on the same page.",
            },
            {"type": "h3", "text": f"Proactive Painting's Full Range of {svc} Services"},
            {
                "type": "p",
                "text": "Our professional painters are licensed, insured, and bonded. We use only the best paints, primers, "
                "brushes, and rollers to provide the highest standard of quality.",
            },
            {"type": "h3", "text": "Prompt, Professional Painters"},
            {
                "type": "p",
                "text": "We work quickly yet meticulously to get the job done to your liking. No matter the job, "
                "you will be sure to adore how your property looks once we've completed the work.",
            },
            {"type": "h2", "text": f"Call the Best {svc} Contractors Around"},
            {"type": "p", "text": "Contact us now at (408) 516-7750 for exceptional paintwork."},
        ]
        return {"title": title, "description": f"Professional {svc.lower()} services. Call (408) 516-7750.", "blocks": blocks}

    if path.startswith("/other-services/") and len(parts) == 2:
        svc = slug_to_title(parts[1])
        title = f"{svc} | Proactive Painting"
        blocks = [
            {"type": "h2", "text": svc},
            {
                "type": "p",
                "text": f"In addition to our painting services, Proactive Painting offers professional {svc.lower()} "
                f"for homes and businesses in the Bay Area.",
            },
            {"type": "p", "text": "Contact us at (408) 516-7750 for a free estimate."},
            {"type": "h3", "text": "Quality Workmanship"},
            {
                "type": "p",
                "text": "Our team brings the same attention to detail and professionalism to every project, "
                "whether it's painting, drywall, or specialty services.",
            },
        ]
        return {"title": title, "description": f"{svc} in San Jose, Palo Alto, Los Gatos.", "blocks": blocks}

    if path == "/about-us/":
        return {
            "title": "About Proactive Painting | Painting Company",
            "description": "Learn about Proactive Painting, the Bay Area's premium painting company since 2018.",
            "blocks": [
                {"type": "h2", "text": "About Proactive Painting"},
                {"type": "p", "text": "Proactive Painting CSLB #1042658"},
                {"type": "h3", "text": "Who We Are — Premium Craftsmanship for the Bay Area's Finest Spaces"},
                {
                    "type": "p",
                    "text": "At Proactive Painting, we elevate painting into a luxury service experience. Serving the Bay Area's most "
                    "discerning homeowners, architects, and builders, our work is defined by precision, artistry, and an "
                    "uncompromising commitment to quality.",
                },
                {"type": "h3", "text": "Our Story"},
                {
                    "type": "p",
                    "text": "Our story began in 2018, born from a vision to bring innovation, reliability, and customer-focused service "
                    "into the painting industry — inspired by the fast-paced, forward-thinking culture of Silicon Valley.",
                },
                {
                    "type": "p",
                    "text": "Starting as a two-man operation, Proactive Painting Inc. quickly gained recognition for reliability and "
                    "attention to detail. Today we stand at the intersection of craftsmanship and innovation.",
                },
                {"type": "h3", "text": "Mission Statement"},
                {
                    "type": "p",
                    "text": "Our mission is to elevate the painting experience through uncompromising craftsmanship, modern technology, "
                    "and proactive communication.",
                },
            ],
        }

    if path == "/faq/":
        return {
            "title": "FAQ | Proactive Painting",
            "description": "Frequently asked questions about Proactive Painting services.",
            "blocks": [
                {"type": "h2", "text": "Frequently Asked Questions"},
                {"type": "h3", "text": "What areas do you serve?"},
                {"type": "p", "text": "We serve San Jose, Palo Alto, Los Gatos, and surrounding Bay Area communities."},
                {"type": "h3", "text": "Do you offer free estimates?"},
                {"type": "p", "text": "Yes! Contact us at (408) 516-7750 for a free, no-obligation estimate."},
                {"type": "h3", "text": "Are you licensed and insured?"},
                {"type": "p", "text": "Yes. Proactive Painting is licensed (CSLB #1042658), insured, and bonded."},
                {"type": "h3", "text": "What services do you offer?"},
                {
                    "type": "p",
                    "text": "We offer residential and commercial painting, interior and exterior painting, drywall repair, "
                    "epoxy flooring, pressure washing, stucco repair, and more.",
                },
            ],
        }

    if path == "/gallery/":
        return {
            "title": "Gallery | Proactive Painting",
            "description": "View our latest painting projects and completed work.",
            "blocks": [
                {"type": "h2", "text": "Our Latest Projects"},
                {
                    "type": "p",
                    "text": "Browse our portfolio of completed residential and commercial painting projects throughout the Bay Area. "
                    "Contact us at (408) 516-7750 to discuss your project.",
                },
            ],
        }

    if path == "/contact-us/":
        return {"title": "Contact Us | Proactive Painting", "description": "Contact Proactive Painting for a free estimate.", "blocks": []}

    if path.startswith("/policy/"):
        policy = parts[-1].replace("-", " ").title()
        return {
            "title": f"{policy} | Proactive Painting",
            "description": f"{policy} for proactivepainting.net",
            "blocks": [
                {"type": "h1", "text": policy},
                {"type": "p", "text": f"This {policy.lower()} governs your use of the Proactive Painting website and services."},
            ],
        }

    if path == "/painting/":
        return {
            "title": "Painting Services | Proactive Painting",
            "description": "Full-service painting company serving the Bay Area.",
            "blocks": [
                {"type": "h2", "text": "Professional Painting Services"},
                {
                    "type": "p",
                    "text": "Proactive Painting offers a comprehensive range of painting services for residential and commercial properties.",
                },
            ],
        }

    if path == "/other-services/":
        return {
            "title": "Other Services | Proactive Painting",
            "description": "Drywall, epoxy flooring, pressure washing and more.",
            "blocks": [
                {"type": "h2", "text": "Additional Services"},
                {"type": "p", "text": "Beyond painting, we offer a range of specialty services for your property."},
            ],
        }

    h1 = slug_to_title(parts[-1]) if parts else "Proactive Painting"
    return {
        "title": f"{h1} | Proactive Painting",
        "description": "",
        "blocks": [
            {"type": "h1", "text": h1},
            {"type": "p", "text": "Contact Proactive Painting at (408) 516-7750 for more information."},
        ],
    }


def merge_content(path: str, cached: dict) -> dict:
    fallback = generate_fallback(path)
    merged = {
        "title": cached.get("title") or fallback["title"],
        "description": cached.get("description") or fallback.get("description", ""),
        "keywords": cached.get("keywords") or fallback.get("keywords", ""),
        "canonical": cached.get("canonical") or fallback.get("canonical", ""),
        "json_ld": cached.get("json_ld") or fallback.get("json_ld"),
        "blocks": cached.get("blocks") or fallback["blocks"],
    }
    return merged


def seo_kwargs(cached: dict, path: str, blocks: Optional[list] = None) -> dict:
    blks = blocks if blocks is not None else cached.get("blocks", [])
    return {
        "keywords": keywords_for_path(path, cached.get("keywords", "")),
        "canonical": canonical_for_path(path, cached.get("canonical", "")),
        "json_ld": cached.get("json_ld"),
        "blocks": blks,
    }


def generate_sitemap(paths: list) -> str:
    seen = set()
    entries = []

    def add(path: str, priority: str, changefreq: str = "monthly"):
        loc = canonical_for_path(path)
        if loc in seen:
            return
        seen.add(loc)
        entries.append(
            f"  <url>\n    <loc>{html.escape(loc)}</loc>\n"
            f"    <changefreq>{changefreq}</changefreq>\n    <priority>{priority}</priority>\n  </url>"
        )

    add("/home/", "1.0", "weekly")
    for path in paths:
        if path in ("/", "/home/"):
            continue
        priority = "0.8"
        if path.startswith("/areas-of-service/"):
            priority = "0.7"
        elif path.startswith("/policy/"):
            priority = "0.3"
        add(path, priority)

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(entries)
        + "\n</urlset>\n"
    )


def generate_robots_txt() -> str:
    return f"""User-agent: *
Allow: /

Sitemap: {SITE_URL}/sitemap.xml
"""


def build_root_page(home_cached: dict) -> str:
    title = home_cached.get("title", f"{BUSINESS_NAME} | Painting Contractor")
    desc = home_cached.get(
        "description",
        f"{BUSINESS_NAME} is the top-rated painting contractor in the community. Contact us at {PHONE}.",
    )
    kw = keywords_for_path("/home/", home_cached.get("keywords", ""))
    canon = SITE_URL + "/"
    schemas = build_json_ld("/home/", title, desc, home_cached.get("json_ld"), home_cached.get("blocks", []))
    head = seo_head("/home/", title, desc, kw, canon, schemas)
    return f"""<!DOCTYPE html>
<html lang="en-US">
<head>
{head}
  <meta http-equiv="refresh" content="0;url=home/">
  <link rel="canonical" href="{html.escape(canon)}">
</head>
<body>
  <p><a href="home/">Go to {BUSINESS_NAME} Home</a></p>
</body>
</html>"""


def write_page(path: str, html_content: str):
    rel = path.strip("/")
    if not rel:
        out = SITE / "index.html"
    else:
        out = SITE / rel / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_content, encoding="utf-8")
    return out


def service_areas_extra(current_path: str) -> str:
    links = []
    for city_slug, city_name in CITIES:
        for svc_slug, svc_name in PAINTING_SERVICES[:4]:
            links.append(
                f'<li><a href="{rel_path(current_path, f"/areas-of-service/{city_slug}-{svc_slug}/")}">'
                f"{svc_name} in {city_name}</a></li>"
            )
    sample = "\n".join(links[:12])
    return f"""
  <section class="service-areas-preview">
    <div class="container">
      <h2>Service Areas</h2>
      <p>We proudly serve San Jose, Palo Alto, and Los Gatos with professional painting services.</p>
      <ul class="area-links">{sample}
      </ul>
      <a class="btn btn-secondary" href="{rel_path(current_path, '/service-areas/')}">View All Service Areas</a>
    </div>
  </section>"""


def build_service_areas_page(path: str) -> str:
    sections = []
    for city_slug, city_name in CITIES:
        links = []
        for svc_slug, svc_name in PAINTING_SERVICES + OTHER_SERVICES:
            label = svc_name if "painting" in svc_slug or svc_slug in (
                "deck-staining", "epoxy-flooring", "stucco-repair"
            ) else svc_name
            links.append(
                f'<li><a href="{rel_path(path, f"/areas-of-service/{city_slug}-{svc_slug}/")}">'
                f"{label} — {city_name}</a></li>"
            )
        sections.append(f"<h2>{city_name}</h2><ul>{''.join(links)}</ul>")
    body = "<h1>Proactive Painting Service Areas</h1>" + "\n".join(sections)
    return page_template(
        path,
        "Service Areas | Proactive Painting",
        "Proactive Painting serves San Jose, Palo Alto, and Los Gatos with professional painting services.",
        body,
        keywords=DEFAULT_KEYWORDS,
        canonical=canonical_for_path(path),
        blocks=[{"type": "h1", "text": "Proactive Painting Service Areas"}],
    )


def build_contact_page(path: str, cached: dict) -> str:
    body = render_blocks(cached.get("blocks", []))
    if not body.strip():
        body = f"""
    <h1>Contact Us</h1>
    <p>Ready to start your painting project? Get in touch with Proactive Painting today.</p>
    <div class="contact-grid">
      <div class="contact-card">
        <h3>Phone</h3>
        <p><a href="tel:{PHONE_TEL}">{PHONE}</a></p>
      </div>
      <div class="contact-card">
        <h3>Email</h3>
        <p><a href="mailto:{EMAIL}">{EMAIL}</a></p>
      </div>
      <div class="contact-card">
        <h3>Location</h3>
        <p>San Jose, CA<br>Serving San Jose, Palo Alto, Los Gatos</p>
      </div>
      <div class="contact-card">
        <h3>License</h3>
        <p>CSLB #{CSLB}</p>
      </div>
    </div>
    <h2>Hours</h2>
    <ul>
      <li>Monday – Friday: 8:00 AM – 5:00 PM</li>
      <li>Saturday – Sunday: By Appointment</li>
    </ul>"""
    return page_template(path, cached["title"], cached["description"], body, **seo_kwargs(cached, path))


def build_home_page(path: str, cached: dict) -> str:
    testimonials = """
    <section class="testimonials">
      <h2>Testimonials</h2>
      <div class="testimonial-grid">
        <blockquote>
          <p>"Proactive Painting did an amazing job on our home exterior. Professional, on time, and the quality exceeded our expectations."</p>
          <cite>— Satisfied Customer</cite>
        </blockquote>
        <blockquote>
          <p>"From the initial consultation to the final walkthrough, the team was communicative and detail-oriented. Highly recommend!"</p>
          <cite>— Bay Area Homeowner</cite>
        </blockquote>
        <blockquote>
          <p>"We hired them for our commercial space and couldn't be happier. Clean, efficient, and great results."</p>
          <cite>— Local Business Owner</cite>
        </blockquote>
      </div>
    </section>"""
    services_grid = """
    <section class="services-grid-section">
      <h2>Our Services</h2>
      <div class="services-grid">"""
    all_svcs = PAINTING_SERVICES + OTHER_SERVICES
    for slug, name in all_svcs:
        base = "/painting/" if slug in [s[0] for s in PAINTING_SERVICES] else "/other-services/"
        services_grid += f"""
        <a class="service-card" href="{rel_path(path, base + slug + '/')}">
          <h3>{html.escape(name)}</h3>
        </a>"""
    services_grid += "</div></section>"

    body = render_blocks(cached.get("blocks", [])) + services_grid + testimonials
    return page_template(
        path, cached["title"], cached["description"], body, hero=True,
        extra=service_areas_extra(path),
        **seo_kwargs(cached, path),
    )


def main():
    print("Building Proactive Painting site from Wayback cache...")
    pages_data = {}
    unique_paths = list(dict.fromkeys(CONTENT_PAGES))

    print(f"Fetching {len(unique_paths)} pages from archive...")
    for i, path in enumerate(unique_paths, 1):
        print(f"  [{i}/{len(unique_paths)}] {path}")
        html_text = fetch_page(path)
        if html_text:
            pages_data[path] = extract_page(html_text)
        else:
            pages_data[path] = generate_fallback(path)

    # Save extracted data
    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    serializable = {
        k: v for k, v in pages_data.items()
    }
    (data_dir / "pages.json").write_text(
        json.dumps(serializable, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print("Generating HTML pages...")
    count = 0

    # Root page with full SEO + redirect to /home/
    home_data = merge_content("/home/", pages_data.get("/home/", {}))
    write_page("/", build_root_page(home_data))
    count += 1

    for path in unique_paths:
        if path == "/":
            continue
        cached = merge_content(path, pages_data.get(path, {}))
        title = cached.get("title", BUSINESS_NAME)
        desc = cached.get("description", "")
        blocks = cached.get("blocks", [])
        sk = seo_kwargs(cached, path, blocks)

        if path == "/home/":
            html_out = build_home_page(path, cached)
        elif path == "/service-areas/":
            html_out = build_service_areas_page(path)
        elif path == "/contact-us/":
            html_out = build_contact_page(path, cached)
        elif path.startswith("/areas-of-service/"):
            body = render_blocks(blocks)
            if not body:
                body = f"<h1>{html.escape(title.replace(' | Proactive Painting', ''))}</h1><p>Contact us at <a href=\"tel:{PHONE_TEL}\">{PHONE}</a> for a free estimate.</p>"
            html_out = page_template(path, title, desc, body, extra=service_areas_extra(path), **sk)
        else:
            body = render_blocks(blocks)
            if not body:
                h1 = title.split("|")[0].strip()
                body = f"<h1>{html.escape(h1)}</h1><p>Contact Proactive Painting at <a href=\"tel:{PHONE_TEL}\">{PHONE}</a> for more information.</p>"
            html_out = page_template(path, title, desc, body, **sk)

        write_page(path, html_out)
        count += 1

    # SEO files
    (SITE / "sitemap.xml").write_text(generate_sitemap(unique_paths), encoding="utf-8")
    (SITE / "robots.txt").write_text(generate_robots_txt(), encoding="utf-8")
    count += 2
    print("Generated sitemap.xml and robots.txt")

    print(f"Done! Generated {count} pages in {SITE}")
    print(f"Run: cd {SITE} && python3 -m http.server 8080")


if __name__ == "__main__":
    main()
