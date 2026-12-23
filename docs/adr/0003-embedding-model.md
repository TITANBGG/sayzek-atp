# ADR-003: Embedding Modeli Seçimi

## Bağlam
Hem anlamsal önbellek (Faz 2) hem de embedding+LR / kNN yönlendiricileri (Faz 1) için Türkçe sorgularda düşük gecikmeli, düşük bellekli ve sert negatifleri olabildiğince ayırabilen bir gömme (embedding) modeli gereklidir. v2 denetiminde 30 ms ek yük hedefinin gerçekçi olmadığı görülmüş, bütçenin Faz 0 ölçümüyle sabitlenmesine karar verilmiştir.

## Karar
**Faz 0 kararı (`2026-12-03`, proje sahibi seçeneği A):**
- **Model:** Önbellek embedding'i EVREN API üzerinden `qwen3-embedding-8b` ile alınır. Ağ geçidi bunun için tek ve kalıcı bir HTTP bağlantısı kullanır.
- **Ek yük bütçesi:** `730 ms` (aşağıda).
- **Fail-open:** EVREN embedding hatası (`503`, zaman aşımı, bağlantı kopması) isteği durdurmaz; istek önbelleği atlar.
- **Karşılaştırma:** `multilingual-e5-small` (int8/ONNX, Kaggle) Faz 2'de doğruluk ve gecikme karşılaştırması için tutulur; `BGE-M3` yalnızca doğruluk üst sınırıdır.
- **Doğruluk:** Sert negatif ayrımı henüz ölçülmedi; Faz 2'de dev kümesinde ölçülecek. **Ölçüldü (`2026-12-23`, geliştirme havuzu):** Embedding aday bulmak için yeterli, karar vermek için yetersiz. Parafrazların kendi mesajı ilk üç adayın içinde %98–100 oranında bulunuyor, ama parafraz ile tuzağı ayırma gücü yazı tura düzeyinde (AUROC 0,50–0,58). Ayrıntı: [rapor](../reports/olcumler/2026-12-23-2.4-onbellek-parafraz/README.md), öneri: [ADR-011](0011-cache-verifier.md).

## Alternatifler
- **`multilingual-e5-small` (int8 / ONNX):** Küçük ayak izi, CPU ve GPU'da hızlı çıkarım, çok dilli Türkçe desteği.
- **`BGE-M3`:** Daha yüksek doğruluk tavanı, ancak yüksek VRAM/RAM ve gecikme maliyeti; ana üretim varsayılanı yerine üst sınır referansı olarak değerlendirilir.
- **Yalnızca kelime/TF-IDF temsili:** Parafraz yakalama başarısı düşük kalır.

