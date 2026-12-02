---
name: new-adr
description: Şablondan yeni bir Mimari Karar Kaydı (ADR) oluşturur ve docs/adr/README.md dizinini günceller.
---

# Yeni ADR Aç (`/new-adr`)

1. `docs/adr/` klasörünü inceleyerek bir sonraki sıradaki 4 haneli numarayı (`NNNN`) belirle.
2. `docs/adr/0000-template.md` şablonunu kullanarak `docs/adr/NNNN-kisa-baslik.md` dosyasını Türkçe oluştur.
3. Durum alanını (`Taslak`, `Önerilen`, `Kabul Edildi` veya `Reddedildi`) ve tarih/bağlantı bilgilerini eksiksiz doldur; ölçülmemiş değerler için `TODO(ölçülecek)` yaz.
4. `docs/adr/README.md` içindeki dizin ve durum tablosunu yeni ADR ile güncelle.
