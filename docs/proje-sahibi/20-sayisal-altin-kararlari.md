# 20 — Sayısal soruların 35'inde doğru cevaba karar ver

> **Durum (2026-12-23): öneriler uygulandı.** Dosyayı doldurduğunu bildirdin, ama işaretli hâlini ne bu klasörde, ne git'te, ne de bilgisayarındaki başka bir kopyada bulabildim. Sormadan devam etmemi istediğin için her kararda "önerim" yazan seçeneği uyguladım. Aynısını işaretlediysen yapacağın bir şey yok. Farklı işaretlediğin bir karar varsa numarasını ve seçeneğini yazman yeterli (örneğin "20.4 B"); veri ve etiketler birkaç saniyede yeniden üretilir.

> **Senden şunu yapmanı istiyorum:** Aşağıdaki 13 kararın her birinde soruyu oku ve **tek bir kutuyu** işaretle. Hepsi ~15–20 dk. Önerilerime katılıyorsan yalnızca şu kutu yeter:
>
> - [ ] **13 önerinin tamamını kabul ediyorum.**

## Neden sana soruyorum?

Train ve val bölümlerindeki 392 sayısal soruyu metinlerinden yeniden çözdüm. 39 altın cevap kesin yanlıştı, düzelttim. Aşağıdaki 35 soruda ise cevap, sorunun nasıl okunduğuna bağlı. Birini ben seçseydim veri setinin ne ölçtüğüne senin yerine karar vermiş olurdum.

Modellerin bu sorulara ne yanıt verdiğini ve seçeneklerin etiketleri nasıl değiştireceğini **bilerek yazmadım**. Kararını yalnızca soru metnine göre ver.

- **Seçenek işaretlersen** o değer yeni altın cevap olur.
- **"Çıkar" işaretlersen** soru eğitimde ve değerlendirmede kullanılmaz.

Önerilerimin hepsini kabul edersen 17 soru altın cevabını alır, 18 soru çıkar (13 train, 5 val). Soru numaraları kısaltıldı: `018-01`, `rb1-num-018-01` demek.

## A. Hangi okuma doğru? (17 soru)

### 20.1 "Her saat başında mola" kaç mola eder?

> **082-06:** Bir telekomünikasyon arıza ekibi, müşteriye ulaşmak için 40 km/sa hızla 2 saat, sonra 70 km/sa hızla 1 saat ve en son 100 km/sa hızla 1 saat yol alıyor. Her saat başında 20 dakika mola veriyor. Toplam varış süresi kaç dakikadır?
>
> **018-01:** Bir imalat atölyesinde 300 adet ürün üretilecektir. Her ürünün üretim süresi 10 dakikadır. Atölyede günde 7 saat çalışılmakta ve her saat başında 20 dakika mola verilmektedir. Buna göre, üretimin tamamlanması için kaç iş günü gereklidir? (Sonucu en yakın tam sayıya yuvarlayınız.)

| Soru | A: saat sayısı kadar mola | B: son saatte mola yok | Dosyadaki altın |
| :--- | ---: | ---: | ---: |
| `018-01` | `11` | `10` | `10` |
| `082-06` | `320` | `300` | `15080` |
| `082-07` | `390` | `385` | `22830` |
| `082-08` | `300` | `285` | `19860` |

**Önerim: A.** Veri setinde aynı ifadeyi kullanan 035 ve 050 numaralı sorular böyle sayıyor; tek kural kalmış olur. B'nin güçlü yanı şu: 082'de ekip vardıktan sonra mola vermez. B'yi seçersen aynı kural için `035-06`, `035-07`, `035-08`, `050-03` ve `050-05` altınları da değişir.

- [ ] A (önerim)
- [ ] B
- [ ] Çıkar

### 20.2 "Kaç fazladır?" sorusunda sayı aslında daha azsa

> **024-06:** Bir restoranın mutfak ekibi, vardiya devrinde toplam 280 görevi tamamlamıştır. Bu görevlerin 40%'i gıda güvenliği kontrolü, kalanı ise temizlik görevidir. Gıda güvenliği kontrolü görevlerinin sayısı, temizlik görevlerinin sayısından kaç fazladır? (Sonucu tam sayı olarak hesaplayın.)

| Soru | A: işaretli fark | B: farkın büyüklüğü | Dosyadaki altın |
| :--- | ---: | ---: | ---: |
| `024-06` | `-56` | `56` | `56` |
| `024-07` | `-40` | `40` | `40` |

**Önerim: A.** Gıda güvenliği görevleri 112, temizlik 168; "56 fazladır" demek yanlış olur. Sorunun varsayımı baştan hatalı olduğu için "Çıkar" da savunulabilir.

