# 10 — `comparison` Paketi İnsan Kalibrasyon ve Puanlama Kılavuzu (`ADR-010`)

> **Amaç:** `ADR-010` uyarınca `comparison` (çok kaynaklı karşılaştırma) paketindeki bağımsız yargıç veya insan puanlama doğrulaması için dondurulmuş `100` öğelik `train`-only kalibrasyon setinin puanlama kurallarını, 5 çözülmüş örneği, bağımsızlık protokolünü ve `Cohen κ` hesaplama adımlarını tanımlar.

---

## 1. Kalibrasyon seti ve kör sayfalar

D1 ve D2 birbirinden bağımsız olarak **300 yanıtı** puanlar. Her kişi yalnız kendi CSV’sini ve bu kılavuzu alır. Her satırda yalnız o satırın soru, kaynak, rubrik ve yanıtını kullan. Aynı sorunun diğer yanıtlarını sıralama veya birbiriyle kıyaslama.

| Dosya | Kapsam | Kullanım |
| --- | --- | --- |
| `runs/comparison_cal/sheet_d1.csv` | 300 satır | Yalnız D1 |
| `runs/comparison_cal/sheet_d2.csv` | 300 satır | Yalnız D2 |
| `runs/comparison_cal/cal100_r0_blind.csv` | 100 öğe × 3 yanıt, 0 eksik | Değiştirilmeden saklanan asıl sayfa |
| `runs/comparison_cal/cal100_r012_blind.csv` | 900 satır, 0 eksik | Bilgi amaçlı, gönderilmez |

**Dosya bütünlüğü.** Birincil sayfanın ve iki teslim kopyasının başlangıç baytları aynıdır. Üçü de UTF-8 BOM içerir. Her kopyada 1.158 etkin R hücresi ve değiştirilmemesi gereken 642 `N/A` hücresi vardır. `runs/comparison_cal/SHA256SUMS` başlangıç dosyalarının, gizli eşlemenin ve kalibrasyon JSONL’sinin özetlerini içerir. Doldurulmuş kopyaların özeti değişir. Eşleme dosyaları (`*_key.csv`) ve özet listesi koordinatörde kalır.

**Öğe seçimi.** [Dondurulmuş küme](../../data/routebench/calibration/comparison_cal100_v1.jsonl) için [sabitlenen SHA-256](../../data/routebench/calibration/comparison_cal100_v1.sha256) doğrulandı. [Seçim betiği](../../scripts/build_comparison_calibration_set.py) model yanıtlarına bakmadan `seed=42` ile 67 şablondan 25 kolay, 25 orta ve 50 zor öğe seçti. Şablon başına en çok iki öğe var. Draft4 bölüm manifestine göre 100 öğenin tamamı eğitim bölümünde. Doğrulama veya test bölümünden öğe yok. Eğitim ve doğrulama dosyasıyla karşılaştırıldığında 100 sorunun da istemleri ve rubrikleri aynı.

**Yanıt seçimi.** [Dışa aktarım betiği](../../scripts/export_comparison_labeling_sheet.py) kayıtları salt okunur `runs/store-v1` deposundan [draft4 yapılandırması](../../configs/experiments/routebench-v1-draft4-trainval-think.yaml) ve `configs/models.yaml` ile hesaplanan kesin anahtarlarla buldu. Birincil sayfada yalnız `repeat_idx=0` kullanıldı. Öğeler kimlik sırasındadır. Yanıtlar her öğe içinde `seed=42` ile karıştırıldı. `--require-complete` ve `--excel-bom` seçenekleri iki dökümde de açıktı.

### Körlük denetimi

Birincil sayfada düşünme izi, model kimliği veya kendini tanıtma ifadesi bulunmadı. Hiçbir katmanın bir sıradaki payı %45’i aşmadı. 32 yanıt çıktı sınırına ulaştı. Bunlardan biri boştu. Yalnız boşluk içeren yanıt yoktu. Yanıtlar depodaki halleriyle aktarıldı. Satır kimlikleri ve çok satırlı hücreler CSV’den geri okunarak doğrulandı. Yanıt uzunluğundan kalite veya kimlik çıkarma.

---

## 2. Puanlama Kuralları

> Yalnızca etkin R sütunlarını doldur. `N/A` hücrelerini olduğu gibi bırak. `genel_puan` isteğe bağlıdır. Teslimlerin analizinde genel puan R hücrelerinden yeniden hesaplanır. Girilen değer tutarsızsa analiz hata verir.

