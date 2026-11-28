#!/usr/bin/env python3
"""Toplayıcının uçtan uca testi - internete çıkmaz, Gratis sayfa yapısını taklit eden
sahte sayfalarla 3 tur çalıştırır ve çıkan indirim listesini doğrular.

Kullanım: python3 tests/test_run.py
"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "collector"))
import collect  # noqa: E402

TMP = os.path.join(ROOT, "tests", "_tmp")
BASE = "https://www.gratis.com"
ROBOTS = """User-agent: *
Allow: /
Disallow: /search
Disallow: /*?sort=
Disallow: /*?query=
Disallow: /cart$
"""
SITEMAP = f"""<urlset><url><loc>{BASE}/makyaj-c-501</loc></url>
<url><loc>{BASE}/makyaj/dudak-makyaji-c-50101</loc></url>
<url><loc>{BASE}/parfum-deodorant/parfum-c-50401</loc></url>
<url><loc>{BASE}/anne-bebek-c-509</loc></url></urlset>"""


def product(pid, name, brand, cats, normal, public, promo=0, img=True, ean=""):
    o = {"id": str(pid), "stockStatus": "HIGH",
         "prices": {"currency": "TRY", "discountedPrice": public, "normalPrice": normal,
                    "promotionPrice": promo, "discountedText": "Gratis Kart ile",
                    "promotionLabel": "Gold&Platinum Ozel Fiyat"},
         "shareLink": f"{BASE}/urun/x-p-{pid}",
         "attributes": {"brand": brand, "displayName": name, "categories": cats, "eanUpc": ean,
                        "description": "$14", "tags": ["a", "b"], "boosts": {"x": 1}}}
    if img:
        o["imageUrls"] = [{"fileUrl": f"https://api.gratis.retter.io/x/CALL/Image/getImage/{pid}_1024x1024.jpg"}]
    return o


def page(products, slug="urun"):
    """Next.js akış biçimi: veri, kaçışlı JS dizgesi olarak ve iki parçaya bölünmüş gelir."""
    row = '5:["$","div",null,{"facets":[{"value":"Bej","count":3}],"products":' + \
          json.dumps(products, ensure_ascii=False) + ',"total":1760}]\n'
    cut = len(row) // 2
    pushes = "".join(f"<script>self.__next_f.push([1,{json.dumps(part, ensure_ascii=False)}])</script>"
                     for part in (row[:cut], row[cut:]))
    ld = {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "url": f"{BASE}/{slug}/x-p-{p['id']}"}
        for i, p in enumerate(products)]}
    return (f"<html><body><script type=\"application/ld+json\">{json.dumps(ld)}</script>"
            f"<div>liste</div>{pushes}</body></html>")


WBASE = "https://www.watsons.com.tr"
WSITEMAP = f"""<urlset><url><loc>{WBASE}/makyaj/dudak-makyaji/c/203</loc></url>
<url><loc>{WBASE}/flormar/b/12</loc></url><url><loc>{WBASE}/ev-ve-yasam/c/900</loc></url></urlset>"""
WROBOTS = "User-agent: *\nDisallow: *page=*\nDisallow: /search/*\n"


def wproduct(code, name, brand, price, ean, was=None):
    return {"code": code, "name": name, "ean": ean, "masterBrand": {"name": brand}, "inactive": False,
            "categoryNameHierarchy": "Makyaj/Dudak Makyajı/Ruj ve Lipstick/undefined",
            "price": {"currencyIso": "TRY", "value": price},
            "otherPrices": [{"priceType": "WAS", "value": was}] if was else [],
            "images": {"PRIMARY": {"thumbnail": {"url": f"https://media.watsons.com.tr/{code}.jpg"}}},
            "url": f"/x/p/{code}"}


def wpage(products):
    st = {"e2-seo-203": {}, "e2-breadcrumb-pageBreadCrumbs$": {"searchModel": {
        "pagination": {"totalPages": 39}, "products": products}}, "cx-state": {"cms": {}}}
    return ('<html><script id="spartacus-app-state" type="application/json">'
            + json.dumps(st, ensure_ascii=False).replace("<", "\\u003C") + "</script></html>")


RBASE = "https://www.rossmann.com.tr"
RINDEX = f"<sitemapindex><sitemap><loc>{RBASE}/media/sitemap/sitemap-1-1.xml</loc></sitemap></sitemapindex>"
RSITEMAP = f"""<urlset><url><loc>{RBASE}/makyaj/ruj</loc></url>
<url><loc>{RBASE}/alterra-ruj-p-sr1</loc></url><url><loc>{RBASE}/temizlik/deterjan</loc></url></urlset>"""


def rproduct(sku, name, brand, price, special, crm, barcode, stock=1):
    return {"_index": "x", "_id": sku, "_score": None, "_source": {
        "id": 1, "sku": sku, "is_in_stock": stock, "barcode": barcode, "brand": brand, "name": name,
        "image": f"/e/e/{sku}.jpeg", "url_key": f"{name.lower().replace(' ', '-')}-p-{sku.lower()}",
        "delist": "0", "price": price, "special_price": special, "crm_price": crm,
        "breadcrumb": json.dumps([{"link": "makyaj", "name": "Makyaj"}, {"link": "makyaj/ruj", "name": "Ruj"},
                                  {"link": "", "name": name}])}}


def rpage(products):
    return ("<html><script>(function () { let e = new CustomEvent(\"mnm-datalayer-product-impressions\", "
            "{ 'detail': { 'products': " + json.dumps(products, ensure_ascii=False) + " } }); })();</script></html>")


class FakeFetcher(collect.Fetcher):
    def __init__(self, pages):
        super().__init__("IndirimTakipBot/0.1 (test)", delay=0, max_requests=50)
        self.pages, self.asked = pages, []

    def _raw(self, url):
        self.count += 1
        self.asked.append(url)
        if url in self.pages:
            return 200, self.pages[url]
        return 404, ""


def pages_for(dudak, parfum, makyaj_p2=None, watsons=None, rossmann=None):
    return {
        f"{RBASE}/robots.txt": "User-agent: *\nDisallow: /catalog/\nDisallow: *?dir*\n",
        f"{RBASE}/media/sitemap/sitemap.xml": RINDEX,
        f"{RBASE}/media/sitemap/sitemap-1-1.xml": RSITEMAP,
        f"{RBASE}/makyaj/ruj": rpage(rossmann or []),
        f"{WBASE}/robots.txt": WROBOTS,
        f"{WBASE}/api/v2/wtctr/sitemaps/Category-tr_TR-TRY": WSITEMAP,
        f"{WBASE}/makyaj/dudak-makyaji/c/203": wpage(watsons or []),
        f"{BASE}/robots.txt": ROBOTS,
        f"{BASE}/sitemap/Category-tr-TRY.xml": SITEMAP,
        f"{BASE}/makyaj/dudak-makyaji-c-50101": page(dudak, "dudak"),
        f"{BASE}/makyaj/dudak-makyaji-c-50101?page=2": page(makyaj_p2 or [], "dudak"),
        f"{BASE}/makyaj-c-501": page(dudak[:1], "makyaj"),
        f"{BASE}/parfum-deodorant/parfum-c-50401": page(parfum, "parfum"),
    }


def check(cond, msg):
    print(("  ok   " if cond else "  HATA ") + msg)
    if not cond:
        check.failed += 1


check.failed = 0


def main():
    shutil.rmtree(TMP, ignore_errors=True)
    data, out = os.path.join(TMP, "data"), os.path.join(TMP, "docs", "data")
    config = collect.load_json(os.path.join(ROOT, "config.json"), None)
    for st in config["stores"]:      # test, kapalı mağazaların adaptörünü de dener
        st["enabled"] = True
    config.pop("probe", None)
    M = ["Makyaj", "Dudak Makyajı", "Dudak Kalemi"]
    P = ["Parfüm & Deodorant", "Parfüm"]
    t0 = 1_800_000_000

    print("robots.txt kuralları")
    r = collect.Robots(ROBOTS, "IndirimTakipBot/0.1")
    check(r.allowed(f"{BASE}/makyaj-c-501"), "kategori sayfası serbest")
    check(r.allowed(f"{BASE}/makyaj-c-501?page=2"), "sayfalama serbest")
    check(not r.allowed(f"{BASE}/makyaj-c-501?sort=price"), "sıralama parametresi yasak")
    check(not r.allowed(f"{BASE}/search/ruj"), "arama yasak")
    check(not r.allowed(f"{BASE}/cart") and r.allowed(f"{BASE}/cart-x"), "$ ile biten kural")
    r2 = collect.Robots("User-agent: *\nUser-agent: Googlebot\nDisallow: /gw/\n\nUser-agent: Kotu\nDisallow: /", "IndirimTakipBot/0.1")
    check(not r2.allowed(f"{BASE}/gw/x") and r2.allowed(f"{BASE}/y"), "ortak grup doğru okunuyor")

    print("1. tur: ilk kayıt")
    dudak = [product(1, "LYKD Dudak Kalemi 203", "LYKD", M, 16100, 16100, 6400, ean="2050000120770"),
             product(2, "Beaulis Ruj 164", "Beaulis", M, 26100, 26100, 0, ean="8690000000022"),
             product(3, "Ruj İndirimli", "Flormar", M, 30000, 21000, 0, img=False)]
    parfum = [product(10, "Parfüm EDT 50 ml", "Marka", P, 120000, 120000, 0)]
    p2 = [product(4, "İkinci Sayfa Ruj", "Pastel", M, 20000, 15000, 0)]
    # Watsons: 2 numaralı ruj aynı barkodla daha ucuz (239 < 261); W2 sadece Watsons'ta ve indirimli;
    # W3'ün barkodu Gratis'in iç koduyla aynı görünse de eşleşmemeli
    wat = [wproduct("BP_1", "Beaulis Ruj 164", "BEAULIS", 239.0, "08690000000022"),
           wproduct("BP_2", "Flormar Ruj 013", "FLORMAR", 299.9, "8682536012119", was=399.9),
           wproduct("BP_3", "Başka Ürün", "X", 50.0, "2050000120770")]
    # Rossmann: 3 numaralı Gratis ürünüyle aynı barkod; kart fiyatı ayrı; stokta olmayan atlanır
    dudak[2]["attributes"]["eanUpc"] = "4305615050546"
    ros = [rproduct("SR1", "Ruj İndirimli", "Flormar", 229, 229, "134.000000", "4305615050546"),
           rproduct("SR2", "Stoksuz Ruj", "X", 100, 100, "0.000000", "8690000000999", stock=0)]
    f = FakeFetcher(pages_for(dudak, parfum, p2, wat, ros))
    meta = collect.run(config, f, t0, data, out)
    deals = {d["id"]: d for d in collect.load_json(os.path.join(out, "deals.json"), [])}
    check(meta["tracked"] == 9, f"9 ürün takipte (bulunan {meta['tracked']})")
    r1 = deals.get("rossmann:SR1", {})
    check(r1.get("p") == 229.0 and r1.get("kp") == 134.0 and r1.get("kd") == 41 and r1.get("kl") == "Rossmann Card ile"
          and r1.get("u") == f"{RBASE}/ruj-i̇ndirimli-p-sr1".replace("i̇", "i̇") and "/e/e/SR1.jpeg" in r1.get("i", ""),
          "Rossmann: fiyat 229, kart 134 (%41), link ve görsel")
    g3 = deals.get("gratis:3", {})
    check(r1.get("best") == 1 and r1.get("o") and r1["o"][0][:2] == ["gratis", 210.0],
          "karşılaştırma kart fiyatıyla: Rossmann kartla 134 < Gratis 210 -> 'en ucuz' Rossmann")
    check(g3.get("best") == 0 and g3.get("o") == [["rossmann", 134.0, r1.get("u"), 229.0]],
          "Gratis kartında 'daha ucuzu var: Rossmann 134' çıkacak; kartsız 229 da taşınıyor")
    check(not any("deterjan" in u or "-p-sr1" in u for u in f.asked), "Rossmann: liste dışı kategori ve ürün sayfası çekilmedi")
    check(set(deals) == {"gratis:1", "gratis:3", "gratis:4", "watsons:BP_1", "watsons:BP_2", "rossmann:SR1"},
          f"fırsatlar doğru: {sorted(deals)}")
    w1 = deals.get("watsons:BP_1", {})
    check(w1.get("best") == 1 and w1.get("o") and w1["o"][0][:2] == ["gratis", 261.0],
          "karşılaştırma: aynı barkod, Watsons 239 < Gratis 261 -> 'en ucuz' Watsons")
    check(deals.get("watsons:BP_2", {}).get("d") == 25 and "o" not in deals.get("watsons:BP_2", {}),
          "Watsons indirimi (399,90 -> 299,90, %25) okundu")
    check("o" not in deals.get("gratis:1", {}), "mağazaya özel iç barkod eşleştirilmedi")
    check(not any("/b/" in u or "ev-ve-yasam" in u or "page=" in u for u in f.asked if WBASE in u),
          "Watsons: marka sayfası, liste dışı kategori ve sayfalama çekilmedi")
    d1 = deals.get("gratis:1", {})
    check(d1.get("p") == 161.0 and d1.get("d") == 0 and d1.get("kp") == 64.0 and d1.get("kd") == 60
          and d1.get("kl") == "Gold & Platinum Özel Fiyat",
          "ana fiyat herkese açık fiyat (161); kart fiyatı ayrı: 64 TL, %60")
    check(d1.get("u", "").endswith("-p-1") and "getImage" in d1.get("i", ""), "ürün linki ve görseli bulundu")
    check(collect.load_json(os.path.join(data, "state", "gratis.json"), {})["2"].get("e") == "8690000000022", "barkod kaydedildi")
    check(deals.get("gratis:3", {}).get("i") == "", "görselsiz ürün boş görselle geçiyor")
    check(deals.get("gratis:4", {}).get("c") == "Makyaj", "2. sayfa okundu, kategori Makyaj")
    check(not any("anne-bebek" in u for u in f.asked), "listede olmayan kategori çekilmedi")
    check("pp" not in d1 and "low" not in d1, "ilk gün 'düştü' / 'en düşük' etiketi yok")

    print("2. tur: 1 saat sonra parfüm 1200 -> 899 TL")
    parfum2 = [product(10, "Parfüm EDT 50 ml", "Marka", P, 120000, 89900, 0)]
    collect.run(config, FakeFetcher(pages_for(dudak, parfum2, p2, wat, ros)), t0 + 3600, data, out)
    deals = {d["id"]: d for d in collect.load_json(os.path.join(out, "deals.json"), [])}
    d10 = deals.get("gratis:10", {})
    check(d10.get("pp") == 1200.0 and d10.get("p") == 899.0 and d10.get("pt") == t0 + 3600,
          "düşüş yakalandı: 1200 -> 899")
    check(len(d10.get("h", [])) == 2, "grafik için 2 nokta var")
    check("low" not in d10, "takip 3 günden kısa: 'kayıtlı en düşük' henüz yok")
    first = collect.load_json(os.path.join(out, "deals.json"), [])[0]["id"]
    check(first == "gratis:10", "en yeni düşüş listenin başında")

    print("3. tur: 4 gün sonra parfüm 899 -> 799, ruj zamlandı 261 -> 300")
    parfum3 = [product(10, "Parfüm EDT 50 ml", "Marka", P, 120000, 79900, 0)]
    dudak3 = [dudak[0], product(2, "Beaulis Ruj 164", "Beaulis", M, 30000, 30000, 0), dudak[2]]
    wat3 = [wproduct("BP_1", "Beaulis Ruj 164", "BEAULIS", 310.0, "08690000000022"), wat[1], wat[2]]
    collect.run(config, FakeFetcher(pages_for(dudak3, parfum3, p2, wat3, ros)), t0 + 4 * 86400, data, out)
    deals = {d["id"]: d for d in collect.load_json(os.path.join(out, "deals.json"), [])}
    check("watsons:BP_1" not in deals and "gratis:2" not in deals, "fiyatlar yaklaşınca (300 / 310) karşılaştırma fırsatı kalktı")
    d10 = deals.get("gratis:10", {})
    check(d10.get("low") == 1 and d10.get("lo") == 799.0 and d10.get("pp") == 899.0,
          "'kayıtlı en düşük fiyat' etiketi geldi (799)")
    st = collect.load_json(os.path.join(data, "state", "gratis.json"), {})
    check(st["2"]["h"][-1][1] == 300.0 and st["2"]["hi"] == 300.0, "zam da geçmişe yazıldı")

    print("4. tur: site cevap vermiyor")
    bad = FakeFetcher({f"{BASE}/robots.txt": ROBOTS, f"{WBASE}/robots.txt": WROBOTS, f"{RBASE}/robots.txt": ""})
    collect.run(config, bad, t0 + 4 * 86400 + 3600, data, out)
    kept = collect.load_json(os.path.join(out, "deals.json"), [])
    check(len(kept) == len(deals), "site çökünce önceki liste korunuyor")

    print("5. tur: robots.txt her şeyi yasaklarsa")
    deny = pages_for(dudak, parfum)
    deny[f"{BASE}/robots.txt"] = "User-agent: *\nDisallow: /"
    fd = FakeFetcher(deny)
    collect.run(config, fd, t0 + 4 * 86400 + 7200, data, out, dry=True)
    check([u for u in fd.asked if BASE in u] == [f"{BASE}/robots.txt"], "yasak varsa hiçbir sayfa çekilmiyor")

    print("\nSONUÇ:", "HEPSİ GEÇTİ" if not check.failed else f"{check.failed} HATA")
    sys.exit(1 if check.failed else 0)


if __name__ == "__main__":
    main()
