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
- **Önbellek ek yük bütçesi (`0.8` / `ADR-003`, Kabul Edildi `2026-12-03`):** EVREN `qwen3-embedding-8b` üzerinde (`ağ dahil`, `500` ölçüm) `pipeline` (normalleştirme + embedding) `P95 = 486,2 ms × 1,5` kuralıyla **`730 ms`** ek yük bütçesi sabitlenmiştir (aşımında regresyon sayılır).
- **Onay etiketi (`Karar K1–K9`, `2026-12-03`):** Nihai Faz 0 ön kayıt kilidi **`prereg-v0-2026-12-03`** (`K1–K9`, `ADR-003` `730 ms` bütçesi, `ADR-004` kabul, `ADR-009` `lightweight_rule` kararlarıyla; eski `prereg-v0-draft-2026-12-02` taslak etiketi tarihsel kayıt olarak durur).

## 2. Oracle Etiketleme Kuralı ve Örnekleme Ayarı (Sabit — Onaylı 2A & 3A)
- TR-RouteBench'teki her soru, değerlendirilen her model katmanına (küçük, orta, büyük) **3 kez** sorulur.
- **Görev türüne göre doğruluk eşiği (3A):** İkili puanlayıcılarda (`numeric`, `label`) **`skor == 100`**, kısmi/sürekli puanlayıcılarda (`em_f1`, ADR-010 `rubric`) **`skor ≥ 80`** (`src/sayzek/scoring/oracle.py`).
- Bir katman en az **2/3** doğru cevap verirse o soruda **"yeterli"** sayılır.
- **Oracle örnekleme ve düşünme ayarı (Karar K4 — 2026-12-03, `2A` korunur):** `temperature = 0.7`, `top_p = 0.95`, tekrar başı `seed = 42·1000 + tekrar`; `small` (`gemma-4-31b`) ve `medium` (`qwen3.8-flash-next`) için `enable_thinking: false`, `max_tokens: 256`; `large` (`glm-5.3`) için `enable_thinking: true`, `max_tokens: 4096`. (`TR-RouteBench v1` üretiminde katman ayrımını belirginleştirmek için daha yüksek zorluklu sorular hedeflenir.)
  - **B1 ("hep büyük") maliyet asimetrisi ve ek duyarlılık:** Düşünme modu yalnız `large` katmanda açık tutulduğu için B1 çıktı tokenı küçük katmanın ~37×'ine (`P95 = 140.283 ms`, ayrıca Koşu 2'de `21` adet `503`/`429` hatası) çıkmaktadır; bu durum tek başına B1 referansıyla `≥ %40` maliyet düşüşü karşılaştırmasını kolaylaştırabileceğinden, RQ1 raporunda **B1 (düşünme açık, birincil)** yanında **B1 (düşünme kapalı, ikincil duyarlılık)** referansı ve asimetri notu birlikte sunulur.
  - **Orta katman değişikliği (12. karar, Seçenek A — `2026-12-24`):** RQ1'de `medium` katmanı `qwen3.8-flash-next` yerine **düşünen `gemma-4-31b`**'dir (`enable_thinking: true`, `max_tokens: 4096`); `small`, `large`, örnekleme ayarları, §1 ölçütleri, `δ_max` ve ağırlıklar aynıdır. Gerekçe: `train+val` ölçümünde büyük modelin üstünlüğü düşünme kipinden geliyordu ve düşünen küçük model ondan `%92` ucuzdu (`docs/reports/olcumler/2026-12-23-1.3-dusunme-kipi/README.md`). Değişiklik `train+val` sonuçları görüldükten sonra, **test bölümü açılmadan** ve yeni katmanlarla politika sonuçları hesaplanmadan yazılmıştır. Ek okuma kuralı: bir yönlendirici ancak "hep orta"dan ucuzsa ve ona göre kaybı `3` puanı aşmıyorsa işe yarıyor sayılır. Kurallar: `docs/superpowers/specs/2026-12-23-middle-tier-design.md`. Eski katmanlarla çıkan tablolar "önceki katman tanımı" olarak yayımda kalır; RQ4 pilotu eski katmanları kullanır.
- **Oracle etiketi:** Yeterli olan **en ucuz** katmandır (sıralı etiket).
- Hiçbir katman yeterli değilse soru **"çözülemez"** işaretlenir (yönlendirici eğitiminden çıkarılır, test raporunda ayrı gösterilir).
- Küçük katmanın yeterli olup orta katmanın yeterli olmadığı örnekler **"monoton olmayan"** olarak ayrı işaretlenir.

## 2b. Sayısal Puanlama Kuralı (Faz 1 Testi Öncesi Sabit)
- `parse_turkish_number` (`src/sayzek/scoring/metrics.py`), yanıt içi ara adımlardan değil sonuçtan puanlamak için **son geçerli sayısal belirteci** seçer; bozuk gruplamalı/yapışık sayıları (`103575.395.879,50`, `2.2.4400`) geçersiz sayarak atlar.
- Türkçe metin varsayımı gereği `[1-9]\d{0,2}(?:\.\d{3})+` kalıbı binlik ayırıcı kabul edilir (`0.xxx` ondalık kalır); bu seçimin ödünleşimi olarak İngilizce üç ondalıklı değerler (`2.125`, `1.500`) binlik olarak ayrıştırılır ve istemlerde virgüllü ondalık (`2,125`) / ayırıcısız çıktı esas alınır. Bu kural test kümesi koşulmadan önce sabitlenmiştir.

