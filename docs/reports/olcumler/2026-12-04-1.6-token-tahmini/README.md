# Faz 1.6 — Token Tahmini ile Ölçülen EVREN Token Sayısının Karşılaştırması (`2026-12-04`)

## Veri
- **Kaynak:** pilot koşu çıktıları (`runs/store`, değişmez depo). Her pilot öğesi için her katmanda (`small`, `medium`, `large`) EVREN'in döndürdüğü `usage.prompt_tokens` alındı; toplam **300** (öğe, katman) çifti.
- **Dışa aktarma:** `uv run python scripts/token_counts.py --out tests/fixtures/pilot_prompt_token_counts.json`. Dosyada yalnızca sayılar var: öğe kimliği, katman, revizyon, istek JSON'unun karakter sayısı ve ölçülen token sayısı. İstem metni yok.
- **Sınır:** Pilot istemleri kısa (`142–478` karakter, medyan `222,5`) ve hiçbirinde `tools` yok. Uzun belgeli istemler ve araç şemaları **ölçülmedi**: `TODO(ölçülecek)`.

## Sonuç (ölçülen / tahmin; `> 1` = tahmin eksik saydı)
| Tahminci | Kullanıldığı yer | Eksik sayılan | En kötü oran | Medyan oran |
| :--- | :--- | :---: | :---: | :---: |
| `max(kelime, ceil(karakter/3,5))` | Yönlendirici özelliği (`router.types.estimate_tokens`) | 300/300 | `1,88` | `1,29–1,45` (katmana göre) |
| `ceil(JSON karakter/3)` | **Eski** S4 bütçe rezervasyonu ve önbelleğin 512 token sınırı | 173/300 | `1,45` | `1,03` |
| `ceil(JSON karakter/2,5) + 16` | aday | 16/300 | `1,09` | `0,75` |
| `ceil(UTF-8 bayt/3) + 16` | aday | 32/300 | `1,23` | `0,82` |
| `ceil(JSON karakter/2)` | aday | 0/300 | `0,97` | `0,69` |
| **`ceil(JSON karakter/2) + 16`** | **Yeni** rezervasyon ve 512 sınırı (`sayzek.tokens`) | **0/300** | **`0,89`** | `0,62` |

## Karar ve etkisi
- S4 rezervasyonu "en kötü durum" olmak zorunda. Eski tahminci gerçek sayının altında kalıyordu; büyük katmanda isteklerin %95'inde. Yani eşzamanlı istekler günlük bütçeyi rezervasyonun izin verdiğinden fazla aşabiliyordu. Yeni tahminci pilotta hiç eksik saymadı. Bedeli: Kısa isteklerde rezervasyon yaklaşık 1,6 kat fazla, bu yüzden bütçe sınırına yakın kullanıcı `429`'u daha erken alır.
- Önbelleğin 512 token sınırı (ADR-006 kural 2) aynı tahminciyi kullanıyor. Eskiden 1.000–1.500 karakterlik bölünemeyen mesajlar sınırı geçmeden kabul ediliyordu.
- Yönlendirici tahmincisi **değiştirilmedi**. O bir üst sınır değil, bir özellik; değiştirmek 1.4 sonuçlarını değiştirirdi. Sistematik olarak eksik saydığı bilinsin.
- Regresyon testi: `tests/unit/test_token_estimate.py::test_upper_estimate_never_undercounts_measured_pilot_tokens`. Testteki bütçe eşikleri yeni formüle göre yeniden hesaplandı; her testin sınadığı sınır koşulu korundu.
