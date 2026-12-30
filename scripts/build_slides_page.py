#!/usr/bin/env python3
"""Build the two-level slides section from manifests.

  slides/index.html          list of all slide decks (one card per deck: cover + title + downloads)
  slides/<slug>.html         detail page: full-page JPEGs by default, toggle to embedded PDF

Usage:

    python3 scripts/build_slides_page.py scripts/slides/<slug>.json [--force-pages]
    python3 scripts/build_slides_page.py scripts/slides/<slug>.json --no-render
    python3 scripts/build_slides_page.py --index-only

Outputs:

    slides/index.html                       the slides list (from scripts/slides_index_template.html)
    slides/<slug>.html                      the detail page (from scripts/slides_template.html)
    downloads/<slug>-pages/p01.jpg ...      page images for the "整页图" view (pymupdf)

Manual follow-ups that stay outside this script (see scripts/update_modified_dates.py):
  * add ``("slides/<slug>.html", "slides/<slug>.html")`` to ``PAGES`` there
  * add the pages to ``sitemap.xml`` and ``.github/workflows/update-modified-dates.yml``
  * link it from the homepage News list and ``llms.txt``

Manifest fields (see scripts/slides/unified-fid.json for a filled-in example):
  slug, title, subtitle, byline, lang, locale, page_title, description,
  og_title, og_description, og_image, og_image_alt, keywords, datePublished, author, publisher,
  cover {src, width, height, alt}, source_pdf, pdf_preview, pdf_title,
  pages {dir, prefix, zoom, quality, digits}, page_alts, page_size,
  downloads [{label, note, href, download?, primary?, ghost?, count?, encoding?}],
  alternates [{type, href, title}], pages_label, footer,
  counter {key, base, cache, api?, comment?}
"""
import argparse
import datetime as dt
import glob
import html
import json
import math
import os
import sys
from string import Template

try:
    import pymupdf
except ImportError:  # older PyMuPDF exposes the same API as fitz
    try:
        import fitz as pymupdf
    except ImportError:
        pymupdf = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://knightzjz.github.io"
TEMPLATE = os.path.join(ROOT, "scripts", "slides_template.html")
INDEX_TEMPLATE = os.path.join(ROOT, "scripts", "slides_index_template.html")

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


def page_first_line(page):
    """First meaningful line of a page, for the image alt text."""
    lines = [ln.strip() for ln in page.get_text().splitlines() if ln.strip()]
    for ln in lines[:5]:
        if len(ln) >= 4 and not ln.replace("/", "").replace("-", "").replace(".", "").isdigit():
            return ln
    return lines[0] if lines else ""


def page_paths(pcfg, slug):
    out_dir_rel = pcfg.get("dir", f"downloads/{slug}-pages").strip("/")
    return (os.path.join(ROOT, out_dir_rel), out_dir_rel,
            pcfg.get("prefix", "p"), pcfg.get("digits", 2))


def render_pages(manifest, force=False):
    if pymupdf is None:
        raise RuntimeError("pymupdf is required to render pages; use --no-render to reuse existing JPEGs")
    src = os.path.join(ROOT, manifest["source_pdf"])
    pcfg = manifest.get("pages", {})
    out_dir, out_dir_rel, prefix, digits = page_paths(pcfg, manifest["slug"])
    zoom = pcfg.get("zoom", 1.75)
    quality = pcfg.get("quality", 80)
    os.makedirs(out_dir, exist_ok=True)
    doc = pymupdf.open(src)
    size = (math.ceil(doc[0].rect.width * zoom), math.ceil(doc[0].rect.height * zoom))
    alts = []
    try:
        from PIL import Image as PILImage
    except ImportError:
        PILImage = None
    for i, page in enumerate(doc, 1):
        stem = f"{prefix}{i:0{digits}d}"
        fn = os.path.join(out_dir, f"{stem}.jpg")
        if force or not os.path.exists(fn):
            page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).save(fn, jpg_quality=quality)
        if PILImage is not None:
            big_wp = os.path.join(out_dir, f"{stem}.webp")
            sm_wp = os.path.join(out_dir, f"{stem}_sm.webp")
            if force or not (os.path.exists(big_wp) and os.path.exists(sm_wp)):
                im = PILImage.open(fn).convert("RGB")
                im.save(big_wp, "WEBP", quality=80, method=6)
                im.resize((840, 472), PILImage.LANCZOS).save(sm_wp, "WEBP", quality=78, method=6)
        alts.append(page_first_line(page))
    keep = {f"{prefix}{i:0{digits}d}.jpg" for i in range(1, doc.page_count + 1)}
    if PILImage is not None:
        keep |= {f"{prefix}{i:0{digits}d}.webp" for i in range(1, doc.page_count + 1)}
        keep |= {f"{prefix}{i:0{digits}d}_sm.webp" for i in range(1, doc.page_count + 1)}
    for fn in sorted(os.listdir(out_dir)):
        if fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) and fn not in keep:
            os.remove(os.path.join(out_dir, fn))
    return doc.page_count, alts, size, out_dir_rel, prefix, digits