## 2c. Sınıflandırma Etiket Puanlama Kuralı (Faz 1 Testi Öncesi Sabit — Karar 2026-12-10)
- Etiket, Türkçe normalleştirme ve noktalama temizliğinden sonra seçeneklerden biriyle birebir eşleşmelidir. İstemde numaralı `Seçenekler: 1) A  2) B …` satırı varsa (`TR-RouteBench v1_draft3+`), yanıtın **yalnızca** bir seçenek numarasından (`2`, `2)`) ya da numara ile **o numaranın kendi etiketinden** (`2) B`, `**2) B**`, `2. B`) oluştuğu durumda yanıt o seçenek sayılır; numara ile etiket uyuşmazsa (`1) B`), numara aralık dışındaysa ya da yanıtta başka sözcük varsa (`Cevap: 2`, `2) B çünkü …`) puan `0`'dır (`exact_label_score`, `SCORER_VERSION v1.4`).
- **Gerekçe ve kayıt:** Numaralı seçenek biçimi `v1_draft3` ile (Kart F) eklendi ve `medium` katman (`qwen3.8-flash-next`) `888` `train+val` yanıtın `506`'sında seçeneği numarasıyla yazdı (`438` `N) etiket`, `68` yalnız numara); `540` önekli yanıtın tamamında numara etiketle uyuşuyordu. Katı eşleşme bu nedenle sınıflandırma becerisini değil biçim yankısını ölçüyordu. Kural proje sahibinin `2026-12-10` kararıyla (Seçenek A), **hiçbir test koşusundan önce**, tüm katmanlara ve bölünmelere eşit uygulanır. Kural `train+val` yanıt **biçimleri** incelenerek tanımlandığı için sonuç görüldükten sonra yapılmış bir değişikliktir; bu nedenle en dar biçimde tutuldu (uyuşmayan numara ve ek sözcük kabul edilmez) ve hiçbir eşik, ağırlık ya da `δ_max` değiştirilmedi. Ayrıntı: `docs/reports/olcumler/2026-12-08-1.3-oracle-etiketleri/README.md` §10.

## 3. Görev Karışımı (Trafik Ağırlıkları — Karar 2026-12-03, K2 + K6)
*(Proje sahibi kararı `K2` uyarınca `5B` orantılı ağırlıklar korunur; `K6` (2026-12-03) ile alan paketi kapsamdan çıkarılmış ve kalan 5 paketin ağırlıkları yeniden normalize edilmiştir. Tablodaki boyutlar oransal taban plandır; nihai mutlak boyut §4b `K3` kuralıyla belirlenir.)*

| Görev Paketi | TR-RouteBench Hedef Boyut | İlan Edilen Trafik Ağırlığı (`5B` / K2) |
| :--- | :---: | :--- |
| Belgeden bilgi çıkarma | 250 | **`%27,8`** (`250 / 900`) |
| Çok kaynaklı karşılaştırma | 200 | **`%22,2`** (`200 / 900`) |
| Sayısal akıl yürütme | 200 | **`%22,2`** (`200 / 900`) |
| Basit sohbet / sınıflandırma | 150 | **`%16,7`** (`150 / 900`) |
| Çok adımlı ajan görevi (RQ4) | 100 | **`%11,1`** (`100 / 900`) |
| **Toplam** | **900** | **`%100,0`** |

*Çıkarılan paket: "Alan paketi" (eski "Mentor alan paketi", 200 soru). Gerekçe (K6): kurumsal alan verisinin kaynağı mentor devriyle ortadan kalktı; sentetik bir alan paketi ek 200 soruluk emek gerektirir ve RQ1–RQ4'ten hiçbirini tek başına sınamaz. Güç analizi paket sayısından bağımsız olduğu için gerekli test boyutu değişmez.*

## 4. Güç Analizi (Faz 0.15)
*(Ölçüm aracı: `scripts/power_and_budget.py`, `src/sayzek/stats/power.py` · sonuç: `runs/power-budget/power_budget_summary.json`)*

- **Hedef güç:** `%80` (tek yönlü tip-I hata `α = 0,05`, `δ_max = 3` puan marjını test etmek için; minimum taban `400` öğe).
- **Koşu 1 (düşünme kapalı, `collect-20261202-134026-e6be71e6`, `n = 100`):**
  - B0/B1 ikili uyuşmazlık oranı: `0,230` (`21` yalnız küçük, `2` yalnız büyük) · eşleştirilmiş fark SD: `41,98` puan.
  - Gereken test boyutu: ikili `1.580` · sürekli `1.211` → `diff_plus_ci` (düşünme kapalı `glm-5.3` bozuk olduğu için referans alınmaz).
- **Koşu 2 (büyük katman thinking açık, `collect-20261202-185839-b8ebd59f`, `n = 81` tam öğe):**
  - B0/B1 ikili uyuşmazlık oranı: `0,086` (`3` yalnız küçük, `4` yalnız büyük) · eşleştirilmiş fark SD: `22,97` puan.
  - Gereken test boyutu: ikili `594` · sürekli `363` (önerilen taban `594`; oransal taban plan `900 × %40 = 360`, nihai boyut §4b `K3` ile).
- **Yedek kural:** Test kümesi `594` öğeye (ve `K3` DEFF düzeltmesiyle gereken boyuta) büyütülemezse veya EVREN katman seçimi değişirse RQ1 non-inferiority yerine `fark + GA` olarak raporlanır ve iddia daraltılır (`δ_max` asla güç analizine göre genişletilmez).

## 4b. Şablon Kümelenmesi (DEFF) Örneklem Boyutu ve Bütçe Kararı (Karar 2026-12-03 — K3)
*(Proje sahibi kararı `K3`, 2026-12-03; nihai kilit: `prereg-v0-2026-12-03`.)*

