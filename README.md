# İndirim Takip

Saatte bir mağazalardan (şimdilik Gratis ve Rossmann) fiyat toplar; indirimleri, fiyat düşüşlerini
("1.200 TL → 899 TL"), kayıtlı en düşük fiyatı ve aynı ürünün hangi mağazada daha ucuz olduğunu
(barkod eşleştirmesiyle) telefondan açılan bir web uygulamasında gösterir.
Kurulduktan sonra kendi kendine, ücretsiz çalışır.

## Klasörler

- `collector/` – toplayıcı (Python, ek kurulum istemez)
  - `collect.py` – ana program: çekim, fiyat geçmişi, indirim listesi
  - `stores/gratis.py`, `stores/rossmann.py` – mağaza adaptörleri (her mağaza için bir dosya)
  - `stores/watsons.py` – hazır ama kapalı: Watsons GitHub sunucularına HTTP 403 dönüyor
  - `common.py` – barkod eşleştirme ve kategori listesi yardımcıları
- `config.json` – hangi mağaza, hangi kategoriler, kaç sayfa
- `data/state/` – fiyat geçmişi (toplayıcı yazar)
- `docs/` – uygulama (GitHub Pages bu klasörü yayınlar); `docs/data/` listeyi tutar
- `.github/workflows/collect.yml` – saatlik zamanlayıcı
- `tests/test_run.py` – internete çıkmadan uçtan uca test

## Kurulum (bir kere)

1. github.com'da ücretsiz hesap aç, **public** bir repo oluştur (ör. `indirim-takip`).
2. Bu klasörün içindeki her şeyi repoya yükle (`.github` klasörü dahil).
3. Repo → Settings → Pages → Source: "Deploy from a branch", Branch: `main`, klasör: `/docs`.
4. Repo → Settings → Actions → General → Workflow permissions: "Read and write".
5. Repo → Actions → "Fiyatları topla" → "Run workflow" ile ilk çekimi başlat.
6. Uygulama adresi: `https://KULLANICIADIN.github.io/indirim-takip/`
   Telefonda aç → Paylaş → "Ana Ekrana Ekle".

## Elle çalıştırma / test

    python3 tests/test_run.py            # testler
    python3 collector/collect.py --dry-run   # gerçek çekim, dosya yazmadan özet
    python3 collector/collect.py         # gerçek çekim

## Kurallar

- Toplayıcı her mağazanın robots.txt dosyasını okur; yasaklanan sayfayı çekmez.
- İstekler arasında 1,5 sn bekler; mağaza başına saatlik istek bütçesi `config.json`'dadır.
- Watsons sayfalamayı yasakladığı için her kategorinin yalnızca ilk sayfası okunur;
  kategoriler saatten saate dönüşümlü taranır.
- Mağazalar arası eşleştirme barkodla yapılır; mağazaya özel iç barkodlar eşleştirilmez.
- Fiyat geçmişi ve karşılaştırma, kart fiyatı varsa kart fiyatı üzerinden tutulur
  (Gratis Kart / Rossmann Card); kartsız fiyat ayrıca gösterilir.
- "Kayıtlı en düşük", takibin başladığı günden itibaren görülen en düşük fiyattır;
  etiket en az 3 günlük takipten sonra çıkar.

## Yeni mağaza eklemek

`collector/stores/` altına `collect(store, fetcher, now)` fonksiyonu olan bir dosya ekle,
`config.json`'a mağazayı yaz. Trendyol ve Hepsiburada bu yolla eklenmez (sayfalarını
botlara kapatıyorlar); onlar için satış ortaklığı (affiliate) ürün beslemesi gerekir.
