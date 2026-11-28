#!/usr/bin/env python3
"""İndirim Takip - saatlik toplayıcı.

Mağazaların botlara açık (robots.txt'in izin verdiği) kategori sayfalarını okur,
fiyat geçmişini data/state/<mağaza>.json içinde tutar ve uygulamanın okuduğu
docs/data/deals.json + docs/data/meta.json dosyalarını üretir.

Sadece Python standart kütüphanesi kullanır.
Kullanım:  python3 collector/collect.py            (gerçek çekim)
           python3 collector/collect.py --dry-run  (dosya yazmadan özet)
"""
import argparse
import gzip
import importlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HIST_MAX = 400          # ürün başına saklanan en fazla fiyat değişimi
DEAL_HIST = 40          # uygulamaya gönderilen grafik noktası
DROP_WINDOW = 7 * 86400  # "fiyatı düştü" etiketi kaç saniye geçerli
STALE = 6 * 3600        # bu süredir görülmeyen ürün listeye girmez
MIN_DISCOUNT = 5        # yüzde; bunun altı "indirim" sayılmaz
LOW_MIN_AGE = 3 * 86400  # "kayıtlı en düşük" için en az takip süresi


# ---------------------------------------------------------------- robots.txt
class Robots:
    """robots.txt kurallarını (* ve $ dahil) uygular. En uzun eşleşen kural kazanır."""

    def __init__(self, text, ua):
        self.rules = []
        groups, agents, rules, last_was_agent = [], [], [], False
        for raw in (text or "").splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, val = [x.strip() for x in line.split(":", 1)]
            key = key.lower()
            if key == "user-agent":
                if not last_was_agent and (agents or rules):
                    groups.append((agents, rules))
                    agents, rules = [], []
                agents.append(val.lower())
                last_was_agent = True
            elif key in ("allow", "disallow"):
                last_was_agent = False
                if val or key == "allow":
                    rules.append((key == "allow", val))
            else:
                last_was_agent = False
        if agents or rules:
            groups.append((agents, rules))
        token = ua.split("/")[0].lower()
        specific = [r for a, r in groups if any(x != "*" and x in token for x in a)]
        generic = [r for a, r in groups if "*" in a]
        for rs in (specific or generic):
            self.rules.extend(rs)

    @staticmethod
    def _rx(pat):
        end = pat.endswith("$")
        if end:
            pat = pat[:-1]
        return re.compile("".join(".*" if c == "*" else re.escape(c) for c in pat) + ("$" if end else ""))

    def allowed(self, url):
        p = urllib.parse.urlsplit(url)
        path = (p.path or "/") + ("?" + p.query if p.query else "")
        best_len, best_allow = -1, True
        for allow, pat in self.rules:
            if not pat:
                continue
            if self._rx(pat).match(path):
                n = len(pat)
                if n > best_len or (n == best_len and allow):
                    best_len, best_allow = n, allow
        return best_allow