- **Kararlı kural (K3):**
  1. **Test boyutu ölçekleme kuralı:** Nihai test boyutu, Faz 1 `val` kümesinde yeniden ölçülen `ICC` ile `max(ICC_val, 0.25)` kullanılarak hesaplanır (`DEFF = 1 + (m - 1)·ICC`, burada `m` bağlı bileşen başına ortalama öğe sayısıdır).
  2. **Paket bazında hedef küme boyutu (`m`):** Altın cevabı koddan hesaplanan paketlerde (ör. sayısal akıl yürütme) hedef **`m = 8`**; elle etiketlenen paketlerde (ör. bilgi çıkarma, sınıflandırma) hedef **`m = 4`** olarak benimsenir.
- **Değerlendirme uyumu:** Nihai RQ1 karşılaştırmalarında bağlı bileşen düzeyinde blok bootstrap (`paired_bootstrap_ci(..., cluster_ids=...)`, `src/sayzek/stats/tests.py`) kullanılır.
- **Koşu 2 (`collect-20261202-185839-b8ebd59f`, `n = 81`, thinking açık) tabanlı duyarlılık tablosu (`scripts/power_and_budget.py`):**

| ICC | `m` | DEFF | Gerekli Test `n` | Toplam Veri (`Test %40`) | Oracle Çağrı (`×3×3`) | Bileşen / Paket (`5` paket) | EVREN Gün (`10M/gün`) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.05 | 3 | 1.10 | 654 | 1,635 | 14,715 | 109 | 0.242 |
| 0.05 | 4 | 1.15 | 683 | 1,708 | 15,372 | 86 | 0.253 |
| 0.05 | 6 | 1.25 | 743 | 1,858 | 16,722 | 62 | 0.275 |
| 0.05 | 8 | 1.35 | 802 | 2,005 | 18,045 | 51 | 0.297 |
| 0.15 | 3 | 1.30 | 772 | 1,930 | 17,370 | 129 | 0.286 |
| 0.15 | 4 | 1.45 | 861 | 2,153 | 19,377 | 108 | 0.319 |
| 0.15 | 6 | 1.75 | 1,039 | 2,598 | 23,382 | 87 | 0.384 |
| 0.15 | 8 | 2.05 | 1,218 | 3,045 | 27,405 | 77 | 0.451 |
| 0.25 | 3 | 1.50 | 891 | 2,228 | 20,052 | 149 | 0.330 |
| 0.25 | 4 | 1.75 | 1,039 | 2,598 | 23,382 | 130 | 0.384 |
| 0.25 | 6 | 2.25 | 1,336 | 3,340 | 30,060 | 112 | 0.494 |
| 0.25 | 8 | 2.75 | 1,633 | 4,083 | 36,747 | 103 | 0.604 |

*\*Not: Toplam veri `ceil(Gerekli Test n / 0.40)`, oracle çağrı sayısı `Toplam Veri × 3 katman × 3 tekrar`, paket başına bağımsız bileşen sayısı `ceil(Toplam Veri / (5 paket × m))` (`K6`; eski 6 paketlik tablo `git` geçmişindedir) eşitliğiyle; EVREN gün sayısı ise Koşu 2 pilotta ölçülen katman başına ortalama tokenlarla (`small: 100.26/4.55`, `medium: 104.22/4.67`, `large: 109.88/169.69` girdi/çıktı token) günlük `10M` token kotasına oranlanarak hesaplanmıştır.*

- **Karar gerekçesi (Kapasite vs. Emek Ödünleşimi):** Pilot token ortalamalarına göre EVREN `10M/gün` token kotası bağlayıcı değildir (`m = 8, ICC = 0,25` için bile `~0,604` gün); ancak pilot soruları ve yanıtları kısa olduğu için bu süre bir **alt sınırdır** (`TR-RouteBench v1` metin parçalı çıkarım ve daha zor sorularda girdi/çıktı tokenı birkaç kat artabilir). Asıl bağlayıcı kısıtlar: **(1)** büyük katmanda `503`/`429` kapasite ve yeniden deneme kayıpları (Koşu 2 pilotta `~%8`, `21` hata) ile **(2)** iki ters bileşene ayrılan insan emeğidir: küçük `m` API çağrı yükünü azaltıp daha az toplam öğenin altın cevabını doğrulatır (`m = 3` → `2.228` vs `m = 8` → `4.083` öğe), buna karşılık paket başına daha fazla bağımsız şablon/bileşen yazdırır (`m = 3` → `149` vs `m = 8` → `103` bileşen/paket, 5 paket). Altın cevabı koddan hesaplanan paketlerde (sayısal) öğe başı doğrulama ucuz olduğundan `m = 8`, elle etiketlenen paketlerde (çıkarım, sınıflandırma) öğe başı doğrulama yükünü sınırlamak için `m = 4` seçilerek bu ödünleşim paket türüne göre dengelenmiştir.
- **`K3` karma tasarımının karşılığı (Koşu 2, `K2+K6` ağırlıkları):** Sayısal pakette `m = 8`, diğer dört pakette `m = 4` → öğe ağırlıklı ortalama küme boyutu `m̄ = 4,89`.

