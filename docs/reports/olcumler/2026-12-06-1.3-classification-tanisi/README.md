# Faz 1.3 — Duman Koşusu `classification` Puan Tanısı (Kart C)

- **Tarih:** 2026-12-06
- **Kapsam:** [50 Öğelik Oracle Duman Koşusu](../2026-12-06-1.3-oracle-duman/README.md) içindeki `10` `classification` öğesi (`4` katman/mod × `3` tekrar = `120` `OutputRecord`, kaynak depo: `runs/store-v1`, veri kümesi: `data/routebench/v1_draft2.jsonl` / `smoke_train_50_v1_draft2.jsonl`).
- **Harcanan EVREN token'ı:** `0` (tamamen çevrimdışı inceleme; kod değişikliği yapılmamıştır).

---

## 1. Yönetici Özeti ve Doğrudan Yanıt

Duman raporunda `classification` paketinde (`n=10`) `small` **`70.00`** (`21/30` çağrı, `7/10` öğede 2/3 geçer), `medium` **`60.00`** (`18/30`, `6/10`), `large (thinking=on)` **`40.00`** (`12/30`, `4/10`) ve `large (thinking=off)` **`46.67`** (`14/30`, `4/10`) puan almıştır. `3` kesilen `large (on)` yanıtının tek başına bu `30.00` puanlık farkı açıklamadığı doğrudur. Çevrimdışı `120` kayıt incelemesinin ana bulguları şunlardır:

