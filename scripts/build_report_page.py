#!/usr/bin/env python3
"""Build one report page from a manifest — the fixed "preview + download + all pages" scheme.

Every report on this site uses the SAME layout (see ``report_template.html``):

  1. top bar (site nav)
  2. preview header: cover image + title/subtitle/author + one-line lead + download buttons
  3. ``.pages``: ALL pages of the report, one page image per row, for in-browser reading
     (each image links to the full-size JPEG; the badge shows ``N / total``)

Adding a new report:

    cp scripts/reports/unified-fid.json scripts/reports/<slug>.json   # edit the fields
    python3 scripts/build_report_page.py scripts/reports/<slug>.json [--force-pages]

Outputs:

    report/<slug>.html                      the page (from scripts/report_template.html)
    downloads/<slug>-pages/p01.jpg ...      page images rendered from the source PDF (pymupdf)

Manual follow-ups that stay outside this script (see scripts/update_modified_dates.py):
  * add ``("report/<slug>.html", "report/<slug>.html")`` to ``PAGES`` there
  * add the page + page images to ``sitemap.xml`` and ``.github/workflows/update-modified-dates.yml``
  * link it from the homepage News list and ``llms.txt``

Manifest fields (see scripts/reports/unified-fid.json for a filled-in example):
  slug, title, subtitle, kicker, byline, lead, lang, locale, page_title, description,
  og_title, og_description, og_image, og_image_alt, keywords, datePublished, author, publisher,
  cover {src, width, height, alt}, source_pdf, pages {dir, prefix, zoom, quality, digits},
  downloads [{label, note, href, download?, primary?, ghost?, count?, encoding?}],
  alternates [{type, href, title}], nav [[href, text]], pages_label, note, footer,
  counter {key, base, cache, api?, comment?}
"""
import argparse
import datetime as dt
import html
import json
import math
import os
import sys
from string import Template

try:
    import pymupdf
except ImportError:  # older PyMuPDF exposes the same API as fitz
    import fitz as pymupdf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://knightzjz.github.io"
TEMPLATE = os.path.join(ROOT, "scripts", "report_template.html")

COUNTER_JS = """<script>
(function(){
  /* $comment
     仅记录下载（带 data-dl-pdf 的按钮），不拦截下载本身。 */
  var KEY = '$key';
  var BASE = $base;
  var CACHE_KEY = '$cache';
  var API = '$api';
  var links = document.querySelectorAll('a[data-dl-pdf]');
  if (!links.length) return;
  function record() {
    fetch(API + 'hit/' + KEY, { keepalive: true })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (j && j.value !== undefined && j.value !== null && Number.isFinite(Number(j.value))) {
          var shown = Number(j.value) + BASE;
          var prev = NaN;
          try { prev = Number(localStorage.getItem(CACHE_KEY)); } catch (_) {}
          if (!Number.isFinite(prev) || shown > prev) {
            try { localStorage.setItem(CACHE_KEY, String(shown)); } catch (_) {}
          }
        }
      })
      .catch(function () { /* silent: never block the download */ });
  }
  Array.prototype.forEach.call(links, function (a) {
    a.addEventListener('click', record);
    a.addEventListener('auxclick', function (e) { if (e.button === 1) record(); });
  });
})();
</script>"""


def e(text):
    return html.escape(str(text), quote=True)


def human_size(n):
    if n >= 1_000_000:
        return f"约 {n / 1_000_000:.1f} MB"
    return f"约 {n / 1000:.0f} KB"


def page_first_line(page):
    """First meaningful line of a page, for the image alt text."""
    lines = [ln.strip() for ln in page.get_text().splitlines() if ln.strip()]
    for ln in lines[:5]:
        if len(ln) >= 4 and not ln.replace("/", "").replace("-", "").replace(".", "").isdigit():
            return ln
    return lines[0] if lines else ""


def render_pages(manifest, force=False):
    """Render every page of source_pdf to downloads/<slug>-pages/<prefix>NN.jpg."""
    src = os.path.join(ROOT, manifest["source_pdf"])
    pcfg = manifest.get("pages", {})
    out_dir = os.path.join(ROOT, pcfg.get("dir", f"downloads/{manifest['slug']}-pages"))
    prefix = pcfg.get("prefix", "p")
    digits = pcfg.get("digits", 2)
    zoom = pcfg.get("zoom", 1.75)
    quality = pcfg.get("quality", 80)
    os.makedirs(out_dir, exist_ok=True)
    doc = pymupdf.open(src)
    size = (math.ceil(doc[0].rect.width * zoom), math.ceil(doc[0].rect.height * zoom))
    alts = []
    for i, page in enumerate(doc, 1):
        fn = os.path.join(out_dir, f"{prefix}{i:0{digits}d}.jpg")
        if force or not os.path.exists(fn):
            page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).save(fn, jpg_quality=quality)
        alts.append(page_first_line(page))
    # stale images from an earlier, longer version
    keep = {f"{prefix}{i:0{digits}d}.jpg" for i in range(1, doc.page_count + 1)}
    for fn in sorted(os.listdir(out_dir)):
        if fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) and fn not in keep:
            os.remove(os.path.join(out_dir, fn))
    return doc.page_count, alts, size, pcfg.get("dir", f"downloads/{manifest['slug']}-pages"), prefix, digits