| ICC | DEFF | Gerekli Test `n` | Toplam Veri | Oracle Çağrı | Bileşen: çıkarım / karşılaştırma / sayısal / sohbet / ajan | Toplam Bileşen |
| ---: | ---: | ---: | ---: | ---: | :--- | ---: |
| 0.15 | 1.58 | 941 | 2,353 | 21,177 | 164 / 131 / 66 / 99 / 66 | 526 |
| 0.25 | 1.97 | 1,172 | 2,930 | 26,370 | 204 / 163 / 82 / 123 / 82 | 654 |

  *Hesap: `DEFF = 1 + (m̄ − 1)·ICC`, `m̄ = Σ (paket ağırlığı × m)`; paket bileşeni `ceil(Toplam Veri × ağırlık / m)`. `K3` kuralı `max(ICC_val, 0,25)` olduğundan planlama satırı `ICC = 0,25`'tir: **~2.930 öğe, ~654 bağımsız şablon/bileşen, ~26.370 oracle çağrısı.** Tüm paketlerde `m = 8` seçilseydi aynı güç `4.083` öğe ve `515` bileşenle sağlanırdı; `K3` karma tasarımı ~1.150 daha az öğe doğrulatıp ~140 daha fazla şablon yazdırır.*

## 4c. `ICC_val` Ölçüm ve Nihai Test Boyutu Hesap Kuralı (Faz 1.1 — `2026-12-03`, `val` verisi üretilmeden önce)
*(Uygulama: `src/sayzek/sim/sizing.py` → `final_test_size_from_val`, `src/sayzek/stats/power.py` → `anova_icc`; altın testler `tests/unit/test_final_test_size.py`.)*

§4b `K3` kuralı hangi büyüklüğün ve hangi tahmincinin kullanılacağını belirtmiyordu. Aşağıdaki ayrıntılar **hiçbir `val` veya test sonucu görülmeden** sabitlenmiştir ve sonuçlara bakılarak değiştirilemez:

1. **Küme:** Bağlı bileşen — ortak `template_id` veya `source_group_id` ile (geçişli) bağlanan öğeler; 50/10/40 bölünmesinin birimiyle aynıdır (`connected_component_ids`).
2. **Ölçülen büyüklük:** Öğe başına eşleştirilmiş fark `d = puan_küçük − puan_büyük` (0–100 puan; tekrarlı oracle çağrılarında güç analiziyle aynı biçimde ilk tekrar). Güç analizi bu farkın varyansına dayandığı için ICC da bu fark üzerinden ölçülür.
3. **Tahminci:** Tek yönlü rastgele etkiler ANOVA `ICC(1)`, eşit olmayan küme boyutları için `n0` düzeltmesiyle: `ICC = (MSB − MSW) / (MSB + (n0 − 1)·MSW)`, `n0 = (N − Σnᵢ²/N)/(k − 1)`. Negatif tahmin `0`'a kırpılır.
4. **Kullanılan değer:** `ICC_kullanılan = max(ICC_val, 0,25)`; `m̄` = `val` kümesindeki öğe sayısı / bileşen sayısı (planlamadaki hedef `m̄ = 4,89` değil, gerçekleşen değer).
5. **Nihai test boyutu:** `paired_non_inferiority_power` (`δ_max = 3`, `α = 0,05`, güç `%80`, taban `400`) `val` puanlarından uyuşmazlık oranı ve eşleştirilmiş fark SD'sini alır, `DEFF = 1 + (m̄ − 1)·ICC_kullanılan` ile ölçekler; ikili ve sürekli hesaplardan büyüğü alınır. Toplam veri `= ⌈test / 0,40⌉`.
6. **Üretim hedefi ile ilişki:** 1.2 veri üretimi §4b planlama satırıyla (`ICC = 0,25` → ~2.930 öğe) başlar. Hesaplanan boyut bunu aşarsa test kümesi dondurulmadan önce yeni bileşenlerle büyütülür; aşamıyorsa §4 yedek kuralı (`fark + GA`) uygulanır. Sonuç, test kümesi koşulmadan önce tarihli git etiketiyle bu bölüme işlenir.

## 5. Hesaplama Bütçesi Tahmini ve Durdurma Kuralı (Faz 0.15)
- **Oracle tahmini çağrı sayısı:** Oransal taban plan `900 × 3 katman × 3 tekrar = 8.100` çağrı; `K3` planlama satırıyla (`ICC = 0,25`) **`2.930 × 3 × 3 = 26.370`** çağrı. Nihai sayı Faz 1 `ICC_val` ölçümünden sonra §4b kuralıyla sabitlenir.
- **EVREN token ve kredi tahmini (`configs/models.yaml`, tüm API anahtarları toplamı `10M token/gün`, sıfırlama her gün TSİ `03:00`; öğe başı = 3 katman × 3 tekrar toplamı):**
  - **Önbellek ağırlıklı kota (EVREN paneli, 2026-12-03):** EVREN yanıtlarında önbellekten okunan girdi tokenları (`cached_tokens_in`) telemetriye ayrı kaydedilir ve günlük `10M` kotaya **`%3`** ağırlıkla yansır (`uncached_in + 0,03 × cached_in + out`). Tam oracle koşularında fiili önbellek isabet oranı henüz ölçülmediğinden **`TODO(ölçülecek)`** kabul edilir; aşağıdaki tavanlar tutucu biçimde `%0` önbellek isabeti varsayar.
  - **Düşünme kapalı profili (`134026`, `n = 100`):** öğe başı `~1.017` token → 900 öğe: **`915.570`** token (`~2,30 CR` off-peak).
  - **Büyük katman thinking açık profili (`185839`, `n = 81`; birincil, K4):** öğe başı `~1.480` token → 900 öğe: **`1.331.812`** token (`~9,49 CR` off-peak); `K3` planlama boyutu 2.930 öğe: **`~4,34M`** token (`~0,43` gün kota). Pilot yanıtları kısa olduğu için bunlar alt sınırdır.
  - **GPU-saniye karşılığı (Onaylı 4A):** EVREN API GPU-saniye raporlamaz; bu görünüm Kaggle 2× T4 (vLLM) üzerinde ayrı profilleme/doğrulama koşusuyla ölçülüp ayrı raporlanır (`PREREG.md` §1). *(Not: Kaggle 2× T4 EVREN büyük katmanının yedeği değildir; `ADR-004`.)*
