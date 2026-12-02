---
name: check
description: Lint, tip kontrolü ve test paketini çalıştırır; başarısız kontrolleri düzeltir.
---

# Kalite Kontrol (`/check`)

1. Önce `make check` komutunu çalıştır (Windows ortamında `make` yoksa sırasıyla `uv run ruff check src tests scripts`, `uv run ruff format --check src tests scripts`, `uv run mypy`, `uv run pytest` çalıştır).
2. Herhangi bir lint, format, tip veya test hatası varsa kök nedenini düzelt (testi silme, atlama veya gevşetme).
3. Tüm kontroller temiz geçene kadar yeniden çalıştır ve sonucu raporla.
