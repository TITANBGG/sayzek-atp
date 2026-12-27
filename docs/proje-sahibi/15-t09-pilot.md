# 15. T09 pilotu için eşikler ve kör etiketleme

Senden iki karar istiyorum. Önce aşağıdaki eşik önerisini ve pilot bütçesini değerlendir. Sonra çağrıları, otomatik tahminleri görmeden etiketleyecek kişiyi belirle. **Son tarih 31 Ocak 2027.** Bu dosya onay kaydı içindir. Duman koşusu pilotun yerine geçmez.

## 1. Pilot başlamadan önce

Planlayıcı iki koşuda da `medium`. Yürütücü aynı 20 eğitim görevini önce `small`, sonra `medium` ile deneyecek. Amaç küçük ve orta katmanın araç kullanma becerisini ve adım çıkarımını sınamak. [Tasarım ve bütçe hesabını incele](../superpowers/specs/2026-12-17-t09-pilot-design.md).

**Önerim** her katman için en az %90 geçerli araç yanıtı ve tüm çağrılarda en az %85 doğru adım etiketi. Araç sunulan çağrıda boş yanıt veya tek bir bozuk araç bile o yanıtı geçersiz kılar. Şemaya uyan yanlış işlem ayrıca görev puanını düşürür.

Bu sayılar pratik tolerans önerileri. Her 10 araç isteğinde en çok bir biçim hatasına ve her 100 çağrıda en çok 15 adım hatasına izin verir. Hatalar çok adımlı görevde birikebilir. Doğrulanmış bir literatür standardına veya duman sonucuna dayanmıyor. Örneklem küçük olduğu için pay ve paydayı da incele.

| Önerilen koşul | Önerilen karar |
| --- | --- |
| Adım doğruluğu ≥ %85 ve iki katman da ≥ %90 | RQ4 tam kapsamla devam etsin |
| Adım doğruluğu ≥ %85, yalnızca orta katman ≥ %90 | Karşılaştırmayı orta ve büyük katmanla sınırla |
| Adım doğruluğu < %85 veya orta katman < %90 | RQ4 keşifsel kalsın |
| Eksik iz, eksik etiket veya boş payda | Karar verme, eksikliği kayda geçir |

**Bu eşikler doğru kararı ne sıklıkla verdirir?** 23 Aralık'ta hesaplandı ([rapor, 7. bölüm](../reports/olcumler/2026-12-23-3.1-rq3-provasi/README.md)). Tabloda modellerin gerçek başarısı bilinseydi 20 görevlik pilotun hangi kararı hangi olasılıkla vereceği var.

| Küçük / orta modelin gerçek araç başarısı | Gerçek adım doğruluğu | Devam | Daralt | Keşifsel |
| --- | ---: | ---: | ---: | ---: |
| %95 / %95 | %90 | %91 | %3 | %6 |
| %90 / %98 | %95 | %62 | %38 | %0 |
| %85 / %98 | %95 | %22 | %77 | %0 |

Pilot %95'lik bir modeli nadiren eliyor, ama %85'lik bir küçük model yaklaşık beşte bir olasılıkla geçebiliyor. Gerçek değer eşiğin tam üstündeyse karar yazı turaya yakın. Geçersiz yanıt görevi bitirdiği için başarısız görevler hesaba az çağrıyla giriyor. **Önerim:** eşikler kalsın, yanına hiç geçersiz yanıt vermeden biten görev sayısı da (20 üzerinden) yazılsın. Bu sayı karar kuralını değiştirmez, zayıf bir modeli görünür kılar.

- [x] Eşikler ve karar tablosu: öneri kabul edildi (28 Aralık 2026)
- [x] Temiz biten görev sayısı da raporlanacak
- [x] Bütçe: sahip EVREN token sınırını kaldırdı, yalnızca günlük kota geçerli (28 Aralık 2026)
- [ ] Kör etiketleyici ve yedeği … *(28 Aralık: pilot iki düzende de bitti, 20 görev ve 208 çağrı. Etiketlenecek dosya `runs/t09-mm-20261228/blind.csv`)*
- [x] Onay: 28 Aralık 2026, proje sahibi (proje sohbetindeki toplu onay)

Onayladığın değerleri pilot öncesinde `PREREG.md` dosyasına sen veya sonraki görev eklemeli. ADR-008'in kabulü ayrı bir karar. Etiketleyici sen olacaksan bu aşamadan sonra izleri, sonuçları ve otomatik tahminleri etiketleme bitene kadar açma.

## 2. Kör etiketleme

Önerim, pilotu çalıştırmayan ve tahminleri görmeyen tek bir Türkçe etiketleyici seçmen. D1 uygunsa ona yalnızca kör CSV'yi ve bu bölümün talimatını ver. D1 uygun değilse aynı koşullarla yedek kişiyi seç. Duman CSV'sini kullanma.

Dosyada her çağrı bir satır. Görevler tek tek ilerlerse yaklaşık **216 satır** bekliyoruz. İki düzenin toplam üst sınırı 272 satır. Satır başına 15–25 saniye ayırırsan 216 satır yaklaşık 54–90 dakika sürer. Bunlar iş planı tahmini.

1. CSV'yi UTF-8 olarak aç. `satir_id` dahil ilk dört sütunu koru. Satırlar karışık sırada.
2. Kısaltılmış kullanıcı isteğini, mesaj rollerini ve o anda sunulan araçları oku. Modelden o anda beklenen işi düşün. Her `adim_etiketi` hücresine tablodaki dört değerden birini yaz. Otomatik kuralı çalıştırma.
3. Kararsızsan satır kimliğini ayrı not al. Tahminleri görmeden netleştir. Boşluk, çift satır veya yeni sınıf bırakma.
4. Tamamlanmış dosyayı virgül ayrımlı UTF-8 CSV olarak `data/t09/labels/pilot_v1.csv` yoluna kaydet. Yalnızca son sürüm hazır olunca hesaplat.

| Değer | Anlam | Örnek |
| --- | --- | --- |
| `planning` | İşin sırasını belirlemek | Önce stok kontrolünü, sonra bildirimi planla |
| `tool_call` | Bir işlevi seçip argümanlarını vermek | Stok sonucundan sonra aktarım talebi aç |
| `observation` | Araç sonucunu yorumlamak veya özetlemek | İade kaydının sonucunu kullanıcıya açıkla |
| `query` | Yukarıdaki işlerden bağımsız genel sorgu | Eski araç sonucundan sonra gelen bağımsız bir kavram sorusunu yanıtla |

## 3. Takvim önerisi

| En geç | Senden beklediğim |
| --- | --- |
| 4 Ocak 2027 | Eşikleri, kapsam kuralını, bütçeyi ve kişiyi belirle |
| 6 Ocak | Pilot öncesi yazılı kaydı ve iki koşu için izni doğrula |
| 8 Ocak | İki düzeni çalıştırdıktan sonra kör dosyayı teslim et |
| 13 Ocak | Etiketleri tamamla ve dosyayı kilitle |
| 14 Ocak | Tek hesapta karışıklık matrisini ve katman paydalarını kontrol et |
| 15 Ocak | Yazılı kapsam kararını kaydet |
| 18–29 Ocak | Eksik kayıt veya erişim sorunu için tamponu kullan |

31 Ocak 2027 son sınır. Sonuçlar geldikten sonra eşikleri değiştirme. Kararını ve tarihini buraya yaz …

İlk bölümü doldurduğunda bana “15 numaralı dosyanın kararlarını doldurdum” de.