- **Koşu başı bütçe sınırı ve durdurma kuralı:**
  1. *(Kaldırıldı: proje sahibi kararı, `2026-12-23`, test koşulmadan önce.)* Koşular her gün ve her saatte yapılabilir. Eski kural büyük oracle toplama koşularını hafta içi `09:00–18:00` dışına alıyordu; yazılı gerekçesi o saatlerdeki `2×` kredi tarifesiydi. Raporlanan maliyet token sayısı ve `configs/models.yaml` liste fiyatıyla hesaplandığı için koşu saatinden etkilenmez.
  2. Koşu başı üst sınır (`per_item_token_cap × N`, `1,2×` güvenlik paylı): thinking açık oracle koşusu için **`N × 1.776` token** (`N = 2.930` için `~5,20M`); düşünme kapalı için `N × 1.221` token (ek olarak sabit `per_run_token_cap` verilirse ikisinden küçüğü geçerlidir). Kredi sınırı aynı oranla ölçeklenir. `run_used ≥ koşu tavanı` olduğunda veya kalan günlük EVREN kotası uçuş içi güvenlik rezervinin (`concurrency × (max_tokens + ortalama girdi tokenı) × 1,2`) altına düştüğünde yeni çağrı başlatılmadan durulur; **TSİ 03:00** kota sıfırlamasından sonra değişmez depo üzerinden kaldığı yerden devam edilir (yarım yanıt veya üzerine yazma yok).
  3. `routed_model` değişirse (`RevisionDriftError`, Sert Kapı 8) koşu iptal edilir. Sunucunun bildirdiği bekleme (`resets_at`/`Retry-After`) `max_total_wait_s`'yi aşıyorsa veya kayan `50` mantıksal çağrılık pencerede retry tükenmesiyle biten `503`/`429` oranı `%20`'yi aşarsa **kapasite devre kesicisi** tüm koşuyu durdurur (`stopped_for_capacity=true`, uçuştakiler tamamlanır); yeniden başlatmada depodan devam edilir.

## 6. Bağımsız Morfoloji Değerlendirme Protokolü (Faz 0.12 / ADR-009 — Karar 2026-12-03, K5)
- **Bağımsız değerlendiriciler:** İki bağımsız değerlendirici, tüm dosya ve çıktılarda yalnızca anonim kodlarıyla (**`D1`**, **`D2`**) yer alır; gerçek isim hiçbir dosyaya yazılmaz. Kurallar: yapay zekâ kullanılmaz, repoya bakılmaz, birbirleriyle konuşulmaz.
- **Görev A (Üretim — `D1`, `D2`):** Her değerlendirici `60` cümle çifti yazar (`20` `ayni_anlam` + `40` `tuzak`); kategoriler `{yeniden_ifade, yazim_farki, olumsuzluk, kisi, zaman_kip, yeterlilik_izin, soru, diger}` kümesini kapsar ve `soru` çiftlerinin yarısı `?` işareti olmadan yazılır.
- **Köken kaydı (K7, `2026-12-03`):** Görev A dosyalarının kökeni (gönderen kodu, SHA-256, beyan) `data/cache_eval/incoming/PROVENANCE.md`'de kaydedilir. Yapay zekâ cümle üretiminde kullanılmaz; yalnızca biçimlendirme amaçlı kullanım beyan edilerek kayda geçirilir. İçe aktarımda ham dosyalar düzeltilmez; mekanik düzeltmeler türev dosyada satır bazında işaretlenir.
- **Görev B (Kör Çapraz Etiketleme):** `D1` ve `D2` birbirlerinin çiftlerini karıştırılmış sırada, `tur`/`kategori`/`not` gizlenmiş ve `cumle_1`/`cumle_2` sırası rastgele değiştirilmiş olarak kör etiketler (`evet` / `hayir` / `emin_degilim`). `evet`/`hayir` üzerinde Cohen `κ`, ham uyum oranı, kategori bazında uyum ve `emin_degilim` sayısı raporlanır.
- **Birincil değerlendirme kuralı (K5):** Birincil `0.12` (ADR-009) değerlendirmesi yalnızca üretici ile kör etiketleyicinin uyuştuğu çiftler üzerinde (%30 `dev` / %70 salt okunur `test` tabakalı bölünmesi ve SHA-256 sabitlemesiyle) yürütülür; uyuşmayan çiftler birincil ölçümden dışarıda bırakılır ve yalnızca sayı/kategori olarak ayrı tabloda raporlanır. Analizör kodları yalnızca `dev` üzerinde ayarlanır, `test` her yapılandırma için **bir kez** koşulur (Sert Kapı 6).
- **Görev B uygulama ayrıntıları (Aşama 3, `2026-12-03`):** Araç `scripts/cache_eval.py`, yapılandırma `configs/cache_eval.yaml`.
  - **Körleme:** Tohum `blind_seed = 4212`. Her etiketleyicinin sayfasında diğer değerlendiricinin `60` çifti karıştırılır; her çiftte cümle sırası `0,5` olasılıkla değiştirilir. Gizli anahtar (`sira → pair_id`, `swapped`) `data/cache_eval/blind/key_v1.jsonl`'de tutulur; anahtar bir kez üretildikten sonra `--force` olmadan yeniden üretilmez. Sayfada yalnızca `sira`, iki cümle, `etiket` ve `not` sütunları bulunur.
  - **Girdi kaydı:** İçe aktarılan çiftler `data/cache_eval/pairs_v1.jsonl` (SHA-256 `79bc786f258931f8a12bb2675277d2854c3460472451c213e8858de6b9230454`); kör sayfa ve anahtar özetleri `data/cache_eval/blind/SHA256SUMS`'ta.
  - **Etiket eşlemesi:** `evet` ↔ `ayni_anlam`, `hayir` ↔ `tuzak`. `emin_degilim` uyum ve κ hesabına girmez, sayısı ayrıca raporlanır; boş etiket eksik sayılır ve tahmin edilmez.
  - **Bölünme:** Yalnızca yazar–etiketleyici uyuşan çiftler, `yazar × kategori` tabakalarında `split_seed = 4213` ile %30 `dev` (tabaka başına `⌊0,3·n + 0,5⌋`) / %70 `test` olarak bölünür. `data/cache_eval/test/pairs.jsonl` salt okunurdur; araç var olan dosyanın üzerine yazmaz. Uyuşmayan ve `emin_degilim` çiftler `data/cache_eval/excluded.jsonl`'e yazılır ve yalnızca sayı/kategori olarak raporlanır.
  - **Örnek örtüşmesi duyarlılığı:** Rehber/mesaj örnekleriyle örtüşen çiftler (`ornek_ortusmesi`, `D2`: `15, 21, 29, 37, 53`) veri kümesinde kalır; uyum ve `0.12` sonuçları bu çiftler **dahil** (birincil) ve **hariç** (duyarlılık) olarak iki kez raporlanır.
  - **Dondurulmuş özetler** (bölünme koşulunca araç tarafından doldurulur):
