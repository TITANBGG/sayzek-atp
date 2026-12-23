# Kart N — `comparison` Rubriklerinde Ayrıntı Ödüllendirmesi (Uzunluk Yanlılığı) Analizi

> **Kapsam Sınırı:** Bu analiz yalnızca `train + val` bölünmesindeki `56` bayraklı öğe (`46 train + 10 val`, `v1_draft2.jsonl`) ve `runs/store-v1` duman deposu üzerinden yapılmıştır (**0 EVREN tokenı**, veri değişikliği yok, `0` `test` öğesi incelendi).

---

## 1. `train + val` 56 Bayraklı Öğenin Sınıflandırması (`A / B / C / D`)

### Özet Dağılım (`n = 56`: `46 train + 10 val`)

| Sınıf | Anlamı | Öğe | Oran | `train` / `val` | `easy` / `medium` / `hard` |
| :---: | :--- | :---: | :---: | :---: | :---: |
| **A** | **Gerçek çelişki** (rubrik `gold_answer` ile çelişiyor) | **1** | `%1,8` | `1` / `0` | `0` / `0` / `1` |
| **B** | **Ayrıntı ödülü** (rubrik sorunun istemediği olguyu puanlıyor) | **23** | **`%41,1`** | `20` / `3` | **`18`** / `2` / `3` |
| **C** | **Meşru kapsam** (soru istiyor, `gold_answer` eksik bırakmış) | **10** | `%17,9` | `10` / `0` | `1` / `3` / `6` |
| **D** | **Yanlış pozitif** (Kart M sözcüksel kuralının sınırları) | **22** | `%39,3` | `15` / `7` | `4` / `2` / `16` |
| **Toplam** | — | **56** | `%100,0` | `46` / `10` | `23` / `7` / `26` |

- **Ana bulgu:** Bayrakların **`%41,1`'i (`23/56`) doğrudan B sınıfı ayrıntı ödülüdür** ve bunların **`%78,3`'ü (`18/23`) `easy`** öğelerde toplanmaktadır (`13` öğede kazanan dışındaki elenen seçeneklerin değerleri, `7` öğede sorulmayan `Kaynak N` teyit/kılavuz atıfları, `3` öğede sorulmayan ara fark/dönem tekrarı puanlanmaktadır).

### Tüm `56` Öğenin Sınıflandırma Listesi

