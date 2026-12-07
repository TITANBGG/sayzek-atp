# 10 — `comparison` Paketi İnsan Kalibrasyon ve Puanlama Kılavuzu (`ADR-010`)

> **Amaç:** `ADR-010` uyarınca `comparison` (çok kaynaklı karşılaştırma) paketindeki bağımsız yargıç veya insan puanlama doğrulaması için dondurulmuş `100` öğelik `train`-only kalibrasyon setinin puanlama kurallarını, 5 çözülmüş örneği, bağımsızlık protokolünü ve `Cohen κ` hesaplama adımlarını tanımlar.

---

## 1. Kalibrasyon Seti ve Kör Döküm Dosyaları

- **Seçim betiği:** [`scripts/build_comparison_calibration_set.py`](../../scripts/build_comparison_calibration_set.py) (`seed=42`, model çıktısına bakılmadan yalnız veri alanlarından deterministik seçim).
- **Dondurulmuş kalibrasyon veri seti:** [`data/routebench/calibration/comparison_cal100_v1.jsonl`](../../data/routebench/calibration/comparison_cal100_v1.jsonl)
  - **Öğe sayısı:** `100` (`67` farklı şablon, şablon başına en fazla `2` öğe).
  - **Zorluk dağılımı (`train` ile orantılı):** `25 easy` + `25 medium` + `50 hard`.
  - **Bölünme kuralı:** Yalnızca `train` (`0 val`, `0 test`; şablon/kaynak sızıntısı yok).
  - **SHA-256:** `eecf28cd076059480853700ee15548e882d65c3469b81a7aeda114c243ed1913` ([`.sha256`](../../data/routebench/calibration/comparison_cal100_v1.sha256)).
- **Kör puanlama CSV üreteci:** [`scripts/export_comparison_labeling_sheet.py`](../../scripts/export_comparison_labeling_sheet.py)
  - Her kalibrasyon öğesi için model katmanını ve model adını **tamamen gizler** (`row_id = CAL-0001..`), yanıt sırasını öğe içinde `seed` ile karıştırır ve yanıtı depoda olmayan öğeleri atlayıp sayısını loglar.
  - Üretilen sütunlar: `row_id, item_id, soru, kaynaklar, rubrik_maddeleri, yanit, R1..Rn, genel_puan, not`.
  - **Gizli eşleme dosyası (`*_key.csv`):** Ayrı yazılır; değerlendiricilere **gönderilmez** ve git deposuna **asla** eklenmez.
- **Duman deposu örnek çıktısı:** `runs/store-v1` içindeki `10` duman `comparison` öğesinden **`2`** öğe (`rb1-cmp-003-04`, `rb1-cmp-108-03`) bu `100` öğelik kalibrasyon setine düşmüştür; `repeat_idx=0` için üretilen `6` satırlık örnek kör sayfa [`smoke_sample_blind_sheet.csv`](../../data/routebench/calibration/smoke_sample_blind_sheet.csv) dosyasında yer alır.

---

## 2. Puanlama Kuralları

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

## 5. `Cohen κ` ve Uzunluk Yanlılığı Hesaplama Adımı

`D1` ve `D2` doldurulmuş kör sayfaları (`sheet_d1.csv`, `sheet_d2.csv`) teslim ettikten sonra uyuşma ve uzunluk yanlılığı [`src/sayzek/stats/agreement.py`](../../src/sayzek/stats/agreement.py) içindeki `cohen_kappa` ile hesaplanır:

1. **İki düzeyde `κ` hesaplanır:**
   - **İkili karar (`genel_puan ≥ 80`) uyumu (`ADR-010` / `PREREG.md` §2 eşiği):** Tüm ortak satırlarda `cohen_kappa(d1_pass, d2_pass)` (`hedef κ ≥ 0,80`).
   - **Madde düzeyinde (`R1..Rk` ∈ `{0, 1}`) uyum:** Tüm aktif rubrik hücreleri birleştirilerek madde başı ikili `κ`.
2. **Uzunluk–puan korelasyonu (`ADR-010`):** Geri çözüm (`decode_blind_sheet`) sonrasında katman/uzunluk bilgisiyle `len(yanit)` ile `genel_puan` arasındaki korelasyon (Spearman/Pearson) raporlanır.
3. **Örnek doğrulama komutu (yerelde çalıştırılır):**

```python
import csv
from pathlib import Path
from sayzek.stats.agreement import cohen_kappa

def load_labels(path: Path) -> tuple[list[int], list[str]]:
    binary_pass, item_cells = [], []
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            binary_pass.append(1 if float(row["genel_puan"]) >= 80.0 else 0)
            for k, v in row.items():
                if k.startswith("R") and v in {"0", "1"}:
                    item_cells.append(v)
    return binary_pass, item_cells

p1, r1 = load_labels(Path("runs/cal_d1.csv"))
p2, r2 = load_labels(Path("runs/cal_d2.csv"))
print("pass@80 kappa:", cohen_kappa(p1, p2), "rubric-item kappa:", cohen_kappa(r1, r2))
```

---

## 6. Raporlama

1. **Uyarılar:**
   - `comparison_cal100_v1.jsonl` seçiminde `v1_draft2` `train` içindeki tüm `81` şablondan zorluk hedeflerine göre (`25/25/50`) `seed=42` ile örnekleme yapılmış, `67` benzersiz şablon kapsanmıştır; şablon başına tavan `2`'dir.
   - `smoke_sample_blind_sheet.csv` içindeki yanıtlar duman koşusunun yalnızca kalibrasyon setiyle kesişen `2` öğesinden (`repeat_idx=0`, `6` satır) üretilmiştir; gizli eşleme dosyası commite dahil edilmemiştir.
2. **Doğrulayamadıklarım:**
   - Stage 3 oracle koşusu henüz tamamlanmadığından `100` öğenin tamamı (`900` yanıt) üzerindeki canlı döküm ve gerçek `D1`/`D2` `κ` ölçümü henüz yapılamamıştır.
3. **Test edilmeyen varsayımlar:**
   - Seçilen `25/25/50` zorluk dağılımlı `100` `train` öğesinin tüm `comparison` kümesinin (`val` ve `test` dahil) rubrik çeşitliliğini yeterince temsil ettiği varsayılmıştır.
