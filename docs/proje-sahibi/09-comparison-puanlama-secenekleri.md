# 09 — `comparison` Paketi Puanlama Seçenekleri Analizi (Karar Belgesi)

> **Durum:** Proje sahibi kararı bekleniyor. EVREN çağrısı yapılmadı (**0 token**); kod veya test dosyası değiştirilmedi.

## Senden şunları yapmanı istiyorum

`comparison` (çok kaynaklı karşılaştırma) paketinin Faz 1 oracle ve test değerlendirmesinde **nasıl puanlanacağına** karar vermeni istiyorum. Aşağıdaki 4 seçeneği incele, öneriyi değerlendir ve ilgili onay kutusunu işaretleyerek kararı bildir (`test` kümesi koşulmadan önce sabitlenmelidir):

- [ ] **Seçenek 1b (Öğe başına alt küme insan puanlaması):** Yalnızca `100` öğe × `3` katman (`r=0`) insan puanıyla `comparison` kapsamını daraltmak (kalan `val`/`test` için plan eklenir; `2/3` kuralı korunmaz).
- [ ] **Seçenek 1c (`2/3` kuralını koruyan alt küme insan puanlaması):** `100` öğe × `3` katman × `3` tekrar (`900` puanlama) ile `2/3` kuralını koruyarak alt küme oluşturmak.
- [ ] **Seçenek 2 (Deterministik kontrol listesi):** *Önerilmiyor — çevrimdışı incelemede özellikle `hard` öğelerde `%80` oranında başarısız.*
- [ ] **Seçenek 3 (EVREN dışı bağımsız yargıç — *Önerilen Birincil Yol*):** `≥ 100` öğelik insan kalibrasyon seti + EVREN dışı farklı aile yargıç API'si (sağlayıcı/bütçe onayıyla, ör. OpenAI, Anthropic, Meta Llama veya Mistral).
- [ ] **Seçenek 4a (`comparison` toplanıp saklanır, RQ1'den ayrılır — *Önerilen B Planı (1)*):** Stage 3 EVREN maliyeti değişmez (`15.912` çağrı, `~8,42M` token); `val` ve `test` sonuçları görülmeden `PREREG.md` §3 ağırlıkları kalan 4 pakete normalize edilir ve `comparison` insan puanlı alt kümede ayrı tablo olarak raporlanır.
- [ ] **Seçenek 4b (`comparison` Stage 3'te hiç toplanmaz — *Önerilen B Planı (2)*):** Stage 3'te `comparison` atlanarak `3.528` çağrı (`≈ %22`) ve duman hesabına göre `3.166.772` (`≈ 3,17M`, `≈ %38`) ağırlıklı token tasarrufu sağlanır; yalnızca `4` paket raporlanır.

---

## 1. Sorun Özeti ve Ölçek

- **Bağımsızlık kısıtı (`ADR-010`):** Değerlendirilen model aileleri — Google (`gemma-4-31b`), Qwen (`qwen3.8-flash-next`), ZAI (`glm-5.3`) — ve taslak veri/rubrik üreticisi DeepSeek (`deepseek-v4.1-flash`, `K10`) yargıç olamaz.
- **EVREN kataloğu durumu (`2026-12-06` doğrulaması):** EVREN `/v1/models` içindeki `laya` (`evren/laya-tr-v5`) ve `clef` (`Cloudflare/clef`) modelleri `task: "decision"` türünde ikili karar sınıflandırıcılarıdır (`tools/thinking/response_format: false`); rubrik maddesi düzeyinde 0–100 üretici `chat` yargıcı bulunmamaktadır.
- **Kesin veri ölçeği (`data/routebench/v1_draft2.jsonl`, T03 `seed=42` bölünmesi):**

| Bölünme | `comparison` Öğe | Şablon Sayısı | 3 Katman × 3 Tekrar Çağrı/Yanıt | Not |
| :--- | :---: | :---: | :---: | :--- |
| `train` | `324` (`81` easy / `81` medium / `162` hard) | `81` | `2.916` | Yönlendirici eğitimi / kalibrasyon havuzu |
| `val` | `68` | — | `612` | Eşik ve bütçe seçimi |
| **`train + val`** | **`392`** | — | **`3.528`** | **Stage 3 oracle puanlama yükü** |
| `test` | `260` | — | `2.340` | Salt okunur nihai değerlendirme |
| **Toplam** | **`652`** | **`163`** | **`5.868`** | Paket toplamı |

---

## 2. Seçeneklerin Ayrıntılı Analizi

### Seçenek 1 — Yalnız İnsan Puanlaması (Tam Oracle vs. Alt Küme Oracle)

#### 1a. Tam Oracle (`train+val = 3.528`, tüm veri = `5.868` yanıt)
- **Kapsam:** Her öğe × 3 katman × 3 tekrar (`r=0,1,2`), maddesel rubrik (3–5 madde) karşısında kaynak metinlere bakılarak puanlanır.
- **Emek tahmini:** Kaynak belgeli karşılaştırma çıktısında rubrik kontrolü yanıt başına ortalama `~45–90 sn` sürer (*varsayım*):
  - `train+val` (`3.528` yanıt): **`~44–88` insan saati**.
  - `test` dahil tümü (`5.868` yanıt): **`~73–147` insan saati**.
- **`κ` gereksinimi (`docs/PLAN.md` §3):** Etiketleyiciler arası uyum (`Cohen κ ≥ 0,80` / ağırlıklı `κ`) için `%20` bağımsız alt küme (`train+val` için `~706` yanıt) veya `200` kör çift ikinci kişi tarafından puanlanmalıdır; bu da **`+9–18` saat** (veya `200` çiftte `~2,5–5` saat) ek yük demektir.
- **Takvim riski:** `docs/scope.md` §4'te `D1`/`D2` haftalık etiketleme kapasitesi hâlâ `TODO(proje sahibi)` durumundadır; bu hacim Faz 1'in `26 Şub 2027` teslim tarihini ciddi biçimde tehlikeye atar.

#### 1b. Öğe Bazlı Alt Küme Oracle (`100` öğe × `3` katman, tekrar başına değil öğe başına = `300` puanlama)
- **Kapsam:** Örnekleme `100` temsili `comparison` öğesinde yalnızca `r=0` tekrarları puanlanır (`100 × 3 = 300` yanıt; `3 × 3 = 9` değil `3` yanıt/öğe).
- **Emek ve `κ` tahmini:** `300` yanıt **`~3,75–7,5` insan saati** + `60–100` kör çift `κ ≥ 0,80` kontrolü `~1–2,5` saat → **toplam `~5–10` saat**.
- **Önemli ödünleşimler:**
  1. `PREREG.md` §2'deki **2/3 tekrar çoğunluğu** kuralı bozulur: tek tekrar (`r=0`) gürültüsüne açık kalınır; ayrıca bu `100` öğe yalnızca `train` kapsamını kısmen doldurur, `test` (`260 × 3 = 780` tek tekrar veya `2.340` üç tekrar) için ek puanlama kararını çözmez.
  2. Öte yandan bu **`100` öğelik set zaten `ADR-010` kapsamındaki zorunlu insan kalibrasyon kümesinin kendisidir** (`300` tek tekrar ya da `33–34` öğede `300` karışık tekrar).

#### 1c. `2/3` Kuralını Koruyan Alt Küme Oracle (`100` öğe × `3` katman × `3` tekrar = `900` puanlama)
- **Kapsam:** `100` temsili öğenin her biri `3` katman × `3` tekrar (`r=0,1,2`) tam olarak puanlanır (`900` puanlama).
- **Emek ve `κ` tahmini (`45–90 sn/yanıt` varsayımıyla):**
  - Birincil puanlama (`900` yanıt): **`~11,25–22,5` insan saati**.
  - `κ` yükü (`docs/PLAN.md` §3): `%20` bağımsız örneklem (`180` yanıt) için **`~2,25–4,5` saat** (`200` kör çift olursa `~2,5–5` saat) → **toplam `~13,5–27,5` insan saati**.
- **`PREREG.md` etkisi ve sınırlar:** `PREREG.md` §2'deki **2/3 tekrar çoğunluğu kuralı korunur** (1b'deki tek tekrar gürültüsü olmaz); ancak `train+val` oracle kapsamı `392` öğeden `100` öğeye iner (`test`'teki `260 × 9 = 2.340` yanıt ayrıca çözülmedikçe `test` alt kümesi de daraltılmalıdır), bu nedenle `PREREG.md` §3'te `comparison` örneklem boyutu istisnası tanımlanması gerekir.

---

### Seçenek 2 — Deterministik Kontrol Listesi Puanlayıcısı (20 Öğelik Çevrimdışı İnceleme)

- **İnceleme protokolü:** `data/routebench/v1_draft2.jsonl` `train` (`seed=42`, `324` öğe, `81` şablon) içinden zorluk dağılımıyla orantılı **`20` farklı şablon** (`5 easy, 5 medium, 10 hard`) çevrimdışı incelendi (**0 EVREN çağrısı**; inceleme için geçici bir Python komutu kullanıldı, betik commitlemedik).
- **Şema bulgusu:** Her öğede `gold_answer` (serbest madde listesi) ve `rubric` (`list[str]`, `2–6` adet serbest Türkçe rubrik cümlesi) bulunuyor; ancak makineye doğrudan bağlanacak yapısal `(varlık, öznitelik, beklenen_değer, kutup/olumsuzluk)` alanı **yoktur**.

| # | Öğe Kimliği | Zorluk | Rubrik Madde | Bulgu / Dönüştürülebilirlik | Sınıf |
| :-: | :--- | :---: | :---: | :--- | :--- |
| 1 | `rb1-cmp-025-01` | `easy` | 4 | Varlık + sayısal değer/fark (`Kuzeyvadi=60, Mavişehir=48, 12`) — eşleştirilebilir | Doğrudan |
| 2 | `rb1-cmp-010-01` | `easy` | 3 | `Teklif C` sabit, ancak `"otomatik rapor vurgulama / e-posta"` parafraz gerektirir | Kısmi |
| 3 | `rb1-cmp-071-01` | `easy` | 3 | Sayısal süreler ve fark (`30`, `45`, `15` gün) açık | Doğrudan |
| 4 | `rb1-cmp-067-01` | `easy` | 3 | `%10`, `%15` açık; `R3` (`"Kaynak 1 doğrular"`) bağlama göre serbest ifade | Kısmi |
| 5 | `rb1-cmp-061-01` | `easy` | 3 | Süreler ve fark (`8`, `11`, `3` dk) açık | Doğrudan |
| 6 | `rb1-cmp-029-02` | `medium` | 3 | Sayılar (`42.500`, `38.200`, `4.300`) ve yön (`Kuzey`) | Doğrudan |
| 7 | `rb1-cmp-024-02` | `medium` | 3 | Anahtar terim + oran (`soğutucu ünite`, `%15`, `%25`) | Doğrudan |
| 8 | `rb1-cmp-020-02` | `medium` | 4 | `"hortumların değiştirilmediği"` vs `"değiştirildiği"` olumsuzluk tuzağı | Uygun değil |
| 9 | `rb1-cmp-139-02` | `medium` | 4 | Sayılar (`5.000`, `12.000`, `4`, `2`) var; `"risk sınıfına göre farklılaşma"` kural gerektirir | Kısmi |
| 10 | `rb1-cmp-109-02` | `medium` | 5 | Oran/süreler sayısal; `R5` genel yargı (`"daha iyi performans"`) | Kısmi |
| 11 | `rb1-cmp-011-03` | `hard` | 5 | `"kayıt bulunmadığı / izlenebilirliğin arttığı"` tamamen anlamsal/olumsuzluk | Uygun değil |
| 12 | `rb1-cmp-160-03` | `hard` | 5 | Çoklu durum geçişi (`tamamlanmış / korunmuş / tespit→onarım / yeni sorun`) | Uygun değil |
| 13 | `rb1-cmp-144-03` | `hard` | 4 | `Mart'ta yok`, `Eylül'de oluşturuldu`, `Ocak'ta güncel` — zaman+kutup bağlama hassas | Uygun değil |
| 14 | `rb1-cmp-057-03` | `hard` | 3 | `"yaşlanma artırmıştır / şarj istasyonu azaltmıştır"` saf nedensellik cümlesi | Uygun değil |
| 15 | `rb1-cmp-062-03` | `hard` | 4 | `"dahil"` vs `"ek ücretli"`, `"bütçe payını artırabilir"` koşullu çıkarım | Uygun değil |
| 16 | `rb1-cmp-127-03` | `hard` | 4 | `"yok → zorunlu"`, `"yılda bir → altı ayda bir"` geçiş & olumsuzluk | Uygun değil |
| 17 | `rb1-cmp-146-03` | `hard` | 4 | Saatler (`24/48/12`) net; `"yedekleme vs iletim / en hızlı"` bağlam eşlemesi kısmi | Kısmi |
| 18 | `rb1-cmp-050-03` | `hard` | 4 | Rakamlar net, ancak `R4` (`B: 7 iş günü "en uzun"`) `gold_answer`'daki `A: 10 iş günü` ile çelişiyor | Kısmi |
| 19 | `rb1-cmp-091-03` | `hard` | 4 | `"gönüllü vs zorunlu / erken uyum"` yorumsal | Uygun değil |
| 20 | `rb1-cmp-080-03` | `hard` | 4 | `"olumlu eğilim / çaba göstergesi / yenileme kararında belirleyici"` öznel | Uygun değil |

- **Özet oranlar (`20` `train` şablonu):**
  - **Doğrudan makineyle denetlenebilir:** **`5 / 20` (`%25`)** (`easy`: `3/5`, `medium`: `2/5`, **`hard`: `0/10`**) — üstelik bunlarda bile `"Kuzey %15, Güney %25"` yer değiştirmesini yakalamak için öğe başına özel regex/pencere kuralı yazmak gerekir (`652` öğe için ölçeklenmez).
  - **Kısmen dönüştürülebilir:** **`6 / 20` (`%30`)** (`easy`: `2/5`, `medium`: `2/5`, `hard`: `2/10`).
  - **Makineyle güvenle denetlenemez:** **`9 / 20` (`%45`)** (`easy`: `0/5`, `medium`: `1/5`, **`hard`: `8/10` (`%80`)**).
- **Sonuç ve ek bulgu:** Yönlendirici ayrımının (`small` vs `large`) asıl ölçüleceği **`hard` öğelerin `%80`'inde** deterministik kelime/sayı kontrolü olumsuzlukları (`var/yok`), varlık-değer değiş-tokuşunu ve nedensellik cümlelerini kaçırır. Ayrıca `[18] rb1-cmp-050-03`'te görülen sentetik rubrik tutarsızlığı (`R4`), Faz 1 `Görev C` insan doğrulamasının önemini doğrulamaktadır.

---

### Seçenek 3 — EVREN Dışı Bağımsız Yargıç (Farklı Aile)

- **Uygun aileler (`ADR-010`):** Google, Qwen, ZAI ve DeepSeek dışından bir model:
  - *Ticari API yolu:* OpenAI (`GPT` ailesi) veya Anthropic (`Claude` ailesi) — yüksek Türkçe rubrik doğruluğu, yerel/Kaggle GPU gerektirmez.
  - *Açık ağırlıklı Kaggle 2× T4 yolu:* Meta (`Llama`) veya Mistral (`Mistral`) — token ücreti yok, ancak `vLLM` + `GPU-saniye` kurulumu ve nicemleme revizyon sabitlemesi gerekir.
- **Bağımsızlık notu (Claude ailesi):** Anthropic `Claude` ailesi bu projede kod inceleme ve düzeltme ajanı olarak kullanılmaktadır; yargıç modeli olarak seçilirse bu rol ayrımı ve olası dolaylı önyargı riski yöntem bölümünde açıkça beyan edilmelidir (alternatif bağımsız aileler: OpenAI `GPT`, Meta `Llama`, Mistral `Mistral`).
- **API izni (`docs/scope.md` `K1`, `K9`):** `K1` ile tüm kapsam/sağlayıcı yetkisi proje sahibinindir; `K9` gereği kurumsal/gizli veri yoktur ve EVREN/GitHub dışı ağ kısıtı bulunmamaktadır. Yalnızca proje sahibinin harici sağlayıcı, bütçe tavanı ve anahtar yönetimini (`SAYZEK_JUDGE_API_KEY` ortam değişkeni) onaylayıp `docs/scope.md` §2 ve `ADR-010`'a eklemesi gerekir (Sert Kapı 8 revizyon kilidiyle).
- **Token ve maliyet tahmini (*varsayım*):** Yargıç çağrısı başına `~1.200–1.800` girdi tokenı (kaynak metin + soru + rubrik + aday yanıt) ve `~150–300` çıktı tokenı (rubrik madde puanı + kısa JSON gerekçe) beklenir:
  - `train+val` (`3.528` çağrı): **`~4,8M–7,4M` harici token** (`~4,2M–6,3M` girdi + `~0,5M–1,1M` çıktı).
  - Tüm veri (`5.868` çağrı): **`~7,9M–12,3M` harici token** (`~7,0M–10,6M` girdi + `~0,9M–1,8M` çıktı).
  - **Dolar maliyeti (`TODO(ölçülecek)`):** Seçilen model ve batch/cache indirimi onaylanmadan uydurma tarife yazılmamıştır; model kesinleşince güncel resmi tarifeyle `manifest.json` içine yazılır.
- **Zorunlu `ADR-010` kalibrasyonu:** Önce **`≥ 100` öğelik insan puanlı kalibrasyon seti** (`~5–10` insan saati, `κ ≥ 0,80` kör alt kümeyle) hazırlanır; seçilen yargıcın bu sette **insan uyumu `κ ≥ 0,80`** ve uzunluk–skor yanlılığı (verbosity bias) kontrolü raporlanır. Yargıç eşiği geçemezse `ADR-010` gereği reddedilir.

---

### Seçenek 4 — `comparison` Paketini RQ1 Oracle'ından Çıkarıp Ayrı Raporlamak

- **`PREREG.md` §3 trafik ağırlıklarına etkisi:** `200 / 900` (`%22,2`) çıkarıldığında kalan `4` paketin toplamı `700` üzerinden yeniden normalize edilir (`K6` alan paketi emsali):

| Görev Paketi | Mevcut Boyut & Ağırlık (`K2+K6`) | Seçenek 4 Sonrası Boyut & Ağırlık | `v1_draft2` `test` Öğesi |
| :--- | :---: | :---: | :---: |
| Belgeden bilgi çıkarma (`extraction`) | `250` (`%27,8`) | `250 / 700` → **`%35,7`** | `326` |
| Çok kaynaklı karşılaştırma (`comparison`) | `200` (`%22,2`) | *RQ1 oracle'ından ayrı raporlanır* | *(`260` ayrı)* |
| Sayısal akıl yürütme (`numeric`) | `200` (`%22,2`) | `200 / 700` → **`%28,6`** | `262` |
| Basit sohbet / sınıflandırma (`classification`) | `150` (`%16,7`) | `150 / 700` → **`%21,4`** | `196` |
| Çok adımlı ajan görevi (`agent`) | `100` (`%11,1`) | `100 / 700` → **`%14,3`** | `132` |
| **Toplam** | **`900` (`%100,0`)** | **`700` (`%100,0`)** | **`916`** |

- **Stage 3 maliyet kırılımı — 4a vs. 4b ayrımı ([2026-12-06 duman raporu](../reports/olcumler/2026-12-06-1.3-oracle-duman/README.md) paket başı token değerleriyle):**

  | Paket | `train+val` Öğe | Çağrı (`×3×3`) | Öğe Başı Ağırlıklı Token (Duman) | Toplam Ağırlıklı Token (`train+val`) | Pay |
  | :--- | ---: | ---: | ---: | ---: | ---: |
  | `extraction` | 492 | 4.428 | 2.719,6 | 1.338.043,2 | `%15,89` |
  | `comparison` | **392** | **3.528** | **8.078,5** | **3.166.772,0** | **`%37,60`** (`%22,17` çağrı) |
  | `numeric` | 392 | 3.528 | 2.407,0 | 943.544,0 | `%11,20` |
  | `classification` | 296 | 2.664 | 4.194,7 | 1.241.631,2 | `%14,74` |
  | `agent` | 196 | 1.764 | 8.841,8 | 1.732.992,8 | `%20,57` |
  | **Toplam (5 paket)** | **1.768** | **15.912** | *(paket ağırlıklı 4.764,1)* | **8.422.983,2** *(raporda `8.422.980`)* | **`%100,00`** |
  | **4b Kalan (4 paket)** | **1.376** | **12.384** | — | **5.256.211,2** (`≈ 5,26M`) | `%62,40` (`%77,83` çağrı) |

  - **Seçenek 4a (`comparison` toplanır ve saklanır):** `comparison` çıktıları Stage 3'te toplanıp değişmez depoda saklanır; **Stage 3 EVREN maliyeti değişmez** (`15.912` çağrı, `~8,42M` ağırlıklı token). Avantajı: `comparison` çıktıları arşivde kalır ve insan puanlı alt kümede ayrı ek tablo olarak raporlanabilir.
  - **Seçenek 4b (`comparison` Stage 3'te toplanmaz):** `comparison` Stage 3 toplamasından çıkarılır; **`train+val` aşamasında `3.528` çağrı (`3.528 / 15.912 = %22,17 ≈ %22` çağrı)** ve duman verisine göre **`3.166.772,0` ağırlıklı token (`≈ 3,17M`, `3.166.772 / 8.422.983,2 = %37,60 ≈ %38`) tasarruf** edilir. Dezavantajı: `comparison` yanıtları toplanmadığı için insan puanlı ek tablo da üretilemez.

- **Güç analizi (`PREREG.md` §4 / §4b) etkisi:** Hem `4a` hem `4b` altında `v1_draft2` test kümesi **`1.176` öğeden `916` öğeye (`−260`)** düşer; `K3` kuralındaki `ICC = 0,25` (`m̄ = 4,89`) planlama hedefi olan **`1.172` öğenin altına** ineceği için ya kalan 4 pakette `val ICC` hesabına göre ek bileşen üretilmeli ya da `PREREG.md` §4 yedek kuralı (`fark + GA`) uygulanmalıdır. Ayrıca çok kaynaklı uzun sentez görevi RQ1 ana eğrisinde doğrudan temsil edilmez.
- **"Test sonucuna göre metrik değiştirme" sayılmaması için 4 zorunlu koşul:**
  1. Karar **`test` kümesi koşulmadan ve `val` oracle sonuçları görülmeden önce** alınır.
  2. Sabit hedeflere (`δ_max = 3`, `%40` maliyet düşüşü, `2/3` oracle kuralı) ve kalan `4` paketin metriklerine **hiçbir şekilde dokunulmaz**.
  3. Değişiklik gerekçesi (`ADR-010` bağımsızlık kısıtı + `EVREN` dışı yargıç bütçe/erişim kısıtı, `K6` alan paketi kararıyla tutarlı biçimde) `PREREG.md` ve `ADR-010` içine **tarihli git etiketi** ile işlenir.
  4. **4a seçilirse** `comparison` çıktıları gizlenmeden insan puanlı alt kümede ayrı bir ek tablo olarak yayımlanır; **4b seçilirse** `comparison`'ın Stage 3 bütçesi nedeniyle toplanmadığı önceden kaydedilir (`PREREG.md`).

---

## 3. Seçeneklerin Karşılaştırma Tablosu

| Seçenek | İnsan Saati (Tahmin) | EVREN / Harici Token | Takvime Etkisi (Faz 1, 2. Rapor `26 Şub 2027`) | Yöntemsel Risk | Gereken ADR / PREREG Değişikliği |
| :--- | :---: | :---: | :--- | :--- | :--- |
| **1a. Yalnız insan (Tam oracle: `3.528` + `2.340` test)** | `~53–106` saat (`train+val` + `κ`) / `~82–165` saat (tüm veri) | `0` yargıç tokenı *(EVREN oracle zaten toplanıyor)* | **Çok yüksek risk:** `D1`/`D2` kapasitesi hâlâ belirsiz; `26 Şub` hedefini aşabilir | Düşük ölçüm yanlılığı; ancak yorgunluk kaynaklı etiket kayması riski | Yok (`ADR-010` "yalnız insan" yedek yoluyla uyumlu) |
| **1b. Yalnız insan (Alt küme: `100` öğe × `3`, `r=0`)** | `~5–10` saat (`κ` dahil) | `0` yargıç tokenı | **Düşük risk:** 1–2 haftada biter (`test` hariç) | **Yüksek risk:** `2/3` tekrar kuralı bozulur; `val`/`test` kapsanmaz (`392` yerine `100`) | `PREREG.md` §2 (`2/3` kuralı istisnası) + §3 (`comparison` örneklem boyutu) |
| **1c. Yalnız insan (Alt küme: `100` öğe × `3` × `3` = `900`)** | `~13,5–27,5` saat (`900` + `%20` / `200` `κ`) | `0` yargıç tokenı | **Düşük–orta risk:** `D1`/`D2` veya proje sahibi kapasitesi uygunsa 2–3 haftada biter (`test` hariç) | **Orta risk:** `2/3` kuralı korunur ama `train+val` `392→100` daralır; `test` (`2.340`) için ek karar gerekir | `PREREG.md` §3 (`comparison` alt küme boyutu istisnası) |
| **2. Deterministik kontrol listesi** | Yük yazımına `~25–40` saat + bakım + `Görev C` | `0` yargıç tokenı | **Orta–yüksek risk:** Özel kural mühendisliği + kalibrasyon gerektirir | **Çok yüksek risk:** `hard` öğelerin `%80`'inde olumsuzluk/nedensellik kırılıyor | `docs/metrics.md` + `ADR-010` rubrik tanımı değişikliği *(önerilmez)* |
| **3. EVREN dışı bağımsız yargıç (`ADR-010`)** | `~5–10` saat (`≥ 100` kalibrasyon seti + `κ`) | `0` ek EVREN · `~4,8M–7,4M` harici (`train+val`), `~7,9M–12,3M` (tümü) *(varsayım)* | **Düşük–orta risk:** İnsan yükü `~5–10` saat ile sınırlı, `26 Şub`'a yetişir | Düşük: bağımsız aile + insan kalibrasyonu (`κ ≥ 0,80`) + uzunluk kontrolü *(Claude seçilirse ajan rolü beyan edilir)* | `ADR-010` Kabul (seçilen yargıç + kalibrasyon `κ`) + `docs/scope.md` §2 harici API onayı + Sert Kapı 8 revizyon kilidi |
| **4a. RQ1'den çıkarma (`comparison` toplanıp saklanır)** | `0` saat (ek insan tablosu için `~5–10` saat) | EVREN maliyeti **değişmez** (`15.912` çağrı, `~8,42M` token) · `0` harici | **Düşük takvim riski:** `26 Şub` güvenceye alınır | **Orta–yüksek risk:** `test` boyutu `1.176 → 916` iner (**`1.172` hedefinin altı**); ek bileşen veya `fark + GA` gerekir | `PREREG.md` §3 trafik ağırlıkları + §4/§4b güç notu + `ADR-010` güncellemesi (**`val`/`test` görülmeden, git etiketli**) |
| **4b. RQ1'den çıkarma (`comparison` toplanmaz)** | `0` saat | **`−3.528` çağrı (`≈ %22`)**, **`−3,17M` ağırlıklı token (`≈ %38`)** · `0` harici | **En düşük takvim riski:** En hızlı ve en ucuz yol (`~5,26M` token) | **Yüksek risk:** `test` `1.176 → 916` iner (**`1.172` hedefinin altı**) ve ek `comparison` tablosu da üretilemez | `PREREG.md` §3 trafik ağırlıkları + §4/§4b güç notu + `ADR-010` güncellemesi (**`val`/`test` görülmeden, git etiketli**) |

---

## 4. Öneri (Karar Proje Sahibinindir)

1. **Birincil yol olarak Seçenek 3 (EVREN dışı bağımsız yargıç):** `≥ 100` öğelik insan kalibrasyon seti (`~5–10` saat, `D1`/`D2` veya proje sahibi) zaten Seçenek 1b/1c'nin kalıcı temelini oluşturduğundan, makul bütçeli bağımsız bir harici API (ör. OpenAI/Anthropic batch veya Kaggle Llama/Mistral; Claude seçilirse kod inceleme ajanı rolü yöntemde beyan edilerek) ile `comparison` paketi `26 Şub 2027` takvimini bozmadan, `PREREG.md` §3 karışımını daraltmadan ve `test` gücünü (`1.176` > `1.172`) koruyarak tam `2/3` oracle kuralıyla sürdürülebilir.
2. **Net B Planı olarak Seçenek 4 (`4a` tercihli, bütçe kısıtı ağır basarsa `4b`):** Harici API bütçesi/onayı sağlanamazsa **veya** bağımsız adaylar `≥ 100` kalibrasyon setinde `κ ≥ 0,80` eşiğini geçemezse, `test` (ve `val`) sonuçları **hiç görülmeden** Seçenek 4'e geçilmelidir. **Ancak Seçenek 4'ün kritik bedeli açıkça görülmelidir:** `comparison`'ı RQ1'den çıkarmak **`test` kümesi boyutunu `1.176` öğeden `916` öğeye (`−260`) indirir** ve bu sayı `PREREG.md` §4b `K3` (`ICC = 0,25`, `m̄ = 4,89`) için sabitlenen **`1.172` öğelik planlama hedefinin altına düşer**. Bu nedenle Seçenek 4 seçilirse ya kalan 4 pakete `val ICC` sonrası ek bileşen üretilmeli ya da `PREREG.md` §4 yedek kuralına (`δ_max` non-inferiority yerine `fark + GA`) geçilmelidir.
3. **Seçenek 2 (Deterministik kontrol listesi) elenmelidir:** Çevrimdışı 20 öğelik inceleme bu yaklaşımın zor sorularda (`%80` uygun değil) geçersiz olduğunu göstermiştir.

---

## 5. Raporlama

1. **Uyarılar:**
   - Bu belgede geçen insan saati (`45–90 sn/yanıt`) ve harici yargıç token hacmi (`~1.200–1.800` girdi + `150–300` çıktı tokenı/çağrı) ölçülmüş değer değil planlama kestirimidir.
   - `20` öğelik çevrimdışı incelemede `rb1-cmp-050-03` (`hard`) öğesinde sentetik rubrik tutarsızlığı gözlendi (`R4` vs `gold_answer`), bu nedenle Faz 1 `Görev C` insan doğrulaması her seçenekte kritik kalmaktadır.
2. **Doğrulayamadıklarım:**
   - Seçenek 3 için harici API güncel dolar/kredi tarifesi ve Kaggle 2× T4 üzerinde seçilecek açık ağırlıklı modelin gerçek `GPU-saniye` süresi ile `κ ≥ 0,80` geçip geçemeyeceği bu analizde ölçülememiştir (`TODO(ölçülecek)`).
   - `D1` ve `D2`'nin Faz 1 için ayırabileceği gerçek haftalık insan saati (`docs/scope.md` §4 `TODO(proje sahibi)`) henüz bilinmemektedir.
3. **Test edilmeyen varsayımlar:**
   - `data/routebench/v1_draft2.jsonl` verisinin `comparison` öğelerindeki rubrik üslubunun (`%25 easy / %25 medium / %50 hard`) rastgele seçilen 20 farklı şablon dışında kalan 61 `train` şablonuyla benzer yapıda olduğu varsayılmıştır.
   - Aday modellerin `comparison` yanıtlarının ortalama uzunluğu göz önüne alınarak yargıç bağlam penceresi ve çıktı gerekçesi kestirilmiştir.