| # | Öğe Kimliği | Bölünme / Zorluk | Sınıf | Tek Satır Gerekçe (Soru Metnine Göre) |
| :-: | :--- | :---: | :---: | :--- |
| 1 | `rb1-cmp-003-01` | `train` / `easy` | **B** | Soru yalnız "kaçar yıldır?" diye sorarken `R3` sorulmayan "1 yıl artış" farkını puanlıyor. |
| 2 | `rb1-cmp-005-04` | `train` / `hard` | **C** | Soru dört metrik üzerinden kıyas isterken `gold_answer` sayı değerlerini yazıp "Güney Şube" adını atlamış. |
| 3 | `rb1-cmp-009-01` | `val` / `easy` | **D** | Soru yalnız tek şubenin talep sayısını ister; `"Kuzey Bölge Şubesi"` stem-eşleşme ayrımı kaynaklı yanlış pozitif. |
| 4 | `rb1-cmp-009-04` | `val` / `hard` | **D** | Soru zaten Güney Şubesi'ni soruyor; `R1` şube adını tekrarlıyor, `gold_answer` tek şubeli yanıtta adı kısaltmış. |
| 5 | `rb1-cmp-014-01` | `train` / `easy` | **B** | Soru yalnız en düşük tedarikçi ve fiyatını sorarken `R3` elenen `42 TL` ve `45 TL` tekliflerini istiyor. |
| 6 | `rb1-cmp-015-01` | `train` / `easy` | **B** | Soru yalnız eski/yeni yönetmelik sınırını sorarken `R3` sorulmayan 2024 geçiş kılavuzunu puanlıyor. |
| 7 | `rb1-cmp-018-03` | `train` / `hard` | **D** | Soru üç programı soruyor; `gold_answer` `Kaynak N` yerine `K1/K2/K3` kısaltmasını kullandığı için yanlış pozitif. |
| 8 | `rb1-cmp-018-04` | `train` / `hard` | **D** | Aynı biçimde `gold_answer` `Kaynak N` yerine `K1/K2/K3` kısaltmasını kullanıyor. |
| 9 | `rb1-cmp-019-04` | `train` / `hard` | **D** | Soru "Kaynak 3'teki zorlukları" açıkça istiyor; `gold_answer` maddeyi kaynak numarası yazmadan vermiş. |
| 10 | `rb1-cmp-022-01` | `train` / `easy` | **B** | Soru yalnız en düşük kiralama bedelli teklifi sorarken `R2–R3` elenen Teklif A/C tutarlarını puanlıyor. |
| 11 | `rb1-cmp-026-01` | `train` / `easy` | **B** | Soru yalnız hangi kaynakta bildirim şartı olduğunu sorarken `R2–R3` elenen Kaynak 1/2'nin sürelerini istiyor. |
| 12 | `rb1-cmp-038-04` | `train` / `hard` | **C** | Soru kapsam ve ek maliyet riskini gerekçeli isterken `gold_answer` risk gerekçesindeki `2 yıl`/`4 yıl` sayısını yazmamış. |
| 13 | `rb1-cmp-039-04` | `train` / `hard` | **D** | Soru zaten "2024 yönetmeliği" adını veriyor; `gold_answer` bunu "yeni yönetmelik" olarak ifade etmiş. |
| 14 | `rb1-cmp-050-01` | `train` / `easy` | **B** | Soru yalnız en kısa/uzun sürümleri sorarken `R3` ortadaki elenen "Sürüm A (30 dakika)" bilgisini puanlıyor. |
| 15 | `rb1-cmp-050-03` | `train` / `hard` | **A** | `R4` Sürüm B (`7 iş günü`) için "en uzun" diyerek `gold_answer`'daki Sürüm A (`10 iş günü`) değeriyle doğrudan çelişiyor. |
| 16 | `rb1-cmp-053-01` | `val` / `easy` | **B** | Soruda zaten "2025 ikinci çeyrek" verilmişken `R3` dönem tekrarını ayrı puan maddesi yapmış. |
| 17 | `rb1-cmp-053-03` | `val` / `hard` | **D** | Kural 2 iyileşme farkı (`7 dk`) ile toplam süreyi (`29 dk`) aynı birimde karıştırdığı için yanlış pozitif. |
| 18 | `rb1-cmp-057-02` | `train` / `medium` | **B** | Soru yalnız farkı ve kazanan şubeyi sorarken `R2` kaybeden Kuzey Şube'nin ham yüzdesini (`%15`) istiyor. |
| 19 | `rb1-cmp-067-01` | `train` / `easy` | **B** | Soru yalnız üst sınırları sorarken `R3` yanıtla ilgisiz `"Kaynak 1 eski oranı, Kaynak 2 yeni oranı doğrular"` meta-atıfını istiyor. |
| 20 | `rb1-cmp-067-02` | `train` / `medium` | **B** | Soru süre/onay değişimini sorarken `R4` ayrıca `"Kaynak 3 ... doğrular"` meta-atıfı puanlıyor. |
| 21 | `rb1-cmp-067-03` | `train` / `hard` | **B** | Soru ek onay ve eski eşiği sorarken `R3` ekstra `"Kaynak 1 ve Kaynak 2 bu farkı destekler"` meta-atıfını puanlıyor. |
| 22 | `rb1-cmp-067-04` | `train` / `hard` | **B** | Soru ortak ve yeni gerekçeyi sorarken `R3` fazladan `"Kaynak 1 ... Kaynak 2 ... belirtir"` teyidi istiyor. |
| 23 | `rb1-cmp-078-01` | `train` / `easy` | **B** | Soru yalnız en düşük toplam bedelli teklifi sorarken `R2–R3` elenen Firma A/C fiyatlarını istiyor. |
| 24 | `rb1-cmp-078-02` | `train` / `medium` | **D** | Küçük hata payı (`±%0,02`) "en yüksek doğruluk" demektir; kural 2 sayısal büyüklüğü ters yorumladı. |
| 25 | `rb1-cmp-090-01` | `val` / `easy` | **B** | Soru yalnız en kısa müdahale süreli teklifi sorarken `R2–R3` elenen Teklif A/C sürelerini puanlıyor. |
| 26 | `rb1-cmp-090-03` | `val` / `hard` | **D** | Soru gerekçeli en yoğun programı istiyor; `gold_answer` A/B'yi "Teklif A/B" yerine kısaltarak `"A:"`, `"B:"` yazmış. |
| 27 | `rb1-cmp-090-04` | `val` / `hard` | **D** | `gold_answer`'daki `"2.4M TL"` ile rubrikteki `"2.4 milyon TL"` eşdeğer; birim gösterim farkı. |
| 28 | `rb1-cmp-092-01` | `train` / `easy` | **B** | Soru yalnız ihlal tespit edilen tek raporu sorarken `R2–R3` güncel kalan Kaynak 2/3'ün de yazılmasını istiyor. |
| 29 | `rb1-cmp-100-01` | `train` / `easy` | **D** | `R3` elenen şirketten "bahsedilmez veya karşılaştırma yapılmaz" diyerek negatif kontrol koymuş; sözcüksel tarama `7` sayısını yakaladı. |
| 30 | `rb1-cmp-104-01` | `train` / `easy` | **B** | Soru yalnız hangi bölgede tutarsızlık olduğunu sorarken `R2` normal çıkan Güney Bölge'yi ayrıca puanlıyor. |
| 31 | `rb1-cmp-111-04` | `train` / `hard` | **C** | Soru üç kaynaktan zorlukları isterken `gold_answer` yalnızca "geçiş süreleri" deyip (`12/6/18 ay`) ayrıntısını eksik bırakmış. |
| 32 | `rb1-cmp-113-04` | `train` / `hard` | **C** | Soru Ege ile Marmara kıyasını tam isterken `gold_answer` Marmara'nın manuel azalma oranını (`%30`) atlamış. |
| 33 | `rb1-cmp-114-01` | `val` / `easy` | **B** | Soru yalnız tam uyum sağlayan teklifleri sorarken `R3` kısmen uyumlu elenen Teklif B'yi istiyor. |
| 34 | `rb1-cmp-114-03` | `val` / `hard` | **D** | Soru üç teklifi kıyaslayıp gerekçe istiyor; `gold_answer` `A`/`B`'yi `"Teklif A/B"` yerine harfle yazmış. |
| 35 | `rb1-cmp-117-01` | `train` / `easy` | **B** | Soruda Kuzey Şube zaten verilmişken `R2` istenmeyen `"Kaynak 1'de belirtilmiştir"` meta-atıfını puanlıyor. |
| 36 | `rb1-cmp-117-02` | `train` / `medium` | **C** | Soru iki şubenin sürelerini karşılaştırmayı isterken `gold_answer` `4,5 - 3,8 = 0,7` sayılarının yanına "Kuzey Şube" adını yazmamış. |
| 37 | `rb1-cmp-117-03` | `train` / `hard` | **D** | `gold_answer` `%83,3` / `%76,2`, rubrik yuvarlanmış `"yaklaşık %83"` / `"%76"` yazdığı için ondalık fark yanlış pozitifi. |
| 38 | `rb1-cmp-117-04` | `train` / `hard` | **C** | Soru "Kaynak 3 notunu Kaynak 1 ve 2 ile doğrulayın" derken `gold_answer` kaynak atıflarını yazmadan özetlemiş. |
| 39 | `rb1-cmp-121-01` | `train` / `easy` | **D** | Soru zaten Kuzey Liman Şubesi'ni soruyor; `R1` şube adını tekrarlıyor, `gold_answer` tek sayıyla kısa yanıt vermiş. |
| 40 | `rb1-cmp-121-03` | `train` / `hard` | **D** | `gold_answer` `"≈ %31"` yuvarlarken rubrik kesir karşılığı `%31,25` yazdığı için sayı eşleşme farkı. |
| 41 | `rb1-cmp-122-01` | `train` / `easy` | **B** | Soru yalnız en kısa teslimatlı tedarikçiyi sorarken `R2–R3` elenen Tedarikçi A (`20 gün`) ve B'yi (`25 gün`) puanlıyor. |
| 42 | `rb1-cmp-122-02` | `train` / `medium` | **C** | Soru üç tedarikçi arasından en dengeliyi gerekçeli isterken `gold_answer` B (`10 iş günü`) ve C (`%3`) karşıt verisini yazmamış. |
| 43 | `rb1-cmp-122-04` | `train` / `hard` | **C** | Soru nakit akışı kıyasını hesaplı isterken `gold_answer` elenen A (`100.000 TL`) ve B (`95.500 TL`) toplamını atlamış. |
| 44 | `rb1-cmp-125-04` | `train` / `hard` | **D** | `gold_answer` memnuniyeti `4,2` / `4,5`, rubrik kesir paydası ile `4,2/5` (`5` sayısı fazladan) yazdığı için yanlış pozitif. |
| 45 | `rb1-cmp-127-01` | `train` / `easy` | **C** | Soru doğrudan "fark nedir?" diye soruyor; `gold_answer` `16` ve `24`'ü yazıp `8 saat` farkı hesaplamayı atlamış. |
| 46 | `rb1-cmp-128-02` | `train` / `medium` | **C** | Soru "fesih kararına etkisini açıklayın" derken `gold_answer` "30 günlük sonuçsuz süre" gerekçesini eksik bırakmış. |
| 47 | `rb1-cmp-139-01` | `train` / `easy` | **B** | Soru yalnız garanti sürelerini sorarken `R3` ekstra `"Kaynak 3'te de teyit edildiği gösterilir"` meta-atıfı puanlıyor. |
| 48 | `rb1-cmp-139-03` | `train` / `hard` | **D** | Soru "Kaynak 3'teki görüşleri kapsayın" diyor; `gold_answer` sorunu yazıp `Kaynak 3` etiketini anmamış. |
| 49 | `rb1-cmp-141-04` | `train` / `hard` | **D** | Soru zaten "Güney Şube için önerilen adımlar" dediği hâlde `gold_answer` şube adını tekrarlamadan maddeleri vermiş. |
| 50 | `rb1-cmp-142-01` | `train` / `easy` | **D** | `R3` `"90 ve 120 günden bahsedilmiyor"` biçiminde olumsuz kontrol maddesi; tarama kuralı sayıların yokluğunu bayrakladı. |
| 51 | `rb1-cmp-143-03` | `val` / `hard` | **D** | Soru "Kaynak 3'te belirtilen geçiş süreci" diyor; `gold_answer` bilgiyi vermiş ama `"Kaynak 3"` etiketini yazmamış. |
| 52 | `rb1-cmp-144-02` | `train` / `medium` | **D** | `gold_answer` `"Mart"`, `"Eylül"` diye yazarken rubrik `"Mart 2025"`, `"Eylül 2025"` yıl ekini yazmış. |
| 53 | `rb1-cmp-144-03` | `train` / `hard` | **D** | `gold_answer` `"Mart/Eylül/Ocak"`, rubrik ise `"Mart 2025/Eylül 2025/Ocak 2026"` yazmış; yıl eki farkı. |
| 54 | `rb1-cmp-146-01` | `train` / `easy` | **B** | Soru yalnız basılı yedek form şartı olan teklifleri sorarken `R3` şart taşımayan Teklif B'nin yokluğunu istiyor. |
| 55 | `rb1-cmp-154-04` | `train` / `hard` | **B** | Soru her alanda en avantajlıyı sorarken `R4–R5` hiçbir alanda en iyi olmayan MaviYol değerlerini puanlıyor. |
| 56 | `rb1-cmp-158-01` | `train` / `easy` | **B** | Soru yalnız en uzun garantili tedarikçiyi sorarken `R2–R3` elenen MaviLiman (`3 yıl`) ve LimanPro (`2 yıl`) sürelerini istiyor. |

