## Özet
Bu PR hangi faz görevini (`docs/phases/faz-*.md`) veya ADR'yi kapatıyor?

## Kontrol Listesi (DoD & Sert Kapılar)
- [ ] `make check` (`lint` + `typecheck` + `test`) yerel olarak yeşil geçti.
- [ ] İlgili testler önce yazıldı ve kapsam çekirdek modüllerde korundu.
- [ ] İlgili ADR / plan / faz dosyasındaki `[ ]` işaretleri güncellendi.
- [ ] Sert kapılar ihlal edilmedi (ADR-004 öncesi cascade yok; ADR-006 öncesi önbellek yok; `data/**/test/` değişmedi).
- [ ] Gerçek kullanıcı verisi, API sırrı veya `.env` eklenmedi (`redact_payloads: true` korundu).
