# Proactive Painting Website

Static website rebuilt from the Internet Archive (Wayback Machine) cache of [proactivepainting.net](https://proactivepainting.net).

## Structure

```
proactive/
├── site/           # Generated static website (114 pages)
├── scripts/        # Build scripts
├── data/cache/     # Cached HTML from Wayback Machine
└── data/pages.json # Extracted page content metadata
```

## Preview locally

```bash
cd site && python3 -m http.server 8080
```

Open http://localhost:8080/home/

## Rebuild from archive

```bash
python3 scripts/build_site.py
```

The build script fetches pages from the Wayback Machine archive (Jan 2024 snapshot), extracts content, and generates static HTML. Pages that fail to fetch use template content based on the original site structure.

## Pages included

- Home, About, Contact, FAQ, Gallery
- 12 painting service pages
- 7 other service pages
- 57 location + service landing pages (San Jose, Palo Alto, Los Gatos)
- 19 service type taxonomy pages
- Policy pages (Privacy, Cookie, Terms)

## Contact info (from original site)

- **Phone:** (408) 516-7750
- **Email:** info@proactivepainting.net
- **License:** CSLB #1042658
- **Service areas:** San Jose, Palo Alto, Los Gatos
