"""Rossmann adaptörü.

Kategori sayfasının HTML'inde bir <script> içinde arama sonucu gömülü gelir:
  'products': [{"_id":"1415","_source":{"sku":..,"barcode":..,"name":..,"brand":..,
                "price":229,"special_price":229,"crm_price":"134.000000",...}}]
price liste fiyatı, special_price herkese açık indirimli fiyat, crm_price Rossmann Card
fiyatıdır. Sayfalama ?p=2 ile yapılır (robots.txt izin veriyor).
"""
import json
import re
import urllib.parse

from common import category_urls, norm_ean, rotate

ARR_RX = re.compile(r"""['"]products['"]\s*:\s*\[""")
MARK = "mnm-datalayer-product-impressions"
IMG_BASE = "https://cdn.rossmann.com.tr/mnpadding/400/400/FFFFFF/media/catalog/product"


def _array_at(text, start):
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
    try:
        arr = json.loads(text[start:j + 1])
    except ValueError:
        return []
    return arr if isinstance(arr, list) else []


def _hits(html):
    i = html.find(MARK)
    for m in ARR_RX.finditer(html, i if i >= 0 else 0):
        hits = [h["_source"] for h in _array_at(html, m.end() - 1)
                if isinstance(h, dict) and isinstance(h.get("_source"), dict)]
        if hits:
            return hits
    return []


def _num(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _sub(src):
    try:
        names = [b.get("name") for b in json.loads(src.get("breadcrumb") or "[]") if b.get("link")]
    except (ValueError, AttributeError):
        names = []
    return names[-1] if len(names) > 1 else ""


def parse(html, page_url, cat):
    out = []
    for s in _hits(html):
        normal = _num(s.get("price"))
        special = _num(s.get("special_price"))
        price = special if 0 < special < normal else normal
        crm = _num(s.get("crm_price"))
        pid = str(s.get("sku") or s.get("id") or "")
        if not pid or not s.get("name") or price <= 0 or not s.get("url_key"):
            continue
        if str(s.get("delist") or "0") == "1" or s.get("is_in_stock") in (0, "0", False):
            continue
        img = s.get("image") or ""
        out.append({
            "id": pid, "title": s["name"], "brand": s.get("brand") or "",
            "url": urllib.parse.urljoin(page_url, "/" + s["url_key"]),
            "img": IMG_BASE + img if img.startswith("/") else "",
            "cat": cat, "sub": _sub(s), "price": price, "normal": max(normal, price),
            "card_price": crm if 0 < crm < price else 0,
            "label": "Rossmann Card ile" if 0 < crm < price else "",
            "ean": norm_ean(s.get("barcode")),
        })
    return out


def collect(store, fetcher, now):
    urls = category_urls(fetcher, store["sitemap"], store["categories"])
    per_cat = store.get("max_pages", 1)
    products, stats = {}, {"pages": 0, "blocked": 0, "failed": 0, "categories": len(urls)}
    for url, cat in rotate(urls, now, max(1, store.get("max_requests", 150) // per_cat)):
        for page in range(1, per_cat + 1):
            page_url = url if page == 1 else f"{url}?p={page}"
            status, html = fetcher.get(page_url)
            if status == -2:
                return list(products.values()), stats
            if status == -1:
                stats["blocked"] += 1
                break
            if status != 200:
                stats["failed"] += 1
                if stats["failed"] >= 8 and not stats["pages"]:
                    return list(products.values()), stats
                break
            stats["pages"] += 1
            found = parse(html, page_url, cat)
            fresh = [p for p in found if p["id"] not in products]
            for p in fresh:
                products[p["id"]] = p
            if not found or (page > 1 and not fresh):
                break
    return list(products.values()), stats