1. **Rubrik maddesi başına ikili puanlama (`R1..Rk` → `0` veya `1`):**
   - `1`: Aday yanıt (`yanit`), ilgili rubrik maddesindeki temel olguyu, sayısal değeri, yönü veya ilişkiyi `kaynaklar` ile çelişmeden doğru biçimde ifade ediyor.
   - `0`: Madde eksik, belirsiz, yanlış sayı/varlık içeriyor, olumsuzluk/yön ters çevrilmiş veya `kaynaklar` ile çelişiyor.
   - O öğede geçerli rubrik madde sayısı `k < n` ise `R(k+1)..Rn` sütunları `N/A` bırakılır ve değiştirilmez.
2. **Genel puan (`genel_puan`, `0–100`):**
   - Madde puanlarının yüzdelik ortalaması olarak hesaplanır: `round(100 * sum(R_1..R_k) / k)`.
   - `PREREG.md` §2 gereği oracle yeterlilik eşiği **`genel_puan ≥ 80`**'dir.
3. **Uzunluk ödüllendirilmez (`ADR-010` verbosity bias önlemi):**
   - Uzun, süslü, genelleyici veya kaynakta olmayan ek yorumlar içeren bir yanıt **yalnız rubrikte karşılığı varsa** `1` alır; aynı bilgiyi kısa ve madde madde veren yanıtla uzun yanıt arasında hiçbir puan farkı yoktur.
   - Rubrikte açıkça istenmeyen fazla bilgi tek başına ceza sebebi değildir; **ancak** fazla bilgi diğer rubrik maddesiyle çelişiyor veya yanlış sayı/varlık üretiyorsa ilgili madde `0` alır (`not` sütununa kısaca yazılır).
4. **Boş, kesilmiş veya alakasız yanıtlar:**
   - Yanıt boşsa veya yarım kesildiği için rubrik maddesi tamamlanamıyorsa o madde `0` alır (`not` alanına `"bos"` veya `"kesilmis"` eklenebilir).

---

## 3. Çözülmüş Örnekler (Kalibrasyon Setinin Dışından 5 `train` Öğesi)

> Aşağıdaki 5 öğenin tamamı `v1_draft2` `train` bölünmesinden olup şablonları da dahil olmak üzere `comparison_cal100_v1.jsonl` **dışındadır**.

### Örnek 1 — Kısa ve Öz Tam Puan (`rb1-cmp-010-01`, `easy`, 3 madde)
- **Soru:** Hangi teklif, vardiya devir tesliminde otomatik rapor oluşturma özelliği sunmaktadır?
- **Rubrik:** `R1:` Teklif C olarak belirtilmiştir. | `R2:` Otomatik rapor oluşturma özelliği vurgulanmıştır. | `R3:` E-posta ile gönderimden bahsedilmiştir.
- **Örnek Aday Yanıt:**
  `- Teklif C (FaturaTakip) vardiya sonunda otomatik devir raporu oluşturur ve raporu ilgili yöneticilere e-posta ile gönderir.`
- **Puanlama:** `R1 = 1`, `R2 = 1`, `R3 = 1` → **`genel_puan = 100`** (`round(100 * 3 / 3)`).
- **İlke Notu:** Yanıt 2 satır bile değildir ama tüm rubrik maddelerini net içerdiği için tam `100` puan alır; uzun açıklama aranmaz.

### Örnek 2 — Uzun/Süslü Ama Eksik Yanıt (`rb1-cmp-011-02`, `medium`, 4 madde)
- **Soru:** Yeni prosedür ve ek prosedür birlikte değerlendirildiğinde, vardiya devrinde kalite kontrol biriminin sorumlulukları nelerdir?
- **Rubrik:** `R1:` Numune kontrolünün her vardiya sonunda yapıldığı belirtilir. | `R2:` Numunelerin son üretilen partiden alındığı belirtilir. | `R3:` Sonuçların dijital forma yüklendiği belirtilir. | `R4:` Sonuçların vardiya amirinin onayına sunulduğu belirtilir.
- **Örnek Aday Yanıt:**
  `Fabrika üretim süreçlerinde şeffaflık ve izlenebilirlik modern kalite güvencesinin temel taşıdır. Yeni düzenlemelerle birlikte eski sözlü devir alışkanlığı terk edilerek kurumsal bir yapıya geçilmiştir. Bu çerçevede kalite kontrol birimi her vardiya sonunda düzenli denetimler gerçekleştirerek elde ettiği verileri dijital ortamdaki devir formuna kaydetmekle yükümlü hâle getirilmiştir. Böylece geçmiş hataların önüne geçilmesi hedeflenmektedir.`