def reuse_pages(manifest):
    pcfg = manifest.get("pages", {})
    out_dir, out_dir_rel, prefix, digits = page_paths(pcfg, manifest["slug"])
    # Count canonical page images only (WebP variants are optional responsive sources).
    names = sorted(fn for fn in os.listdir(out_dir)
                   if fn.startswith(prefix) and fn.lower().endswith((".jpg", ".jpeg", ".png")))
    count = manifest.get("page_count", len(names))
    alts = manifest.get("page_alts", [""] * count)
    size = tuple(manifest.get("page_size", [1681, 945]))
    return count, alts, size, out_dir_rel, prefix, digits


def download_buttons(m, source=None):
    """Return (html buttons, schema encodings) for a manifest.

    ``source`` selects which list to render: ``"index"`` uses ``index_links``
    (with ``placeholder`` buttons that do nothing), otherwise ``downloads``.
    """
    items = m.get("index_links", []) if source == "index" else m.get("downloads", [])
    buttons, encodings = [], []
    for d in items:
        cls = "btn" + (" primary" if d.get("primary") else "") + (" ghost" if d.get("ghost") else "")
        if d.get("placeholder"):
            note = f'<small>{e(d["note"])}</small>' if d.get("note") else ""
            buttons.append(f'      <button type="button" class="{cls} placeholder" disabled>{e(d["label"])}{note}</button>')
            continue
        attrs = f'href="{e(d["href"])}"'
        if d.get("download"):
            attrs += f' download="{e(d["download"])}"'
        if d.get("count"):
            attrs += " data-dl-pdf"
        note = f'<small>{e(d["note"])}</small>' if d.get("note") else ""
        icon = ('<svg class="dl-icon" aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" '
                'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
                'stroke-linejoin="round"><path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></svg>') if d.get("dl_icon") else ""
        buttons.append(f'      <a class="{cls}" {attrs}>{icon}{e(d["label"])}{note}</a>')
        if source != "index" and d.get("encoding"):
            enc = {"@type": "MediaObject"}
            enc.update(d["encoding"])
            enc.setdefault("name", d["label"])
            enc["contentUrl"] = SITE + d["href"]
            local = os.path.join(ROOT, d["href"].lstrip("/"))
            if os.path.exists(local):
                enc["contentSize"] = os.path.getsize(local)
            encodings.append(enc)
    return "\n".join(buttons), encodings


def counter_script(m):
    counter = m.get("counter")
    if not counter:
        return ""
    return Template(COUNTER_JS).safe_substitute(
        key=counter["key"], base=counter.get("base", 0), cache=counter["cache"],
        api=counter.get("api", "https://countapi.mileshilliard.com/api/v1/"),
        comment=counter.get("comment", "讲座幻灯片 PDF 下载计数：全站同一份幻灯片的各下载入口共用一个 countapi key。"),
    )