---

## 2. Duman Verisi Etki Tahmini (`0` Token, `runs/store-v1`)

> **Örneklem Uyarısı:** Duman koşusundaki `10` `comparison` öğesinden **hiçbiri (`0/10`)** Kart M'deki `56` bayraklı öğe içine düşmemektedir. Yalnızca soru metnine göre elle incelendiğinde **`2/10` öğede (`rb1-cmp-113-02` ve `rb1-cmp-061-01`)** sorunun doğrudan istemediği B-benzeri bağlam/ham veri maddeleri gözlenmiştir. Örnek çok küçük olduğu için (`n=2` öğe, `4` madde × `3` tekrar = `12` madde-tekrar) istatistiksel çıkarım yapılmamakta, yalnızca ölçülen gözlemler verilmektedir.

### Katman Başına Yanıt Uzunluğu (`10` `comparison` öğesi × `3` tekrar = `30` yanıt/katman, `smoke-think`)

| Katman (Mod) | Ort. Karakter | Ort. Kelime | Ort. Çıktı Tokenı | Uzunluk Oranı (`large / small`) |
| :--- | ---: | ---: | ---: | :---: |
| `small` (`gemma-4-31b`, `thinking=off`) | `315,3` | `42,4` | `99,9` | `1,00×` |
| `medium` (`qwen3.8-flash-next`, `thinking=off`) | `330,4` | `43,7` | `111,5` | `1,05×` karakter (`1,03×` kelime) |
| `large` (`glm-5.3`, `thinking=on`) | **`798,0`** | **`108,8`** | `897,9` | **`2,53×` karakter (`2,57×` kelime)** |

