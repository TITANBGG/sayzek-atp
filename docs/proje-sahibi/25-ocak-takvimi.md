# 25 — 15 Ocak takvimi: nerede olduğumuz ve sıradaki işler

**25 Aralık 2026.** Proje sahibi bütün sürecin **15 Ocak 2027**'de biteceğini bildirdi. Bu dosya öteki belgelerdeki tarihlerin yerine geçer. İşlerin içeriği, sırası, ölçütler ve sert kapılar değişmedi, yalnızca günler öne geldi. Günler benim tahminim.

## Neredeyiz?

| Bölüm | Durum |
| :--- | :--- |
| RQ1, yönlendirme | Train ve val ölçümleri bugünkü modellerle bitti (28 Aralık). Val'de en iyisi görev türü kuralı: 90,43 puan, B1'den %42 ucuz. Kalite kaybının 3 puanı aşmadığı val'de gösterilemedi ([rapor](../reports/olcumler/2026-12-28-1.4-yeni-modeller/README.md)) |
| RQ1 testi | Yolu prova edildi, test bölümü kapalı. İnsan kontrolünü, yargıcı ve dondurma iznini bekliyor |
| RQ2, önbellek | Geliştirme havuzu ve ön ölçümler hazır. Test çiftlerinin taslakları hazır (31 Aralık), ayrı bir sohbette kör denetim bekliyor ([rapor](../reports/olcumler/2026-12-31-2.1-cachebench-test-havuzu/README.md)). Guard kodu formla toplanacak insan tuzaklarını bekliyor (Sert Kapı 6) |
| RQ3, birleşik sistem | Ağ geçidinde yazıldı ve gerçek modellerle denendi ([28 Aralık](../reports/olcumler/2026-12-28-3.3-canli-deneme/README.md)), deney 9–12 Ocak'ta |
| RQ4, ajan | 20 görevlik pilot iki düzende koşuldu, kör etiketleri bekliyor ([15](15-t09-pilot.md)) |
| Gecikme ve yük | Kayıtlı yanıtlardan süreler hesaplandı, canlı ölçüm yok |
| Rapor | [Taslak](../reports/nihai-rapor-taslak.md) bugünkü modellerle güncellendi (28 Aralık), test sonuçlarının yeri açık |

## Modeller değişti (28 Aralık)

EVREN `gemma-4-31b` ve `glm-5.3` modellerini kaldırdı. Train ve val bugünkü modellerle baştan koşuldu: küçük ve orta katman `gemma-4-26b-moe`, büyük katman `deepseek-v4.1-flash` ([`PREREG.md`](../../PREREG.md) §8, 12. not). Eski sonuçlar ayrı deney olarak kalıyor. Yeni modeller daha hızlı, test yanıtları 31 yerine yaklaşık 6 saatte toplanır.

## Takvim

| Gün | Proje sahibi, D1 ve D2 | Claude ve ajanlar |
| :--- | :--- | :--- |
| 25–26 Aralık | Kararlar; [formlar](26-formlar.md); 22 ve 18'deki paketlerin gönderilmesi; yedek; pilot onayı; RouteLLM | Tuzak yazma formu ve kılavuzu *(28 Aralık'ta bitti)* |
| 27–30 Aralık | D1/D2: kitin ilk dört sekmesi (28). Form gönüllüleri: tuzaklar ve mesaj karşılaştırma (30) | Ajan pilotu ve test altınlarının kör denetimi *(28 Aralık'ta bitti)*; train ve val yanıtlarının yeni modellerle toplanması; RouteLLM satırı |
| 31 Aralık | Sahip: tuzakları sabitle. D1/D2: kalibrasyon sayfaları. Pilotun kör etiketleri | Uyum (κ) hesabı, yeni puanlayıcı, guard kodu |
| 1–3 Ocak | Yargıç komutları; [79 test altını](27-test-altin-kararlari.md); 200 kör önbellek çifti *(sayfalar kör denetimden sonra hazır olur)* ve kitin beşinci sekmesi; RQ4 kapsam kararı | Yargıç analizi, son train/val tabloları, önbellek eşikleri |
| 4 Ocak | Dondurma izni, ön kayıt notunun onayı, etiket | Ön kayıt notu, dondurma |
| 4–7 Ocak | RouteLLM'in ikinci koşusu ve yargıcın test koşusu (7) | RQ1 test yanıtları: iki sırada yaklaşık 6 saat, bir gün yedek |
| 8–9 Ocak | – | RQ1 açılışı ve tablolar; CacheBench dondurma ve RQ2 testi |
| 9–12 Ocak | – | RQ3, kalan ablasyonlar, gecikme ölçümü ([14. karar](21-ertelenen-kararlar.md)), pilot geçerse RQ4, demo |
| 13–14 Ocak | Başka bir bilgisayarda yeniden üretim ([kılavuz](../runbooks/yeniden-uretim.md)); raporun okunması | Rapor ve tez metni, `v1.0` |
| 15 Ocak | Teslim | Son kontroller |

## Ajanlar neyi yapamaz?

- **D1 ve D2'nin yerine geçemez.** Kör etiketler ve bağımsız tuzaklar insandan gelmeli. Ajan yaparsa κ ve yargıç kalibrasyonu insan uyumunu ölçmez.
- **Test izni, ön kayıt onayı ve ücretli anahtar** proje sahibinde.
- **Test toplama süresini kısaltamaz.** EVREN aynı anda en çok iki istek kabul ediyor.

## En büyük risk

D1 ve D2'nin yükü 3 Ocak'a kadar kişi başına yaklaşık 13–20 saat. Gecikirse sırayla şunlar kesilir ve raporda eksik olarak yazılır: RQ4, demo, gecikme ölçümü, kitin beşinci sekmesi, karşılaştırma paketi. Test yalnızca bir kez koşulur, κ sınırı düşürülmez.

4. kararda (daha zor sorular) önerim bu takvimle A'dan **B**'ye döndü: yeni soruların üretimi, kontrolü ve etiketlenmesi 4 Ocak'a yetişmez.

## Durum

- [x] Kararlar geldi *(28 Aralık'ta toplu onay; yargıç (17), test boyutu (16, 19), dondurma ve pilotun kör etiketleyicisi açık)*
- [x] Formlar dağıtıldı *(28 Aralık)*
- [ ] 22 ve 18 gönderildi
- [ ] Tuzaklar sabitlendi
- [ ] Test donduruldu
- [ ] Teslim edildi
