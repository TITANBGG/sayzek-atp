---
name: start-task
description: Aktif faz dosyasından bir görev seçer, kabul kriterlerini okur ve test-öncelikli geliştirme akışını başlatır.
---

# Göreve Başla (`/start-task`)

1. `AGENTS.md` içindeki "Oturum Başlangıcı" adımlarını uygula. Kullanıcı görev verdiyse onu al. Vermediyse `docs/proje-sahibi/25-ocak-takvimi.md` takviminden, insan verisi veya sahip onayı beklemeyen sıradaki işi seç ve `docs/phases/faz-*.md` içindeki satırını bul.
2. Görevin kabul kriterini (DoD + test) ve bağlı olduğu sert kapıları (`AGENTS.md`) doğrula; ilgili ADR kabul edilmeden bağımlı koda başlama.
3. Önce başarısız olan birim/özellik/kontrat/altın/güvenlik testini yaz, ardından en sade kodu ekle.
4. Görev tamamlandığında `/check` çalıştır, faz dosyasındaki durumu `[x]` olarak işaretle ve ilgili ADR/belgeyi güncelle.