### Sınırda B-Benzeri Maddelerin Katman Bazında Karşılanma Gözlemi

- **`rb1-cmp-113-02` (`medium`):** Soru yalnızca *"kargo gecikmeleri açısından"* karşılaştırma isterken `R1` (`Marmara toplam tazminat 18.500 TL`) ve `R2` (`Ege toplam tazminat 22.000 TL`) maddeleri kargo dışı toplam tazminatı puanlamaktadır (`2` madde × `3` tekrar = `6` madde-tekrar/katman).
- **`rb1-cmp-061-01` (`easy`):** Soru yalnızca *"fark kaç dakikadır?"* diye sorarken `R1` (`Kuzey 8 dk`) ve `R2` (`Güney 11 dk`) fark dışındaki iki ham değeri ayrı ayrı puanlamaktadır (`2` madde × `3` tekrar = `6` madde-tekrar/katman).

| Öğe ve Sınırda B-Benzeri Maddeler | `small` Karşılama | `medium` Karşılama | `large` Karşılama | Not |
| :--- | :---: | :---: | :---: | :--- |
| `rb1-cmp-113-02` (`R1, R2` genel toplam `18.500/22.000 TL`) | **`2 / 6` (`%33,3`)** | **`6 / 6` (`%100,0`)** | **`6 / 6` (`%100,0`)** | `small` `r=1` ve `r=2` doğrudan kargo tutarını (`12.000` vs `15.000 TL`) verip öz yanıtladığı için `R1, R2`'den puan kaybediyor. |
| `rb1-cmp-061-01` (`R1, R2` ham değerler `8/11 dk`) | `6 / 6` (`%100,0`) | `6 / 6` (`%100,0`) | `6 / 6` (`%100,0`) | Tüm katmanlar kısa soruda önce ham süreyi sonra farkı yazmış. |
| **Toplam (2 öğe, `12` madde-tekrar)** | **`8 / 12` (`%66,7`)** | **`12 / 12` (`%100,0`)** | **`12 / 12` (`%100,0`)** | Küçük örnekte gözlenen tek fark, kısa-öz yanıt veren `small`'un `rb1-cmp-113-02`'de cezalandırılmasıdır. |

