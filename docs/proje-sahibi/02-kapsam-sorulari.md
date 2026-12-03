# 2 — Faz 0.1 Kapsam Soruları

> **Durum (`2026-12-03`):** 2.1–2.4 önerilen cevaplarla işaretlendi (proje sahibi talimatı) ve `docs/scope.md`'ye işlendi (`K9`). **Hâlâ senden bekleniyor:** 2.5 (D1/D2'nin onayı) ve 2.6 (haftalık saatler). Bunlar gerçek bilgi gerektirdiği için senin adına işaretlenmedi.

Faz 0'ın ilk maddesi (0.1, "yazılı kapsam notu") bu soruların cevabını bekliyor. Cevaplar `docs/scope.md`'ye işlenecek. Her soruda bir öneri işaretledim; katılıyorsan sadece onu işaretle, farklıysa kısa yaz.

## Senden şunları yapmanı istiyorum

### 2.1 Hazır ham veri
Elinde veri setine koyabileceğimiz hazır Türkçe veri (belge, soru-cevap, kurum verisi) var mı?
- [x] Yok; tüm görev paketleri sentetik ve açık kaynak veriyle üretilecek **(önerilen)**
- [ ] Var: ________________________________

### 2.2 Kurumsal veri gizlilik sınıfı
Projede kurumsal ya da gizli veri kullanılacak mı?
- [x] Hayır; yalnızca sentetik ve açık veri, gizlilik sınıfı yok **(önerilen)**
- [ ] Evet: ________________________________

### 2.3 Ağ ve harici API kısıtı
EVREN ve GitHub dışında bir ağ kısıtı var mı (kapalı ağ şartı, yasaklı servis vb.)?
- [x] Kısıt yok **(önerilen)**
- [ ] Var: ________________________________

### 2.4 Hugging Face'ten indirme
Açık ağırlıklı modelleri (ör. embedding modeli, morfoloji araçları) Hugging Face'ten indirmek serbest mi?
- [x] Serbest **(önerilen)**
- [ ] Değil: ________________________________

### 2.5 D1 ve D2'nin yayın onayı
Veri setleri açık yayımlanacağı için (K8) arkadaşlarının yazdığı cümleler de herkese açık olacak; adları hiçbir yerde geçmeyecek, yalnızca D1/D2 kodu. Onlara şu kısa mesajı atıp onay al:

> "Yazdığın cümle çiftleri, adın geçmeden (yalnızca anonim bir kodla) açık kaynak bir araştırma veri setinde CC BY 4.0 lisansıyla yayımlanacak. Uygun mu?"

- [ ] D1 onay verdi
- [ ] D2 onay verdi

### 2.6 Faz 1–2 etiketleme kapasitesi
Faz 1'de (19 Ara – 26 Şub) veri setinin bir kısmı insan kontrolü gerektirecek: altın cevap doğrulama (Görev C) ve önbellek için bağımsız negatif çiftler. Bunun için kim, haftada kaç saat ayırabilir?
- Sen: haftada ____ saat
- D1: haftada ____ saat (ya da "yalnızca Görev C")
- D2: haftada ____ saat (ya da "yalnızca Görev C")
- Başka biri: ________________________________

Bu soru Faz 1 planının gerçekçi olup olmadığını belirleyecek; kabaca bir sayı yeterli.