<!-- cache-eval-hashes:start -->
- `dev/pairs.jsonl`: `49ffd2bdf1b24a16e21266df2596ce398cfeee8fdfed7fca4b466c0a9e962bd8`
- `excluded.jsonl`: `09a5076b304e40fd9780af35a2465267ec2eac974dd1f12112dbbe1efedd05c9`
- `test/pairs.jsonl`: `c55f24bb76b372959e53eb4038396b5911f4dcf292610049022a5689a11f97dd`
<!-- cache-eval-hashes:end -->
- **Aşama 4 — Analizör ölçümü ve karar kuralı (teste dokunulmadan sabitlendi, `2026-12-03`):**
  - **Araç:** `scripts/morph_eval.py`; imza sürümü `v2` (`scripts/bench_morph_analyzers.py`). Dev ayarı yalnızca `dev/pairs.jsonl` (`31` çift) üzerinde yapıldı ve şu genel özellikleri ekledi: iyelik eki, zamir kişisi ve hâli, `-sIz` yokluk eki, olumsuzluk sayısı, kişi ekli olumsuz çekim ve olumsuz emir, bitişik yazılmış soru eki. Dev kayıtları `data/cache_eval/reports/morph_dev_v1.{json,md}` dosyalarında.
  - **Yapılandırmalar:** `lightweight_rule`, `zeyrek` (`0.2.0`) ve `zemberek-python` (`0.2.3`); her biri test kümesinde **bir kez** koşulur. Araç, test dosyasının özeti yukarıdaki kayıtla tutmazsa ya da test raporu zaten varsa çalışmayı reddeder. Deasciifier kolu kapsam dışıdır: projede bir uygulaması yok ve yeni bağımlılık gerektirir (`IDEAS.md`).
  - **Uç noktalar:**
    - **Birincil:** `tuzak` çiftlerinde yakalama (veto) oranı.
    - **İkincil:** `ayni_anlam` çiftlerinde yanlış veto oranı (`yazim_farki` ve `yeniden_ifade` ayrı). Ayrıca çift başına P50/P95 gecikme; bu yerel CPU ölçümü bilgi amaçlıdır, bütçe 0.8 ile sabitlenir.
    - Hepsi %95 Wilson GA ile, kategori ve yazar bazında raporlanır. `ornek_ortusmesi` hariç tutulduğunda duyarlılık ayrıca verilir.
  - **Karar kuralı:**
    1. **Lider:** En çok tuzak yakalayan analizör. Eşitlikte maliyet sırasına göre ucuz olan seçilir: `lightweight_rule` < `zeyrek` < `zemberek`.
    2. **Adaylar:** Lidere göre tuzak yakalamada anlamlı fark göstermeyen analizörler. Fark, tuzak çiftlerinde eşli McNemar testi ve Holm düzeltmesi (`α = 0,05`) ile ölçülür.
    3. **Seçim:** Adaylar arasında ucuz olan seçilir. Daha pahalı bir aday, yalnızca `ayni_anlam` çiftlerinde anlamlı derecede daha az yanlış veto verirse (Holm McNemar) onun yerine geçer.
    4. **Yeterlilik:** Seçilen analizörün tuzak yakalama oranının Wilson alt sınırı `< %80` ise ADR-009, "guard tek başına yetersiz" notuyla kabul edilir.
  - Kural, test sonucuna göre değiştirilmez.
- **Tamamlanan tek seferlik test ölçümü (`2026-12-03`, `scripts/morph_eval.py --split test`, `data/cache_eval/reports/morph_test_v1.{json,md}`):** Önceden kayıtlı kural gereğince **`lightweight_rule` (imza `v2`)** seçildi (`60/60` tuzak yakalama `[%94,0; %100,0]`, `yazim_farki` yanlış veto `0/8`, `yeniden_ifade` yanlış veto `17/17`, `P95 = 0,18 ms`; `ADR-009` `Kabul Edildi`).