---

## 3. `v1_draft4` İçin Tek ve Deterministik Kural Önerisi (Veri Değiştirilmedi)

### Önerilen Kural: **Soru-Kapsamı Rubrik Ağırlık Kuralı (`rubric_weights: list[int]`)**

Mevcut `rubric` metinleri silinmeden korunur; her öğeye deterministik bir **`rubric_weights`** (`0` = bilgi amaçlı/ağırlıksız, `1` = puanlanan) vektörü eklenir ve genel puan yalnızca aktif maddeler üzerinden hesaplanır (`genel_puan = round(100 * sum(w_i * R_i) / sum(w_i))`). Aşağıdaki **üç deterministik koşuldan en az birini** sağlayan maddeye `weight = 0` atanır (tüm maddeler `0` olursa son madde `1` kalır):

1. **İstenmeyen `Kaynak N` meta-atıfı:** `Soru:` metni `"Kaynak "` ifadesini içermiyorken rubrik maddesi `"Kaynak [1-9]"` teyidi/doğrulaması (veya `"kılavuzda doğrular/teyit eder"`) içeriyorsa `weight = 0`.
2. **Elenen / kazanmayan seçenek detayı:** `Soru:` metni tek-kazanan veya en-uç seçim sorusuysa (`"gerekçelendirin"`, `"değerlendirin"`, `"açıklayın"`, `"karşılaştır"` kalıplarını içermeyen `"hangi ... en [kısa/uzun/düşük/yüksek/erken/geç]"` veya `"hangisinde ... belirtilmiştir"` biçimleri) **ve** rubrik maddesi `gold_answer`'da hiç geçmeyen bir seçeneğin (`Teklif/Firma/Sürüm/Kaynak/Bölge`) sayısal değerini veya yokluğunu istiyorsa `weight = 0`.
3. **Sorulmayan ara fark / dönem etiketi tekrarı:** `Soru:` metni `"fark"` / `"artış"` / `"azalış"` içermiyorken rubrik maddesi `"arasındaki fark"` istiyorsa **veya** soruda zaten geçen 4 haneli yıl/çeyrek ifadesini tek başına doğrulama maddesi yapıyorsa `weight = 0`.

