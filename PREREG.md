# Ön Kayıt Belgesi (PREREG) — SAYZEK-ATP

> [!IMPORTANT]
> **Değişiklik Kuralı (Plan v3):** Bu belgedeki sabitlenmiş eşik ve hedefler (`δ_max`, `%40` maliyet düşüşü, görev karışımı, oracle 2/3 kuralı) test sonuçlarına bakılarak **değiştirilemez**. Faz 1'de **yalnızca tek bir kurala göre** güncellenebilirler: oracle üst sınırı (B6) hedefin altında kalırsa hedef, oracle kazancının sabit bir oranına çekilir. Güncelleme, `val` sonuçlarıyla ve gerekçesiyle, **test kümesi koşulmadan önce** yapılır ve tarihli git etiketi ile kaydedilir.

## 1. Ön Kayıtlı Sabit Hedefler

- **Kalite marjı (`δ_max`):** `3` puan (0–100 normalize skor, eşleştirilmiş bootstrap 10.000 yeniden örnekleme ile %95 güven aralığının üst sınırı `≤ 3` puan; "hep büyük model" B1'e göre).
- **Maliyet düşüş hedefi (RQ1, Onaylı 4A):** EVREN API üzerinde birincil maliyet hedefi token/kredi (`$/1M` girdi+çıktı token / `CR`, yardımcı modeller dahil) görünümünde `≥ %40` düşüştür; EVREN API GPU-saniye raporlamadığı için **izole ve amorti GPU-saniye** görünümleri Kaggle 2× T4 (vLLM) üzerinde ayrı profilleme/doğrulama koşusuyla raporlanır (test öncesi gerekçeli güncelleme).
- **Yönlendirici ayrım hedefi:** "Küçük katman yeterli mi?" ikili ayrımında `AUROC ≥ 0,80`.
- **Önbellek hedefleri (RQ2):**
  - Sert negatif yanlış isabet (tek turlu): genel tek yönlü %95 üst sınır `≤ %2` (kategori bazında nokta tahmini + GA).
  - Gerçek parafraz isabeti: `≥ %60`.
  - Çok turlu / araçlı isteklerde isabet: `%0` (bypass).
  - Kullanıcı A → B izolasyon ihlali: `%0`.
- **Onay etiketi (Karar K1 & K2, 2026-12-03):** Geçici yerel taslak etiketi `prereg-v0-draft-2026-12-02` durmaktadır; K1–K5 kararları proje sahibi tarafından işlenmiştir. Nihai ön kayıt kilidi (`prereg-v0-<YYYY-MM-DD>`) tüm Faz 0 ölçümleri tamamlandıktan sonra Aşama 6'da atılacaktır.

## 2. Oracle Etiketleme Kuralı ve Örnekleme Ayarı (Sabit — Onaylı 2A & 3A)
- TR-RouteBench'teki her soru, değerlendirilen her model katmanına (küçük, orta, büyük) **3 kez** sorulur.
- **Görev türüne göre doğruluk eşiği (3A):** İkili puanlayıcılarda (`numeric`, `label`) **`skor == 100`**, kısmi/sürekli puanlayıcılarda (`em_f1`, ADR-010 `rubric`) **`skor ≥ 80`** (`src/sayzek/scoring/oracle.py`).
- Bir katman en az **2/3** doğru cevap verirse o soruda **"yeterli"** sayılır.
- **Oracle örnekleme ve düşünme ayarı (Karar K4 — 2026-12-03, `2A` korunur):** `temperature = 0.7`, `top_p = 0.95`, tekrar başı `seed = 42·1000 + tekrar`; `small` (`gemma-4-31b`) ve `medium` (`qwen3.8-flash-next`) için `enable_thinking: false`, `max_tokens: 256`; `large` (`glm-5.3`) için `enable_thinking: true`, `max_tokens: 4096`. (`TR-RouteBench v1` üretiminde katman ayrımını belirginleştirmek için daha yüksek zorluklu sorular hedeflenir.)
  - **B1 ("hep büyük") maliyet asimetrisi ve ek duyarlılık:** Düşünme modu yalnız `large` katmanda açık tutulduğu için B1 çıktı tokenı küçük katmanın ~37×'ine (`P95 = 140.283 ms`, ayrıca Koşu 2'de `21` adet `503`/`429` hatası) çıkmaktadır; bu durum tek başına B1 referansıyla `≥ %40` maliyet düşüşü karşılaştırmasını kolaylaştırabileceğinden, RQ1 raporunda **B1 (düşünme açık, birincil)** yanında **B1 (düşünme kapalı, ikincil duyarlılık)** referansı ve asimetri notu birlikte sunulur.
