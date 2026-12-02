# Datasheet · Faz 0 Mikro Pilot (`route_pilot.jsonl`, `pilot-v0`)

- **Görev:** Faz 0.9 — 100 soruluk mikro pilot (3 paket)
- **Üretim:** `uv run python scripts/build_pilot.py --seed 42 --out data/pilot/route_pilot.jsonl`
- **SHA-256 (seed 42):** `a5ee17c9a532f4e33c29257d8a5af318eb21e8ec628cc7e87fda8797d58db902`
- **Şema:** [`data/schema/route_item.schema.json`](../schema/route_item.schema.json) (`template_id` ve `source_group_id` zorunlu, Sert Kapı 4)
- **Tazelik kontrolü:** `tests/unit/test_build_pilot.py` dosyanın üretici çıktısıyla birebir aynı olduğunu doğrular; dosya elle düzenlenmez.

## Amaç
Pilot; B0/B1 temel çizgileri, `PREREG.md` güç analizi için uyuşmazlık oranı (`σ`) tahmini ve RQ2 öncül analizi içindir. **Test kümesi değildir**; eşik seçimi veya nihai iddia için kullanılmaz.

## Paketler
| Paket | Puanlayıcı | Öğe | Şablonlar (`template_id`) | Zorluk dağılımı |
| :--- | :--- | :---: | :--- | :--- |
| `extraction` (belgeden bilgi çıkarma) | `em_f1` | 34 | `ext_contract_v1` (6 metin), `ext_meeting_v1` (6), `ext_catalog_v1` (5); metin başına 2 soru | kolay / orta / zor |
| `numeric` (sayısal akıl yürütme) | `numeric` (±%1) | 33 | `num_discount_v1` (9), `num_production_v1` (8), `num_speed_v1` (8), `num_percent_v1` (8) | kolay / orta / zor döngüsel |
| `classification` (basit sınıflandırma) | `label` | 33 | `cls_sentiment_v1` (12), `cls_intent_v1` (11), `cls_topic_v1` (10) | kolay / orta / zor |

Zorluk etiketi `difficulty` alanındadır (değişmez depo anahtarına girmez) ve **tasarım zorluğudur**; oracle etiketi değildir (oracle, 2/3 kuralıyla model koşularından gelir).

## Altın cevapların kaynağı
- **Sayısal:** Cevap kodda saf fonksiyonlarla hesaplanır (`discounted_total`, `production_total`, `average_speed_kmh`, `original_value`) ve el hesabıyla birim testlenir. Altın değer binlik ayırıcısız yazılır (ör. `28496.88`).
- **Bilgi çıkarma:** Altın cevap, kurgusal metne yerleştirilen değerin kendisidir ve metinde birebir geçer. Zor sorular devredilen görev ve "en uzun garantili modeller arasında en ucuz" gibi iki adımlı çıkarım gerektirir.
- **Sınıflandırma:** Cümleler ve etiketler elle seçilmiştir; belirsiz (iki etikete de uyabilecek) örnekler bilerek dışarıda bırakılmıştır. Zor örnekler olumsuzlama ("Hiç de fena değil"), ironi ve dolaylı ifade içerir.

## Üretici–değerlendirici ayrımı
Şablonlar ve küratörlü cümleler değerlendirilen model katmanlarından (`gemma-4-31b`, `qwen3.8-flash-next`, `glm-5.3`) **hiçbiri tarafından üretilmemiştir**; kod ve cümleler geliştirme asistanı (Claude) ile yazılmış, deterministik üreticiyle örneklenmiştir.

## Gizlilik ve lisans
- Tüm kişi, firma ve ürün adları **kurgusaldır**; gerçek kullanıcı verisi yoktur.
- Lisans ve yayın: `docs/scope.md` §3 yazılı izni gelene kadar yalnızca repo içi kullanım.

## Bilinen sınırlılıklar
- Şablon tabanlı olduğu için yüzey çeşitliliği düşüktür; TR-RouteBench v1 (Faz 1.2) bunu genişletecektir.
- Sınıflandırma etiketleri tek kişi tarafından seçilmiştir; ikinci etiketleyici kontrolü `TODO(ölçülecek)`.
- `numeric` puanlayıcısı tek noktalı sayıyı ondalık okur (`1.250` → 1,25). Modelden binlik ayırıcı kullanmaması istenir; buna rağmen oluşan hatalar ayrıca raporlanır (bkz. `docs/OPEN_QUESTIONS.md`).
