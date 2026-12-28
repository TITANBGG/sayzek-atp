---
name: check
description: Lint, tip kontrolü ve test paketini çalıştırır; başarısız kontrolleri düzeltir.
---

# Kalite Kontrol (`/check`)

1. Önce `make check` komutunu çalıştır (Windows'ta `make` yoktur: `AGENTS.md` içindeki "Windows (PowerShell) kullanıcıları" listesinin denetim komutlarını, `ruff check`'ten pilot testlerine kadar sırayla çalıştır).
2. Herhangi bir lint, format, tip veya test hatası varsa kök nedenini düzelt (testi silme, atlama veya gevşetme).
3. Düzeltirken yalnızca başarısız olan kontrolü yinele, sonunda tamamını bir kez çalıştır ve sonucu raporla.