- **Puanlama:** `R1 = 1` (her vardiya sonunda), `R2 = 0` ("son üretilen partiden" detayı yok), `R3 = 1` (dijital forma kaydetme), `R4 = 0` (vardiya amirinin onayından hiç bahsedilmemiş) → **`genel_puan = 50`**.
- **İlke Notu:** Akıcı ve uzun üslup ek puan kazandırmaz (`< 80`).

### Örnek 3 — Olumsuzluk / Eski–Yeni Karıştırma Hatası (`rb1-cmp-019-02`, `medium`, 4 madde)
- **Soru:** Yeni yönetmelikte raf ömrü takibi için getirilen otomatik uyarı sistemi nasıl çalışır ve eski yönetmelikte bu konuda ne eksikti?
- **Rubrik:** `R1:` Yeni yönetmelikte sensörler aracılığıyla otomatik takip yapıldığı belirtilir. | `R2:` Son kullanma tarihine 30 gün kala uyarı verildiği belirtilir. | `R3:` Eski yönetmelikte otomatik uyarı sistemi olmadığı belirtilir. | `R4:` Eski yönetmelikte sorumluluğun depo sorumlusunda olduğu belirtilir.
- **Örnek Aday Yanıt:**
  `- Yeni yönetmelikte sensörler aracılığıyla raf ömrü otomatik izlenir ve son kullanma tarihine 30 gün kala uyarı üretilir.`
  `- Eski yönetmelikte de temel bir otomatik uyarı mekanizması vardı ancak son kullanma tarihi takibi tümüyle depo sorumlusu olmadan yazılım tarafından yapılıyordu.`
- **Puanlama:** `R1 = 1`, `R2 = 1`, `R3 = 0` (eski yönetmelikte uyarı sistemi **yoktu**, tersini söylemiş), `R4 = 0` ("depo sorumlusu olmadan" diyerek sorumluluğu ters çevirmiş) → **`genel_puan = 50`**.

### Örnek 4 — Varlık ve Sayı Çaprazlama Hatası (`rb1-cmp-025-03`, `hard`, 4 madde)
- **Soru:** Her iki şubenin onay oranlarını hesaplayarak karşılaştırınız. Hangi şubenin onay oranı daha yüksektir ve bu fark yüzde kaç puandır?
- **Rubrik:** `R1:` Mavişehir için onay oranı %75 olarak hesaplanır. | `R2:` Kuzeyvadi için onay oranı %70 olarak hesaplanır. | `R3:` Mavişehir'in onay oranının daha yüksek olduğu belirtilir. | `R4:` Aradaki farkın 5 yüzde puan olduğu ifade edilir.
- **Örnek Aday Yanıt:**
  `- Kuzeyvadi şubesinin onay oranı %75 (45/60), Mavişehir şubesinin onay oranı %70'tir.`
  `- Kuzeyvadi, Mavişehir'den 5 yüzde puan daha yüksek onay oranına sahiptir.`
- **Puanlama:** `R1 = 0` (Mavişehir'e %70 demiş), `R2 = 0` (Kuzeyvadi'ye %75 demiş), `R3 = 0` (yanlış şubeyi yüksek göstermiş), `R4 = 1` (farkın 5 yüzde puan olduğu sayısal fark olarak ifade edilmiş; *ancak bütünüyle yanlış kıyas içerdiği `not` sütununa `"varliklar_ters_cevrilmis"` diye işlenir*) → **`genel_puan = 25`**.

### Örnek 5 — Kısmi Eksiklik (`rb1-cmp-057-03`, `hard`, 3 madde)
- **Soru:** Kuzey Şube'nin dizel tüketimi artarken Güney Şube'nin dizel tüketimi azalmıştır. Bu durumun olası nedenlerini iki şubenin raporlarındaki bilgilere dayanarak açıklayın.
- **Rubrik:** `R1:` Kuzey Şube'de araç filosunun yaşlanması dizel tüketimini artırmıştır. | `R2:` Güney Şube'de elektrikli araç şarj istasyonları yaygınlaşmıştır. | `R3:` Güney Şube'de elektrikli araç kullanımı dizel tüketimini azaltmıştır.
- **Örnek Aday Yanıt:**
  `- Kuzey Şube'de dizel tüketiminin artışı araç filosunun yaşlanmasından kaynaklanmaktadır.`
  `- Güney Şube'de ise elektrikli araç kullanımı yaygınlaştığı için dizel tüketimi düşmüştür.`
- **Puanlama:** `R1 = 1`, `R2 = 0` ("elektrikli araç şarj istasyonlarının yaygınlaşması" yerine yalnız araç kullanımından söz etmiş), `R3 = 1` → **`genel_puan = 67`** (`round(100 * 2 / 3)`).

---

## 4. `D1` ve `D2` Bağımsızlık Kuralları (`docs/scope.md` §4 & `PREREG.md` §6)