# ---------------------------------------------------------------- http
class Fetcher:
    def __init__(self, ua, delay=1.5, max_requests=250):
        self.ua, self.delay, self.max_requests = ua, delay, max_requests
        self.count, self._last, self._robots, self.used, self.notes = 0, {}, {}, 0, []

    def start_store(self, budget):
        """Mağaza başına istek bütçesini sıfırlar."""
        self.max_requests, self.used = budget, 0

    def _raw(self, url):
        host = urllib.parse.urlsplit(url).netloc
        wait = self.delay - (time.time() - self._last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={
            "User-Agent": self.ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "tr-TR,tr;q=0.9",
            "Accept-Encoding": "gzip",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                if body[:2] == b"\x1f\x8b":
                    body = gzip.decompress(body)
                return r.status, body.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, ""
        except Exception as e:  # ağ hatası
            print(f"  ! {url}: {e}")
            return 0, ""
        finally:
            self._last[host] = time.time()
            self.count += 1

    def robots(self, url):
        p = urllib.parse.urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            status, text = self._raw(base + "/robots.txt")
            if status == 200:
                self._robots[base] = Robots(text, self.ua)
            elif status == 404:
                self._robots[base] = Robots("", self.ua)
            else:  # okunamadıysa temkinli davran: hiçbir şeye izin yok
                print(f"  ! robots.txt okunamadı ({status}): {base} - mağaza atlanıyor")
                self.notes.append(f"robots.txt okunamadı (HTTP {status}): {base}")
                self._robots[base] = Robots("User-agent: *\nDisallow: /", self.ua)
        return self._robots[base]

    def get(self, url):
        """(durum, metin). robots.txt izin vermiyorsa (-1, '')."""
        if not self.robots(url).allowed(url):
            return -1, ""
        if self.used >= self.max_requests:
            return -2, ""
        self.used += 1
        return self._raw(url)


# ---------------------------------------------------------------- durum / geçmiş
def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def update_state(state, products, now):
    """Ürünleri duruma işler. (yeni, değişen) sayılarını döner."""
    new = changed = 0
    for p in products:
        pid, pub = str(p["id"]), round(float(p["price"]), 2)
        kp = round(float(p.get("card_price") or 0), 2)
        if pub <= 0:
            continue
        # geçmiş, gerçekte ödenen en iyi fiyat üzerinden tutulur (kart fiyatı varsa o)
        price = kp if 0 < kp < pub else pub
        s = state.get(pid)
        if s is None:
            s = state[pid] = {"fs": now, "h": [[now, price]], "lo": price, "lot": now, "hi": price}
            new += 1
        elif s["h"][-1][1] != price:
            s["h"].append([now, price])
            del s["h"][:-HIST_MAX]
            changed += 1
            if price < s["lo"]:
                s["lo"], s["lot"] = price, now
            if price > s["hi"]:
                s["hi"] = price
        s.update({
            "t": p["title"], "b": p.get("brand") or "", "u": p["url"], "i": p.get("img") or "",
            "c": p["cat"], "sc": p.get("sub") or "", "n": round(float(p.get("normal") or pub), 2), "pub": pub,
            "kp": kp if 0 < kp < pub else 0, "kl": p.get("label") or "", "ls": now,
            "e": p.get("ean") or "",
        })
    return new, changed


def build_deals(states, now):
    """İndirim listesi + mağazalar arası karşılaştırma (aynı barkod = aynı ürün)."""
    by_ean = {}
    for store_id, state in states.items():
        for pid, s in state.items():
            if s.get("e") and now - s.get("ls", 0) <= STALE:
                offers = by_ean.setdefault(s["e"], {})
                cur = offers.get(store_id)
                if cur is None or s["h"][-1][1] < cur[0]:   # aynı mağazada çift kayıt: ucuz olan
                    offers[store_id] = (s["h"][-1][1], s["u"], s.get("pub") or s["h"][-1][1])
    deals, matched = [], 0
    for store_id, state in states.items():
        for pid, s in state.items():
            if now - s.get("ls", 0) > STALE:
                continue
            h = s["h"]
            price = h[-1][1]
            pub = s.get("pub") or price
            normal = max(s.get("n") or pub, pub)
            disc = round((normal - pub) * 100 / normal) if normal > 0 else 0
            prev = h[-2][1] if len(h) > 1 else None
            changed_at = h[-1][0] if len(h) > 1 else None
            dropped = prev is not None and price < prev and now - changed_at <= DROP_WINDOW
            others = sorted(([sid, o[0], o[1], o[2]] for sid, o in by_ean.get(s.get("e") or "", {}).items()
                             if sid != store_id), key=lambda o: o[1])
            best = bool(others) and price <= others[0][1]
            if others and best:
                matched += 1
            cheaper_here = best and others[0][1] >= price * (1 + MIN_DISCOUNT / 100)
            kp = price if price < pub else 0
            kdisc = round((normal - kp) * 100 / normal) if kp else 0
            if disc < MIN_DISCOUNT and kdisc < MIN_DISCOUNT and not dropped and not cheaper_here:
                continue
            low = len(h) > 1 and price <= s["lo"] and now - s["fs"] >= LOW_MIN_AGE
            d = {"id": f"{store_id}:{pid}", "s": store_id, "t": s["t"], "b": s["b"], "u": s["u"],
                 "i": s["i"], "c": s["c"], "sc": s["sc"], "p": pub, "n": normal, "d": disc,
                 "lo": s["lo"], "fs": s["fs"]}
            if kdisc:
                d["kp"], d["kl"], d["kd"] = kp, s.get("kl", ""), kdisc
            if dropped:
                d["pp"], d["pt"] = prev, changed_at
            if low:
                d["low"] = 1
            if len(h) > 1:
                d["h"] = h[-DEAL_HIST:]
            if others:
                d["o"], d["best"] = others, 1 if best else 0
            deals.append(d)
    deals.sort(key=lambda d: (-(d.get("pt") or 0), -d["d"], -d.get("kd", 0)))
    return deals, matched


# ---------------------------------------------------------------- ana akış
def run(config, fetcher, now, data_dir, out_dir, dry=False):
    states, meta_stores = {}, []
    for store in config["stores"]:
        sid = store["id"]
        path = os.path.join(data_dir, "state", f"{sid}.json")
        state = load_json(path, {})
        states[sid] = state
        if not store.get("enabled", True):
            continue
        adapter = importlib.import_module(f"stores.{store['adapter']}")
        print(f"[{store['name']}]")
        fetcher.start_store(store.get("max_requests", 150))
        try:
            products, stats = adapter.collect(store, fetcher, now)
        except Exception as e:  # bir mağaza bozulursa diğerleri devam etsin
            print(f"  ! {store['name']} toplanamadı: {e!r}")
            products, stats = [], {"error": repr(e)}
        new, changed = update_state(state, products, now)
        print(f"  {len(products)} ürün okundu, {new} yeni, {changed} fiyat değişimi, {stats}")
        meta_stores.append({"id": sid, "name": store["name"], "seen": len(products),
                            "tracked": len(state), "new": new, "changed": changed, **stats})
        if not dry and products:
            save_json(path, state)

    probe = {}
    for base in config.get("probe", []):   # hangi mağazalar bu sunucudan erişilebilir?
        probe[base] = fetcher._raw(base + "/robots.txt")[0]
    deals, matched = build_deals(states, now)
    old_meta = load_json(os.path.join(out_dir, "meta.json"), {})
    meta = {"updated": now, "started": old_meta.get("started") or now,
            "stores": meta_stores, "deals": len(deals), "matched": matched,
            "tracked": sum(len(s) for s in states.values()), "requests": fetcher.count,
            "notes": fetcher.notes}
    if probe:
        meta["probe"] = probe
    print(f"Toplam: {meta['tracked']} ürün takipte, {len(deals)} fırsat, {matched} ürün birden çok mağazada, {fetcher.count} istek")
    if not dry:
        if not any(m["seen"] for m in meta_stores) and old_meta:
            print("Hiç ürün okunamadı; önceki liste korunuyor.")
            return meta
        save_json(os.path.join(out_dir, "deals.json"), deals)
        save_json(os.path.join(out_dir, "meta.json"), meta)
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--config", default=os.path.join(ROOT, "config.json"))
    a = ap.parse_args()
    config = load_json(a.config, None)
    fetcher = Fetcher(config["user_agent"], config.get("delay", 1.5))
    meta = run(config, fetcher, int(time.time()), os.path.join(ROOT, "data"),
               os.path.join(ROOT, "docs", "data"), a.dry_run)
    if not any(m["seen"] for m in meta["stores"]):
        sys.exit(2)


if __name__ == "__main__":
    main()