- [ ] A (önerim)
- [ ] B
- [ ] Çıkar

### 20.3 İadeler net çıktıdan ayrıca düşülür mü?

> **039-03:** Bir kargo iade merkezinde üretim hızı saatte 80 adettir. Merkez günde 11 saat çalışmakta ve 10% fire oranıyla üretim yapmaktadır. Fire veren ürünlerin %40 kadarı iade olarak geri dönmektedir. Buna göre günlük net çıktı (iade edilenler düşüldükten sonra) kaç adettir?

| Soru | A: fire de iade de düşülür | B: iade zaten firenin içinde | Dosyadaki altın |
| :--- | ---: | ---: | ---: |
| `039-03` | `756.80` | `792` | `475.20` |
| `039-04` | `327.60` | `336` | `302.40` |
| `039-05` | `617.10` | `627` | `438.90` |

**Önerim: A.** Soru "iade edilenler düşüldükten sonra" diye açıkça istiyor.

- [ ] A (önerim)
- [ ] B
- [ ] Çıkar

### 20.4 İki günde iki parti mi, tek parti mi?

> **051-06:** Bir tarım kooperatifi günde 900 kg elmayı soğuk zincire alıyor. İlk gün fire oranı %15, ikinci gün ise %8 olarak gerçekleşiyor. İki günün sonunda net çıktı kaç kg'dır? (Fire oranları birbirinden bağımsız uygulanır.)

| Soru | A: her gün yeni parti | B: tek parti iki kez fire verir | C: ilk parti ikinci gün de fire verir | Dosyadaki altın |
| :--- | ---: | ---: | ---: | ---: |
| `051-06` | `1593` | `703.80` | `1531.80` | `703.80` |
| `051-07` | `2196` | `1003.20` | `2059.20` | `1003.20` |
| `051-08` | `3294` | `1504.80` | `3088.80` | `1504.80` |

**Önerim: A.** "Günde 900 kg" iki günde 1.800 kg demek; "bağımsız uygulanır" da her oranın kendi gününe ait olduğunu söylüyor.

- [ ] A (önerim)
- [ ] B
- [ ] C
- [ ] Çıkar

### 20.5 Kesirli gün mü, tam gün mü?

> **066-03:** Bir restoranın mutfağında 540 kg taze sebze stoğu vardır. Mutfak, 9 gün boyunca günde 25 kg sebze tüketmektedir. Ancak 4 günlük bir mola sırasında hiç tüketim olmamıştır. Mola sonrasında tüketim hızı değişmemiştir. Buna göre, toplam stokun tükenmesi için mola bitiminden itibaren kaç gün daha geçmesi gerekir?

| Soru | A: kesirli | B: yukarı yuvarlanmış | Dosyadaki altın |
| :--- | ---: | ---: | ---: |
| `066-03` | `12.60` | `13` | `16.60` |
| `066-04` | `1.67` | `2` | `3.67` |

**Önerim: A.** Gün bölünebilen bir süre ve soru yuvarlama istemiyor.

- [ ] A (önerim)
- [ ] B
- [ ] Çıkar

### 20.6 Yarım dolan raf sayılır mı?

> **080-06:** Bir depoda A ürününden 540 adet, B ürününden ise 600 adet bulunmaktadır. A ürününün %15 kadarı, B ürününün ise %25 kadarı raf ömrünü doldurduğu için imha edilmiştir. Kalan A ve B ürünleri karıştırılmadan ayrı ayrı raflara yerleştirilecektir. Her rafta 30 ürün olacak şekilde, toplam kaç raf gereklidir? (Kalan ürünler tam sayı olarak hesaplanacaktır, küsuratlar dikkate alınmayacaktır.)

| Soru | A: sayılır | B: sayılmaz | Dosyadaki altın |
| :--- | ---: | ---: | ---: |
| `080-06` | `31` | `30` | `30` |
| `080-07` | `93` | `91` | `91` |
| `080-08` | `48` | `46` | `46` |

**Önerim: A.** Artan ürünler için de raf gerekir. "Küsuratlar dikkate alınmaz" notu raflardan değil, kalan ürün sayısından söz ediyor.

- [ ] A (önerim)
- [ ] B
- [ ] Çıkar

## B. Soru düzelmeden tek cevabı yok (18 soru)

Bu soruların metni eksik ya da çelişkili. Önerim hepsinde **Çıkar**. Bir seçeneği yine de doğru buluyorsan onu işaretleyebilirsin.

### 20.7 Soru "sonuç tam sayı" diyor, ama değil

