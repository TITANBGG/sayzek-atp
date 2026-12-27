# 18 — Senden şunu yapmanı istiyorum

**Kapsamı ve teslim tarihini belirle, sonra kör sayfaları D1 ve D2’ye ayrı ayrı gönder.** Bu görev proje sahibi içindir. Değerlendiricilere yalnız kendi sayfalarını ve [kılavuz 10’u](10-comparison-kalibrasyon-kilavuzu.md) ilet.

## 1. Kapsamı seç

- [x] **r=0, 300 satır (önerilen).** 100 ayrı eğitim öğesi ADR-010’un en az 100 öğe koşulunu karşılıyor. Her öğenin üç yanıtı ayrı ayrı puanlanıyor. Tekrarlar aynı öğeye ait olduğu için bağımsız öğe sayısını artırmıyor. Kişi başına 300 × 45–90 saniye, yani **3 saat 45 dakika–7 saat 30 dakika**.
- [ ] **r=0,1,2, 900 satır.** Kişi başına 900 × 45–90 saniye, yani **11 saat 15 dakika–22 saat 30 dakika**. Bu kapsamı seçersen gönderimden önce iki teslim kopyasının, kılavuzun ve başlangıç özetlerinin yeni kapsama göre hazırlanmasını iste. Bilgi amaçlı tam sayfayı gönderme.

[Görev 09](09-comparison-puanlama-secenekleri.md) yanıt başına 45–90 saniye varsayıyor. Süreler bu varsayımdan hesaplandı. Gerçek etiketleme süresi ölçülmedi.

## 2. Teslim tarihini belirle

**Karar (2026-12-22, proje sahibi):** Kapsam r=0, 300 satır. Teslim tarihi **10 Ocak 2027**. Gönderim, proje sahibinin hesabında hazırlanan iki ayrı Gmail taslağıyla yapılır. Taslaklar proje sahibi gözden geçirip gönderene kadar gönderilmez.

> **Takvim değişti (25 Aralık 2026).** Süreç 15 Ocak'ta bittiği için sayfalara 10 Ocak'tan önce ihtiyaç var: [25 numaralı takvimde](25-ocak-takvimi.md) günü **31 Aralık**. Aşağıdaki hesaplar eski tarihe göre.

22 Aralık 2026 ile 10 Ocak 2027 arasında 19 gün var. Üst süre tahminiyle (7,5 saat) kişi başına haftada yaklaşık 2,76 saat (7,5 × 7 ÷ 19) gerekir. [Haftalık kapasite](../scope.md) §4’te hâlâ `TODO(proje sahibi)`. D1 ve D2’nin bu süreyi ayırabildiği doğrulanmadı.

İlk öneri en geç **5 Şubat 2027** idi. 10 Ocak bu öneriden 26 gün önce olduğundan uzlaştırma ve yargıç kalibrasyonu için ek pay kalır. 26 Şubat 2027’den geriye doğru 7 gün rapor ve son kontroller, 7 gün yargıç kalibrasyonu ve inceleme, 7 gün insan uyumu ve uzlaştırma ayırınca 26 Şubat − 21 gün = 5 Şubat kalıyor. Bu bir planlama önerisidir. 20 Aralık 2026 ile 5 Şubat 2027 arasında 47 gün var. Bugün başlandığı varsayımıyla üst süre tahminini karşılamak için kişi başına haftada 300 satırda yaklaşık 1,12 saat (7,5 × 7 ÷ 47), 900 satırda yaklaşık 3,35 saat (22,5 × 7 ÷ 47) gerekir. Daha geç başlarsanız hesabı kalan gün sayısıyla yenileyin.

## 3. Ayrı gönder

Dosyalar ana çalışma dizinindeki `runs/comparison_cal/` klasöründe. Kılavuzun bağımsız bir kopyasını ekle. Depo veya klasör erişimi verme.

| Alıcı | Yalnız bu iki dosyayı gönder |
| --- | --- |
| D1 | `sheet_d1.csv` ve kılavuz 10 |
| D2 | `sheet_d2.csv` ve kılavuz 10 |

**`*_key.csv` dosyalarını ASLA gönderme.** Özet listesini, asıl sayfayı, tam sayfayı, diğer kişinin kopyasını ve bu görev dosyasını da ekleme.

## 4. Her ikisine aynı talimatı ilet

> Puanlamayı bağımsız yap. Diğer değerlendiriciyle konuşma, sayfanı paylaşma, model veya katman tahmini yapma. Başka bir LLM’e puanlatma ve yapay zekâdan yardım alma.
>
> Excel’de **Veri → Metin/CSV’den** yoluyla UTF-8 ve virgül ayırıcı seç. Türkçe karakterleri, sütun başlıklarını ve çok satırlı yanıtların tek hücrede kaldığını kontrol et. Gerekirse metin sütunlarını içe alırken **Metin** türüne ayarla.
>
> Yalnız etkin R hücrelerine 0 veya 1 yaz. `genel_puan` isteğe bağlıdır. `N/A` hücrelerini, `row_id` değerlerini ve metinleri değiştirme. Sütun silme, satırları veya sütunları yeniden sıralama. Aynı adla **CSV UTF-8 (virgülle ayrılmış)** olarak kaydet ve yalnız koordinatöre geri gönder.

## 5. Teslimleri kaydet

Her dosyada 300 satır, 1.158 puanlanmış R hücresi ve değişmeden kalan 642 `N/A` hücresi bekleniyor. Doldurulmuş dosyaları ana çalışma dizininde `runs/comparison_cal/sheet_d1.csv` ve `runs/comparison_cal/sheet_d2.csv` adlarıyla ilgili boş kopyaların yerine koy. Asıl sayfayı ve `SHA256SUMS` dosyasını değiştirme. Bu özetler gönderim öncesi sürümlere aittir. Her teslim geldiğinde hemen [kılavuz 10 §5](10-comparison-kalibrasyon-kilavuzu.md)'teki `check` komutunu çalıştır. Excel'in `;` ayırıcısı sorun değildir. Komut sabit metinlerde değişiklik bulursa dosyayı değerlendiriciye geri gönder. İki dosya da geldiğinde Claude’a veya Codex’e **“18 numaralı dosyayı doldurdum”** de.