1. **Etiket ayrıştırıcı / puanlayıcı (`exact_label_score`) ve toplayıcı (`collect.py`) hatası yok (`0/120` yanlış puanlama):**
   - **Düşünme içeriği sızıntısı yok (`0/30`):** [`src/sayzek/sim/collect.py`](../../../../src/sayzek/sim/collect.py#L861) yalnızca `message.get("content") or ""` alanını saklar; `reasoning_content` kaydedilmez. İncelenen `30` `large (on)` kaydının hiçbirinde düşünme metni sızıntısı görülmemiştir.
   - **Markdown / biçim ayrıştırma hatası yok (`0/120`):** [`src/sayzek/scoring/metrics.py`](../../../../src/sayzek/scoring/metrics.py#L19-L33) içindeki `exact_label_score` → `turkish_exact_match` → `_clean_for_em_f1` akışı Türkçe normalleştirme sonrasında noktalama ve markdown işaretlerini zaten temizler. `120` kayıtta biçim işareti içeren yalnız `2` kayıt vardır (`rb1-cls-010-04` ve `rb1-cls-079-04`, ikisi de `large (off)` r0: `'**Revizyon Talebi**'` → `'revizyon talebi'`, `'**duyuru**'` → `'duyuru'`); ikisi de temizlenmiş dize `gold_answer`'dan farklı sınıf olduğu için (`'Red'`, `'yönlendirme'`) haklı olarak `0.0` almıştır.
   - **Boş `content` yalnızca gerçek `length` kesilmelerinde görülür (`3/30`):** Tüm `120` kayıtta boş `response_text == ""` olan yalnız `3` çağrı vardır; üçü de `large (on)` katmanında `finish_reason == "length"` ve `tokens_out == 4096` ile düşünme bütçesini tüketen çağrılardır (`rb1-cls-010-03` r0, `rb1-cls-079-04` r0 ve r1). Üstelik `large (on)`, bu `2` öğenin kesilmeyen diğer tekrarlarında da (`rb1-cls-010-03` r1/r2 `'Revizyon Talebi'`, `rb1-cls-079-04` r2 `'fatura'`) altın etiketten farklı sınıf seçtiği için, 2/3 çoğunluk kararı kesilmeden bağımsız olarak `0/3` başarısızdır.
   - **Sonuç:** Puanlayıcıda düzeltilecek bir hata bulunmadığından ayrı düzeltme PR'ına ve `scorer_version` artışına gerek yoktur.

2. **`small` (`70.00`) vs `large (on)` (`40.00`) `30.00` puanlık farkın tam ayrışımı:**
   - **Grup A (`4/10` öğe — tam mutabakat):** `small`, `medium` ve `large (on)` tümünde `12/12` (`100.00`) almıştır (`large (off)` `9/12`).
   - **Grup B (`3/10` öğe — tüm katmanların ortak başarısızlığı / istem ve veri kusurları):** `rb1-cls-010-04`, `rb1-cls-034-04`, `rb1-cls-036-04` (hepsi `hard`). Tüm katmanlarda `0/3` 2/3 çoğunluk geçer oranı vardır (`small` `0/9`, `medium` `0/9`, `large (on)` `0/9`, `large (off)` `2/9`).
   - **Grup C (`3/10` öğe — `30.00` puanlık farkın tamamı):** `rb1-cls-010-03`, `rb1-cls-073-02`, `rb1-cls-079-04`. Bu `3` öğede `small` `9/9` (`3/3` × `3`), `large (on)` ise `0/9` (`3` `length` kesilmesi + `6` `stop` farklı sınıf seçimi) almıştır. Farkı `3` `length` kesilmesi (`10.0` puan) + düşünme açıkken aşırı yorumlama / çok-ipuçlu metinde sınıf ayrışması (`6` `stop` çağrısı, `20.0` puan) oluşturur.

---

## 2. Katman ve Mod Özeti (`n=10` Öğe, `120` Kayıt)

| Katman (Mod) | Ort. Puan | Doğru Çağrı | 2/3 Geçer Öğe | `finish_reason="length"` | Boş `content` | Markdown / Satır Sonu | Seçenekler İçi Yanıt | Ort. Çıktı Token | Ort. Gecikme (s) |
| :--- | ---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: |
| `small` (`off`, `max=256`) | **70.00** | `21/30` | `7/10` | `0/30` | `0/30` | `0/30` | `27/30` | `5.0` | `3.22` |
| `medium` (`off`, `max=256`) | **60.00** | `18/30` | `6/10` | `0/30` | `0/30` | `0/30` | `29/30` | `4.8` | `2.56` |
| `large` (`on`, `max=4096`) | **40.00** | `12/30` | `4/10` | `3/30` | `3/30` | `0/30` | `23/30` | `988.8` | `50.54` |
| `large` (`off`, `max=256`) | **46.67** | `14/30` | `4/10` | `0/30` | `0/30` | `2/30` | `30/30` | `5.4` | `1.03` |

*Notlar:*
- `small` ve `medium` katmanlarında "Seçenekler dışı" görünen `3` ve `1` çağrı, `rb1-cls-010-04` öğesinde modellerin `'Onay veya Red'` biçimindeki birleşik seçeneği aynen üretmesinden kaynaklanır.
- `large (on)` katmanındaki `7` seçenek-dışı çağrının `3`'ü `length` kesilmesi (`''`), `3`'ü `rb1-cls-010-04` (`'Onay veya Red'`), `1`'i ise `rb1-cls-034-04` r0'daki İngilizce yanıt (`'Risky'`) kaynaklıdır.

---

## 3. `10` Öğenin Tam Çevrimdışı Dökümü ve Kök Neden Sınıflandırması

| Öğe (`difficulty`) | Altın Etiket (`gold_answer`) | `small` (r0 / r1 / r2) | `medium` (r0 / r1 / r2) | `large (on)` (r0 / r1 / r2) | `large (off)` (r0 / r1 / r2) | Grup & Kök Neden |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `rb1-cls-015-01` (`easy`) | `'Vardiya Devri'` | **3/3** `'Vardiya Devri'` | **3/3** `'Vardiya Devri'` | **3/3** `'Vardiya Devri'` (`143–161t`) | **1/3** `'Vardiya Devri'`, `'Duyuru'` ×2 | **A:** Tam mutabakat (`large off` gürültüsü hariç) |
| `rb1-cls-023-04` (`hard`) | `'Duyuru'` | **3/3** `'Duyuru'` | **3/3** `'Duyuru'` | **3/3** `'Duyuru'` (`160–205t`) | **3/3** `'Duyuru'` | **A:** Tam mutabakat |
| `rb1-cls-059-01` (`easy`) | `'Onaylandı'` | **3/3** `'Onaylandı'` | **3/3** `'Onaylandı'` | **3/3** `'Onaylandı'` (`447–705t`) | **2/3** `'Onaylandı'`, `'Beklemede'` | **A:** Tam mutabakat |
| `rb1-cls-082-03` (`hard`) | `'karşı'` | **3/3** `'karşı'` | **3/3** `'karşı'` | **3/3** `'karşı'` (`181–289t`) | **3/3** `'karşı'` | **A:** Tam mutabakat |
| `rb1-cls-010-04` (`hard`) | `'Red'` | **0/3** `'Onay veya Red'` ×3 | **0/3** `'Onay'` ×2, `'Onay veya Red'` | **0/3** `'Onay veya Red'` ×3 (`1322–2223t`) | **0/3** `'**Revizyon Talebi**'`, `'Bütçe Kesintisi'` ×2 | **B:** `Seçenekler:` satırında `..., Onay veya Red.` biçim belirsizliği + çok-ipuçlu metin |
| `rb1-cls-034-04` (`hard`) | `'Belirsiz'` | **0/3** `'Riskli'` ×3 | **0/3** `'Riskli'` ×3 | **0/3** `'Risky'` (`686t`), `'Riskli'` ×2 (`339–387t`) | **1/3** `'Belirsiz'`, `'Riskli'` ×2 | **B:** Tartışmalı sentetik altın etiket (`son kullanma tarihi geçmiş ürünler hâlâ rafta` → modellerce `'Riskli'`); `large (on)` r0 dil kayması (`'Risky'`) |
| `rb1-cls-036-04` (`hard`) | `'Belirsiz'` | **0/3** `'Uygunsuz'` ×3 | **0/3** `'Uygunsuz'` ×2, `'Uygun'` | **0/3** `'Uygunsuz'` ×3 (`324–584t`) | **1/3** `'Belirsiz'`, `'Şartlı'`, `'Uygun'` | **B:** Tartışmalı sentetik altın etiket (liman ekinde güvenlik sınırı yok → denetim açısından `'Uygunsuz'` yorumlanıyor) |
| `rb1-cls-010-03` (`hard`) | `'Bütçe Kesintisi'` | **3/3** `'Bütçe Kesintisi'` | **3/3** `'Bütçe Kesintisi'` | **0/3** `''` (`length`, `4096t`), `'Revizyon Talebi'` ×2 (`643t`, `1038t`) | **3/3** `'Bütçe Kesintisi'` | **C:** Saf thinking regresyonu (`large off` dahil herkes `3/3`, `large on` r0 kesilme + r1/r2 aşırı yorumlama) |
| `rb1-cls-073-02` (`medium`) | `'Dağıtım Merkezi Gecikmesi'` | **3/3** `'Dağıtım Merkezi Gecikmesi'` | **3/3** `'Dağıtım Merkezi Gecikmesi'` | **0/3** `'Transfer Planlama Hatası'` ×3 (`338–700t`) | **0/3** `'Rezervasyon Veri Tutarsızlığı'` ×3 | **C:** Çok-ipuçlu metinde `glm-5.3` sınıf ayrışması (`large` her iki modda da farklı yanlış sınıf seçti) |
| `rb1-cls-079-04` (`hard`) | `'yönlendirme'` | **3/3** `'yönlendirme'` | **0/3** `'fatura'` ×3 | **0/3** `''` ×2 (`length`, `4096t`), `'fatura'` (`2440t`) | **0/3** `'**duyuru**'`, `'duyuru'` ×2 | **C:** Metin 5 sınıf adını birden içeriyor; net öncelik kuralı yok (`medium` ve `large on` r2 `'fatura'`, `large off` `'duyuru'`) |

### Kök Nedenlerin Ayrıntısı

- **Grup B — İstem biçim kusuru (`rb1-cls-010-04`) ve tartışmalı sentetik altın etiketler (`rb1-cls-034-04`, `rb1-cls-036-04`):**
  - `rb1-cls-010-04` isteminin seçenek satırı `Seçenekler: Bütçe Artışı, Bütçe Kesintisi, Revizyon Talebi, Onay veya Red.` şeklindedir. Son iki sınıf iki tekil sözcük olduğundan (`Onay`, `Red`) hem `small` (`3/3`), hem `medium` (`1/3`), hem de `large (on)` (`3/3`, `1.322–2.223` çıktı token'ı harcayarak) `"Onay veya Red"` öbeğini **tek bir birleşik sınıf adı** sanıp doğrudan onu çıktı vermiştir. `gold_answer` ise yalnız `'Red'`'dir.
  - `rb1-cls-034-04` ve `rb1-cls-036-04` öğelerinde tüm modeller baskın biçimde `'Riskli'` ve `'Uygunsuz'` yanıtını seçerken sentetik altın etiket `'Belirsiz'` olarak atanmıştır. Ayrıca `rb1-cls-034-04` r0'da `large (on)` `'Risky'` diyerek İngilizce karşılık üretmiştir (`0` puan).
- **Grup C — `small` (`70.00`) vs `large (on)` (`40.00`) arasındaki `30.00` puanlık fark:**
  - **`rb1-cls-010-03` (saf düşünme-açık regresyonu):** `small` (`3/3`), `medium` (`3/3`) ve **`large (off)` (`3/3`)** aynı modelle/istemle `'Bütçe Kesintisi'` derken, yalnız `large (on)` düşünme sürecinde ikincil ipucuna (`ek bütçe talep etti ... onaylamadı`) odaklanarak `r1`/`r2`'de `'Revizyon Talebi'` üretmiş, `r0`'da ise `4.096` token düşünüp `response_text == ""` bırakmıştır.
  - **`rb1-cls-073-02` (çok-ipuçlu sentetik metin):** Metin hem `Dağıtım merkezinden çıkan`, hem `bölgesel depo aktarımındaki barkod okuma arızası`, hem `rezervasyon kayıtları doğruydu` ifadelerini taşır. `small` ve `medium` `3/3` altın etiketi seçerken `glm-5.3` hem `thinking=on` (`'Transfer Planlama Hatası'`), hem `thinking=off` (`'Rezervasyon Veri Tutarsızlığı'`) modunda farklı seçeneklere kaymıştır.
  - **`rb1-cls-079-04` (beş sınıfın tamamının metne gömülmesi + düşünme döngüsü):** Metin (`Duyuruda belirtilen ölçüm sonuçlarına rağmen kalibrasyon tarihi güncellenmemiş; yönlendirme metni ise fatura kesimini işaret ediyor.`) 5 seçenek adının tamamını (`duyuru`, `ölçüm`, `kalibrasyon`, `yönlendirme`, `fatura`) harfiyen içerir ve metinde öncelik kuralı yoktur. Bu belirsizlik `large (on)` modelini `r0` ve `r1`'de `4.096` token'lık düşünme döngüsüne sokmuş, `r2`'de `2.440` token sonunda `medium` gibi `'fatura'` cevabına götürmüştür (`large (off)` ise `'duyuru'` seçmiştir).

---

## 4. Puanlayıcı ve Toplayıcı Doğrulaması (`metrics.py` & `collect.py`)

1. **`collect.py` alan ayrıştırması:** [`src/sayzek/sim/collect.py`](../../../../src/sayzek/sim/collect.py#L861) yanıt metnini `response_text=str(message.get("content") or "")` olarak kaydeder; `reasoning` / `reasoning_content` alanları hiç okunmaz (`collect.py:573-574`). Dolayısıyla `large (on)` çağrılarının `40.00` almasının nedeni düşünme metninin `exact_label_score`'a girmesi **değildir**.
2. **`exact_label_score` normalleştirmesi:** [`src/sayzek/scoring/metrics.py`](../../../../src/sayzek/scoring/metrics.py#L19-L33) `_clean_for_em_f1` içinde `normalize_turkish(text)` ve `_PUNCT_STRIP_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)` uygular. Doğrudan kayıt doğrulaması:
   - `rb1-cls-010-04` `large (off)` r0: ham `'**Revizyon Talebi**'` → temiz `'revizyon talebi'` (altın `'red'`, puan `0.0`).
   - `rb1-cls-079-04` `large (off)` r0: ham `'**duyuru**'` → temiz `'duyuru'` (altın `'yönlendirme'`, puan `0.0`).
   - Markdown yıldızları veya noktalama yüzünden puan kaybeden **tek bir kayıt bile (`0/120`) yoktur**.
3. **Alt-dize (`substring`) taraması:** Başarısız `55/120` çağrı içinde tahminin `gold_answer`'ı alt-dize olarak içerdiği (ya da tersi) tek örnek `rb1-cls-010-04`'teki `7` adet `'Onay veya Red'` yanıtıdır (`gold_answer='Red'`). Bu hata puanlayıcıdan değil, `Seçenekler:` satırının virgül + `veya` bağlacıyla yazımının son iki tek-kelimelik etiketi tek seçenek gibi göstermesinden kaynaklanır.

---

## 5. `v1_draft2.jsonl` Geneli Tarama (`n=492`) ve Öneriler

Aynı örüntülerin `classification` paketinin tamamındaki (`data/routebench/v1_draft2.jsonl`, `n=492`) yaygınlığı çevrimdışı taranmıştır:

| Ölçüm (`v1_draft2.jsonl`, `classification`, `n=492`) | Değer | Not |
| :--- | :---: | :--- |
| Zorluk dağılımı (tam küme) | `easy=123` (`%25.0`), `medium=123` (`%25.0`), `hard=246` (`%50.0`) | Duman `n=10` örneklemi (`seed=42`) rastlantısal olarak **`hard=7, easy=2, medium=1`** (`%70` hard) çekmiştir; küçük örneklem `hard` ağırlıklıdır |
| `Seçenekler:` satırında `, ... veya ...` bağlacı | **`492/492`** (`%100.0`) | Tüm öğeler son iki seçeneği `veya` ile birleştirir |
| Doğru bölme (`,\s*\|\s+veya\s+`) sonrası seçenek dışı altın | **`0/492`** (`%0.0`) | `veya` doğru bölündüğünde tüm altın etiketler seçenek listesindedir |
| Altın etiketin son `"X veya Y"` çiftinde yer alması | **`228/492`** (`%46.3`) | Tek-sözcüklü `"X veya Y"` sonu en sık örnekler: `uygunsuz veya belirsiz` (`12`), `Uygunsuz veya Belirsiz` (`8`), `talep veya belirsiz` (`8`), `duyuru veya yönlendirme` (`8`), `Onay veya Red` (`4`, `rb1_cls_t010`) |
| `Metin:` içinde ≥ `2` seçenek etiketinin birebir geçmesi | **`50/492`** (`%10.2`); `hard` içinde **`42/246`** (`%17.1`) | Çok-ipuçlu sentetik metinler özellikle `hard` katmanında yoğunlaşır |

### Aksiyon Önerileri (Kod / Puanlayıcı Değişikliği Olmadan)

1. **`exact_label_score` ve `max_tokens=4096` değiştirilmemeli:** Puanlayıcı temiz çalışmaktadır ve Aşama 3 `large` `max_tokens=4096` kararı (`5/150` düşünme döngüsü kesilmesi, kesilmeyen tekrarlarda da etiket hatası) bu incelemeyle tutarlıdır.
2. **Faz 1.2 insan doğrulaması (`05-faz1-veri-uretimi.md` §5.3) öncelik listesi:** 200 öğelik insan gözden geçirmesinde şu kalıplara öncelik verilmelidir:
   - Tek-sözcüklü `"X veya Y"` sonlu seçenek listeleri (`rb1_cls_t010` `Onay veya Red` başta olmak üzere) — seçenekleri ayırıcı biçimde (`1) ..., 2) ...` ya da yalnızca virgülle) netleştirmek,
   - `Metin:` içinde birden çok sınıf adının geçtiği `hard` öğeler (`rb1-cls-079-04` vb., `42/246`),
   - Tartışmalı `'Belirsiz'` altın etiketli kalıplar (`rb1-cls-034-04`, `rb1-cls-036-04`).
3. **Beklenen Aşama 3 oracle davranışı:** `small`'un geçip `large`'ın kaldığı (`rb1-cls-010-03`, `rb1-cls-073-02`, `rb1-cls-079-04`) durumlar puanlama hatası değil gerçek katman/düşünme-modu davranış farklılığıdır; `scripts/label_oracle.py` çalıştırıldığında [`oracle_label(..., non_monotonic=True)`](../../../../src/sayzek/scoring/oracle.py#L54-L66) bayrağıyla doğal biçimde yakalanacaktır.

---

### Uyarılar
- Bu rapor yalnızca `runs/store-v1` içindeki `10` duman `classification` öğesi (`120` çağrı) ve `data/routebench/v1_draft2.jsonl` metin taraması üzerinedir; diğer paketler (`extraction`, `numeric`, `comparison`, `agent`) ve kod dosyaları değiştirilmemiştir.
- Açık taslak PR #41 ile çakışma yaratmamak için [`docs/phases/faz-1.md`](../../../phases/faz-1.md) bu dalda güncellenmemiştir.

### Doğrulayamadıklarım
- `large (on)` çağrılarının iç düşünme (`reasoning_content`) metinleri `runs/store-v1` deposunda saklanmadığı için (`collect.py:573-574`) modellerin tam düşünme zincirleri doğrudan okunamamıştır; aşırı yorumlama ve düşünme döngüsü tanısı `tokens_out`, `finish_reason` ve nihai `response_text` değerlerinden çıkarılmıştır.
- Kalan `482/492` `classification` öğesi henüz EVREN katmanlarına gönderilmediğinden tam kümedeki katman bazlı `classification` puan sıralaması henüz doğrulanmamıştır.

### Test edilmeyen varsayımlar
- Tam `train+val` (`1768` öğe) toplandığında, özellikle `easy` ve `medium` zorluk oranları dengeye gelince (`easy %25`, `medium %25`, `hard %50`; dumanda `%70` hard), `small` ile `large (on)` arasındaki farkın duman örneklemindeki `30.00` puandan daha daralabileceği veya `AUD-RES-09d` (`thinking=off`) avantajının değişebileceği varsayımı henüz test edilmemiştir.