> **066-06:** Bir restoranın soğuk deposunda 850 kg et stoğu bulunmaktadır. Restoran, 8 gün boyunca günde 25 kg et tüketmiştir. Ardından 6 günlük bir mola vermiş ve bu sürede hiç tüketim olmamıştır. Mola sonrasında ise günde 30 kg et tüketmeye başlamıştır. Toplam stokun tükenmesi için mola bitiminden itibaren kaç gün daha geçmesi gerekir? (Tüm değerler tam sayıdır ve stok tam olarak tükenmektedir.)

| Soru | A: kesirli | B: yukarı yuvarlanmış | Dosyadaki altın |
| :--- | ---: | ---: | ---: |
| `066-06` | `21.67` | `22` | `27.67` |
| `066-07` | `18.33` | `19` | `23.33` |
| `066-08` | `27.25` | `28` | `33.25` |

- [ ] Çıkar (önerim)
- [ ] A
- [ ] B

### 20.8 Molalar günlük eğitim sınırına dahil mi?

> **014-05:** Bir arşiv yönetimi birimi, personeline 6 saatlik bir sertifikasyon eğitimi planlamaktadır. Eğitim, her biri 60 dakika süren oturumlar halinde yapılacaktır. Her oturum arasında 5 dakika mola verilecektir. Eğitim günde en fazla 2 saat yapılabildiğine göre, eğitim kaç günde tamamlanır?
>
> **014-08:** Bir kütüphane ve arşiv yönetimi kurumu, 50 personeline 6 saatlik bir sertifikasyon programı düzenleyecektir. Eğitimler, her biri 60 dakika süren oturumlar halinde yapılacak ve her oturumda en fazla 20 personel eğitilecektir. Oturumlar arasında 15 dakika mola verilecektir. Eğitim her gün en fazla 2 saat yapılabilecektir. Buna göre, tüm personelin eğitimi kaç günde tamamlanır?

| Soru | A: dahil, oturum bölünmez | B: dahil değil | C: molalı toplam süre / günlük sınır | Dosyadaki altın |
| :--- | ---: | ---: | ---: | ---: |
| `014-05` | `6` | `3` | `4` | `4` |
| `014-07` | `26` | `22` | `25` | `28` |
| `014-08` | `18` | `9` | `12` | `13` |

`014-08`'de grup sayısı yerine toplam kişi-saat bölünürse dördüncü bir cevap (`15`) daha çıkıyor.

- [ ] Çıkar (önerim)
- [ ] A
- [ ] B
- [ ] C

### 20.9 Yüzdeler neyin yüzdesi?

> **049-06:** Bir eğitim koordinasyon birimi, personel sertifikası için kademeli bir maliyet hesaplaması yapıyor. Toplam eğitim maliyeti 80.000 TL'dir. Bu maliyet, katılımcı sayısına göre kademeli olarak bölüştürülecektir: İlk 15 kişi için kişi başı maliyet 25% oranında, sonraki 10 kişi için 25% oranında ve geri kalan kişiler için 15% oranında pay alacaktır. Toplam 50 kişi katılacaktır. Ayrıca, hesaplanan kişi başı maliyetlere %20 oranında vergi eklenecektir. Buna göre, toplam gelir (vergi dahil) kaç TL'dir?

| Soru | A: her kişi toplam maliyetin yüzdesini öder | B: her grup toplam maliyetin yüzdesini öder | C: maliyetin tamamı dağıtılır | Dosyadaki altın |
| :--- | ---: | ---: | ---: | ---: |
| `049-06` | `960000` | `62400` | `96000` | `960000` |
| `049-07` | `330000` | `52800` | `88000` | `330000` |
| `049-08` | `2029500` | `128700` | `198000` | `2029500` |

A'da 80.000 TL'lik eğitimden 960.000 TL toplanıyor; B'de maliyetin tamamı karşılanmıyor.

- [ ] Çıkar (önerim)
- [ ] A
- [ ] B
- [ ] C

### 20.10 Ek sipariş hangi paradan ödeniyor?

> **057-06:** Bir belediye ulaşım hizmetleri bütçe revizyonunda 85.000 TL'lik kesim ve montaj kalemi bulunmaktadır. Malzeme fire payı bütçenin 5 kadarı, kesim artığı ise bütçenin 6 kadarı olarak hesaplanmıştır. Kalan bütçe ile her biri 1.800 TL olan akıllı durak modülü alınacaktır. Ayrıca 20 adet modül için ek sipariş verilecektir. Ek siparişlerin toplam maliyeti 25 indirimle hesaplandığında toplam kaç modül temin edilebilir?