- **Oracle etiketi:** Yeterli olan **en ucuz** katmandır (sıralı etiket).
- Hiçbir katman yeterli değilse soru **"çözülemez"** işaretlenir (yönlendirici eğitiminden çıkarılır, test raporunda ayrı gösterilir).
- Küçük katmanın yeterli olup orta katmanın yeterli olmadığı örnekler **"monoton olmayan"** olarak ayrı işaretlenir.

## 2b. Sayısal Puanlama Kuralı (Faz 1 Testi Öncesi Sabit)
- `parse_turkish_number` (`src/sayzek/scoring/metrics.py`), yanıt içi ara adımlardan değil sonuçtan puanlamak için **son geçerli sayısal belirteci** seçer; bozuk gruplamalı/yapışık sayıları (`103575.395.879,50`, `2.2.4400`) geçersiz sayarak atlar.
- Türkçe metin varsayımı gereği `[1-9]\d{0,2}(?:\.\d{3})+` kalıbı binlik ayırıcı kabul edilir (`0.xxx` ondalık kalır); bu seçimin ödünleşimi olarak İngilizce üç ondalıklı değerler (`2.125`, `1.500`) binlik olarak ayrıştırılır ve istemlerde virgüllü ondalık (`2,125`) / ayırıcısız çıktı esas alınır. Bu kural test kümesi koşulmadan önce sabitlenmiştir.

## 3. Görev Karışımı (Trafik Ağırlıkları — Karar 2026-12-03, K2: `5B` Sabit)
*(Proje sahibi kararı `K2` uyarınca `5B` orantılı ağırlıklar `TR-RouteBench v1` hedef boyutlarına göre sabitlenmiştir.)*

| Görev Paketi | TR-RouteBench Hedef Boyut | İlan Edilen Trafik Ağırlığı (`5B` / K2) |
| :--- | :---: | :--- |
| Belgeden bilgi çıkarma | 250 | **`%22,7`** (`250 / 1100`) |
| Çok kaynaklı karşılaştırma | 200 | **`%18,2`** (`200 / 1100`) |
| Sayısal akıl yürütme | 200 | **`%18,2`** (`200 / 1100`) |
| Basit sohbet / sınıflandırma | 150 | **`%13,6`** (`150 / 1100`) |
| Çok adımlı ajan görevi (RQ4) | 100 | **`%9,1`** (`100 / 1100`) |
| Alan paketi *(eski "Mentor alan paketi")* | 200 | **`%18,2`** (`200 / 1100`) |
| **Toplam** | **1.100** | **`%100,0`** |

## 4. Güç Analizi (Faz 0.15)
*(Ölçüm aracı: `scripts/power_and_budget.py`, `src/sayzek/stats/power.py` · sonuç: `runs/power-budget/power_budget_summary.json`)*

- **Hedef güç:** `%80` (tek yönlü tip-I hata `α = 0,05`, `δ_max = 3` puan marjını test etmek için; minimum taban `400` öğe).
- **Koşu 1 (düşünme kapalı, `collect-20261202-134026-e6be71e6`, `n = 100`):**
  - B0/B1 ikili uyuşmazlık oranı: `0,230` (`21` yalnız küçük, `2` yalnız büyük) · eşleştirilmiş fark SD: `41,98` puan.
  - Gereken test boyutu: ikili `1.580` · sürekli `1.211` → `diff_plus_ci` (düşünme kapalı `glm-5.3` bozuk olduğu için referans alınmaz).
- **Koşu 2 (büyük katman thinking açık, `collect-20261202-185839-b8ebd59f`, `n = 81` tam öğe):**
  - B0/B1 ikili uyuşmazlık oranı: `0,086` (`3` yalnız küçük, `4` yalnız büyük) · eşleştirilmiş fark SD: `22,97` puan.
  - Gereken test boyutu: ikili `594` · sürekli `363` (önerilen taban `594`, planlanan `1.100 × %40 = 440`).
- **Yedek kural:** Test kümesi `594` öğeye büyütülemezse (planlanan `440` kalırsa) veya EVREN katman seçimi değişirse RQ1 non-inferiority yerine `fark + GA` olarak raporlanır ve iddia daraltılır (`δ_max` asla güç analizine göre genişletilmez).

