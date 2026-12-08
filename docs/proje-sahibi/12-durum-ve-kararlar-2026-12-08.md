# 12 — Durum Kaydı ve Senden İstenenler (`2026-12-08`)

> **Durum:** Kart G, H, N2, O, P, Q ve R `main`'e birleştirildi (senin onayınla). Aşama 3a bitti, Aşama 3b (`large`) EVREN kapasite yavaşlamasıyla sürüyor. Ayrıntılı ölçüm: [`docs/reports/olcumler/2026-12-08-1.3-stage3-ara-olcum/`](../reports/olcumler/2026-12-08-1.3-stage3-ara-olcum/README.md).

## 1. `main`'e giren PR'lar (`2026-12-08`, merge commit)

| PR | Kart | İçerik | Merge commit |
| :--- | :--- | :--- | :--- |
| #52 | P | Akış zamanlama testinde kararsızlık giderildi (sahte saat enjeksiyonu) | `3bebf7d` |
| #53 | G | `agent` ilk adım puanlaması, `SCORER_VERSION = v1.3` (Karar 2a) | `4890eda` |
| #54 | O | Sağlayıcıdan bağımsız yargıç altyapısı ve kalibrasyon analizi (canlı çağrı yok) | `590a2fb` |
| #55 | H | `RuleRouter` eşiklerinin yalnız `train` üzerinde ızgara seçimi (Karar 3A; gerçek koşu 3b sonrası) | `adf0482` |
| #50 | N / N2 | `comparison` rubrik ayrıntı ödülü analizi, kural ve 60 öğelik kör etiketleme sayfası | `205edaa` |
| #57 | Q | `test_collect` testi ortam değişkeninden bağımsız | `bcf35c9` |
| #58 | R / R2 | Oracle etiketleme: kalite bayrakları, duyarlılık varyantı, `--allow-partial`, Sert Kapı 7 üyelik denetimi, soy kaydı manifesti | `3424f85` |

Açık kalan: **#56** (Aşama 3 ilerleme kaydı; 3b bitince Kart I-final ile güncellenip birleştirilecek).

## 2. Senden şunu yapmanı istiyorum

### 2.1 Karar 5 — Oracle birincil analiz tanımının onayı (etiketleme öncesi, zorunlu)
Kart R2 ile şu tanım koda işlendi; **etiket sonuçları görülmeden** senin onayınla sabitlenmeli:

- **Birincil (`primary`):** Kayıtlar olduğu gibi puanlanır. Boş yanıt puanlayıcıda başarısız olur; kesilmiş ama cevap içeren yanıt puanlayıcının verdiği skoru alır; kalite bayrakları skoru değiştirmez. Gerekçe: üretimde de boş yanıt bir başarısızlıktır.
- **Duyarlılık (`sensitivity_excl_truncated`):** `finish_reason == "length"` tekrarları çıkarılır, kalanlara 2/3 kuralı oranla uygulanır (2 geçerli → ikisi de doğru; 1 geçerli → o tek tekrar doğru); geçerli tekrar kalmazsa `undetermined`.

- [x] **Karar 5 = Ham skor (`primary`) — onaylandı (`2026-12-08`, etiket sonuçları görülmeden).** Duyarlılık analizi `sensitivity_excl_truncated` olarak kalır. Kodda değişiklik gerekmedi (Kart R2, #58).

### 2.2 Karar 4 — Bağımsız yargıç sağlayıcısı ve bütçesi (açık)
`comparison` paketinin oracle etiketlemesi bunu bekliyor. Yargıç; Google/Gemma, Qwen, ZAI/GLM ve DeepSeek ailesinden **olmamalı** (ADR-010, `FORBIDDEN_JUDGE_FAMILIES`).

- [ ] Sağlayıcı ve model kimliği: `TODO(proje sahibi)`
- [ ] Bütçe üst sınırı: `TODO(proje sahibi)`

### 2.3 `comparison_cal100` insan etiketlemesi (açık)
[`10-comparison-kalibrasyon-kilavuzu.md`](10-comparison-kalibrasyon-kilavuzu.md) ile 100 öğe. Yargıç `κ ≥ 0,80` kalibrasyonu buna dayanır.

- [ ] Etiketleme tamamlandı: `TODO(proje sahibi)`

### 2.4 Kart N2 kör etiketleme — senin 15 öğen (açık)
Sayfa: `docs/reports/olcumler/2026-12-07-comparison-rubrik-ayrinti-odulu/n2_kor_etiketleme_sayfasi.csv`. 45 öğeyi Claude etiketleyecek; senin 15 öğen uyum ölçümü içindir.

- [ ] 15 öğe etiketlendi: `TODO(proje sahibi)`

### 2.5 İsteğe bağlı — EVREN'e kapasite sorusu
`2026-12-08` gündüz saatlerinde `glm-5.3` için `503 upstream_overloaded` yanıtları arttı. İstersen EVREN destek ekibine yoğun olmayan bir zaman penceresi olup olmadığını sorabilirsin. Koşuya müdahale gerekmiyor.

## 3. Sıradaki aşama (3b bittikten sonra, sırayla)

1. **Kart I-final:** 3b kapanış raporu (nihai kayıt sayıları, kalite bayrakları, toplam ağırlıklı token) → #56 birleştirme onayı.
2. **Gerçek oracle etiketleme:** `scripts/label_oracle.py` (`--allow-partial` **olmadan**, üzerine yazma koruması doğrulanarak); `primary` + `sensitivity` tabloları. `comparison` ertelenmiş kalır.
3. **Kart H gerçek koşusu:** `RuleRouter` eşikleri `train` oracle etiketleriyle; Karar 3 kapanışı (`OPEN_QUESTIONS.md`).
4. **Faz 1.1:** `val` oracle puanlarıyla `ICC_val` → nihai test boyutu (`PREREG.md` §4c) ve ön kayıt git etiketi.
5. **Karar 4 hazır olunca:** Kart O gerçek koşusu (yargıç kalibrasyonu) → `comparison` oracle etiketleri.