| Soru | A: kalan bütçeden | B: bütçe dışından | Dosyadaki altın |
| :--- | ---: | ---: | ---: |
| `057-06` | `47` | `62` | `57` |
| `057-07` | `102` | `126` | `120` |
| `057-08` | `59` | `75` | `71` |

Metinde yüzde işaretleri de eksik ("bütçenin 5 kadarı", "25 indirimle").

- [ ] Çıkar (önerim)
- [ ] A
- [ ] B

### 20.11 45 dakika neyin 45 dakikası?

> **062-05:** Belediye ulaşım hizmetleri personeli için sertifikalı eğitim programı düzenleniyor. Eğitimde her personel için 15 dakika ayrılıyor. Eğitim toplam 240 dakika sürüyor ve her 45 dakikada bir 15 dakikalık mola veriliyor. Molalar eğitim süresinden düşüldükten sonra kalan sürede kaç personel eğitilebilir?

| Soru | A: toplam sürenin (5 mola) | B: çalışılan sürenin (4 mola) | Dosyadaki altın |
| :--- | ---: | ---: | ---: |
| `062-05` | `11` | `12` | `11` |

Aynı şablonun diğer sorularında iki okuma aynı cevabı veriyor; yalnızca bu soru etkileniyor.

- [ ] Çıkar (önerim)
- [ ] A
- [ ] B

### 20.12 Ceza hangi fiyat üzerinden?

> **067-07:** Bir üretim tesisinde puant saatlerde (18:00-22:00) tüketilen enerji için birim fiyat 3,80 TL/kWh, normal saatlerde ise 1,90 TL/kWh'dir. Ayrıca toplam tüketim 5.000 kWh'yi aşarsa, aşan kısım için ek olarak 20% ceza uygulanmaktadır. Tesiste puant saatlerde 1.200 kWh, normal saatlerde 5.000 kWh enerji tüketilmiştir. Toplam tüketim 5.000 kWh'yi aştığına göre ödenecek toplam fatura tutarı kaç TL'dir?

| Soru | A: ödenen ortalama fiyat | B: iki fiyatın ortalaması | C: puant fiyatı | D: normal fiyat | Dosyadaki altın |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `067-07` | `14604.26` | `14744` | `14972` | `14516` | `14744` |
| `067-08` | `13392.73` | `13555` | `13810` | `13300` | `13555` |

- [ ] Çıkar (önerim)
- [ ] A
- [ ] B
- [ ] C
- [ ] D

### 20.13 İndirim eşiği hangi adede bakıyor?

> **073-06:** Bir okul, sınav koordinasyonu için 70 adet kalem, 60 adet silgi, 35 adet defter ve 10 adet dosya satın alacaktır. Kalemin birim fiyatı 13 TL, silginin birim fiyatı 5 TL, defterin birim fiyatı 26 TL ve dosyanın birim fiyatı 4 TL'dir. İlk 50 adet ürün için normal fiyat, bu sayıdan sonraki her ürün için %25 indirim uygulanacaktır. Buna göre toplam maliyet kaç TL olur?

| Soru | A: siparişin tamamına, yazılış sırasıyla | B: her ürün türüne ayrı | Dosyadaki altın |
| :--- | ---: | ---: | ---: |
| `073-06` | `1782.50` | `2082.50` | `2082.50` |
| `073-07` | `1785` | `1890` | `1890` |
| `073-08` | `1128` | `1150` | `1150` |

A'da cevap, ürünlerin hangi sırayla sayıldığına da bağlı; soru sırayı söylemiyor.

- [ ] Çıkar (önerim)
- [ ] A
- [ ] B

## Çıkarılan sorular yeniden yazılsın mı?

**Önerim: şimdi değil.** Metni değişen her soru için 9 yeni model yanıtı gerekir; 18 soru için bu 162 çağrı eder. Kaç soruya ihtiyacımız olduğunu test boyutu kararı ([16](16-test-boyutu-karari.md)) belirleyecek.

- [ ] Şimdilik yalnızca çıkar (önerim)
- [ ] Yeniden yaz ve yanıtları topla

## Bana dönüş

Bitince "20 numaralı dosyayı doldurdum" de. Kararlarını yeni veri sürümüne işler, etiketleri mevcut yanıtlarla yeniden hesaplarım. Yeniden yazma istemediğin sürece model çağrısı gerekmez.

Düzelttiğim 39 altının listesi ve gerekçeleri [denetim raporunda](../reports/olcumler/2026-12-23-1.3-sayisal-altin-duzeltme/README.md). Tarafsız kalmak için raporu bu dosyayı doldurduktan sonra oku; orada etiketlere etkisi de yazıyor.