## 7. RQ3 İş Yükü Parametreleri (T08 — Karar 2026-12-05, test öncesi sabit)
RQ3 2×2 faktöriyel deneyinin (Faz 3.1; Önbellek+Guard `{açık, kapalı}` × Yönlendirici `{açık, kapalı}`, Cascade sabit) iş yükü parametreleri, deney koşulmadan önce tek set olarak sabitlenir. Üreteç `src/sayzek/sim/workload.py` (`generate_workload`), havuzlar `src/sayzek/sim/workload_pools.py` (`load_workload_pools`; yalnızca RouteBench `train` ve CacheBench `dev`).

| Parametre | Değer | Anlamı |
| :--- | :--- | :--- |
| `repeat_rate` (3 düzey) | `0,20` (düşük), `0,40` (orta), `0,60` (yüksek) | Zamana duyarlı olmayan isteklerde daha önce görülen sorguya dönüş olasılığı |
| `paraphrase_rate` | `0,50` | Tekrarların yarısı birebir, yarısı parafraz |
| `zipf_s` | `1,0` | Tekrar edilen sorgu, ilk görülme sırasına göre `rank^-1` ağırlıkla seçilir |
| `time_sensitive_rate` | `0,05` | Önbelleğin atlaması gereken istek oranı (ADR-006 L2) |
| `n_requests` | `1.500` | Her tekrar düzeyinde akış uzunluğu |
| `seed` | `42` | Üç düzeyin her biri bu tohumla üretilir |

