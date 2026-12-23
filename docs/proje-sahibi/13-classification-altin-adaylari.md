# 13 — `classification` altın etiket adaylarını incele

> **23 Aralık 2026: şimdilik doldurma.** 296 sınıflandırma sorusunun hepsini altını ve model yanıtlarını görmeden cevapladım. Bu listedeki 46 sorunun 43'ü kusurlu çıktı, ama kusurlu toplam 107 sorunun 64'ü listede yok ([rapor](../reports/olcumler/2026-12-23-1.2-altin-kontrolu/README.md)). Yalnızca bu listeyi düzeltmek yetmez. Nasıl düzeltileceği [21 numaralı dosyadaki](21-ertelenen-kararlar.md) 3. karara bağlı.

> **Senden şunu yapmanı istiyorum:** Aşağıdaki `46` sorunun her birinde metni oku ve **tek bir kutuyu** işaretle: altın doğru mu, yanlış mı, yoksa soru belirsiz mi? Tahmini süre: soru başına 1–2 dk, toplam ~1–1,5 saat. Bölerek yapabilirsin; işaretlediğin kadarını da işleyebilirim.

## Neden bu liste?

Oracle etiketlemede (`SCORER_VERSION v1.4`, `train+val`) her `classification` sorusu için 3 katman × 3 tekrar = `9` model yanıtı var. Bu `46` soruda, altın etiket dışındaki **tek bir seçenek** bu `9` yanıtın en az `5`'ini almış. Modeller birlikte yanılabilir; ama bu kadar güçlü bir ortaklık, altın etiketin hatalı ya da sorunun birden fazla cevaba açık olabileceğine işaret ediyor. Karar bu yüzden senin: model çoğunluğu altını otomatik değiştirmez.

