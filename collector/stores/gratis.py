"""Gratis adaptörü.

Kategori sayfalarının HTML'i içinde (Next.js veri akışı) ürün listesi gömülü gelir:
  "products":[{"id":"...","prices":{"normalPrice":16100,"discountedPrice":16100,
               "promotionPrice":6400,...},"attributes":{"brand":..,"displayName":..}}]
Fiyatlar kuruş cinsindendir. discountedPrice herkesin ödediği fiyattır; promotionPrice
yalnızca belirli Gratis Kart sahiplerine (ör. Gold & Platinum) özeldir ve ayrı tutulur.
"""
import json
import re

from common import category_urls, norm_ean

PUSH_RX = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
LD_RX = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
IMG_RX = re.compile(r'^https?://\S+(getImage|\.(jpe?g|png|webp))', re.I)


def _flight_text(html):
    out = []
    for m in PUSH_RX.finditer(html):
        try:
            out.append(json.loads(m.group(1)))
        except ValueError:
            pass
    return "".join(out)


def _arrays(text, key='"products":['):
    """text içindeki her "products":[...] dizisini ayrıştırıp döner."""
    pos = 0
    while True:
        i = text.find(key, pos)
        if i < 0:
            return
        start = i + len(key) - 1
        depth, in_str, j = 0, False, start
        while j < len(text):
            c = text[j]
            if in_str:
                if c == "\\":
                    j += 1
                elif c == '"':
                    in_str = False
            elif c == '"':
                in_str = True
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        pos = j + 1
        try:
            arr = json.loads(text[start:j + 1])
        except ValueError:
            continue
        if isinstance(arr, list):
            yield arr


def _find_img(obj):
    if isinstance(obj, str):
        return obj if IMG_RX.match(obj) else None
    if isinstance(obj, dict):
        for k in sorted(obj, key=lambda k: 0 if re.search("image|img|media|thumb", k, re.I) else 1):
            if k in ("tags", "boosts", "description"):
                continue
            r = _find_img(obj[k])
            if r:
                return r
    if isinstance(obj, list):
        for v in obj[:5]:
            r = _find_img(v)
            if r:
                return r
    return None


def _first_image(o):
    for it in o.get("imageUrls") or []:
        if isinstance(it, dict) and it.get("fileUrl"):
            return it["fileUrl"]
    return None


def _urls_by_id(html):
    urls = {}
    for m in LD_RX.finditer(html):
        try:
            ld = json.loads(m.group(1))
        except ValueError:
            continue
        for item in (ld.get("itemListElement") or []) if isinstance(ld, dict) else []:
            u = item.get("url") if isinstance(item, dict) else None
            mm = re.search(r"-p-(\d+)$", u or "")
            if mm:
                urls[mm.group(1)] = u
    return urls


def parse(html, page_url, cat):
    urls = _urls_by_id(html)
    products, seen = [], set()
    for arr in _arrays(_flight_text(html)):
        for o in arr:
            if not isinstance(o, dict) or "prices" not in o or "attributes" not in o:
                continue
            pid = str(o.get("id") or "")
            if not pid or pid in seen:
                continue
            pr, at = o["prices"] or {}, o["attributes"] or {}
            normal = (pr.get("normalPrice") or 0) / 100
            public = (pr.get("discountedPrice") or 0) / 100 or normal
            promo = (pr.get("promotionPrice") or 0) / 100
            card = promo if 0 < promo < public else 0
            price = public
            if price <= 0 or not at.get("displayName"):
                continue
            cats = at.get("categories") or []
            seen.add(pid)
            products.append({
                "id": pid, "title": at["displayName"], "brand": at.get("brand") or "",
                "url": o.get("shareLink") or urls.get(pid) or page_url,
                "img": _first_image(o) or _find_img(o) or "", "ean": norm_ean(at.get("eanUpc")),
                "cat": cat, "sub": cats[1] if len(cats) > 1 else "",
                "price": price, "normal": max(normal, price), "card_price": card,
                "label": ((pr.get("promotionLabel") or pr.get("discountedText") or "Gratis Kart ile")
                          .replace("Ozel", "Özel").replace("&", " & ")) if card else "",
            })
    return products


def collect(store, fetcher, now):
    urls = category_urls(fetcher, store["sitemap"], store["categories"])
    # alt kategoriler önce: daha ince kırılım; ana kategori sayfaları sona kalır
    urls.sort(key=lambda x: (x[0].count("/") < 4, x[0]))
    products, stats = {}, {"pages": 0, "blocked": 0, "failed": 0, "categories": len(urls)}
    for url, cat in urls:
        for page in range(1, store.get("max_pages", 1) + 1):
            page_url = url if page == 1 else f"{url}?page={page}"
            status, html = fetcher.get(page_url)
            if status == -2:      # istek bütçesi doldu
                stats["budget"] = True
                return list(products.values()), stats
            if status == -1:      # robots.txt izin vermiyor
                stats["blocked"] += 1
                break
            if status != 200:
                stats["failed"] += 1
                break
            stats["pages"] += 1
            found = parse(html, page_url, cat)
            fresh = [p for p in found if p["id"] not in products]
            for p in fresh:
                products[p["id"]] = p
            if not found or (page > 1 and not fresh):
                break
    return list(products.values()), stats
