# TR-CacheBench test havuzu: üretim ve ön denetim

**31 Aralık 2026.** RQ2 testinin insan tuzakları dışındaki çiftleri üretildi. Kurallar üretimden önce [tasarım notunda](../../../superpowers/specs/2026-12-30-cachebench-test-pool-design.md) sabitlendi. Çiftler henüz **denetlenmedi, dondurulmadı** ve bu raporda metinleri yok. Üreten oturum da metinleri açmadı.

## Üretim

| | Sayı |
| :--- | ---: |
| Konu | 200 |
| Üç denemede de biçimi bozuk olan konu | 1 |
| D1/D2 dev, pilot ya da geliştirme havuzuna çok benzediği için çıkarılan konu (n-gram ≥ 0,85) | 5 |
| Kalan konu | 194 |
| Kalan çift | 814: 388 parafraz, 388 tuzak, 38 ASCII |

Tuzaklar kategorilere dengeli dağılıyor: her birinde 36–40. Üretici `deepseek-v4.1-flash`, düşünme kapalı. Kayda geçen 209 yanıtın ücreti 0,14 CR.

## Kopya taraması (T03)

Kalan 814 çift, 862 çiftlik geliştirme havuzuyla karşılaştırıldı. Konu kimliği ortak değil. Birebir kopya, n-gram kopyası (0,85) ve embedding kopyası (`qwen3-embedding-8b`, 0,90) sayısı **0**. İnsan tuzakları sabitlenince tarama onlarla yeniden koşulur.

Denetim `pilot` kipinde koşuldu, çünkü `val` bölümü henüz ayrılmadı ve test payı %48,6. `pilot` kipi yalnızca bu oran sorunlarını uyarıya çevirir; sızıntı yine hata sayılır.

## Kör denetim

776 çift (ASCII dışında hepsi) karıştırıldı. Etiket ve kategori gizli. Denetimi ayrı bir sohbet yapacak. Dosyaların denetimden önceki SHA-256 özetleri:

| Dosya (`runs/`) | SHA-256 |
| :--- | :--- |
| `cachebench-test-20261230/drafts.jsonl` | `28f28165ee6bd7ce9a7b11b20af401975bcc7cd171271ddb03f46ec0a47ef158` |
| `cachebench-test-20261230/anahtar.json` | `5c2e549c8205f5218c81aca78a772f458383af489d62ef1dcfaf06d4e49a2dd7` |
| `cachebench-test-denetim-20261231/ciftler.tsv` | `9d3a95bee1903196cde007666f808ea814e8514e0dbddd67f28a81181529c82e` |

Geliştirme havuzunda tuzakların %80'i denetimi geçmişti. Aynı oranla yaklaşık 310 tuzak kalır. İnsan tuzağı 117 ise ajan tuzağı olarak 273 gerekiyor.

## Sonraki adımlar

1. Yanıtlar gelince `cache_dev_pool.py build` uyuşmayan çiftleri atar.
2. `cache_human_check.py sheets` D1 ve D2 için aynı 200 çifti hazırlar, `score` uyumu hesaplar.
3. İnsan tuzakları sabitlenince seçim kuralı uygulanır. Dondurma proje sahibinin onayını bekler.

## Sınırlar

- Üretici, istem ve kategoriler geliştirme havuzuyla aynı. Eşik o havuzda seçileceği için bu çiftlerdeki sonuç iyimser olabilir. İnsan tuzakları bu yüzden ayrı raporlanır.
- Kör denetimi yapan da bir dil modelidir, insan onayı değildir.
