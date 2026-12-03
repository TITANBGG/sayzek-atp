# 1 — Görev B: Kör Etiketleme Dosyalarını Gönder

> **Tamamlandı (`2026-12-03`).** İki PDF alındı, cümleler kör sayfalarla birebir doğrulandı ve etiketler içe aktarıldı: `κ = 0,923`, 120 çiftin 116'sında uyum. Senden bu dosyada başka bir şey beklemiyorum.

## Önce bir netleştirme
2 Aralık'ta bana verdiğin dosyalar **Görev A** idi: D1 ve D2'nin kendi yazdığı 60'ar cümle çifti. Onlar tamam ve depoda.

**Görev B** ayrı bir iş ve henüz yapılmadı: her arkadaş, **diğerinin** yazdığı 60 çifti, türünü görmeden "aynı anlamda mı?" diye işaretleyecek. Bu, çiftlerin gerçekten yazarın söylediği gibi olup olmadığını bağımsız olarak kontrol ediyor. Faz 0.12'nin ölçümü bu kontrolden geçen çiftlerle yapılacak (`PREREG.md` §6, karar K5).

## Senden şunları yapmanı istiyorum
- [ ] **D1'e** şu dosyayı gönder: `data/cache_eval/blind/D1_gorev_b.xlsx` (içinde D2'nin çiftleri var).
- [ ] **D2'ye** şu dosyayı gönder: `data/cache_eval/blind/D2_gorev_b.xlsx` (içinde D1'in çiftleri var).
- [ ] Her birine aşağıdaki mesajı yapıştır (dosya adı dışında ikisi aynı).
- [ ] Dolu dosyalar gelince bana getir: "Görev B dosyaları geldi" de ve dosyaları proje klasörüne koy.

**Gönderme:** `key_v1.jsonl` ve `.csv` kopyalarını kimseye gönderme. Dosyaları karıştırma: D1'e D1 dosyası, D2'ye D2 dosyası.

## Gönderilecek mesaj

> Selam! Cümle çiftleri için çok teşekkürler. Şimdi ikinci ve son kısa iş geldi, yaklaşık 30–40 dakika sürer.
>
> Ekteki dosyada başka birinin yazdığı **60 cümle çifti** var. Her satır için şuna karar ver:
>
> **Bu iki cümleye aynı yanıt verilebilir mi (aynı anlamda mı)?**
>
> `etiket` sütununda açılır listeden seç:
> - **evet:** İki cümle aynı şeyi söylüyor ya da soruyor. Farklı kelimeler, yazım hatası, Türkçe karakter eksikliği bir fark yaratmıyorsa da `evet`.
> - **hayir:** Cümleler çok benzese bile anlam farklı. Örneğin kimin yaptığı, ne zaman olduğu, olumlu ya da olumsuz olması değişiyorsa `hayir`.
> - **emin_degilim:** Gerçekten karar veremediysen bunu seç, tahmin etme.
>
> İstersen `not` sütununa kısa açıklama yazabilirsin, zorunlu değil.
>
> **Kurallar:** Cümleleri değiştirme, satırların sırasını bozma. Yapay zekâ kullanma, kimseye danışma; ilk okuduğundaki kendi kararın önemli. Bu işi yapan diğer kişiyle konuşma.
>
> Dosyayı **adını değiştirmeden** bana geri gönder. Excel yoksa Google Drive'a yükleyip Google E-Tablolar'da açabilirsin.
>
> Çok teşekkürler!

## Eğer Görev B'yi atlamak istersen
Mümkün, ama bir bedeli var: çiftlerin doğruluğunu yalnızca yazarın kendi beyanına dayandırmış oluruz ve uyum (κ) hesaplanamaz. Bu, ilk ölçümün geri çekilme nedenine (bağımsız kontrol eksikliği) yakın bir zayıflık. Bunu seçersen PREREG §6'yı (K5) değiştirmemiz gerekir. Önerim: Görev B'yi yaptırmak.

- [ ] Görev B yapılacak (önerilen)
- [ ] Görev B atlanacak; K5 değişsin
