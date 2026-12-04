# Faz 2 · Türkçe Önbellek ve Guard (RQ2)

- **Tarih aralığı:** 27 Şub – 28 Mar 2027
- **Bağlı SAYZEK teslimi:** Kış Kampı (Mart) · Repo `v0.1`

## Amaç
TR-CacheBench v1'i (500 pozitif, 500 sert negatif) tamamlamak, ADR-006 kabulü sonrasında gömülü vektör indeksli anlamsal önbelleği ve ADR-009 analizörlü Türkçe morfoloji guard'ını geliştirip RQ2 deneyini (`≤ %2` yanlış isabet üst sınırı, `≥ %60` parafraz isabeti) ve güvenlik/yaşam döngüsü testlerini geçmektir.

## Görev Tablosu
| ID | Görev | Kabul kriteri (DoD + test) | Bağımlılık | Durum |
| :--- | :--- | :--- | :--- | :--- |
| 2.1 | TR-CacheBench v1 (1.000 çift: 500 pozitif [≥50 ASCII/karışık], 500 sert negatif [≥50/kategori]) + `κ` | `template_id`/`source_group_id` tam, `κ ≥ 0,80` (veya 200 kör çift) | 1.10 | [ ] |
| 2.2 | Önbellek çekirdeği (ADR-006 sonrası): gömülü vektör indeksi (ADR-002), uygunluk, kapsamlı anahtar, yazma politikası, single-flight, fail-open | Çok turlu/araçlı bypass `%0`, single-flight, fail-open çökme/timeout testleri yeşil *(`2026-12-04`: `src/sayzek/cache/` (`eligibility`, `key`, `store`, `embedder`, `semantic`) ve gateway entegrasyonu; testler `tests/unit/test_cache_*.py`, `tests/unit/test_gateway_cache.py`. Önbellek `configs/gateway.yaml`'da **kapalı**; benzerlik eşiği 2.5'te yalnızca dev'de seçilecek. Uygulama kararları ADR-006 §Uygulama'da)* | ADR-006, 1.10 | [x] |
| 2.3 | **T01 (kod)** Yaşam döngüsü: kategori TTL, model revizyonu/belge/rol invalidation, LRU, yanlış isabet silme, `schema_version` | ADR-006'daki her yaşam döngüsü kuralı için ayrı otomatik test yeşil *(`2026-12-04`: L1–L9 `tests/unit/test_cache_lifecycle.py`; tablo–test eşleşmesi otomatik denetleniyor; yanlış isabet için `sayzek cache purge-false-hit`. Ayrıntı ADR-006 §Yaşam Döngüsü Uygulaması)* | 2.2 | [x] |
| 2.4 | Morfoloji guard (ADR-009 analizörü): olumsuzluk, kişi, zaman/kip, soru, yeterlilik + varlık/sayı farkı; B5 ve B5b | Her red gerekçesi loglu; guard dışı alt küme ve B5b karşılaştırması raporlu | 1.10, 2.2 | [ ] |
| 2.5 | Normalleştirme ablasyonu (deasciifier dahil) ve dev çapraz doğrulamayla kategori bazında eşikler (val yalnızca son kontrol) | Eşikler yalnızca dev/val üzerinden seçildi; test sızıntısı yok | 2.1, 2.4 | [ ] |
| 2.6 | **T08** Parametrik iş yükü üreteci (tekrar, parafraz, Zipf, zamana duyarlı oran; tohumlu) | Üretilen akışın ölçülen istatistikleri giriş parametreleriyle uyuşuyor *(`2026-12-04`: üreteç `src/sayzek/sim/workload.py` eklendi. Her istek için sırayla: `time_sensitive_rate` olasılıkla zamana duyarlı havuz; değilse `repeat_rate` olasılıkla daha önce görülen sorguya dönüş (bunların `paraphrase_rate` payı parafraz, kalanı birebir); değilse yeni sorgu. Dönülecek sorgu ilk görülme sırasına göre `rank^-s` (Zipf) ağırlıkla seçilir; parafraz hedefi yalnızca parafrazı olan sorgulardan seçilir. `measure_workload` oranları ölçer, `s`'yi en çok olabilirlikle geri kestirir. Sentetik havuzla (20.000 istek) ölçülen oranlar ±0,015, `s` ±0,1 içinde (`tests/unit/test_workload.py`). Havuz biterse sessiz tekrar yerine hata. **Kalan:** 2.1 sonrası gerçek havuz yükleyicisi (RouteBench dev soruları + CacheBench dev pozitifleri; test bölünmesi ve bağımsız negatifler kullanılmaz) ve RQ3'ün üç tekrar oranı değeri (karar))* | 2.1 | [ ] |
| 2.7 | **T03 (CacheBench)** şablon/kaynak bölünmesi ve anlamsal yakın kopya sızıntı denetimi | Bölünme bütünlük raporu (`0` kopya) ve CI testi yeşil *(`2026-12-05`: araç hazır — `src/sayzek/sim/cache_splits.py` (`template_id`/`source_group_id` bileşenleriyle kategori katmanlı `dev/val/test = 50/10/40`; `independent: true` çiftler ve bileşenleri zorunlu `test`) ve `scripts/audit_splits.py --kind cache` (birebir, char n-gram `0,85`, isteğe bağlı EVREN embedding `0,90`; çiftin iki metni ayrı taranır; rapor çift metni değil yalnızca kimlik/taraf yazar). Testler `tests/unit/test_cache_splits.py`, `tests/unit/test_audit_splits_cli_cache.py`. Tasarım `docs/superpowers/specs/2026-12-05-cachebench-t03-design.md`. **Kalan:** 2.1 verisi gelince bölünmeyi sabitleme, `strict` + EVREN koşusu, raporun `docs/reports/olcumler/` altına konması ve `make test-leakage`'a bağlama)* | 2.1 | [ ] |
| 2.8 | **T04** İzolasyon ve zehirlenme testleri CI'da (kullanıcı A→B `%0`, yazma politikası, enjeksiyonlu yanıt, yetkisiz parafraz) | Tüm güvenlik test paketi CI'da geçiyor *(`2026-12-04`: `tests/security/test_cache_security.py`, `make test` ile CI'da. En kötü durum embedder'ı (her metin aynı vektör) ile izolasyonun yalnızca kapsam anahtarından geldiği gösterildi. Testler mutasyonla doğrulandı: kiracı/kullanıcı/rol anahtardan çıkarılınca 11, `finish_reason` kontrolü kaldırılınca 2 test kırıldı)* | 2.2, 2.3 | [x] |
| 2.9 | **T10** Tek sayfalık tehdit modeli (`docs/threat-model.md`) | Her tehdit için bir kontrol ve bir test adı eşleşmiş *(`2026-12-04`: 22 tehdit (ağ geçidi, cascade, önbellek, telemetri); her satırın test başvurusu `tests/unit/test_threat_model.py` ile `make test` içinde denetleniyor. T20 (anlamsal yanlış isabet) bugün "önbellek kapalı + eşik zorunlu" ile kontrol ediliyor; guard 2.4'te eklenecek)* | 2.8 | [x] |
| 2.10 | CacheBench test dondurma, RQ2 tek koşu, `v0.1` etiketi | Yanlış isabet tek yönlü %95 üst sınır `≤ %2`, parafraz isabeti `≥ %60`, `v0.1` etiketli | 2.4, 2.5, 2.7, 2.8 | [ ] |

## Kapı (Mart Sonu)
- RQ2 sonuçları hazır: sert negatif yanlış isabet tek yönlü %95 üst sınır `≤ %2`, gerçek parafraz isabeti `≥ %60`, çok turlu/araçlı isabet `%0`.
- TR-CacheBench v1 test kümesi donduruldu (SHA-256 `README.md`'de).
- Güvenlik ve yaşam döngüsü testleri CI'da yeşil; repo `v0.1` etiketlendi.

## Faz Sonunda Kesilecekler (Zaman Yetmezse, Sırayla)
1. Kural yetersiz kalırsa planlanan ikincil guard sınıflandırıcısı (kural + varlık/sayı farkıyla yetinilir).
2. Gömülü vektör indeksinde alternatif backend kıyaslaması (ADR-002'de tek seçilen gömülü indeks ile devam edilir).
3. Docker Compose kurulumu gerekmiyorsa Faz 3'e bırakılır (Plan v3: yalnızca ihtiyaç kanıtlanırsa).
