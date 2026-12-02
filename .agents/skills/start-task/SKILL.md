---
name: start-task
description: Aktif faz dosyasından bir görev seçer, kabul kriterlerini okur ve test-öncelikli geliştirme akışını başlatır.
---

# Göreve Başla (`/start-task`)

1. `docs/phases/` altındaki aktif faz dosyasını (`faz-0.md` … `faz-4.md`) oku ve bağımlılıkları sağlanmış sıradaki `[ ]` görevini seç.
2. Görevin kabul kriterini (DoD + test) ve bağlı olduğu sert kapıları (`AGENTS.md`) doğrula; ilgili ADR kabul edilmeden bağımlı koda başlama.
3. Önce başarısız olan birim/özellik/kontrat/altın/güvenlik testini yaz, ardından en sade kodu ekle.
4. Görev tamamlandığında `/check` çalıştır, faz dosyasındaki durumu `[x]` olarak işaretle ve ilgili ADR/belgeyi güncelle.