- **`n_requests` gerekçesi:** Taslak veride (`data/routebench/v1_draft.jsonl`, T03 `seed 42`) RouteBench `train` `1.456` öğe, bunların araçsız olanı `1.296` (`2026-12-05` ölçümü); CacheBench `dev` pozitif sayısı en fazla `≈ 250`. Temel sorgu sayısı `B ≤ ≈ 1.546`. En düşük düzeyde (`r = 0,20`, `t = 0,05`) beklenen yeni sorgu `(1 − 0,05)(1 − 0,20) × 1.500 = 1.140` (standart sapma `≈ 16,5`), yani havuz tükenmez.
- **Tek düzeltme kuralı (`2.1` verisi gelince, test koşulmadan önce, bir kez):** Gerçek havuzla `B = len(load_workload_pools(..., seed=42).bases)` ölçülür. `0,76 × 1.500 ≤ 0,95 × B` (yani `B ≥ 1.200`) ise `n_requests = 1.500` kalır. Değilse `n_requests = 100 × ⌊0,95 × B / 76⌋` alınır (beklenen yeni sorgu havuzun `%95`'ini aşmaz) ve üç düzeyde de aynı değer kullanılır. Bu kural dışında hiçbir parametre değiştirilmez.
- **Kabul ölçütü (T08):** Her düzeyde üretilen akışın `measure_workload` ile ölçülen oranları ve `zipf_s` kestirimi parametrelerle raporlanır. Akış dosyaları ve özetleri deneyden önce sabitlenir.
- Bu bölüm, `§1`'deki RQ1/RQ2 hedeflerini ve önceki ön kayıt etiketlerini değiştirmez.

## 8. Test Öncesi Tarihli Notlar (Karar 2026-12-28)
*(Proje sahibi, `docs/proje-sahibi/21-ertelenen-kararlar.md` içindeki önerilerin uygulanmasını `2026-12-28`'de onayladı. Bu notlar **test bölümü açılmadan**, ama `train+val` sonuçları görüldükten **sonra** yazıldı; raporda böyle belirtilir. `δ_max = 3`, `≥ %40` maliyet düşüşü, `AUROC ≥ 0,80`, paket ağırlıkları, bootstrap yöntemi ve tohumlar değişmedi.)*

1. **RQ1'de sınanacak iddiaların sırası (1. karar, D).** Önce basit görev türü kuralı, §1'deki iki ölçütle (kalite farkının iki yönlü %95 aralığının üst sınırı `≤ 3` puan, maliyet düşüşü `≥ %40`) sınanır. Yalnızca ikisi de tutarsa öğrenilmiş iki aşamalı yönlendirici (B3c) aynı ölçütlerle sınanır. Kural tutmazsa B3c'nin sonucu yalnızca tanımlayıcı olarak verilir, onun için iddia kurulmaz.
2. **Puanlanan yanıt (13. karar, A).** RQ1'in ana sonucu, soru başına üç yanıtın puan ve maliyet ortalamasıyla hesaplanır; ilk yanıtın sonucu yanında verilir. Cascade (B4) ve düşünmesi kapalı B1 yalnızca ilk yanıtla raporlanır.
3. **Altın cevaplar ve puanlayıcı (3. karar, A).** Yeni bir puanlayıcı ve veri sürümü hazırlanır: çıkarımda içerik kuralı, ajanda serbest metin ve sıra aranmaması, belirsiz sorularda birden çok kabul edilen cevap. §2'deki çıkarım eşiği ancak bu sürümle değişir. **Koşul:** altın kontrol kitinin sınıflandırma ve ajan sekmelerinde iki değerlendiricinin cevaplarının en fazla `%10`'u Claude'un kabul listesiyle çelişir. Oran daha yüksekse liste önce onların cevaplarıyla düzeltilir. Koşul sınanmadan yeni sürüm resmî olmaz ve test dondurulmaz.
4. **Test altınlarının denetimi (2. karar, A).** Yönlendirici geliştirmeyen ayrı bir oturum, test sorularını altınları ve model yanıtlarını görmeden cevaplar; karşılaştırmada puanlama maddelerini de okur. Farklı çıkan altınlara insan bakar. Test sorularının metni ilk kez bu amaçla okunur; model yanıtı toplanmaz ve puan hesaplanmaz.
5. **Soru seti (4. karar, B).** Yeni zor soru eklenmez. RQ1 raporu, kazancın ne kadarının yalnızca görev türünü bilmekten geldiğini açıkça yazar.
6. **Karşılaştırma maddeleri (10. karar, A).** Yalnızca sorunun istediği maddeler ağırlık alır, 60 soruda düzeltilmiş madde metni kullanılır, 18 altın düzeltilir. 80 puan sınırı değişmez.
7. **GPU-saniye görünümü (11. karar, A).** §1'deki Kaggle ölçümü yapılmaz, çünkü büyük katman oraya sığmaz. Tek istek görünümü EVREN'in kayıtlı süreleri ve GPU sayılarıyla, yoğun yük görünümü yalnızca eşik olarak raporlanır (`docs/reports/olcumler/2026-12-23-1.6-gpu-gorunumu/README.md`).
8. **RQ2 (6.–8. kararlar, A).** İsabet kararını ADR-011'deki doğrulayıcı verir; imza ve embedding eşiği ayrı kollar olarak karşılaştırılır. Test 390 sert negatifle planlanır, en az `%30`'u bağımsızdır. Sınır çiftlerde soru şudur: birinci mesajın yanıtı tek kelimesi değişmeden ikinciye gönderilebilir mi? Emin olunamayan çift kullanılmaz, sayısı raporlanır.
9. **RQ3 (9. karar, A; §7'yi tamamlar).** Ana ölçü oransal etkileşimdir, CR etkileşimi yanında verilir. Popülerlik–zorluk bağı üç düzeyde denenir (`ρ = −0,5; 0; +0,5`). Her düzeyde saklanan yanıtlarla 200 akış koşulur (§7'deki tek `42` tohumunun yerine; tohumlar deneyden önce sabitlenir). Ana düzende cascade kapalıdır, açık hâli ayrı analizdir. Önbelleğin embedding ve doğrulama masrafı maliyete yazılır. Yaklaşık 150 eğitim sorusuna kör denetlenmiş parafraz yazılır.
10. **Gecikme (14. karar, A).** Ağ geçidi üzerinden görev türü kuralı ile büyük model aynı gün sırayla ölçülür: 1 ve 2 eşzamanlı istek, 20 soru, 5 tekrar. 5–10 eşzamanlı yük "ölçülemedi" diye raporlanır.
11. **RQ4 fizibilite pilotu (T09, pilot koşulmadan önce).** 20 eğitim görevi, planlayıcı `medium`, yürütücü önce `small`, sonra `medium`; token tüketimi yalnızca günlük EVREN kotasıyla sınırlı (proje sahibi, `2026-12-28`), §2'deki orta katman değişikliğinden önceki katmanlarla. Adım doğruluğu `≥ %85` ve iki katmanda geçerli araç yanıtı `≥ %90` ise RQ4 tam kapsamla sürer. Adım doğruluğu `≥ %85` ve yalnızca orta katman `≥ %90` ise karşılaştırma orta ve büyük katmanla sınırlanır. Diğer durumda RQ4 keşifsel kalır. Eksik iz, eksik etiket ya da boş paydayla karar verilmez. Hiç geçersiz yanıt vermeden biten görev sayısı da raporlanır, kararı değiştirmez.
12. **Katman modelleri değişti (`2026-12-28`, yeni modellerin hiçbir yanıtı toplanmadan önce yazıldı).** EVREN `gemma-4-31b` ve `glm-5.3` modellerini kaldırdı. Yerlerine gelen `gemma-4-26b-moe` kataloğa `2026-12-25` 21.05'te (TSİ) eklenmiş. Eski adlara gelen istekler hata vermeden başka modellere gidiyor. §2'deki katmanlarla test koşulamadığı için proje sahibi bugünkü modellerle devam edilmesine karar verdi:
    - `small`: `gemma-4-26b-moe`, düşünme kapalı, en çok 256 token. `medium`: aynı model, düşünme açık, 4.096 token. `large` (B1): `deepseek-v4.1-flash`, düşünme açık, 4.096 token. İstemler, örnekleme ayarları, tohum ve soru başına üç yanıt değişmedi. Kayıt: `configs/models-2026-12-28.yaml`.
    - Bu yeni bir deneydir (Sert Kapı 8). Train ve val baştan toplanır; yönlendirici, eşikler ve kalibrasyon yalnızca yeni train ile yeniden seçilir. RQ1'in test iddiası bu deneyle sınanır. Eski modellerle alınan train ve val sonuçları silinmez, ayrı bir deney olarak raporlanır. İki deneyin yanıtları birleştirilmez.
    - Hedefler değişmedi: `δ_max = 3`, maliyet düşüşü `≥ %40`, `AUROC ≥ 0,80`, paket ağırlıkları, sınama sırası (1. not).
    - **Bilinen iki sorun.** Büyük model TR-RouteBench sorularını ve altınlarını yazan modeldir, bu yüzden puanı kayırılmış olabilir. Çıktı fiyatı da küçük modelinkinin yalnızca 1,8 katıdır (eskiden 13 katıydı), yani `≥ %40` hedefi daha zordur. İkisi de sonuç ne çıkarsa çıksın raporda yazılır.
    - 11. nottaki ajan pilotunda planlayıcı ve orta yürütücü (`qwen3.8-flash-next`) aynıdır, küçük yürütücü `gemma-4-26b-moe` olur. Orta yürütücülü yarı bu not yazılmadan koşuldu, sonucu değerlendirilmedi.

**Bu onayın dışında kalanlar:** test dosyasının dondurulması ve etiketi, yargıcın sağlayıcısı ve bütçesi, test boyutu için §4c'ye yazılacak sapma kaydı (`docs/proje-sahibi/19-test-boyutu-karsilastirma-karari.md`).
