# Kart M — `comparison` Rubrik–Doğru Cevap Tutarlılık Taraması

## 1. Kapsam ve Yöntem

- **Veri kümesi:** `data/routebench/v1_draft2.jsonl` (değiştirilmedi; `0` EVREN API çağrısı).
- **Taranan öğe sayısı:** **`652`** `comparison` öğesi (`seed=42` T03 bölünmesi).
- **En az bir kuraldan bayrak alan benzersiz öğe:** **`95 / 652` (`%14.6`)**.
- **Denetim kuralları:**
  1. `missing_number`: Rubrik maddesinde geçen ancak `gold_answer` içinde hiç bulunmayan sayılar (`Kaynak N`, `Sürüm N` gibi etiket numaraları hariç).
  2. `superlative_mismatch`: Rubrikteki karşılaştırmalı üstünlük ifadelerinin (`en uzun/yüksek/büyük/yavaş/geç/pahalı/ağır/geniş/sıkı` ve `en kısa/düşük/küçük/hızlı/erken/ucuz/hafif/dar/esnek`) `gold_answer` içindeki aynı birimli değerlerle çelişmesi (koşul/eşik bildiren `en az / en fazla` hariç tutulmuştur).
  3. `missing_entity`: Rubrikte geçen varlık adlarının (`Kaynak N`, `Teklif X`, `Sürüm X`, `Firma X` ve özel `Bölge/Şube/Fabrika/Tesis/Depo` adları) `gold_answer` metninde geçmemesi.
- **Sert Kapı 7 (`test` gizliliği):** `test` bölünmesindeki şüpheli öğeler yalnızca toplu sayı olarak raporlanmış; içerikleri veya öğe kimlikleri alıntılanmamıştır.

---

## 2. Bölünme, Zorluk ve Kural Bazında Özet Sayılar

### Bölünmeye Göre Şüpheli Öğe Sayısı

| Bölünme | Toplam `comparison` | Şüpheli (Benzersiz) | Oran | `missing_number` | `superlative_mismatch` | `missing_entity` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `train` | 324 | **46** | `%14.2` | 25 | 2 | 24 |
| `val` | 68 | **10** | `%14.7` | 3 | 1 | 7 |
| `test` | 260 | **39** | `%15.0` | 24 | 0 | 19 |
| **Toplam** | **652** | **95** | **`%14.6`** | **52** | **3** | **50** |

### Zorluk ve `Bölünme × Zorluk` Kırılımı

| Zorluk | Toplam `comparison` | Şüpheli (Benzersiz) | Oran | `train` | `val` | `test` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `easy` | 163 | **47** | `%28.8` | 19 | 4 | 24 |
| `medium` | 163 | **9** | `%5.5` | 7 | 0 | 2 |
| `hard` | 326 | **39** | `%12.0` | 20 | 6 | 13 |