def build_index():
    """Build slides/index.html from every manifest in scripts/slides/*.json."""
    manifests = []
    for path in sorted(glob.glob(os.path.join(ROOT, "scripts", "slides", "*.json"))):
        with open(path, encoding="utf-8") as fh:
            manifests.append(json.load(fh))
    cards = []
    for m in manifests:
        buttons, _ = download_buttons(m, "index")
        href = f"/slides/{m['slug']}.html"
        cards.append(
            f'<article class="rcard">\n'
            f'  <a class="cover" href="{href}">\n'
            f'    <img src="{e(m["cover"]["src"])}" width="{m["cover"]["width"]}" height="{m["cover"]["height"]}" '
            f'alt="{e(m["cover"]["alt"])}" loading="lazy" decoding="async">\n'
            f'  </a>\n'
            f'  <div>\n'
            f'    <h2><a href="{href}">{e(m["title"])}</a></h2>\n'
            f'    <p class="sub">{e(m["subtitle"])}</p>\n'
            f'    <p class="byline">{e(m["byline"])}</p>\n'
            f'    <div class="actions">\n{buttons}\n    </div>\n'
            f'  </div>\n'
            f'</article>'
        )
    tpl = Template(open(INDEX_TEMPLATE, encoding="utf-8").read())
    page = tpl.safe_substitute(
        lang="zh-CN",
        page_title="讲座 / Slides | 周吉喆",
        description="周吉喆（Ji-Zhe Zhou）的讲座幻灯片列表，含统一的伪造图像检测（Unified Fake Image Detection）等讲座幻灯片。",
        canonical=f"{SITE}/slides/",
        og_title="讲座 / Slides | 周吉喆",
        og_description="周吉喆（Ji-Zhe Zhou）的讲座幻灯片列表。",
        og_image=manifests[0]["og_image"] if manifests else "",
        og_image_alt=manifests[0].get("og_image_alt", "") if manifests else "",
        og_locale="zh_CN",
        cards="\n".join(cards),
        counter_script=counter_script(manifests[0]) if manifests else "",
    )
    out = os.path.join(ROOT, "slides", "index.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"built slides/index.html  ({len(manifests)} decks, {os.path.getsize(out) / 1024:.1f} KB)")
    return out


def build(manifest_path, force_pages=False, no_render=False):
    with open(manifest_path, encoding="utf-8") as fh:
        m = json.load(fh)
    slug = m["slug"]
    if no_render:
        count, alts, size, pages_dir_rel, prefix, digits = reuse_pages(m)
    else:
        count, alts, size, pages_dir_rel, prefix, digits = render_pages(m, force_pages)
    out_dir, _, _, _ = page_paths(m.get("pages", {}), slug)
    urls = {i: f"/{pages_dir_rel}/{prefix}{i:0{digits}d}.jpg" for i in range(1, count + 1)}

    figs = []
    for i in range(1, count + 1):
        alt_line = alts[i - 1] if i - 1 < len(alts) else ""
        alt_text = f"《{m['title']}》第 {i} 页（共 {count} 页）" + (f"：{alt_line}" if alt_line else "")
        load = 'loading="eager" fetchpriority="high"' if i == 1 else 'loading="lazy"'
        # Optional WebP variants: full resolution + 840w for narrow screens.
        # Fallback stays the full-resolution JPEG (also used by "点击查看原图").
        stem = f"{prefix}{i:0{digits}d}"
        big_webp = f"/{pages_dir_rel}/{stem}.webp"
        small_webp = f"/{pages_dir_rel}/{stem}_sm.webp"
        picture = ""
        if os.path.exists(os.path.join(out_dir, f"{stem}.webp")) and os.path.exists(os.path.join(out_dir, f"{stem}_sm.webp")):
            picture = (
                f'    <picture>\n'
                f'      <source type="image/webp"\n'
                f'              srcset="{small_webp} 840w, {big_webp} {size[0]}w"\n'
                f'              sizes="(max-width: 900px) 100vw, 1080px">\n'
            )
            closing = "    </picture>\n"
        else:
            closing = ""
        figs.append(
            f'<figure class="rpage" id="{"p" if prefix == "p" else prefix}{i}">\n'
            f'  <a href="{urls[i]}" target="_blank" rel="noopener" aria-label="第 {i} 页，共 {count} 页，点击查看原图">\n'
            f'{picture}'
            f'    <img src="{urls[i]}" width="{size[0]}" height="{size[1]}" {load} decoding="async" alt="{e(alt_text)}">\n'
            f'{closing}'
            f'  </a>\n'
            f'  <figcaption>{i} / {count}</figcaption>\n'
            f'</figure>'
        )
    gallery = "\n".join(figs)
    first_stem = f"{prefix}{1:0{digits}d}"
    preload_img = ""
    if os.path.exists(os.path.join(out_dir, f"{first_stem}.webp")):
        preload_img = f'<link rel="preload" as="image" type="image/webp" href="/{pages_dir_rel}/{first_stem}.webp" fetchpriority="high">'

    buttons, encodings = download_buttons(m)
    alt_links = "\n".join(
        f'<link rel="alternate" type="{e(a["type"])}" href="{e(a["href"])}" title="{e(a["title"])}">'
        for a in m.get("alternates", [])
    )

    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")
    ld = {
        "@context": "https://schema.org",
        "@type": "PresentationDigitalDocument",
        "mainEntityOfPage": {"@type": "WebPage", "@id": f"{SITE}/slides/{slug}.html"},
        "name": m.get("ld_name", f"{m['title']} / {m['subtitle']} — 讲座速览（{count} 页页面图预览）"),
        "headline": m.get("ld_headline", f"{m['title']} / {m['subtitle']}"),
        "description": m["description"],
        "url": f"{SITE}/slides/{slug}.html",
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

    tpl = Template(open(TEMPLATE, encoding="utf-8").read())
    pdf_src = m.get("pdf_preview", next((d["href"] for d in m.get("downloads", []) if d["href"].endswith(".pdf")), ""))
    page = tpl.safe_substitute(
        lang=e(m.get("lang", "zh-CN")),
        page_title=e(m["page_title"]),
        description=e(m["description"]),
        canonical=f"{SITE}/slides/{slug}.html",
        og_title=e(m["og_title"]),
        og_description=e(m["og_description"]),
        og_image=e(m["og_image"]),
        og_image_alt=e(m.get("og_image_alt", m["cover"]["alt"])),
        og_locale=m.get("locale", "zh_CN"),
        alternates=alt_links,
        preload_img=preload_img,
        jsonld=json.dumps(ld, ensure_ascii=False),
        cover_src=e(m["cover"]["src"]),
        cover_w=m["cover"]["width"],
        cover_h=m["cover"]["height"],
        cover_alt=e(m["cover"]["alt"]),
        title=e(m["title"]),
        subtitle=e(m["subtitle"]),
        byline=e(m["byline"]),
        actions=buttons,
        pdf_src=e(pdf_src),
        pdf_title=e(m.get("pdf_title", m["title"])),
        pages_label=e(m.get("pages_label", f"讲座全部 {count} 页页面图")),
        gallery=gallery,
        footer=m["footer"],
        counter_script=counter_script(m),
    )
    out = os.path.join(ROOT, "slides", f"{slug}.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"built slides/{slug}.html  ({count} pages → {pages_dir_rel}, "
          f"{os.path.getsize(out) / 1024:.1f} KB html, PDF {pdf_src})")
    build_index()
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest", nargs="?", help="path to scripts/slides/<slug>.json")
    ap.add_argument("--force-pages", action="store_true", help="re-render page JPEGs even if they exist")
    ap.add_argument("--no-render", action="store_true", help="reuse existing page JPEGs (no pymupdf needed)")
    ap.add_argument("--index-only", action="store_true", help="only rebuild slides/index.html")
    args = ap.parse_args()
    if args.index_only:
        build_index()
    elif args.manifest:
        build(os.path.abspath(args.manifest), args.force_pages, args.no_render)
    else:
        ap.error("provide a manifest path or --index-only")
    sys.exit(0)