## Sonuçlar
- Faz 0.8'de CPU ve GPU'da ayrı aşama gecikmesi ölçülerek ek yük bütçesi ve yardımcı model maliyeti kesinleştirilecektir.
- **Ölçüm protokolü (`2026-12-03`):** `scripts/bench_latency.py`, Kaggle 2× T4 oturumunda (yerel donanım kullanılmaz, ADR-004) üç hedef: CPU fp32, CPU ONNX dinamik int8 (`avx512_vnni` destekleniyorsa o, yoksa `avx2`), GPU fp32. Girdi `data/pilot/route_pilot.jsonl` (100 soru), batch = 1, `query: ` ön eki, `20` ısınma atılır, `500` ölçüm. Adımlar: `docs/runbooks/kaggle-0.8-embedding.md`.
- **Ek yük bütçesi kuralı (ölçümden önce sabitlendi, `2026-12-03`):** Her cihaz için bütçe = ölçülen `pipeline_embed_*` (normalleştirme + embedding) **P95 × 1,5**, en yakın üst `5 ms`'ye yuvarlanır. Faz 2'de önbellek yolunun ek yükü bu bütçeyi aşarsa regresyon sayılır. Bütçe ölçüm sonucuna göre değiştirilmez; yalnızca donanım veya model revizyonu değişirse yeni ölçümle yeniden hesaplanır (Sert Kapı 8).
- **EVREN seçeneği (`2026-12-03`):** EVREN katalogunda `qwen3-embedding-8b` var. Ölçümün nerede ve hangi modelle yapılacağı proje sahibine soruldu (`docs/proje-sahibi/03-embedding-karari.md`: A = EVREN `qwen3-embedding-8b`, B = Kaggle `multilingual-e5-small`, C = ikisi); proje sahibi `2026-12-03`'te **A**'yı seçti (yukarıda §Karar). Bütçe kuralı seçilen yola aynen uygulandı.
- **Ölçüm (`2026-12-03`, seçenek A):**
  - **Protokol:** Kaggle protokolüyle aynı girdi ve adımlar: `data/pilot/route_pilot.jsonl` (100 soru, ortalama 269 karakter), batch = 1, `20` ısınma, `500` ölçüm. Hedef `remote:evren-api` (`scripts/bench_latency.py --targets remote:evren-api`).
  - **Protokol farkları:**
    - E5'e özgü `query: ` ön eki bu modelde kullanılmadı.
    - Ölçüm, ağ geçidinin çalışacağı makineden yapıldı; süreye ağ gecikmesi dahil.
    - Bağlantı düzeyindeki hatada istek bir kez yeniden denenir ve bu süre ölçüme dahil kalır. Bu kural, ilk tam koşu 1.034. çağrıda sunucunun bağlantıyı kapatmasıyla düştükten sonra eklendi. O koşudan hiç örnek kaydedilmediği için kural bir sonuca bakılarak seçilmedi. İkinci koşuda 1 yeniden deneme oldu.
  - **Zaman:** Perşembe `00:22` TSİ, yoğun saat çarpanı dışında.
  - **Tüketim:** Başarılı koşu `1.040` çağrı, `108.087` token, `0,104 CR`. Düşen koşu ve kısa deneme dahil toplam yaklaşık `216.000` token (günlük kotanın yaklaşık `%2`'si).
  - **Kayıt:** `docs/reports/olcumler/2026-12-03-0.8-evren-embedding/`.

  | Aşama | N | Ortalama | P50 | P95 | P99 |
  | :--- | ---: | ---: | ---: | ---: | ---: |
  | `normalize` | 500 | 0,09 ms | 0,08 ms | 0,16 ms | 0,22 ms |
  | `embed_remote_evren_api` | 500 | 351,8 ms | 374,7 ms | 646,5 ms | 820,9 ms |
  | `pipeline_embed_remote_evren_api` | 500 | 236,7 ms | 202,8 ms | **486,2 ms** | 657,6 ms |

- **Ek yük bütçesi (kurala göre):** `486,22 × 1,5 = 729,3` → **`730 ms`** (`EVREN qwen3-embedding-8b`, ağ dahil). Faz 2'de önbellek yolunun normalleştirme + embedding P95'i bunu aşarsa regresyon sayılır.
- **Yorum ve riskler:**
  - **Gürültü:** Normalleştirme 0,2 ms'nin altında. Süreyi ağ ve paylaşımlı sunucu yükü belirliyor: `pipeline` aşaması daha fazla iş yapmasına rağmen yalnız embedding aşamasından daha hızlı çıktı. Tek koşunun gürültüsü büyük; Faz 2'de farklı saatlerde tekrar ölçülmeli.
  - **Gecikme kazancı:** Bu bütçe, ilk plandaki `30 ms` hedefinin çok üstünde ve küçük katmanın tek çağrı süresine (ADR-004'te yaklaşık `0,9 s`) yakın. Önbellek, maliyeti düşürür; ancak gecikmeyi ancak isabet oranı yüksekse ve isabet `large` gibi yavaş katmanların yerini alıyorsa düşürür. RQ2 ve RQ3'te gecikme kazancı bu yüzden ayrıca raporlanmalı.
  - **Yeniden ölçüm:** EVREN'deki embedding modeli veya revizyonu değişirse bütçe yeniden ölçülür (Sert Kapı 8). Embedding yanıtlarındaki `routed_model` alanı Faz 2.2'den beri kaydediliyor: Önbellek kaydında `embedding_revision = <model>@<routed_model>` tutuluyor ve arama yalnızca aynı revizyonla yapılıyor (`src/sayzek/cache/embedder.py`, `2026-12-04`).

## Durum
Kabul Edildi (Faz 0: EVREN `qwen3-embedding-8b`, bütçe `730 ms`; doğruluk Faz 2'de doğrulanacak)

## Tarih
2026-12-02 (taslak); 2026-12-03 (seçenek A, ölçüm ve bütçe)

## Bağlantılar
- [docs/phases/faz-0.md](../phases/faz-0.md) (Görev 0.8, 0.12)
- [ADR-002](0002-vector-index.md)