def build(manifest_path, force_pages=False):
    with open(manifest_path, encoding="utf-8") as fh:
        m = json.load(fh)
    slug = m["slug"]
    count, alts, size, pages_dir_rel, prefix, digits = render_pages(m, force_pages)
    urls = {}
    for i in range(1, count + 1):
        urls[i] = f"/{pages_dir_rel.strip('/')}/{prefix}{i:0{digits}d}.jpg"

    # ---- gallery: all pages, one image per row ----
    figs = []
    for i in range(1, count + 1):
        alt_line = alts[i - 1]
        alt_text = f"《{m['title']}》第 {i} 页（共 {count} 页）" + (f"：{alt_line}" if alt_line else "")
        load = 'loading="eager" fetchpriority="high"' if i == 1 else 'loading="lazy"'
        figs.append(
            f'<figure class="rpage" id="{"p" if prefix == "p" else prefix}{i}">\n'
            f'  <a href="{urls[i]}" target="_blank" rel="noopener" aria-label="第 {i} 页，共 {count} 页，点击查看原图">\n'
            f'    <img src="{urls[i]}" width="{size[0]}" height="{size[1]}" {load} decoding="async" alt="{e(alt_text)}">\n'
            f'  </a>\n'
            f'  <figcaption>{i} / {count}</figcaption>\n'
            f'</figure>'
        )
    gallery = "\n".join(figs)

    # ---- download buttons + structured data encodings ----
    buttons, encodings, alternates = [], [], []
    for d in m.get("downloads", []):
        cls = "btn" + (" primary" if d.get("primary") else "") + (" ghost" if d.get("ghost") else "")
        attrs = f'href="{e(d["href"])}"'
        if d.get("download"):
            attrs += f' download="{e(d["download"])}"'
        if d.get("count"):
            attrs += " data-dl-pdf"
        note = f'<small>{e(d["note"])}</small>' if d.get("note") else ""
        buttons.append(f'      <a class="{cls}" {attrs}>{e(d["label"])}{note}</a>')
        if d.get("encoding"):
            enc = {"@type": "MediaObject"}
            enc.update(d["encoding"])
            enc.setdefault("name", d["label"])
            enc["contentUrl"] = SITE + d["href"]
            local = os.path.join(ROOT, d["href"].lstrip("/"))
            if os.path.exists(local):
                enc["contentSize"] = os.path.getsize(local)
            encodings.append(enc)
        if d.get("alternate"):
            alternates.append(d["alternate"])

    alt_links = "\n".join(
        f'<link rel="alternate" type="{e(a["type"])}" href="{e(a["href"])}" title="{e(a["title"])}">'
        for a in m.get("alternates", [])
    )
    nav = "\n".join(f'      <a href="{e(href)}">{e(text)}</a>' for href, text in m.get("nav", []))

    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")
    ld = {
        "@context": "https://schema.org",
        "@type": "Report",
        "mainEntityOfPage": {"@type": "WebPage", "@id": f"{SITE}/report/{slug}.html"},
        "name": m.get("ld_name", f"{m['title']} / {m['subtitle']} — 报告速览（{count} 页页面图预览）"),
        "headline": m.get("ld_headline", f"{m['title']} / {m['subtitle']}"),
        "description": m["description"],
        "url": f"{SITE}/report/{slug}.html",
        "image": m["og_image"],
        "datePublished": m.get("datePublished", now),
        "dateModified": m.get("dateModified", now),
        "inLanguage": m.get("lang", "zh-CN"),
        "isAccessibleForFree": True,
        "author": m.get("author", {"@type": "Person", "name": "Ji-Zhe Zhou (周吉喆)"}),
        "publisher": m.get("publisher", {"@type": "Person", "name": "Ji-Zhe Zhou (周吉喆)", "url": SITE + "/"}),
        "keywords": m.get("keywords", ""),
        "encoding": encodings,
    }
    for k in ("thumbnailUrl", "license", "about"):
        if m.get(k):
            ld[k] = m[k]

    counter = m.get("counter")
    counter_js = ""
    if counter:
        counter_js = Template(COUNTER_JS).safe_substitute(
            key=counter["key"], base=counter.get("base", 0), cache=counter["cache"],
            api=counter.get("api", "https://countapi.mileshilliard.com/api/v1/"),
            comment=counter.get("comment", "报告 PDF 下载计数：全站同一份报告的各下载入口共用一个 countapi key。"),
        )

    tpl = Template(open(TEMPLATE, encoding="utf-8").read())
    page = tpl.safe_substitute(
        lang=e(m.get("lang", "zh-CN")),
        page_title=e(m["page_title"]),
        description=e(m["description"]),
        canonical=f"{SITE}/report/{slug}.html",
        og_title=e(m["og_title"]),
        og_description=e(m["og_description"]),
        og_image=e(m["og_image"]),
        og_image_alt=e(m.get("og_image_alt", m["cover"]["alt"])),
        og_locale=m.get("locale", "zh_CN"),
        alternates=alt_links,
        jsonld=json.dumps(ld, ensure_ascii=False),
        nav=nav,
        cover_src=e(m["cover"]["src"]),
        cover_w=m["cover"]["width"],
        cover_h=m["cover"]["height"],
        cover_alt=e(m["cover"]["alt"]),
        kicker=e(m["kicker"]),
        title=e(m["title"]),
        subtitle=e(m["subtitle"]),
        byline=e(m["byline"]),
        lead=e(m["lead"]),
        actions="\n".join(buttons),
        pages_label=e(m.get("pages_label", f"全部 {count} 页页面图")),
        gallery=gallery,
        note=m["note"],
        footer=m["footer"],
        counter_script=counter_js,
    )
    out = os.path.join(ROOT, "report", f"{slug}.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"built report/{slug}.html  ({count} pages → {pages_dir_rel}, "
          f"{os.path.getsize(out) / 1024:.1f} KB html, page img {size[0]}×{size[1]})")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest", help="path to scripts/reports/<slug>.json")
    ap.add_argument("--force-pages", action="store_true", help="re-render page JPEGs even if they exist")
    args = ap.parse_args()
    build(os.path.abspath(args.manifest), args.force_pages)
    sys.exit(0)
