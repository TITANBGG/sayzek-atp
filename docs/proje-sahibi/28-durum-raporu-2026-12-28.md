# 28 — Durum raporu: ne yaptık, sırada ne var?

**28 Aralık 2026.** Teslime 18 gün var (**15 Ocak 2027**). Tarihlerde [25 numaralı takvim](25-ocak-takvimi.md) geçerli.

## 1. Kısaca

- **Yazılımın ana parçaları çalışıyor.** Ağ geçidi, yönlendirici ve önbelleğin çekirdeği hazır. Bugün bugünkü modellerle canlı denendi, 109 isteğin hepsi yanıt aldı.
- **Hazırlık ölçümleri bitti, asıl test yapılmadı.** Eldeki bütün sonuçlar eğitim (train) ve doğrulama (val) bölümlerinden. Test bölümü kapalı ve yalnızca bir kez koşulacak.
- **Artık belirleyici olan insan verisi.** Formlar gönderildi. Test 4 Ocak'ta dondurulacağı için D1 ile D2'nin paketleri, tuzaklar ve 79 test cevabı o güne yetişmeli.
- **Bugün senden üç iş bekliyorum:** D1 ve D2'ye paketlerini göndermek, `runs/` klasörünü yedeklemek ve ikinci sohbeti açmak (bölüm 5).

## 2. Bugüne kadar ne yaptık?

2–28 Aralık arasında 119 PR birleşti.

| Dönem | Yapılanlar |
| :--- | :--- |
| **2–4 Aralık** Temel | Ağ geçidi denetlendi ve düzeltildi. 2.944 soruluk `TR-RouteBench` taslağı üretildi. Yönlendirici, cascade, önbellek çekirdeği, kullanıcılar arası sızıntı testleri ve tehdit modeli yazıldı |
| **5–10 Aralık** Veri toplama | Sorular üç model katmanına üçer kez soruldu. Ajan puanlayıcısı, yargıç altyapısı ve karşılaştırma kalibrasyon paketi hazırlandı |
| **17–22 Aralık** İlk sonuçlar | Yönlendiriciler eğitildi ve val'de karşılaştırıldı. Ağ geçidi canlı yanıtlarla sınandı. "Görev türüne bak" kuralı temel çizgi olarak eklendi |
| **23–24 Aralık** Denetim | Sayısal cevapların 392'sinden 55'i yanlış çıktı ve düzeltildi, bütün tablolar yeniden hesaplandı. Önbellek için dil modeli doğrulaması ölçüldü. Tek seferlik test koşusunun provası yapıldı |
| **25–27 Aralık** Yeni takvim | Bitiş tarihi 15 Ocak'a çekildi. Rapor taslağı, demo sayfası ve gönüllü formları hazırlandı |
| **28 Aralık** Yeni modeller | EVREN iki modeli kaldırınca train ve val bugünkü modellerle baştan koşuldu. Ayrıntısı aşağıda |

**Bugün bitenler**

