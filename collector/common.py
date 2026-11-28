"""Adaptörlerin ortak yardımcıları."""
import re
import urllib.parse


def norm_ean(v):
    """Barkodu karşılaştırılabilir hale getirir. Mağazaya özel iç kodlar ('2' ile
    başlayan 13 haneliler) farklı mağazalarda aynı ürünü göstermez; boş döner."""
    d = re.sub(r"\D", "", str(v or ""))
    if len(d) == 13 and d[0] == "2":
        return ""
    d = d.lstrip("0")
    return d if len(d) >= 7 else ""


def category_urls(fetcher, sitemap_url, prefixes, must_contain=""):
    """Site haritasından, config'teki yol ön eklerine uyan kategori adreslerini döner."""
    status, xml = fetcher.get(sitemap_url)
    if status != 200:
        raise RuntimeError(f"kategori listesi okunamadı ({status})")
    locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)
    if "<sitemapindex" in xml:              # dizin dosyası: alt site haritalarını da oku
        children, locs = locs[:6], []
        for child in children:
            st, sub = fetcher.get(child)
            if st == 200:
                locs += re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sub)
    out, seen = [], set()
    for u in locs:
        path = urllib.parse.urlsplit(u).path
        if u in seen or (must_contain and must_contain not in path):
            continue
        for prefix in sorted(prefixes, key=len, reverse=True):
            if path == prefix or path.startswith(prefix + "/") or path.startswith(prefix + "-c-"):
                out.append((u, prefixes[prefix]))
                seen.add(u)
                break
    out.sort()
    return out


def rotate(urls, now, per_run):
    """Liste bütçeden uzunsa her saat farklı bir dilimden başlar; birkaç saatte hepsi dönülür."""
    if not urls or len(urls) <= per_run:
        return urls
    start = (now // 3600 * per_run) % len(urls)
    return urls[start:] + urls[:start]