*(Ek olarak, `rb1-cmp-050-03` gibi `A` sınıfı tekil çelişkiler `superlative_mismatch` taramasıyla ayrı insan/editör düzeltmesine gider.)*

### `test` Bölünmesine İçerik Okunmadan Taşınma (Sert Kapı 7)

1. Kuralın tüm eşik ve düzenli ifadeleri yalnızca `train + val` üzerindeki `56` öğede geliştirilir ve birim testlerle sabitlenir; **hiçbir `test` öğesinin metni ajan veya değerlendirici tarafından okunmaz**.
2. Aynı salt-fonksiyon Python betiği tüm veri kümesine (`train`, `val`, `test`) tek komutla uygulanır ve yeni sürüm `v1_draft4` olarak yazılır:
   - `prompt`, `item_id`, `template_id` ve `source_group_id` değişmediği için **bölünme kimlikleri (`membership_sha256`) korunur**.
   - `prompt` değişmediği için değişmez çıktı deposundaki (`runs/store-v1` / Stage 3) önbellek anahtarları geçerli kalır (**0 ek EVREN tokenı**).
   - `test` bölünmesi için çıktı olarak yalnızca kaç maddenin `weight = 0` aldığı toplu sayı (`ör. test: K madde ağırlıksız`) loglanır.

---

## 4. Raporlama

1. **Uyarılar:**
   - Duman deposunda Kart M bayraklı öğelerle kesişim `0/10` çıktığı için duman etki gözlemi sınırda `2/10` öğe üzerinde sınırlı kalmıştır (`n=2` çok küçüktür, istatistiksel genelleme yapılmamıştır).
   - `D` sınıfındaki `rb1-cmp-100-01` ve `rb1-cmp-142-01` öğelerinde rubrik maddesi `"bahsedilmez"` diyerek negatif kontrol koyduğundan B değil D sayılmıştır, ancak insan/yargıç puanlamasında yanlış anlaşılmaya açık ifadelerdir.
2. **Doğrulayamadıklarım:**
   - `test` bölünmesindeki `39` bayraklı öğenin hiçbiri okunmadığı için `test` içindeki gerçek A/B/C/D oranları doğrulanmamıştır.
   - Önerilen deterministik `rubric_weights` kuralı veri üzerinde henüz uygulanmamış ve kör insan puanlaması (`D1`/`D2`) ile denenmemiştir.
3. **Test edilmeyen varsayımlar:**
   - `v1_draft2` `train+val` içinde gözlenen B/C/D örüntülerinin görünmeyen `test` bölünmesinde ve gelecekte çalıştırılacak tam `100` kalibrasyon öğesinde de benzer oranda ortaya çıkacağı varsayılmıştır.

---

## 5. Kart N2 — Kör Etiket Sayfası ve Kural İsabeti Altyapısı (`v1_draft3`, Yalnız `train`)