1. **Rapor taslağı** bugünkü modellerin sonuçlarıyla yeniden yazıldı ([PR #120](https://github.com/TITANBGG/sayzek-atp/pull/120)). Tabloda embedding ücreti eksik olan dört maliyet satırı da düzeltildi.
2. **Ağ geçidinin canlı denemesi** yapıldı ([PR #121](https://github.com/TITANBGG/sayzek-atp/pull/121)). Deneme bir hata yakaladı: EVREN kaldırılmış bir modelin adıyla gelen isteği başka modele yanıtlatıyor, biz de kayda yanlış model yazıyorduk. Düzeltildi.
3. **RQ3 parafrazları** yazıldı ([PR #122](https://github.com/TITANBGG/sayzek-atp/pull/122), taslak). Kullanılabilmeleri için ayrı bir sohbetin kör denetimi gerekiyor.
4. **İki Google formu** oluşturuldu, kaynak betikle karşılaştırıldı ve gönderildi.

## 3. Şu ana kadar ne bulduk?

Hepsi val ya da geliştirme verisinden. Testte değişebilir.

**RQ1, yönlendirme: hedefe yakın, ama henüz gösterilemedi.** En iyi yöntem basit bir kural: sayısal soruları büyük modele, kalanını küçük modele gönder.

| Politika | Puan | Büyük modele göre maliyet |
| :--- | ---: | ---: |
| Hep büyük model | 91,59 | – |
| **Görev türü kuralı** | **90,43** | **%41,9 daha ucuz** |
| Öğrenen yönlendirici | 86,31 | %13,4 daha pahalı |
| Hep küçük model | 72,24 | %80,1 daha ucuz |

- **Maliyet hedefi (en az %40) kıl payı tutuyor.** Eğitim bölümünde düşüş %39,7.
- **Kalite hedefi gösterilemedi.** Ortalama kayıp 1,16 puan, ama belirsizlik aralığı 4,28'e kadar çıkıyor. Sınır 3 puan.
- **Eski modellerde kazanç çok daha büyüktü** (%94,7). Yeni büyük model ucuzladığı için kaçınılacak masraf azaldı. Bu da raporda yer alan bir bulgu.

**RQ2, önbellek: embedding benzerliği Türkçede yetmiyor.** Yanlış yanıt vermeyecek kadar sıkı bir eşik, aynı isteğin başka sözcüklerle yazılmış hâllerinin yalnızca %1,9'unu tanıyor. Adayı kısa bir dil modeli çağrısıyla doğrulamak bunu %85,6'ya çıkarıyor. Hedef %60.

**RQ3, birlikte kullanım:** Prova yapıldı, deney 9–12 Ocak'ta.

**RQ4, ajan adımları:** 20 görevlik pilot koşuldu, insan etiketlerini bekliyor.

## 4. Neredeyiz?

| Bölüm | Biten | Eksik | Neyi bekliyor? |
| :--- | :--- | :--- | :--- |
| RQ1 | Train ve val, test yolunun provası | Test koşusu | D1/D2 kiti, 79 test cevabı, yargıç, dondurma izni |
| RQ2 | Çekirdek, geliştirme havuzu, ön ölçüm | Guard kodu, eşikler, test kümesi, test | Tuzak formu |
| RQ3 | Prova, canlı deneme, parafrazlar | Kör denetim, deney | İkinci sohbet, sonra RQ2 |
| RQ4 | Pilot koşusu | Kapsam kararı | Kör etiketler |
| Rapor | Taslak | Test sonuçları, tartışma, sonuç | Bütün deneyler |

## 5. Senin sıradaki adımların

### Bugün

- [ ] **D1 ve D2'ye paketlerini gönder.** En acil iş bu: kişi başına yaklaşık 9–15 saat sürüyor. İkisine **ayrı ayrı** gönder, `blind_key.jsonl` ve `*_key.csv` dosyalarını kimseye verme. Hazır mesajlar [22](22-altin-kontrol-kiti.md) ve [18](18-comparison-kalibrasyon-gonderimi.md) numaralı dosyalarda. Önce kitin ilk dört sekmesini istemen yeterli (3–4 saat). 18 numaralı dosyada yazan 10 Ocak eskidi, kalibrasyon için **31 Aralık** iste.
- [ ] **`runs/` klasörünü harici diske kopyala** ([24](24-yedek.md), 5 dakika). Model yanıtlarının bildiğim başka kopyası yok.
- [ ] **İkinci sohbeti aç** ve yalnızca aşağıdakini yapıştır. Bitince buraya `denetim bitti` yaz.

```text
Bu görevde AGENTS.md'deki "Oturum Başlangıcı" adımlarını uygulama; belge, dal, commit veya PR açma, git komutu çalıştırma.
Yalnızca ana klasördeki runs/rq3-parafraz-denetim-20261228/TALIMAT.md dosyasını oku ve uygula.
Klasörün dışında hiçbir dosyayı açma, alt ajan başlatma. Bitince yalnızca "bitti" ve üç sayıyı yaz.
```

### 29–31 Aralık

- [ ] **29 akşamı:** Apps Script'te `durum` işlevini çalıştır, çıktısını bana gönder. 3 yanıtın altında kalan grup varsa kaç kişi daha gerektiğini söylerim.
- [ ] **Tuzak formunu 1–2 kişiye daha ver** (`D9`, `D10`). Altı kişi en çok 120 çift yazabiliyor, planlanan test 117 istiyor. Bir kişi bile yarım bırakırsa test küçülür.
- [ ] **30 Aralık:** Pilotun kör etiketleyicisini belirle ([15](15-t09-pilot.md), yaklaşık 1–1,5 saat). RouteLLM'i Kaggle'da çalıştır ([23](23-routellm-kaggle.md), 15 dakika).
- [ ] **31 Aralık, etiketler:** `etiketleriDisaAktar` işlevini çalıştır, `etiketler.csv` dosyasını `runs/rater_forms-20261227/gelen/` klasörüne koy.
- [ ] **31 Aralık, tuzaklar:** `tuzaklariDisaAktar` işlevini çalıştır. Çıkan dosyaları **bana gösterme**, [06 numaralı dosyadaki](06-bagimsiz-negatifler.md) komutlarla kendin içe aktar ve sabitle.

### 1–4 Ocak

- [ ] **1 Ocak:** Yargıç kararını ver ([17](17-comparison-yargic-kararlari.md)). Önerim Mistral Large 4. Hesaplanan en yüksek toplam bedel 21,13 $, ilk adımın sınırı 3 $.
- [ ] **3 Ocak:** 79 test cevabına karar ver ([27](27-test-altin-kararlari.md), 2–3 saat). Sen ya da D1 yapabilir. Dosyayı bu sohbete gösterme.
- [ ] **3 Ocak:** Test boyutunu onayla ([19](19-test-boyutu-karsilastirma-karari.md), önerim B: 1.176 soruda kal).
- [ ] **4 Ocak:** Testin dondurulmasına izin ver, ön kayıt notunu onayla ve git etiketini koy.

Maliyet hedefi için ayrıca bir şey yapman gerekmiyor: [15. kararda](21-ertelenen-kararlar.md) yanıt gelmezse %40 kalır, önerim de bu.

## 6. Benim sıradaki adımlarım

| Ne gelince? | Ne yapacağım? |
| :--- | :--- |
| Kör denetim bitince | Sonucu işler, PR #122'yi birleştirir ve parafrazları üç katmana sorarım (en çok 1.350 çağrı) |
| Form etiketleri gelince | Dikkatsiz yanıtları eler, uyumu hesaplar, insanların onaylamadığı çiftleri havuzdan çıkarırım |
| Tuzaklar sabitlenince | Guard kodunu yazar, eşikleri seçer ve RQ2 test kümesini tamamlarım |
| D1/D2 kiti dönünce | Uyumu (κ) hesaplar, yeni puanlayıcı kuralını sınar ve son train/val tablolarını çıkarırım |
| Yargıç anahtarı gelince | Kalibrasyonu, sonra karşılaştırma sorularının puanlarını hesaplarım (trafiğin %22'si) |
| Dondurma izni gelince | RQ1 testini tek seferde koşarım, yaklaşık 6 saat |

Sonra sırasıyla RQ2 testi (8–9 Ocak), RQ3 ile gecikme ölçümü (9–12 Ocak) ve son rapor (13–14 Ocak) geliyor.

## 7. Riskler

1. **D1 ve D2 gecikebilir.** En büyük risk bu. Gecikirse takvimdeki sıraya göre önce RQ4, sonra demo ve gecikme ölçümü kesilir. Kesilen her şey raporda yazılır.
2. **Tuzak sayısında pay yok.** 120 çiftin 117'si gerekiyor.
3. **Test hedefleri tutmayabilir.** Kural gerçekte büyük modelle eşitse kalite ölçütünün tutma olasılığı %86. Maliyet de sınırda. Tutmazsa bu, "bu fiyatlarla gösterilemedi" diye yazılacak geçerli bir sonuç.
4. **Depo herkese açık.** Etiketleme formundaki çiftlerin çoğu etiketleriyle birlikte depoda. Yanıtlar toplanana kadar gönüllülere proje adını ya da depo bağlantısını verme.

## 8. Notlar

**Uyarılar**

- Formların giriş metni değişmemiş görünüyor. Yayında hâlâ "tez araştırması" yazıyor, ad ve iletişim bilgisi yok. Yanıtları bozmaz. Eklemek istersen yalnızca ilk paragrafı değiştir, sorulara dokunma.
- Büyük model, soruları yazan modelle aynı. Puanı kayırılmış olabilir, raporun sınırlılıklarında yazıyor.

**Doğrulayamadıklarım**

- Formların kaç kişiye gittiği ve yanıt gelip gelmediği.
- D1 ve D2'nin gereken zamanı ayırıp ayıramayacağı.

**Test edilmeyen varsayımlar**

- Etiketleme süreleri tahmin, ölçülmedi.
- Gönüllülerin formu tek başına ve yapay zekâ kullanmadan doldurduğu.