- Bölüm: `35` train, `11` validation. **Test bölümüne bakılmadı** (Sert Kapı 7).
- Zorluk: `33` zor, `9` orta, `4` kolay.
- Ortaklığın gücü: `16` soruda `9/9`, `5` soruda `8/9`, `6` soruda `7/9`, `7` soruda `6/9`, `12` soruda `5/9` yanıt aynı yanlış seçenekte. `22` soruda altın etikete hiç oy yok; `22` soruda üç katmanın her biri çoğunlukla aynı yanlış seçeneği seçiyor.
- Şu anki oracle etiketleri: `26` çözülemez, `4` small, `10` medium, `6` large (`14`'ü monoton olmayan).

> Raporda daha önce `44` aday yazıyordu. O sayı `v1.3` (katı) puanlamayla hesaplanmıştı ve `2) Bütçe Kesintisi` gibi **doğru** numaralı yanıtları da "yanlış" sayıyordu. `v1.4` eşlemesiyle hesap `46` oldu: `34` soru iki listede ortak, `10` sahte aday çıktı, numaralı yanlış yanıtları artık sayılan `12` soru eklendi.

## Nasıl karar verirsin?

1. Önce yalnızca metni ve seçenekleri oku, **kendi cevabını seç**; altını ve model yanıtlarını sonra karşılaştır. Böylece modellerin yanıtı seni yönlendirmez.
2. Kutulardan birini işaretle:
   - **Altın doğru:** Altın etiket tek en iyi cevap; modeller yanılmış. Soru değişmez.
   - **Altın yanlış:** Başka bir seçenek açıkça doğru. Doğru seçeneği yaz (çoğu zaman modellerin seçtiği, ama başka da olabilir).
   - **Soru belirsiz:** İki seçenek de savunulabilir. Metin ya da seçenekler düzeltilmeli; nasıl düzeltileceğini bir cümleyle yazabilirsin.
3. Emin olmadığın soruyu boş bırak; boş kalanlar değişmez.

## Önemli: seçim yanlılığı

Bu liste yalnızca **modellerin altınla anlaşmadığı** soruları içeriyor. Yalnızca bunları düzeltmek, ölçülen model başarısını yukarı çeker; çünkü modellerin de yanıldığı ve altının yanlış olduğu sorular listeye hiç girmez. Bu yüzden:

- Düzeltmeler yeni bir veri sürümüne (`v1_draft5`) gerekçesiyle yazılır, **test koşusundan önce** yapılır ve bütün katmanlara aynı uygulanır.
- Altın etiket kalitesinin asıl ölçüsü, rastgele örneklem üzerindeki **kör insan kontrolü** (`κ ≥ 0,80`, [05-faz1-veri-uretimi.md](05-faz1-veri-uretimi.md)) olarak kalır; bu liste onun yerine geçmez.

## Tekrar üretim

Liste model çağrısı yapılmadan, `v1.4` etiketleri ve draft4 yayın paketindeki yanıtlardan üretildi. Yanıtlar, etiketleme koşusunun içerik hash'leriyle karşılaştırılarak doğrulandı:

```powershell
uv run python scripts/classification_gold_candidates.py --data data/routebench/train_val_1768_v1_draft4.jsonl --labels runs/oracle-labels-v1draft4-scorer14-20261210/oracle_labels.jsonl --outputs-dir runs/release/tr-routebench-v1-draft4-trainval/outputs --out-dir runs/cls-gold-candidates-20261210
```

Her yanıt, `v1.4` puanlayıcısının kuralıyla bir seçeneğe eşlenir (`2) Kısmen Uygun` ve `2`, 2. seçenek sayılır). Hiçbir seçeneğe eşlenmeyen yanıtlar (boş, kesilmiş ya da açıklamalı) aşağıda `—` olarak görünür.

## Bana dönüş

İşaretlemeyi bitirince bana "13 numaralı dosyayı doldurdum" de. Ben de:
- Kararlarını `v1_draft5` olarak yeni bir veri dosyasına işlerim (eski sürümler arşivde kalır).
- Aynı `15.912` yanıtla model çağrısı yapmadan yeniden etiketlerim ve raporu güncellerim.

## Adaylar

| # | Öğe | Bölüm | Zorluk | Altın | Ortak yanlış | Altına oy | Oracle etiketi |
| ---: | :--- | :--- | :--- | :--- | :--- | ---: | :--- |
| 1 | `rb1-cls-004-03` | validation | hard | Belirsiz | Kısmen Uygun (9/9) | 0/9 | unsolvable |
| 2 | `rb1-cls-012-03` | validation | hard | belirsiz | uygun değil (6/9) | 1/9 | unsolvable |
| 3 | `rb1-cls-015-03` | train | hard | Görev Yönlendirme | Vardiya Devri (5/9) | 4/9 | medium |
| 4 | `rb1-cls-020-02` | train | medium | Şartlı Uygun | Uygun Değil (8/9) | 1/9 | unsolvable |
| 5 | `rb1-cls-021-03` | train | hard | Ekipman | Dokümantasyon (5/9) | 3/9 | small |
| 6 | `rb1-cls-024-04` | validation | hard | istisna | uygun (5/9) | 4/9 | large |
| 7 | `rb1-cls-027-01` | train | easy | bilgi | garanti_kapsami (8/9) | 0/9 | unsolvable |
| 8 | `rb1-cls-029-03` | train | hard | Öneri | Olumlu (9/9) | 0/9 | unsolvable |
| 9 | `rb1-cls-029-04` | train | hard | Olumsuz | Talep (9/9) | 0/9 | unsolvable |
| 10 | `rb1-cls-033-02` | train | medium | Eğitim Talebi | Olumsuz (8/9) | 1/9 | unsolvable |
| 11 | `rb1-cls-033-04` | train | hard | Olumsuz | Olumlu (5/9) | 3/9 | medium |
| 12 | `rb1-cls-034-03` | train | hard | Belirsiz | Riskli (9/9) | 0/9 | unsolvable |
| 13 | `rb1-cls-034-04` | train | hard | Belirsiz | Riskli (7/9) | 0/9 | unsolvable |
| 14 | `rb1-cls-036-04` | train | hard | Belirsiz | Uygunsuz (9/9) | 0/9 | unsolvable |
| 15 | `rb1-cls-039-04` | train | hard | tedarik zinciri | atık yönetimi (7/9) | 2/9 | medium |
| 16 | `rb1-cls-043-03` | train | hard | yönlendirme | diğer (5/9) | 3/9 | large |
| 17 | `rb1-cls-048-02` | train | medium | Değişim Talebi | İnceleme Gerekli (9/9) | 0/9 | unsolvable |
| 18 | `rb1-cls-048-03` | train | hard | Garanti Reddi | İnceleme Gerekli (9/9) | 0/9 | unsolvable |
| 19 | `rb1-cls-052-03` | validation | hard | yüksek | orta (7/9) | 2/9 | unsolvable |
| 20 | `rb1-cls-052-04` | validation | hard | kritik | yüksek (5/9) | 4/9 | medium |
| 21 | `rb1-cls-059-04` | train | hard | Reddedildi | İncelemede (9/9) | 0/9 | unsolvable |
| 22 | `rb1-cls-064-04` | validation | hard | Belirsiz | Uygunsuz (8/9) | 0/9 | unsolvable |
| 23 | `rb1-cls-065-03` | validation | hard | Fiyat itirazı | Yenileme talebi (6/9) | 3/9 | small |
| 24 | `rb1-cls-065-04` | validation | hard | Memnuniyetsizlik | Fiyat itirazı (9/9) | 0/9 | unsolvable |
| 25 | `rb1-cls-068-02` | train | medium | Orta Risk | Düşük Risk (9/9) | 0/9 | unsolvable |
| 26 | `rb1-cls-068-03` | train | hard | Kritik Risk | Yüksek Risk (6/9) | 3/9 | medium |
| 27 | `rb1-cls-068-04` | train | hard | Orta Risk | Düşük Risk (9/9) | 0/9 | unsolvable |
| 28 | `rb1-cls-072-04` | train | hard | Belirsiz | Şartlı Uygun (9/9) | 0/9 | unsolvable |
| 29 | `rb1-cls-073-01` | train | easy | Transfer Planlama Hatası | Rezervasyon Veri Tutarsızlığı (9/9) | 0/9 | unsolvable |
| 30 | `rb1-cls-074-04` | train | hard | Belirsiz | Olumsuz (8/9) | 0/9 | unsolvable |
| 31 | `rb1-cls-079-03` | train | hard | fatura | kalibrasyon (5/9) | 4/9 | small |
| 32 | `rb1-cls-081-03` | train | hard | olumsuz | nötr (6/9) | 3/9 | medium |
| 33 | `rb1-cls-082-02` | train | medium | belirsiz | destekliyor (5/9) | 3/9 | medium |
| 34 | `rb1-cls-085-04` | train | hard | Takip ve Planlama | Teslimat Takvimi Riski (9/9) | 0/9 | unsolvable |
| 35 | `rb1-cls-087-03` | train | hard | Arıza Bildirimi | Yedek Parça Talebi (5/9) | 3/9 | large |
| 36 | `rb1-cls-091-01` | validation | easy | duyuru | bilgilendirme (7/9) | 2/9 | medium |
| 37 | `rb1-cls-094-01` | validation | easy | Ağ Kesintisi | Donanım Arızası (6/9) | 3/9 | large |
| 38 | `rb1-cls-095-02` | train | medium | Yönlendirme | Duyuru (5/9) | 3/9 | large |
| 39 | `rb1-cls-095-04` | train | hard | Uyarı | Yönlendirme (7/9) | 0/9 | unsolvable |
| 40 | `rb1-cls-100-02` | train | medium | kısmi uygun | uygunsuz (5/9) | 3/9 | medium |
| 41 | `rb1-cls-100-04` | train | hard | belirsiz | kısmi uygun (7/9) | 0/9 | unsolvable |
| 42 | `rb1-cls-104-02` | train | medium | Kısmen Uygun | Uygunsuz (5/9) | 4/9 | large |
| 43 | `rb1-cls-104-04` | train | hard | Belirsiz | Uygunsuz (9/9) | 0/9 | unsolvable |
| 44 | `rb1-cls-112-03` | validation | hard | Uygun Değil | Kısmen Uygun (9/9) | 0/9 | unsolvable |
| 45 | `rb1-cls-116-04` | train | hard | Muaf | Uygun (6/9) | 2/9 | medium |
| 46 | `rb1-cls-119-02` | train | medium | Geri Dönüşüm | Karma (6/9) | 3/9 | small |

### 1. `rb1-cls-004-03`

```text
Aşağıdaki denetim notunu, kütüphane ve arşiv atık yönetimi kapsamında uygunluk durumuna göre sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Uygun  2) Kısmen Uygun  3) Uygun Değil  4) Belirsiz
Metin: Denetim raporunda tüm atık kayıtlarının düzenli tutulduğu belirtilmiş; ne var ki raporda imzası bulunan sorumlu müdürün görevden ayrıldığı ve yerine atama yapılmadığı tespit edildi.
```

- **Altın:** Belirsiz
- **Ortak yanlış:** Kısmen Uygun (9/9)
- **Yanıtlar (small | medium | large):** Kısmen Uygun / Kısmen Uygun / Kısmen Uygun | Kısmen Uygun / Kısmen Uygun / Kısmen Uygun | Kısmen Uygun / Kısmen Uygun / Kısmen Uygun
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Kısmen Uygun / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 2. `rb1-cls-012-03`

```text
Aşağıdaki denetim notunu, yenilenebilir enerji bakım acil durum müdahale planı kapsamında uygunluk durumuna göre sınıflandırın: 'uygun', 'kısmi uygun', 'uygun değil' veya 'belirsiz'. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) uygun  2) kısmi uygun  3) uygun değil  4) belirsiz
Metin: Biyogaz tesisinde acil durum tatbikatı yapılmış gibi görünse de katılım kayıtları eksik ve prosedürlerin uygulandığına dair kanıt yok; rağmen denetçi olumlu not vermiş.
```

- **Altın:** belirsiz
- **Ortak yanlış:** uygun değil (6/9)
- **Yanıtlar (small | medium | large):** uygun değil / uygun değil / uygun değil | uygun değil / uygun değil / uygun değil | — / belirsiz / kısmi uygun
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: uygun değil / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 3. `rb1-cls-015-03`

```text
Aşağıdaki metnin hangi sınıfa ait olduğunu belirle: Vardiya Devri, Görev Yönlendirme veya Duyuru. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Vardiya Devri  2) Görev Yönlendirme  3) Duyuru
Metin: Yük elleçleme ekibi, konteyner istifleme görevini tamamladı ancak boş konteynerlerin taşınması için yeni bir görevlendirme bekleniyor.
```

- **Altın:** Görev Yönlendirme
- **Ortak yanlış:** Vardiya Devri (5/9)
- **Yanıtlar (small | medium | large):** Vardiya Devri / Vardiya Devri / Vardiya Devri | Görev Yönlendirme / Görev Yönlendirme / Görev Yönlendirme | Vardiya Devri / Vardiya Devri / Görev Yönlendirme
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Vardiya Devri / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 4. `rb1-cls-020-02`

```text
Aşağıdaki metinleri, kalibrasyon ve ölçüm raporlarına ilişkin sözleşme/denetim notlarının uygunluk durumuna göre 'Uygun', 'Şartlı Uygun' veya 'Uygun Değil' olarak sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Uygun  2) Şartlı Uygun  3) Uygun Değil
Metin: Denetim notunda bazı cihazların kalibrasyon tarihlerinin geçmiş olduğu ancak düzeltici faaliyet planının henüz onaylanmadığı belirtildi.
```

- **Altın:** Şartlı Uygun
- **Ortak yanlış:** Uygun Değil (8/9)
- **Yanıtlar (small | medium | large):** Uygun Değil / Uygun Değil / Uygun Değil | Şartlı Uygun / Uygun Değil / Uygun Değil | Uygun Değil / Uygun Değil / Uygun Değil
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Uygun Değil / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 5. `rb1-cls-021-03`

```text
Aşağıdaki şantiye vardiya devri notunu, yalnızca verilen sınıf etiketlerinden biriyle sınıflandır. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Güvenlik  2) İlerleme  3) Ekipman  4) Dokümantasyon  5) Personel
Metin: Vinç operatörü raporu teslim etti, tabii rapor dediğimiz iki satırlık not; kule vinç arızası yine kayıtlara geçmemiş.
```

- **Altın:** Ekipman
- **Ortak yanlış:** Dokümantasyon (5/9)
- **Yanıtlar (small | medium | large):** Ekipman / Ekipman / Ekipman | Güvenlik / Dokümantasyon / Dokümantasyon | Dokümantasyon / Dokümantasyon / Dokümantasyon
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Dokümantasyon / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 6. `rb1-cls-024-04`

```text
Aşağıdaki sözleşme/denetim notu metnini, atık yönetimi ve geri dönüşüm faturalama süreçlerine uygunluk açısından sınıflandır: metin uygun, ihlal, belirsiz veya istisna kategorilerinden hangisine giriyorsa yalnızca o etiketi seç. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) uygun  2) ihlal  3) belirsiz  4) istisna
Metin: Sözleşmede genel kural olarak atık toplama bedeli ton başına sabitlenmiş; rağmen ambalaj atığı için ayrı bir istisna hükmü eklenerek bu kalemin bedelsiz toplanacağı kararlaştırılmış ve denetim notu bu istisnayı sözleşmeye uygun bulmuştur.
```

- **Altın:** istisna
- **Ortak yanlış:** uygun (5/9)
- **Yanıtlar (small | medium | large):** uygun / uygun / uygun | uygun / uygun / istisna | istisna / istisna / istisna
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: uygun / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 7. `rb1-cls-027-01`

```text
Aşağıdaki metinlerin hangi sınıfa ait olduğunu belirleyiniz: 'garanti_kapsami' mı, 'degisim' mi, 'bilgi' mi? Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) garanti_kapsami  2) degisim  3) bilgi
Metin: Yeni ürünlerimiz için garanti süresi 2 yıl olarak güncellenmiştir.
```

- **Altın:** bilgi
- **Ortak yanlış:** garanti_kapsami (8/9)
- **Yanıtlar (small | medium | large):** garanti_kapsami / garanti_kapsami / garanti_kapsami | garanti_kapsami / garanti_kapsami / garanti_kapsami | garanti_kapsami / garanti_kapsami / —
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: garanti_kapsami / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 8. `rb1-cls-029-03`

```text
Aşağıdaki müşteri geri bildirimlerini inceleyin. Metnin yalnızca duygu durumunu değil, aynı zamanda bir talep veya öneri içerip içermediğini belirleyin. Her metni aşağıdaki etiketlerden biriyle sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Olumlu  2) Olumsuz  3) Talep  4) Öneri
Metin: Raf ömrü raporları çok detaylı ama arayüz biraz karmaşık; yine de genel olarak memnunum.
```

- **Altın:** Öneri
- **Ortak yanlış:** Olumlu (9/9)
- **Yanıtlar (small | medium | large):** Olumlu / Olumlu / Olumlu | Olumlu / Olumlu / Olumlu | Olumlu / Olumlu / Olumlu
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Olumlu / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 9. `rb1-cls-029-04`

```text
Aşağıdaki müşteri geri bildirimlerini inceleyin. Metnin yalnızca duygu durumunu değil, aynı zamanda bir talep veya öneri içerip içermediğini belirleyin. Her metni aşağıdaki etiketlerden biriyle sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Olumlu  2) Olumsuz  3) Talep  4) Öneri
Metin: Ürünlerimizin çoğu zamanında teslim ediliyor, ancak son sevkiyatta soğuk zincir kırıldı ve müşterilerimiz şikayet etti. Bu konuda acil çözüm bekliyoruz.
```

- **Altın:** Olumsuz
- **Ortak yanlış:** Talep (9/9)
- **Yanıtlar (small | medium | large):** Talep / Talep / Talep | Talep / Talep / Talep | Talep / Talep / Talep
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Talep / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 10. `rb1-cls-033-02`

```text
Aşağıdaki müşteri geri bildirimini, personel sertifikasyonu ve eğitimle ilgili olarak olumlu geri bildirim, olumsuz geri bildirim veya eğitim talebi olarak sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Olumlu  2) Olumsuz  3) Eğitim Talebi
Metin: Kalite kontrol eğitimini tamamladım ancak sertifikamın hâlâ sisteme yüklenmediğini görüyorum, bu konuda yardım bekliyorum.
```

- **Altın:** Eğitim Talebi
- **Ortak yanlış:** Olumsuz (8/9)
- **Yanıtlar (small | medium | large):** Olumsuz / Olumsuz / Olumsuz | Olumsuz / Olumsuz / Eğitim Talebi | Olumsuz / Olumsuz / Olumsuz
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Olumsuz / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 11. `rb1-cls-033-04`

```text
Aşağıdaki müşteri geri bildirimini, personel sertifikasyonu ve eğitimle ilgili olarak olumlu geri bildirim, olumsuz geri bildirim veya eğitim talebi olarak sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Olumlu  2) Olumsuz  3) Eğitim Talebi
Metin: Sertifikasyon sürecinin bu kadar hızlı ilerlemesi harika, rağmen bazı belgelerim eksik kaldı.
```

- **Altın:** Olumsuz
- **Ortak yanlış:** Olumlu (5/9)
- **Yanıtlar (small | medium | large):** Olumlu / Olumlu / Olumlu | Olumsuz / Olumsuz / Olumsuz | Olumlu / — / Olumlu
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Olumlu / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 12. `rb1-cls-034-03`

```text
Aşağıdaki metinlerdeki stok ve raf ömrü durumunu en uygun sınıf etiketiyle belirleyin. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Güvenli  2) Riskli  3) Belirsiz
Metin: Etiketinde 'taze' yazan ama buzdolabında değil, oda sıcaklığında bekletilen ürünler için stok kaydı güvenli diyor; oysa raf ömrü çoktan dolmuş olabilir.
```

- **Altın:** Belirsiz
- **Ortak yanlış:** Riskli (9/9)
- **Yanıtlar (small | medium | large):** Riskli / Riskli / Riskli | Riskli / Riskli / Riskli | Riskli / Riskli / Riskli
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Riskli / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 13. `rb1-cls-034-04`

```text
Aşağıdaki metinlerdeki stok ve raf ömrü durumunu en uygun sınıf etiketiyle belirleyin. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Güvenli  2) Riskli  3) Belirsiz
Metin: Stok kontrolünde her şey yolunda denildi ama son kullanma tarihi geçmiş ürünler hâlâ rafta; yine de sistem bunları güvenli olarak işaretlemiş.
```

- **Altın:** Belirsiz
- **Ortak yanlış:** Riskli (7/9)
- **Yanıtlar (small | medium | large):** Riskli / Riskli / Riskli | Riskli / Riskli / Riskli | Riskli / — / —
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Riskli / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 14. `rb1-cls-036-04`

```text
Aşağıdaki denetim notunu, liman sözleşmesi uygunluk durumuna göre sınıflandırın. Her metin için yalnızca verilen etiketlerden birini seçin. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Uygun  2) Şartlı  3) Uygunsuz  4) Belirsiz
Metin: Denizcilik ve Liman İşletmesi'nin bölgesel dağıtım ağı için hazırlanan sözleşme ekinde, konteyner istifleme yüksekliği sınırına ilişkin herhangi bir ölçüm değeri veya referans standart belirtilmemiştir.
```

- **Altın:** Belirsiz
- **Ortak yanlış:** Uygunsuz (9/9)
- **Yanıtlar (small | medium | large):** Uygunsuz / Uygunsuz / Uygunsuz | Uygunsuz / Uygunsuz / Uygunsuz | Uygunsuz / Uygunsuz / Uygunsuz
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Uygunsuz / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 15. `rb1-cls-039-04`

```text
Aşağıdaki metinlerin hangi sınıfa ait olduğunu belirleyiniz. Sınıflar: 'atık yönetimi', 'geri dönüşüm', 'tedarik zinciri', 'duyuru'. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) atık yönetimi  2) geri dönüşüm  3) tedarik zinciri  4) duyuru
Metin: Tedarik zinciri verimliliği artırıldı deniyor; oysa atık yönetimi maliyetleri hızla yükseliyor.
```

- **Altın:** tedarik zinciri
- **Ortak yanlış:** atık yönetimi (7/9)
- **Yanıtlar (small | medium | large):** atık yönetimi / atık yönetimi / atık yönetimi | atık yönetimi / tedarik zinciri / tedarik zinciri | atık yönetimi / atık yönetimi / atık yönetimi
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: atık yönetimi / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 16. `rb1-cls-043-03`

```text
Aşağıdaki metni okuyup hangi sınıfa ait olduğunu belirle: 'ihale' (ihale duyurusu/takvimi), 'teslimat' (teslimat/iade takvimi bilgisi), 'yönlendirme' (birim yönlendirme/başvuru metni) veya 'diğer' (bu kategorilere uymayan içerik). Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) ihale  2) teslimat  3) yönlendirme  4) diğer
Metin: İhale duyurusu yapıldı ama teslimat takvimi henüz netleşmedi; başvurular için lojistik birimine yönlendiriliyorsunuz.
```

- **Altın:** yönlendirme
- **Ortak yanlış:** diğer (5/9)
- **Yanıtlar (small | medium | large):** diğer / diğer / diğer | diğer / yönlendirme / diğer | yönlendirme / ihale / yönlendirme
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: diğer / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 17. `rb1-cls-048-02`

```text
Aşağıdaki denetim notunu, yenilenebilir enerji santrali ekipmanlarının garanti kapsamı ve değişim süreçlerine ilişkin sınıflandırma etiketlerinden biriyle eşleştirin. Notun içerdiği olumlu/olumsuz ifadeleri ve bağlaçları dikkate alarak en uygun etiketi seçin. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Garanti Onayı  2) Garanti Reddi  3) Değişim Talebi  4) İnceleme Gerekli
Metin: Güneş paneli invertöründe meydana gelen arıza için değişim talebi oluşturuldu ancak saha denetimi henüz tamamlanmadı.
```

- **Altın:** Değişim Talebi
- **Ortak yanlış:** İnceleme Gerekli (9/9)
- **Yanıtlar (small | medium | large):** İnceleme Gerekli / İnceleme Gerekli / İnceleme Gerekli | İnceleme Gerekli / İnceleme Gerekli / İnceleme Gerekli | İnceleme Gerekli / İnceleme Gerekli / İnceleme Gerekli
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: İnceleme Gerekli / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 18. `rb1-cls-048-03`

```text
Aşağıdaki denetim notunu, yenilenebilir enerji santrali ekipmanlarının garanti kapsamı ve değişim süreçlerine ilişkin sınıflandırma etiketlerinden biriyle eşleştirin. Notun içerdiği olumlu/olumsuz ifadeleri ve bağlaçları dikkate alarak en uygun etiketi seçin. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Garanti Onayı  2) Garanti Reddi  3) Değişim Talebi  4) İnceleme Gerekli
Metin: Üretici firma, arızanın kullanıcı hatası kaynaklı olduğunu belirterek garanti talebini reddetti; buna rağmen saha ekibi arızanın üretim hatası olduğunu savunuyor.
```

- **Altın:** Garanti Reddi
- **Ortak yanlış:** İnceleme Gerekli (9/9)
- **Yanıtlar (small | medium | large):** İnceleme Gerekli / İnceleme Gerekli / İnceleme Gerekli | İnceleme Gerekli / İnceleme Gerekli / İnceleme Gerekli | İnceleme Gerekli / İnceleme Gerekli / İnceleme Gerekli
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: İnceleme Gerekli / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 19. `rb1-cls-052-03`

```text
Aşağıdaki vardiya devri notlarını, bakım riski şiddetine göre sınıflandırın: düşük, orta, yüksek veya kritik. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) düşük  2) orta  3) yüksek  4) kritik
Metin: Rüzgar türbini 12'nin dişli kutusunda anormal titreşim var ama yağ basıncı normal; rağmen vardiya devrinde bu durum izlenmeli.
```

- **Altın:** yüksek
- **Ortak yanlış:** orta (7/9)
- **Yanıtlar (small | medium | large):** orta / orta / orta | yüksek / orta / orta | yüksek / orta / orta
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: orta / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 20. `rb1-cls-052-04`

```text
Aşağıdaki vardiya devri notlarını, bakım riski şiddetine göre sınıflandırın: düşük, orta, yüksek veya kritik. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) düşük  2) orta  3) yüksek  4) kritik
Metin: Biyogaz jeneratöründe soğutma suyu kaçağı yok deniyor, lakin basınç düşüşü sürüyor; acil müdahale gerekmez diye not düşülmüş, oysa sistem alarm veriyor.
```

- **Altın:** kritik
- **Ortak yanlış:** yüksek (5/9)
- **Yanıtlar (small | medium | large):** yüksek / yüksek / kritik | kritik / kritik / kritik | yüksek / yüksek / yüksek
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: yüksek / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 21. `rb1-cls-059-04`

```text
Aşağıdaki metinleri, gümrük ve belge kontrolü süreçlerindeki yönlendirme türüne göre sınıflandırın. Her metin için uygun etiketi seçin. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Beklemede  2) Onaylandı  3) Reddedildi  4) İncelemede
Metin: İthalat dosyasındaki tüm belgeler onaylanmış görünüyordu ama gümrük müşaviri, imza sirkülerinin süresinin dolduğunu fark edince dosya yeniden değerlendirmeye alındı.
```

- **Altın:** Reddedildi
- **Ortak yanlış:** İncelemede (9/9)
- **Yanıtlar (small | medium | large):** İncelemede / İncelemede / İncelemede | İncelemede / İncelemede / İncelemede | İncelemede / İncelemede / İncelemede
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: İncelemede / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 22. `rb1-cls-064-04`

```text
Aşağıdaki metni, eğitim ve sınav koordinasyonu bütçe revizyonu ve kesinti sürecine ilişkin sözleşme/denetim notu uygunluğu açısından değerlendirip uygun sınıf etiketiyle eşleştiriniz. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Uygun  2) Uygunsuz  3) Belirsiz
Metin: Raporda bütçe revizyonunun tümüyle sözleşmeye uygun olduğu vurgulanmış ama kesintiye ilişkin harcama kalemlerinin denetim izinden yoksun olduğu da itiraf edilmiştir; bu çelişki, notun uygunluk açısından güvenilirliğini zedelemektedir.
```

- **Altın:** Belirsiz
- **Ortak yanlış:** Uygunsuz (8/9)
- **Yanıtlar (small | medium | large):** Uygunsuz / Uygunsuz / Uygunsuz | Uygunsuz / Uygunsuz / Uygunsuz | Uygunsuz / Uygunsuz / —
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Uygunsuz / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 23. `rb1-cls-065-03`

```text
Müşteri geri bildirimini okuyup sözleşme yenileme veya fesih süreciyle ilgili hangi duygu ve niyeti yansıttığını belirle. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Yenileme talebi  2) Fesih talebi  3) Fiyat itirazı  4) Memnuniyetsizlik  5) Belirsizlik
Metin: Faturadaki tutar beklediğimden yüksek geldi, ama yine de yenileme seçeneklerini konuşmak isterim.
```

- **Altın:** Fiyat itirazı
- **Ortak yanlış:** Yenileme talebi (6/9)
- **Yanıtlar (small | medium | large):** Fiyat itirazı / Fiyat itirazı / Fiyat itirazı | Yenileme talebi / Yenileme talebi / Yenileme talebi | Yenileme talebi / Yenileme talebi / Yenileme talebi
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Yenileme talebi / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 24. `rb1-cls-065-04`

```text
Müşteri geri bildirimini okuyup sözleşme yenileme veya fesih süreciyle ilgili hangi duygu ve niyeti yansıttığını belirle. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Yenileme talebi  2) Fesih talebi  3) Fiyat itirazı  4) Memnuniyetsizlik  5) Belirsizlik
Metin: Her ay düzenli ödüyorum, hizmette aksaklık yok; yine de sözleşmeyi yenilemek için neden ekstra ücret ödeyeyim ki?
```

- **Altın:** Memnuniyetsizlik
- **Ortak yanlış:** Fiyat itirazı (9/9)
- **Yanıtlar (small | medium | large):** Fiyat itirazı / Fiyat itirazı / Fiyat itirazı | Fiyat itirazı / Fiyat itirazı / Fiyat itirazı | Fiyat itirazı / Fiyat itirazı / Fiyat itirazı
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Fiyat itirazı / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 25. `rb1-cls-068-02`

```text
Aşağıdaki metinlerdeki denetim bulgularının bütçe revizyonu ve kesinti risk şiddetini sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Düşük Risk  2) Orta Risk  3) Yüksek Risk  4) Kritik Risk
Metin: Bütçe revizyonu sırasında forklift bakım giderleri için ayrılan pay yüzde on azaltıldı; ancak yedek parça stokları yeterli olduğundan operasyonel aksama beklenmiyor.
```

- **Altın:** Orta Risk
- **Ortak yanlış:** Düşük Risk (9/9)
- **Yanıtlar (small | medium | large):** Düşük Risk / Düşük Risk / Düşük Risk | Düşük Risk / Düşük Risk / Düşük Risk | Düşük Risk / Düşük Risk / Düşük Risk
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Düşük Risk / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 26. `rb1-cls-068-03`

```text
Aşağıdaki metinlerdeki denetim bulgularının bütçe revizyonu ve kesinti risk şiddetini sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Düşük Risk  2) Orta Risk  3) Yüksek Risk  4) Kritik Risk
Metin: Yönetim, lojistik bütçesinde yapılacak kesintilerin depo güvenlik sistemlerini etkilemeyeceğini açıkladı; fakat denetim raporu, kamera bakım sözleşmesinin iptal edildiğini ve acil durum aydınlatmasının yedek parça stokunun tükendiğini gösteriyor.
```

- **Altın:** Kritik Risk
- **Ortak yanlış:** Yüksek Risk (6/9)
- **Yanıtlar (small | medium | large):** Yüksek Risk / Yüksek Risk / Yüksek Risk | Kritik Risk / Yüksek Risk / Kritik Risk | Kritik Risk / Yüksek Risk / Yüksek Risk
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Yüksek Risk / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 27. `rb1-cls-068-04`

```text
Aşağıdaki metinlerdeki denetim bulgularının bütçe revizyonu ve kesinti risk şiddetini sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Düşük Risk  2) Orta Risk  3) Yüksek Risk  4) Kritik Risk
Metin: Bütçe revizyonu kapsamında depo personelinin fazla mesai bütçesi kısıldı; rağmen vardiya planlaması yeniden düzenlenerek müşteri teslimat sürelerinde herhangi bir sapma öngörülmüyor.
```

- **Altın:** Orta Risk
- **Ortak yanlış:** Düşük Risk (9/9)
- **Yanıtlar (small | medium | large):** Düşük Risk / Düşük Risk / Düşük Risk | Düşük Risk / Düşük Risk / Düşük Risk | Düşük Risk / Düşük Risk / Düşük Risk
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Düşük Risk / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 28. `rb1-cls-072-04`

```text
Aşağıdaki gümrük ve belge kontrolü denetim notunu, uygunluk durumuna göre sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Uygun  2) Uygunsuz  3) Şartlı Uygun  4) Belirsiz
Metin: Denetim notunda herhangi bir eksiklik veya aykırılık belirtilmemiş; aksine tüm kontrollerin sorunsuz geçtiği ifade edilmiştir, ancak bazı belgelerin okunaksız olduğu da eklenmiştir.
```

- **Altın:** Belirsiz
- **Ortak yanlış:** Şartlı Uygun (9/9)
- **Yanıtlar (small | medium | large):** Şartlı Uygun / Şartlı Uygun / Şartlı Uygun | Şartlı Uygun / Şartlı Uygun / Şartlı Uygun | Şartlı Uygun / Şartlı Uygun / Şartlı Uygun
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Şartlı Uygun / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 29. `rb1-cls-073-01`

```text
Aşağıdaki rezervasyon ağı kayıtlarında gecikmenin asıl kök nedenini belirleyip uygun sınıf etiketiyle eşleştir. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Tedarikçi Kapasite Yetersizliği  2) Transfer Planlama Hatası  3) Bölgesel Hava Muhalefeti  4) Rezervasyon Veri Tutarsızlığı  5) Dağıtım Merkezi Gecikmesi
Metin: Kıyı bölgesindeki üç otelin transfer aracı, rezervasyon sisteminde aynı plakaya atandığı için sabah turu iki saat rötarlı başladı.
```

- **Altın:** Transfer Planlama Hatası
- **Ortak yanlış:** Rezervasyon Veri Tutarsızlığı (9/9)
- **Yanıtlar (small | medium | large):** Rezervasyon Veri Tutarsızlığı / Rezervasyon Veri Tutarsızlığı / Rezervasyon Veri Tutarsızlığı | Rezervasyon Veri Tutarsızlığı / Rezervasyon Veri Tutarsızlığı / Rezervasyon Veri Tutarsızlığı | Rezervasyon Veri Tutarsızlığı / Rezervasyon Veri Tutarsızlığı / Rezervasyon Veri Tutarsızlığı
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Rezervasyon Veri Tutarsızlığı / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 30. `rb1-cls-074-04`

```text
Aşağıdaki metinlerde turizm ve konaklama rezervasyonu bağlamında atık yönetimi ve geri dönüşümle ilgili ifadeleri sınıflandırın. Her metin için uygun etiketi seçin. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Olumlu  2) Olumsuz  3) Belirsiz
Metin: Geri dönüşüm istasyonlarını lobiye taşıdık; misafirlerin ilgisi artmadı değil, aksine azaldı.
```

- **Altın:** Belirsiz
- **Ortak yanlış:** Olumsuz (8/9)
- **Yanıtlar (small | medium | large):** Olumsuz / Olumsuz / Olumsuz | Olumsuz / Olumsuz / Olumsuz | Olumsuz / Olumsuz / —
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Olumsuz / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 31. `rb1-cls-079-03`

```text
Aşağıdaki metinleri, finansal muhasebe ve faturalama alanındaki kalibrasyon/ölçüm raporu duyurularına göre sınıflandır. Her metin için uygun sınıf etiketini seç. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) fatura  2) kalibrasyon  3) ölçüm  4) duyuru  5) yönlendirme
Metin: Kalibrasyon raporu faturaya eklenmiş ama ölçüm cihazının seri numarası eksik.
```

- **Altın:** fatura
- **Ortak yanlış:** kalibrasyon (5/9)
- **Yanıtlar (small | medium | large):** fatura / fatura / fatura | kalibrasyon / fatura / kalibrasyon | kalibrasyon / kalibrasyon / kalibrasyon
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: kalibrasyon / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 32. `rb1-cls-081-03`

```text
Aşağıdaki müşteri geri bildirimlerini duygu durumuna göre sınıflandırın: 'olumlu', 'olumsuz' veya 'nötr' etiketlerinden birini seçin. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) olumlu  2) olumsuz  3) nötr
Metin: Eğitimde anlatılanlar faydalıydı, lakin enerji tüketim hesaplamaları konusunda hiçbir yenilik yoktu.
```

- **Altın:** olumsuz
- **Ortak yanlış:** nötr (6/9)
- **Yanıtlar (small | medium | large):** nötr / nötr / nötr | olumsuz / olumsuz / olumsuz | nötr / nötr / nötr
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: nötr / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 33. `rb1-cls-082-02`

```text
Aşağıdaki metinlerde imalat ve kalite kontrol bütçesiyle ilgili bir revizyon veya kesinti kararının desteklenip desteklenmediğini belirleyiniz. Metin, doğrudan bir onay veya reddetme içermeyebilir; olumsuzlama, karşıt bağlaç veya ince imaları dikkate alınız. Her metin için uygun sınıf etiketini seçiniz. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) destekliyor  2) karşı  3) belirsiz
Metin: Bütçe kesintisi kalite kontrolü olumsuz etkileyecek deniyor ama mevcut kaynaklarla da idare edilebilir.
```

- **Altın:** belirsiz
- **Ortak yanlış:** destekliyor (5/9)
- **Yanıtlar (small | medium | large):** destekliyor / destekliyor / destekliyor | destekliyor / belirsiz / belirsiz | destekliyor / belirsiz / —
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: destekliyor / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 34. `rb1-cls-085-04`

```text
Aşağıdaki saha olay bildirimini, ihale ve teslimat takvimi bağlamında aciliyet derecesine göre sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Acil Müdahale Gerekli  2) Takip ve Planlama  3) Rutin Bildirim  4) Teslimat Takvimi Riski
Metin: İhale sözleşmesine göre her ayın 5'inde 1000 kg kuru gıda teslim edilmeli. Bu ayın 5'i resmi tatile denk geliyor; tedarikçi 6'sında teslim etmek istiyor. Depoda yer var, ancak okulların açılışı nedeniyle 7'sinde ek talep var. Rutin bir gecikme gibi görünse de sözleşmede ceza maddesi var.
```

- **Altın:** Takip ve Planlama
- **Ortak yanlış:** Teslimat Takvimi Riski (9/9)
- **Yanıtlar (small | medium | large):** Teslimat Takvimi Riski / Teslimat Takvimi Riski / Teslimat Takvimi Riski | Teslimat Takvimi Riski / Teslimat Takvimi Riski / Teslimat Takvimi Riski | Teslimat Takvimi Riski / Teslimat Takvimi Riski / Teslimat Takvimi Riski
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Teslimat Takvimi Riski / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 35. `rb1-cls-087-03`

```text
Aşağıdaki metinleri, turizm ve konaklama rezervasyonu alanındaki bakım arızası ve yedek parça bildirimlerinin türüne göre sınıflandır. Her metin için yalnızca verilen etiketlerden birini seç. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Arıza Bildirimi  2) Yedek Parça Talebi  3) Bilgilendirme
Metin: Havuz pompası arızası giderildi sanılıyordu, ancak sabah kontrolünde su basıncının hâlâ düşük olduğu görüldü; yedek conta takılması gerekiyor.
```

- **Altın:** Arıza Bildirimi
- **Ortak yanlış:** Yedek Parça Talebi (5/9)
- **Yanıtlar (small | medium | large):** Yedek Parça Talebi / Yedek Parça Talebi / Yedek Parça Talebi | Yedek Parça Talebi / Arıza Bildirimi / Yedek Parça Talebi | Arıza Bildirimi / — / Arıza Bildirimi
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Yedek Parça Talebi / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 36. `rb1-cls-091-01`

```text
Aşağıdaki metnin hangi sınıfa ait olduğunu belirleyiniz. Sınıf etiketleri: duyuru, yönlendirme, bilgilendirme. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) duyuru  2) yönlendirme  3) bilgilendirme
Metin: Kiralık forklift filosuna yeni eklenen 5 tonluk elektrikli modeller için sigorta poliçesi güncellenmiştir.
```

- **Altın:** duyuru
- **Ortak yanlış:** bilgilendirme (7/9)
- **Yanıtlar (small | medium | large):** bilgilendirme / bilgilendirme / bilgilendirme | duyuru / duyuru / bilgilendirme | bilgilendirme / bilgilendirme / bilgilendirme
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: bilgilendirme / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 37. `rb1-cls-094-01`

```text
Aşağıdaki destek kaydını, vardiya devri sırasında öncelik verilmesi gereken ana konuya göre sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Ağ Kesintisi  2) Donanım Arızası  3) Yapılandırma Hatası  4) Müşteri Talebi
Metin: Vardiya devrinde not: Bölge 4'teki baz istasyonu tamamen çöktü, saha ekibi yönlendirildi.
```

- **Altın:** Ağ Kesintisi
- **Ortak yanlış:** Donanım Arızası (6/9)
- **Yanıtlar (small | medium | large):** Donanım Arızası / Donanım Arızası / Donanım Arızası | Donanım Arızası / Donanım Arızası / Donanım Arızası | Ağ Kesintisi / Ağ Kesintisi / Ağ Kesintisi
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Donanım Arızası / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 38. `rb1-cls-095-02`

```text
Aşağıdaki metinlerde restoran ekipmanı kiralama ve sigorta süreçlerine ilişkin haber/duyuru başlığı ile birim yönlendirme metnini, verilen etiketlerden uygun olanla sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Haber  2) Duyuru  3) Yönlendirme  4) Uyarı
Metin: Kiralık fırın kullanımına ilişkin güvenlik talimatları güncellendi; lütfen sevkiyat öncesi kontrol listesini inceleyin.
```

- **Altın:** Yönlendirme
- **Ortak yanlış:** Duyuru (5/9)
- **Yanıtlar (small | medium | large):** Duyuru / Duyuru / Duyuru | Duyuru / Yönlendirme / Duyuru | Yönlendirme / Yönlendirme / —
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Duyuru / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 39. `rb1-cls-095-04`

```text
Aşağıdaki metinlerde restoran ekipmanı kiralama ve sigorta süreçlerine ilişkin haber/duyuru başlığı ile birim yönlendirme metnini, verilen etiketlerden uygun olanla sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Haber  2) Duyuru  3) Yönlendirme  4) Uyarı
Metin: Yeni kiralama modeli maliyetleri düşürecek deniyor; ancak sigorta primi artışı riski göz ardı edilmemeli, bu konuda birimimize danışın.
```

- **Altın:** Uyarı
- **Ortak yanlış:** Yönlendirme (7/9)
- **Yanıtlar (small | medium | large):** Yönlendirme / Yönlendirme / Yönlendirme | Yönlendirme / Yönlendirme / Yönlendirme | — / — / Yönlendirme
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Yönlendirme / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 40. `rb1-cls-100-02`

```text
Aşağıdaki sözleşme/denetim notunu, stok ve raf ömrü takibi açısından uygunluk durumuna göre sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) uygun  2) uygunsuz  3) kısmi uygun  4) belirsiz
Metin: Sözleşmede stok devir hızı için aylık raporlama zorunlu olmasına rağmen, denetim notunda son iki aya ait raporların eksik olduğu belirtilmiş; ancak depo sorumlusu sözlü olarak raporların hazırlandığını ifade etmiştir.
```

- **Altın:** kısmi uygun
- **Ortak yanlış:** uygunsuz (5/9)
- **Yanıtlar (small | medium | large):** uygunsuz / uygunsuz / uygunsuz | kısmi uygun / kısmi uygun / kısmi uygun | — / uygunsuz / uygunsuz
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: uygunsuz / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 41. `rb1-cls-100-04`

```text
Aşağıdaki sözleşme/denetim notunu, stok ve raf ömrü takibi açısından uygunluk durumuna göre sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) uygun  2) uygunsuz  3) kısmi uygun  4) belirsiz
Metin: Denetçi, stok kayıtlarının düzenli tutulduğunu ve raf ömrü uyarı sisteminin çalıştığını belirtmiş; fakat saha gözleminde bazı raflarda süresi geçmiş ürünlerin ayrıştırılmadan bekletildiğini not etmiştir. Buna rağmen genel uygunluk notu vermiştir.
```

- **Altın:** belirsiz
- **Ortak yanlış:** kısmi uygun (7/9)
- **Yanıtlar (small | medium | large):** kısmi uygun / kısmi uygun / kısmi uygun | uygunsuz / kısmi uygun / uygunsuz | kısmi uygun / kısmi uygun / kısmi uygun
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: kısmi uygun / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 42. `rb1-cls-104-02`

```text
Aşağıdaki metni, tarım ve soğuk zincir sözleşmeleri ile denetim notları bağlamında değerlendirerek uygunluk durumunu belirtilen etiketlerden biriyle sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Uygun  2) Uygunsuz  3) Kısmen Uygun  4) Belirsiz
Metin: Sözleşmede belirtilen -18°C saklama koşulu, bazı partilerde -15°C'ye kadar yükselmiş; ancak ürünlerde bozulma tespit edilmemiş.
```

- **Altın:** Kısmen Uygun
- **Ortak yanlış:** Uygunsuz (5/9)
- **Yanıtlar (small | medium | large):** Uygunsuz / Uygunsuz / Uygunsuz | Uygunsuz / Kısmen Uygun / Uygunsuz | Kısmen Uygun / Kısmen Uygun / Kısmen Uygun
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Uygunsuz / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 43. `rb1-cls-104-04`

```text
Aşağıdaki metni, tarım ve soğuk zincir sözleşmeleri ile denetim notları bağlamında değerlendirerek uygunluk durumunu belirtilen etiketlerden biriyle sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Uygun  2) Uygunsuz  3) Kısmen Uygun  4) Belirsiz
Metin: Denetim notunda 'soğuk zincir kırılmamıştır' ifadesi yer almakla birlikte, aynı notta iki ayrı sevkiyatın sıcaklık kayıtlarının eksik olduğu ve bu eksikliğin giderilmediği belirtilmiştir.
```

- **Altın:** Belirsiz
- **Ortak yanlış:** Uygunsuz (9/9)
- **Yanıtlar (small | medium | large):** Uygunsuz / Uygunsuz / Uygunsuz | Uygunsuz / Uygunsuz / Uygunsuz | Uygunsuz / Uygunsuz / Uygunsuz
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Uygunsuz / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 44. `rb1-cls-112-03`

```text
Aşağıdaki denetim notunu, enerji tüketimi ve verimlilik açısından uygunluk durumuna göre sınıflandırın. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Uygun  2) Kısmen Uygun  3) Uygun Değil
Metin: Isıtma sistemi verimli olarak güncellenmiş gibi görünse de, otelin genel enerji tüketimi son çeyrekte artmıştır.
```

- **Altın:** Uygun Değil
- **Ortak yanlış:** Kısmen Uygun (9/9)
- **Yanıtlar (small | medium | large):** Kısmen Uygun / Kısmen Uygun / Kısmen Uygun | Kısmen Uygun / Kısmen Uygun / Kısmen Uygun | Kısmen Uygun / Kısmen Uygun / Kısmen Uygun
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Kısmen Uygun / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 45. `rb1-cls-116-04`

```text
Aşağıdaki denetim notunu, belirtilen sınıf etiketlerinden biriyle sınıflandırın. Notun genel uygunluk durumunu dikkate alın; olumsuzlama, karşıt bağlaç veya ince ayrım içeren ifadelere karşı dikkatli olun. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) Uygun  2) Şartlı Uygun  3) Uygun Değil  4) Muaf
Metin: Yeni açılan şube, geçici faaliyet izni kapsamında olduğu için bazı denetim maddelerinden muaf tutulmuş; buna rağmen gönüllü olarak tüm kayıtları tutmaya devam ediyor.
```

- **Altın:** Muaf
- **Ortak yanlış:** Uygun (6/9)
- **Yanıtlar (small | medium | large):** Uygun / Uygun / Uygun | Muaf / Şartlı Uygun / Muaf | Uygun / Uygun / Uygun
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Uygun / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli

### 46. `rb1-cls-119-02`

```text
Aşağıdaki metnin hangi birime yönlendirilmesi gerektiğini belirle: metin iade süreciyle ilgiliyse 'İade', atık/geri dönüşüm süreciyle ilgiliyse 'Geri Dönüşüm', her ikisine de eşit derecede değiniyorsa 'Karma' etiketini seç. Yalnızca etiketi yaz; başka kelime ekleme.
Seçenekler: 1) İade  2) Geri Dönüşüm  3) Karma
Metin: Depoya dönen hasarlı ambalajlar ayrıştırılarak geri dönüşüm hattına yönlendirilecek, sağlam ürünler ise yeniden satışa sunulacak.
```

- **Altın:** Geri Dönüşüm
- **Ortak yanlış:** Karma (6/9)
- **Yanıtlar (small | medium | large):** Geri Dönüşüm / Geri Dönüşüm / Geri Dönüşüm | Karma / Karma / Karma | Karma / Karma / Karma
- **Karar:**
  - [ ] Altın doğru, değişmesin
  - [ ] Altın yanlış, doğrusu: Karma / başka: ______
  - [ ] Soru belirsiz (birden fazla seçenek savunulabilir), düzeltilmeli