## 4b. Şablon Kümelenmesi (DEFF) Örneklem Boyutu ve Bütçe Kararı (Karar 2026-12-03 — K3)
*(Proje sahibi kararı `K3`, 2026-12-03. Nihai ön kayıt git etiketi `prereg-v0-<YYYY-MM-DD>` Aşama 6'da atılacaktır.)*

- **Kararlı kural (K3):**
  1. **Test boyutu ölçekleme kuralı:** Nihai test boyutu, Faz 1 `val` kümesinde yeniden ölçülen `ICC` ile `max(ICC_val, 0.25)` kullanılarak hesaplanır (`DEFF = 1 + (m - 1)·ICC`, burada `m` bağlı bileşen başına ortalama öğe sayısıdır).
  2. **Paket bazında hedef küme boyutu (`m`):** Altın cevabı koddan hesaplanan paketlerde (ör. sayısal akıl yürütme) hedef **`m = 8`**; elle etiketlenen paketlerde (ör. bilgi çıkarma, sınıflandırma) hedef **`m = 4`** olarak benimsenir.
- **Değerlendirme uyumu:** Nihai RQ1 karşılaştırmalarında bağlı bileşen düzeyinde blok bootstrap (`paired_bootstrap_ci(..., cluster_ids=...)`, `src/sayzek/stats/tests.py`) kullanılır.
- **Koşu 2 (`collect-20261202-185839-b8ebd59f`, `n = 81`, thinking açık) tabanlı duyarlılık tablosu (`scripts/power_and_budget.py`):**

| ICC | `m` | DEFF | Gerekli Test `n` | Toplam Veri (`Test %40`) | Oracle Çağrı (`×3×3`) | Bileşen / Paket (`6` paket) | EVREN Gün (`10M/gün`) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.05 | 3 | 1.10 | 654 | 1,635 | 14,715 | 91 | 0.242 |
| 0.05 | 4 | 1.15 | 683 | 1,708 | 15,372 | 72 | 0.253 |
| 0.05 | 6 | 1.25 | 743 | 1,858 | 16,722 | 52 | 0.275 |
| 0.05 | 8 | 1.35 | 802 | 2,005 | 18,045 | 42 | 0.297 |
| 0.15 | 3 | 1.30 | 772 | 1,930 | 17,370 | 108 | 0.286 |
| 0.15 | 4 | 1.45 | 861 | 2,153 | 19,377 | 90 | 0.319 |
| 0.15 | 6 | 1.75 | 1,039 | 2,598 | 23,382 | 73 | 0.384 |
| 0.15 | 8 | 2.05 | 1,218 | 3,045 | 27,405 | 64 | 0.451 |
| 0.25 | 3 | 1.50 | 891 | 2,228 | 20,052 | 124 | 0.330 |
| 0.25 | 4 | 1.75 | 1,039 | 2,598 | 23,382 | 109 | 0.384 |
| 0.25 | 6 | 2.25 | 1,336 | 3,340 | 30,060 | 93 | 0.494 |
| 0.25 | 8 | 2.75 | 1,633 | 4,083 | 36,747 | 86 | 0.604 |

*\*Not: Toplam veri `ceil(Gerekli Test n / 0.40)`, oracle çağrı sayısı `Toplam Veri × 3 katman × 3 tekrar`, paket başına bağımsız bileşen sayısı `ceil(Toplam Veri / (6 paket × m))` eşitliğiyle; EVREN gün sayısı ise Koşu 2 pilotta ölçülen katman başına ortalama tokenlarla (`small: 100.26/4.55`, `medium: 104.22/4.67`, `large: 109.88/169.69` girdi/çıktı token) günlük `10M` token kotasına oranlanarak hesaplanmıştır.*

- **Karar gerekçesi (Kapasite vs. Emek Ödünleşimi):** Pilot token ortalamalarına göre EVREN `10M/gün` token kotası bağlayıcı değildir (`m = 8, ICC = 0,25` için bile `~0,604` gün); ancak pilot soruları ve yanıtları kısa olduğu için bu süre bir **alt sınırdır** (`TR-RouteBench v1` metin parçalı çıkarım ve daha zor sorularda girdi/çıktı tokenı birkaç kat artabilir). Asıl bağlayıcı kısıtlar: **(1)** büyük katmanda `503`/`429` kapasite ve yeniden deneme kayıpları (Koşu 2 pilotta `~%8`, `21` hata) ile **(2)** iki ters bileşene ayrılan insan emeğidir: küçük `m` API çağrı yükünü azaltıp daha az toplam öğenin altın cevabını doğrulatır (`m = 3` → `2.228` vs `m = 8` → `4.083` öğe), buna karşılık paket başına daha fazla bağımsız şablon/bileşen yazdırır (`m = 3` → `124` vs `m = 8` → `86` bileşen/paket). Altın cevabı koddan hesaplanan paketlerde (sayısal) öğe başı doğrulama ucuz olduğundan `m = 8`, elle etiketlenen paketlerde (çıkarım, sınıflandırma) öğe başı doğrulama yükünü sınırlamak için `m = 4` seçilerek bu ödünleşim paket türüne göre dengelenmiştir.

## 5. Hesaplama Bütçesi Tahmini ve Durdurma Kuralı (Faz 0.15)
- **Oracle tahmini çağrı sayısı:** `1.100 × 3 katman × 3 tekrar = 9.900` çağrı.
- **EVREN token ve kredi tahmini (`configs/models.yaml`, 10M token/gün kotası):**
  - **Düşünme kapalı profili (`134026`, `n = 100`):** `~1.059.300` girdi + `~59.730` çıktı = **`1.119.030` toplam token** (`~2,81 CR` off-peak, `~5,62 CR` hafta içi 09:00–18:00 ×2; günlük `10M` kotanın `%11,2`'si).
  - **Büyük katman thinking açık profili (`185839`, `n = 81`):** `~1.037.382` girdi + `~590.388` çıktı = **`1.627.770` toplam token** (`~11,60 CR` off-peak, `~23,20 CR` peak ×2; günlük `10M` kotanın `%16,3`'ü).
  - **GPU-saniye karşılığı (Onaylı 4A):** EVREN API GPU-saniye raporlamaz; bu görünüm Kaggle 2× T4 (vLLM) üzerinde ayrı profilleme/doğrulama koşusuyla ölçülüp ayrı raporlanır (`PREREG.md` §1).
- **Koşu başı bütçe sınırı ve durdurma kuralı:**
  1. Tüm büyük oracle toplama koşuları hafta içi `09:00–18:00` (Europe/Istanbul) **dışında** (off-peak `1×` tarife) çalıştırılır.
  2. Koşu başı üst sınır (`1,2×` güvenlik payı): thinking açık oracle koşusu için **`1.953.324` toplam token** veya **`13,92 CR`** (düşünme kapalı için `1.342.836` token / `3,37 CR`). Aşımında koşu durdurulur (`daily_budget_usd` / kredi tavanı) ve küme boyutu küçültülür.
  3. `routed_model` değişirse (`RevisionDriftError`, Sert Kapı 8) veya ardışık üstel geri çekilme sonrası `503 upstream_overloaded` oranı `%20`'yi aşarsa toplama durdurulup kapasite/alternatif model incelenir.

## 6. Bağımsız Morfoloji Değerlendirme Protokolü (Faz 0.12 / ADR-009 — Karar 2026-12-03, K5)
- **Bağımsız değerlendiriciler:** İki bağımsız değerlendirici, tüm dosya ve çıktılarda yalnızca anonim kodlarıyla (**`D1`**, **`D2`**) yer alır; gerçek isim hiçbir dosyaya yazılmaz. Kurallar: yapay zekâ kullanılmaz, repoya bakılmaz, birbirleriyle konuşulmaz.
- **Görev A (Üretim — `D1`, `D2`):** Her değerlendirici `60` cümle çifti yazar (`20` `ayni_anlam` + `40` `tuzak`); kategoriler `{yeniden_ifade, yazim_farki, olumsuzluk, kisi, zaman_kip, yeterlilik_izin, soru, diger}` kümesini kapsar ve `soru` çiftlerinin yarısı `?` işareti olmadan yazılır.
- **Görev B (Kör Çapraz Etiketleme):** `D1` ve `D2` birbirlerinin çiftlerini karıştırılmış sırada, `tur`/`kategori`/`not` gizlenmiş ve `cumle_1`/`cumle_2` sırası rastgele değiştirilmiş olarak kör etiketler (`evet` / `hayir` / `emin_degilim`). `evet`/`hayir` üzerinde Cohen `κ`, ham uyum oranı, kategori bazında uyum ve `emin_degilim` sayısı raporlanır.
- **Birincil değerlendirme kuralı (K5):** Birincil `0.12` (ADR-009) değerlendirmesi yalnızca üretici ile kör etiketleyicinin uyuştuğu çiftler üzerinde (%30 `dev` / %70 salt okunur `test` tabakalı bölünmesi ve SHA-256 sabitlemesiyle) yürütülür; uyuşmayan çiftler birincil ölçümden dışarıda bırakılır ve yalnızca sayı/kategori olarak ayrı tabloda raporlanır. Analizör kodları yalnızca `dev` üzerinde ayarlanır, `test` her yapılandırma için **bir kez** koşulur (Sert Kapı 6).
