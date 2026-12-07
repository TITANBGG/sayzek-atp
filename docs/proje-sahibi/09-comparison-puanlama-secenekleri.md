# 09 — `comparison` Paketi Puanlama Seçenekleri Analizi (Karar Belgesi)

> **Durum:** Proje sahibi kararı bekleniyor. EVREN çağrısı yapılmadı (**0 token**); kod veya test dosyası değiştirilmedi.

## Senden şunları yapmanı istiyorum

`comparison` (çok kaynaklı karşılaştırma) paketinin Faz 1 oracle ve test değerlendirmesinde **nasıl puanlanacağına** karar vermeni istiyorum. Aşağıdaki 4 seçeneği incele, öneriyi değerlendir ve ilgili onay kutusunu işaretleyerek kararı bildir (`test` kümesi koşulmadan önce sabitlenmelidir):

- [ ] **Seçenek 1b (Öğe başına alt küme insan puanlaması):** Yalnızca `100` öğe × `3` katman (`r=0`) insan puanıyla `comparison` kapsamını daraltmak (kalan `val`/`test` için plan eklenir).
- [ ] **Seçenek 2 (Deterministik kontrol listesi):** *Önerilmiyor — çevrimdışı incelemede özellikle `hard` öğelerde `%80` oranında başarısız.*
- [ ] **Seçenek 3 (EVREN dışı bağımsız yargıç — *Önerilen Birincil Yol*):** `≥ 100` öğelik insan kalibrasyon seti + EVREN dışı farklı aile yargıç API'si (sağlayıcı/bütçe onayıyla, ör. Anthropic/OpenAI veya Kaggle Llama/Mistral).
- [ ] **Seçenek 4 (`comparison` paketini RQ1 ana oracle'ından çıkarıp ayrı raporlamak — *Önerilen B Planı*):** `val` ve `test` sonuçları görülmeden `PREREG.md` §3 ağırlıklarını kalan 4 pakete normalize etmek ve `comparison` sonuçlarını insan puanlı alt kümede ayrı tablo olarak raporlamak.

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

#### 1b. Öğe Bazlı Alt Küme Oracle (`100` öğe × `3` katman, tekrar başına değil öğe başına)
- **Kapsam:** Örnekleme `100` temsili `comparison` öğesinde yalnızca `r=0` tekrarları puanlanır (`100 × 3 = 300` yanıt; `3 × 3 = 9` değil `3` yanıt/öğe).
- **Emek ve `κ` tahmini:** `300` yanıt **`~3,75–7,5` insan saati** + `60–100` kör çift `κ ≥ 0,80` kontrolü `~1–2,5` saat → **toplam `~5–10` saat**.
- **Önemli ödünleşimler:**
  1. `PREREG.md` §2'deki **2/3 tekrar çoğunluğu** kuralı bozulur: tek tekrar (`r=0`) gürültüsüne açık kalınır; ayrıca bu `100` öğe yalnızca tek başına kalibrasyon/`train` kapsamını kısmen doldurur, `test` (`260 × 3 = 780` tek tekrar veya `2.340` üç tekrar) için ek puanlama kararını çözmez.
  2. Öte yandan bu **`100` öğelik set zaten `ADR-010` kapsamındaki zorunlu insan kalibrasyon kümesinin kendisidir** (`300` tek tekrar ya da `33–34` öğede `300` karışık tekrar).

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
  - *Ticari API yolu:* Anthropic (`Claude` ailesi) veya OpenAI (`GPT` ailesi) — yüksek Türkçe rubrik doğruluğu, yerel/Kaggle GPU gerektirmez.
  - *Açık ağırlıklı Kaggle 2× T4 yolu:* Meta (`Llama`) veya Mistral (`Mistral`) — token ücreti yok, ancak `vLLM` + `GPU-saniye` kurulumu ve nicemleme revizyon sabitlemesi gerekir.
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

- **Güç analizi (`PREREG.md` §4 / §4b) etkisi:** `v1_draft2` test kümesi `1.176` öğeden `916` öğeye düşer; `K3` kuralındaki `ICC = 0,25` (`m̄ = 4,89`) planlama hedefi `1.172`'nin altına ineceği için ya kalan 4 pakette `val ICC` hesabına göre ek bileşen üretilmeli ya da `PREREG.md` §4 yedek kuralı (`fark + GA`) uygulanmalıdır. Ayrıca çok kaynaklı uzun sentez görevi RQ1 ana eğrisinde doğrudan temsil edilmez.
- **"Test sonucuna göre metrik değiştirme" sayılmaması için 4 zorunlu koşul:**
  1. Karar **`test` kümesi koşulmadan ve `val` oracle sonuçları görülmeden önce** alınır.
  2. Sabit hedeflere (`δ_max = 3`, `%40` maliyet düşüşü, `2/3` oracle kuralı) ve kalan `4` paketin metriklerine **hiçbir şekilde dokunulmaz**.
  3. Değişiklik gerekçesi (`ADR-010` bağımsızlık kısıtı + `EVREN` dışı yargıç bütçe/erişim kısıtı, `K6` alan paketi kararıyla tutarlı biçimde) `PREREG.md` ve `ADR-010` içine **tarihli git etiketi** ile işlenir.
  4. `comparison` çıktıları toplanıp **saklanır ve gizlenmez**: insan puanlı alt kümede (`100` öğe veya `3` katman tek tekrar) ayrı bir ek tablo olarak yayımlanır.

---

## 3. Seçeneklerin Karşılaştırma Tablosu

| Seçenek | İnsan Saati (Tahmin) | EVREN / Harici Token | Takvime Etkisi (Faz 1, 2. Rapor `26 Şub 2027`) | Yöntemsel Risk | Gereken ADR / PREREG Değişikliği |
| :--- | :---: | :---: | :--- | :--- | :--- |
| **1a. Yalnız insan (Tam oracle: `3.528` + `2.340` test)** | `~53–106` saat (`train+val` + `κ`) / `~82–165` saat (tüm veri) | `0` yargıç tokenı *(EVREN oracle zaten toplanıyor)* | **Çok yüksek risk:** `D1`/`D2` kapasitesi hâlâ belirsiz; `26 Şub` hedefini aşabilir | Düşük ölçüm yanlılığı; ancak yorgunluk kaynaklı etiket kayması riski | Yok (`ADR-010` "yalnız insan" yedek yoluyla uyumlu) |
| **1b. Yalnız insan (Alt küme: `100` öğe × `3`, `r=0`)** | `~5–10` saat (`κ` dahil) | `0` yargıç tokenı | **Düşük risk:** 1–2 haftada biter (`test` hariç) | **Yüksek risk:** `2/3` tekrar kuralı bozulur; `val`/`test` kapsanmaz (`392` yerine `100`) | `PREREG.md` §2 (`2/3` kuralı istisnası) + §3 (`comparison` örneklem boyutu) |
| **2. Deterministik kontrol listesi** | Yük yazımına `~25–40` saat + bakım + `Görev C` | `0` yargıç tokenı | **Orta–yüksek risk:** Özel kural mühendisliği + kalibrasyon gerektirir | **Çok yüksek risk:** `hard` öğelerin `%80`'inde olumsuzluk/nedensellik kırılıyor | `docs/metrics.md` + `ADR-010` rubrik tanımı değişikliği *(önerilmez)* |
| **3. EVREN dışı bağımsız yargıç (`ADR-010`)** | `~5–10` saat (`≥ 100` kalibrasyon seti + `κ`) | `0` ek EVREN · `~4,8M–7,4M` harici (`train+val`), `~7,9M–12,3M` (tümü) *(varsayım)* | **Düşük–orta risk:** İnsan yükü `~5–10` saat ile sınırlı, `26 Şub`'a yetişir | Düşük: bağımsız aile + insan kalibrasyonu (`κ ≥ 0,80`) + uzunluk kontrolü | `ADR-010` Kabul (seçilen yargıç + kalibrasyon `κ`) + `docs/scope.md` §2 harici API onayı + Sert Kapı 8 revizyon kilidi |
| **4. `comparison`'ı RQ1'den çıkarıp ayrı raporlama** | `0` saat (veya ek tablo için `~5–10` saat) | `0` ek EVREN · `0` harici | **En düşük takvim riski:** `26 Şub` güvenceye alınır; Stage 3 maliyetini de ~`%28` azaltır | **Orta risk:** Çok kaynaklı sentez RQ1 Pareto'sundan düşer; kalan `test=916` için güç kontrolü gerekir | `PREREG.md` §3 trafik ağırlıkları + §4/§4b güç notu + `ADR-010` güncellemesi (**`val`/`test` görülmeden, git etiketli**) |

---

## 4. Öneri (Karar Proje Sahibinindir)

1. **Birincil yol olarak Seçenek 3 (EVREN dışı bağımsız yargıç):** `≥ 100` öğelik insan kalibrasyon seti (`~5–10` saat, `D1`/`D2` veya proje sahibi) zaten Seçenek 1b'nin kalıcı temelini oluşturduğundan, makul bütçeli bağımsız bir harici API (ör. Anthropic/OpenAI batch veya Kaggle Llama/Mistral) ile `comparison` paketi `26 Şub 2027` takvimini bozmadan ve `PREREG.md` §3 karışımını daraltmadan tam `2/3` oracle kuralıyla korunabilir.
2. **Net B Planı olarak Seçenek 4:** Harici API bütçesi/onayı sağlanamazsa **veya** bağımsız adaylar `≥ 100` kalibrasyon setinde `κ ≥ 0,80` eşiğini geçemezse, `test` (ve `val`) sonuçları **hiç görülmeden** Seçenek 4'e geçilerek `PREREG.md` §3 yeniden normalize edilmeli ve `comparison` insan alt kümesi ayrı ek tablo olarak yayımlanmalıdır.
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