- **Betik ve testler:** `scripts/rubric_detail_bias_rule.py` ve `tests/unit/test_rubric_detail_bias_rule.py`.
- **Uygulanan kural özeti (`train`, `n = 324` `comparison` öğesi):** Bölüm 3'teki üç deterministik koşul, soru metnindeki standart *"Kaynakları karşılaştırarak yalnızca madde madde ve öz yanıtla."* alt satırı ayrıştırıldıktan sonra çalıştırıldığında `train` içinde **`32 / 324` bayraklı** (`15 easy`, `6 medium`, `11 hard`; kural dağılımı `unrequested_source_ref=19`, `eliminated_option_detail=8`, `unrequested_diff_or_period=6`) ve **`292 / 324` bayraksız** öğe üretmiştir.
- **Kör etiketleme sayfası (`n = 60`, `seed = 42`):** [`n2_kor_etiketleme_sayfasi.csv`](n2_kor_etiketleme_sayfasi.csv)
  - Yalnızca `train` bölünmesinden zorluk katmanlı **`30` bayraklı + `30` bayraksız = `60` öğe** seçilip karıştırılmıştır.
  - Sayfada kural çıktısı (`rule_flagged`, `rubric_weights`, `rules_triggered`), zorluk ve model katmanı bilgisi **yer almaz**.
  - Gizli eşleme ve 15 öğelik proje sahibi tekrar-etiketleme örneklemi (`owner_overlap=1`) git-dışı `runs/kart_n2_rubric_rule_key.csv` dosyasında saklanır (`_key.csv` commit edilmez).
- **Etiketleme, tek revizyon ve kabul protokolü:**
  1. Claude (inceleyici) 60 satırdaki `ayrinti_odulu_var` (`0`/`1`) sütununu doldurur; proje sahibi gizli anahtardaki 15 öğeyi bağımsız olarak tekrar etiketler.
  2. `scripts/rubric_detail_bias_rule.py score` kesinlik, duyarlılık, F1, doğruluk ve 15 öğelik uyum oranını (`cohen_kappa`) hesaplar.
  3. Yalnız `train` sonuçlarına bakılarak en fazla **bir** kural revizyonu yapılabilir; ardından donmuş kural `val`'deki `comparison` öğelerinde **tek seferlik** ölçülür (`eval-val --confirm-single-val-pass`).
  4. **Kabul eşiği:** `TODO(proje sahibi)` *(öneri: kesinlik ≥ 0,80)*.

### Sonuç (23 Aralık 2026, yalnız `train`)

Claude 60 soruyu kuralın çıktısını görmeden etiketledi ve etiketler puanlamadan önce donduruldu ([`n2_etiketler_inceleyici.csv`](n2_etiketler_inceleyici.csv), commit `e15453f`). Proje sahibinin 15 soruluk ikinci etiketi henüz yok.

| Kural | Bayraklı / 60 | Kesinlik | Duyarlılık | `train`'deki bayraklı soru (324) |
| :--- | ---: | ---: | ---: | ---: |
| İlk hâli | 30 | 0,60 (18/30) | 0,82 (18/22) | 32 |
| Tek düzeltmeden sonra | 19 | 0,89 (17/19) | 0,77 (17/22) | 21 |

- **Düzeltme:** Kural artık soruda "kaynak" kelimesinin her çekimini tanıyor ("üç kaynağı", "kaynaklar"). "Karşılaştırın" ve "kıyaslayın" diyen sorularda farkı ve dönemi istenmemiş saymıyor. İkinci satır aynı 60 soruda ölçüldüğü için iyimserdir.
- **Duyarlılık gerçekte daha düşük.** Örneklemin yarısı bayraklı sorulardan seçildi. Bütün `train`'e ağırlıklandırınca `comparison` sorularının yaklaşık %18'i sorulmayan ayrıntıya puan veriyor ve kural bunların yaklaşık %31'ini yakalıyor. Yani kural güvenilir ama eksiktir, uzunluk yanlılığını tek başına çözmez.
- **`val` ölçümü (23 Aralık, tek geçiş):** kesinlik 4/4, duyarlılık 4/13 (0,31). Etiketler [tam denetimden](../2026-12-23-1.2-altin-kontrolu/karsilastirma.md) geliyor.
- **Tam sayım tahminden kötü.** Denetime göre `train` sorularının %24'ü sorulmayan ayrıntıya puan veriyor ve kural bunların %22'sini buluyor. Yukarıdaki %18 ve %31 örneklemden hesaplanmış tahminlerdi.
- **Önerim kuralı kullanmamak.** Ağırlıklar denetim dosyasından gelirse ([21](../../../proje-sahibi/21-ertelenen-kararlar.md), 10. karar) 15 soruluk ikinci etikete de gerek kalmaz.
- **Düzeltilen not:** `N2-033` satırındaki "altın toplam tutar veriyor" notu yanlıştı, kaynak bu değerlere birim fiyat diyor. Not silindi, etiket (`0`) değişmedi.
