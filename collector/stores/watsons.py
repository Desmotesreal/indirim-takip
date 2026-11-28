"""Watsons adaptörü.

Kategori sayfasının HTML'inde <script id="spartacus-app-state"> içinde arama sonucu
gömülü gelir: searchModel.products[] -> code, name, ean, masterBrand.name, price.value.
robots.txt sayfalamayı (page=) yasakladığı için her kategorinin yalnızca ilk sayfası okunur.
"""
import json
import re
import urllib.parse

from common import category_urls, norm_ean, rotate

STATE_RX = re.compile(r'<script id="spartacus-app-state" type="application/json">(.*?)</script>', re.S)


def _state(html):
    m = STATE_RX.search(html)
    if not m:
        return None
    raw = m.group(1)
    try:
        return json.loads(raw)
    except ValueError:
        for a, b in (("&q;", '"'), ("&s;", "'"), ("&l;", "<"), ("&g;", ">"), ("&a;", "&")):
            raw = raw.replace(a, b)
        try:
            return json.loads(raw)
        except ValueError:
            return None


def _find_products(o, depth=0):
    if depth > 8:
        return None
    if isinstance(o, dict):
        ps = o.get("products")
        if isinstance(ps, list) and ps and isinstance(ps[0], dict) and "code" in ps[0] and "price" in ps[0]:
            return ps
        for v in o.values():
            r = _find_products(v, depth + 1)
            if r:
                return r
    elif isinstance(o, list):
        for v in o[:5]:
            r = _find_products(v, depth + 1)
            if r:
                return r
    return None


def _img(p):
    prim = (p.get("images") or {}).get("PRIMARY") or {}
    for fmt in ("product", "zoom", "thumbnail"):
        u = (prim.get(fmt) or {}).get("url")
        if u:
            return u
    for v in prim.values():
        if isinstance(v, dict) and v.get("url"):
            return v["url"]
    return ""


def parse(html, page_url, cat):
    state = _state(html)
    out = []
    for p in _find_products(state) or []:
        price = ((p.get("price") or {}).get("value")) or 0
        if not p.get("code") or not p.get("name") or price <= 0 or p.get("inactive"):
            continue
        others = [x.get("value") for x in (p.get("otherPrices") or []) if isinstance(x, dict)]
        normal = max([price] + [v for v in others if isinstance(v, (int, float))])
        hier = [h for h in (p.get("categoryNameHierarchy") or "").split("/") if h and h != "undefined"]
        out.append({
            "id": str(p["code"]), "title": p["name"], "brand": (p.get("masterBrand") or {}).get("name") or "",
            "url": urllib.parse.urljoin(page_url, p.get("url") or ""), "img": _img(p),
            "cat": cat, "sub": hier[-1] if len(hier) > 1 else "",
            "price": price, "normal": normal, "ean": norm_ean(p.get("ean")),
        })
    return out


def collect(store, fetcher, now):
    urls = category_urls(fetcher, store["sitemap"], store["categories"], "/c/")
    products, stats = {}, {"pages": 0, "blocked": 0, "failed": 0, "categories": len(urls)}
    for url, cat in rotate(urls, now, store.get("max_requests", 150)):
        status, html = fetcher.get(url)
        if status == -2:
            break
        if status == -1:
            stats["blocked"] += 1
            continue
        if status != 200:
            stats["failed"] += 1
            if stats["failed"] >= 8 and not stats["pages"]:
                break   # site bizi istemiyor; ısrar etme
            continue
        stats["pages"] += 1
        for p in parse(html, url, cat):
            products.setdefault(p["id"], p)
    return list(products.values()), stats