- **`missing_entity` alt tür sayıları (anım sayısı):** `bolge_sube`=21, `firma`=2, `kaynak`=32, `surum`=1, `teklif`=28. *(Not: `kaynak` bayrakları çoğu zaman model cevabında `Kaynak 1/2` etiketi geçmesi beklenmeyen meta-atıflardan, `bolge_sube`/`teklif`/`surum` bayrakları ise `gold_answer`'ın yalnızca kazananı yazıp elenen seçeneği dışarıda bırakmasından veya kısmi rubrik kapsamından kaynaklanır.)*

---

## 3. İlk 20 Örnek (Yalnızca `train` ve `val`)

| # | Öğe Kimliği | Bölünme / Zorluk | Kural | Kısa Alıntı (`rubric` vs `gold_answer`) |
| :-: | :--- | :---: | :--- | :--- |
| 1 | `rb1-cmp-050-03` | `train` / `hard` | `superlative_mismatch` | Üstünlük (en yüksek/uzun) iddiası=7 iş günü, gold max=10 iş günü · **R4:** "Sürüm B'nin rapor süresinin en uzun (7 iş günü) olduğunu belirtir." · **Gold:** "- En sıkı: Sürüm C (yılda 6 tatbikat, 5 iş günü rapor) - En esnek: Sürüm B (yılda 2 tatbikat, 7 iş günü rapor) - Sürüm …" |
| 2 | `rb1-cmp-053-03` | `val` / `hard` | `superlative_mismatch` | Üstünlük (en düşük/kısa) iddiası=29 dakika, gold min=7 dakika · **R4:** "En kısa sürenin Güney Şube'de (29 dakika) olduğu ifade edilir." · **Gold:** "- Kuzey: 45 dk → 38 dk (7 dk iyileşme). - Güney: 52 dk → 29 dk (23 dk iyileşme). - En kısa süre Güney'de (29 dk)." |
| 3 | `rb1-cmp-078-02` | `train` / `medium` | `superlative_mismatch` | Üstünlük (en yüksek/uzun) iddiası=0.02 %, gold max=0.1 % · **R1:** "Firma C en yüksek doğruluğa (±%0,02) sahiptir." · **Gold:** "Firma C: ±%0,02 doğruluk, 14.000 TL; Firma B ±%0,1 ve 11.000 TL, Firma A ±%0,05 ve 12.500 TL." |
| 4 | `rb1-cmp-003-01` | `train` / `easy` | `missing_number` | Eksik sayı(lar): 1 · **R3:** "İki süre arasındaki fark (1 yıl artış) doğru verilir." · **Gold:** "- Eski yönetmelik: 2 yıl - Yeni yönetmelik: 3 yıl" |
| 5 | `rb1-cmp-014-01` | `train` / `easy` | `missing_number` | Eksik sayı(lar): 42, 45 · **R3:** "Diğer tedarikçilerin fiyatlarından (42 TL ve 45 TL) daha düşük olduğu ima edilir." · **Gold:** "- En düşük birim fiyat: Akdeniz Kumaş - Fiyat: 40 TL/metre" |
| 6 | `rb1-cmp-015-01` | `train` / `easy` | `missing_number` | Eksik sayı(lar): 2024 · **R3:** "Geçiş dönemi kılavuzunda 2024 için 120.000 TL uygulanacağı ifade edilir." · **Gold:** "- Eski yönetmelik: 50.000 TL - Yeni yönetmelik: 120.000 TL" |
| 7 | `rb1-cmp-022-01` | `train` / `easy` | `missing_number` | Eksik sayı(lar): 12000 · **R2:** "Teklif A'nın aylık kiralama bedeli 12.000 TL'dir." · **Gold:** "- Teklif B (Varlık Filo Çözümleri) aylık 11.500 TL ile en düşüktür." |
| 8 | `rb1-cmp-026-01` | `train` / `easy` | `missing_number` | Eksik sayı(lar): 30 · **R2:** "Kaynak 1'de yazılı başvuru ve 30 gün sonuçlandırma süresi vardır ancak red durumunda bildirimden söz edilmez." · **Gold:** "- Telora İletişim (Kaynak 3) - Reddedilen taleplerde gerekçeli yazılı bildirim şartı vardır." |
| 9 | `rb1-cmp-038-04` | `train` / `hard` | `missing_number` | Eksik sayı(lar): 2, 4 · **R4:** "Teklif C'nin kısa garanti (2 yıl) ve yedek parça (4 yıl) süresine dikkat çekilir." · **Gold:** "- Teklif A: Ana fiyat 2.400.000 TL; opsiyonel kalemler 180.000 TL; toplam 2.580.000 TL. Kapsam dışı kalemler var. - Tek…" |
| 10 | `rb1-cmp-039-04` | `train` / `hard` | `missing_number` | Eksik sayı(lar): 2024 · **R2:** "Yeni kiralamalarda 2024 yönetmeliği uygulanır." · **Gold:** "- Geçiş hükümleri, devam eden kiralamalarda eski yönetmeliğin uygulanmasını sağlar. - Yeni kiralamalarda yeni yönetmeli…" |
| 11 | `rb1-cmp-050-01` | `train` / `easy` | `missing_number` | Eksik sayı(lar): 30 · **R3:** "Sürüm A'nın 30 dakika olduğunu doğru şekilde konumlandırır." · **Gold:** "- En kısa: Sürüm C (20 dakika) - En uzun: Sürüm B (45 dakika)" |
| 12 | `rb1-cmp-053-01` | `val` / `easy` | `missing_number` | Eksik sayı(lar): 2025 · **R3:** "Her iki tutar da 2025 ikinci çeyrek verisi olarak sunulur." · **Gold:** "- Kuzey Şube: 1.250.000 TL - Güney Şube: 1.480.000 TL" |
| 13 | `rb1-cmp-078-01` | `train` / `easy` | `missing_number` | Eksik sayı(lar): 12500 · **R2:** "Firma A'nın toplam bedeli 12.500 TL'dir." · **Gold:** "Firma B: 11.000 TL (KDV hariç)." |
| 14 | `rb1-cmp-090-01` | `val` / `easy` | `missing_number` | Eksik sayı(lar): 45 · **R2:** "Teklif A'nın müdahale süresi 45 dakikadır." · **Gold:** "- Teklif B: 30 dakika." |
| 15 | `rb1-cmp-090-04` | `val` / `hard` | `missing_number` | Eksik sayı(lar): 2.4 · **R1:** "Teklif A'nın maliyeti 2.4 milyon TL'dir." · **Gold:** "- Teklif A: 2.4M TL, aylık rapor, tek yazılım. - Teklif B: 2.8M TL, haftalık rapor, bulut tabanlı. - Teklif C: 2.6M TL,…" |
| 16 | `rb1-cmp-100-01` | `train` / `easy` | `missing_number` | Eksik sayı(lar): 7 · **R3:** "Lojistik A.Ş.'nin süresinden (7 gün) bahsedilmez veya karşılaştırma yapılmaz." · **Gold:** "- Hızlı Kargo Ltd. Şti. - 3 gün" |
| 17 | `rb1-cmp-111-04` | `train` / `hard` | `missing_number` | Eksik sayı(lar): 6, 12, 18 · **R5:** "Geçiş süreçleri (12 ay genel, 6 ay stok, 18 ay personel) uygulama zorluğunu hafifletmeyi amaçlar." · **Gold:** "- Yenilikler: dijital arıza bildirimi, asgari stok listesi, personel belgesi, elektronik kayıt, bağımsız denetim. - Zor…" |
| 18 | `rb1-cmp-113-04` | `train` / `hard` | `missing_number` | Eksik sayı(lar): 30 · **R2:** "Ege'de manuel işlem azalması %40'tır ve Marmara'dan (%30) fazladır." · **Gold:** "- Olumlu: Ege'de işlem süresi daha kısa (3,8 gün) ve manuel işlem azalması daha yüksek (%40). - Olumsuz: Ege'de şikâyet…" |
| 19 | `rb1-cmp-117-03` | `train` / `hard` | `missing_number` | Eksik sayı(lar): 83 · **R3:** "Kuzey'in oranı yaklaşık %83'tür." · **Gold:** "- Kuzey: 150/180 ≈ %83,3 - Güney: 160/210 ≈ %76,2 - Kuzey Şube'nin oranı daha yüksektir." |
| 20 | `rb1-cmp-121-03` | `train` / `hard` | `missing_number` | Eksik sayı(lar): 31.25 · **R3:** "Güney'in gecikme oranı %50, Kuzey'in %31,25'tir." · **Gold:** "- Gecikme şikâyeti oranı: Kuzey 15/48 ≈ %31, Güney 18/36 = %50 → Güney daha yüksek. - Ortalama çözüm süresi: Kuzey 12 g…" |

---

## 4. `v1_draft4` İçin Düzeltme Önerisi (Veri Değiştirilmedi)

- Bu taramada `data/routebench/v1_draft2.jsonl` verisi değiştirilmemiştir; tüm `test` ve `val`/`train` kayıtları korunmaktadır.
- Bulgular iki ayrı kök nedene ayrılmaktadır:
  1. **Doğrudan çelişki (`superlative_mismatch`):** Örn. `rb1-cmp-050-03` (`R4`: B'nin 7 iş gününü "en uzun" sayarken `gold_answer` A'nın 10 iş günü olduğunu yazıyor). Az sayıdaki gerçek çelişki mutlaka düzeltilmelidir.
  2. **Rubrik kapsam taşması (`missing_number` / `missing_entity`):** Özellikle `easy` öğelerde `gold_answer` yalnızca sorulan en iyi seçeneği (ör. `Teklif B: 11.500 TL` veya `2 yıl / 3 yıl`) içerirken, rubrik elenen seçeneklerin sayısını veya ara farkı (`Teklif A: 12.000 TL`, `1 yıl artış`, `Sürüm A: 30 dakika`) şart koşmaktadır.
- **Öneri (`v1_draft4` karar konusu):** Etkilenen `comparison` öğeleri (ve bölünmeleri bozmadan eşlenik `v1_draft4` sürümü üzerinde) ya `gold_answer` tüm rubrik olgularını kapsayacak biçimde genişletilmeli ya da rubrik sorulmayan karşıt seçenek/meta-atıf maddelerinden arındırılmalıdır; bu karar `Görev C` insan doğrulamasıyla birlikte ele alınmalıdır.

---

## 5. Raporlama

1. **Uyarılar:**
   - Eşleştirme kuralları sözcüksel/birimsel kalıplara dayanır; dolayısıyla eşanlamlı ifadeler (ör. `"diğer teklifler"` yerine `"Teklif A"`) veya tam tersi cümle içi kapsam dışı farklar kısmen yanlış pozitif üretebilir.
   - `en az` / `en fazla` kalıpları çoğunlukla eşik koşulu (`"en fazla 12 ay"`) olduğundan kural 2 dışında tutulmuştur.
   - `superlative_mismatch` içindeki 3 bulgudan `rb1-cmp-050-03` gerçek rubrik–cevap çelişkisidir; `rb1-cmp-053-03` (`7 dk iyileşme` vs `29 dk` toplam süre aynı `dk` birimini paylaştığı için) ve `rb1-cmp-078-02` (`±%0,02` daha küçük toleransın "en yüksek doğruluk" anlamına gelmesi nedeniyle) sezgisel yanlış pozitif örnekleridir (benzer biçimde `#19`/`#20` yuvarlama farkları `83` vs `83,3` içerir).
2. **Doğrulayamadıklarım:**
   - Bayrak alan her öğenin gerçek anlamda bozuk mu yoksa yalnızca rubrik–`gold_answer` ayrıntı düzeyi farkı mı olduğu tüm `comparison` havuzunda tek tek insan incelemesiyle teyit edilmemiştir.
   - `test` bölünmesindeki bayraklı öğelerin içerikleri Sert Kapı 7 gereği rapora alıntılanmamıştır.
3. **Test edilmeyen varsayımlar:**
   - Birim normalleştirmesinin (`dakika`/`dk`, `%`, `iş günü`, `TL`, `kWh`) aynı sayısal ölçekteki tüm karşılaştırma birimlerini kapsadığı varsayılmıştır.