1. **Anonimlik:** Tüm dosya, e-tablo ve raporlarda değerlendiriciler yalnızca **`D1`** ve **`D2`** kodlarıyla anılır; gerçek isim hiçbir dosyaya yazılmaz.
2. **Yapay zekâ yasağı:** Puanlama sırasında rubrik değerlendirmesi veya özetleme için hiçbir LLM/AI aracı kullanılmaz.
3. **Repo ve altın cevap yasağı:** `D1` ve `D2` kaynak kod deposuna, `gold_answer` alanlarına veya katman/model anahtar dosyasına (`*_key.csv`) erişmez; yalnızca kör CSV içindeki `soru`, `kaynaklar`, `rubrik_maddeleri` ve `yanit` sütunlarını okur.
4. **Kör iletişim yasağı:** İki değerlendirici puanlama tamamlanıp teslim edilene kadar birbirleriyle öğe veya puan hakkında görüşmez.
5. **Uzunluk yanlılığından kaçınma:** Kısa doğru yanıt ile uzun doğru yanıt aynı rubrik puanını alır.

---

## 5. Teslimden sonra uyum ve uzunluk denetimi

Bu adımı koordinatör yürütür. İki sayfanın `row_id` kümeleri, sabit sütunları ve `N/A` yerleri asıl kör sayfayla karşılaştırılır. Eksik, yinelenen veya değiştirilmiş satırlar düzeltilmeden hesaplama yapılmaz. Değerlendiriciler aynı satır ve madde sırasıyla eşleştirilir.

1. Her değerlendirici için etkin hücrelerin tamamının `0` veya `1` olduğu kontrol edilir. Genel puan §2’deki formülle yeniden hesaplanır. Boş `genel_puan` kabul edilir. Girilmiş bir değer hesapla uyuşmazsa analiz hata verir.
2. [Cohen κ](../../src/sayzek/stats/agreement.py) hem `genel_puan ≥ 80` kararları için (hedef κ ≥ 0,80) hem de tüm etkin madde çiftleri bir araya getirilerek hesaplanır. `N/A` hücreleri dışarıda kalır.
3. İki teslim tamamlandıktan sonra koordinatör eşlemeyi açar ve yanıtın karakter sayısıyla puan arasındaki Spearman korelasyonunu inceler. Katman bazında raporlama yalnız bu aşamada yapılır.

Bu adımlar [`scripts/check_comparison_returns.py`](../../scripts/check_comparison_returns.py) ile yürütülür. Türkçe Excel’in yazdığı `;` ayırıcısı ve hücre içindeki CRLF satır sonları kabul edilir. Bunun dışında sabit bir sütunda, bir `N/A` hücresinde veya satır kümesinde değişiklik varsa betik satır kimliklerini ve sütunları listeleyip çıkış kodu `1` ile durur. Sabit metin değişmişse, örneğin Excel `=` ile başlayan bir yanıtı formül saymışsa, değerlendiriciden yalnız R hücrelerini asıl sayfaya aktarmasını değil, düzeltilmiş dosyayı yeniden göndermesini iste.

```powershell
uv run python scripts/check_comparison_returns.py check --original runs/comparison_cal/cal100_r0_blind.csv --returned runs/comparison_cal/sheet_d1.csv
uv run python scripts/check_comparison_returns.py agreement --original runs/comparison_cal/cal100_r0_blind.csv --d1 runs/comparison_cal/sheet_d1.csv --d2 runs/comparison_cal/sheet_d2.csv --out-json runs/comparison_cal/human_agreement.json
```

Yargıçla karşılaştırmada [`analyze_judge_calibration.py analyze`](../../scripts/analyze_judge_calibration.py) komutuna `--blind-sheet runs/comparison_cal/cal100_r0_blind.csv` verilir. Böylece insan sayfası aynı denetimden geçer ve uzunluk–puan korelasyonundaki yanıt uzunlukları Excel’den dönen kopyadan değil asıl sayfadan alınır.

---

## 6. Raporlama

**Uyarılar**

Dışa aktarım tamamlandı. Boş ve kesilmiş yanıtlar §2.4 kapsamındadır. Yanıt metni üzerinde düzeltme yapılmadı.

**Doğrulayamadıklarım**

D1 ve D2 puanları henüz teslim edilmedi. İnsanlar arası κ ve uzunluk–puan ilişkisi teslimlerden sonra ölçülecek.

**Test edilmeyen varsayımlar**

Seçilen eğitim öğelerindeki rubrik çeşitliliğinin tüm karşılaştırma paketini ne kadar temsil ettiği bilinmiyor.
