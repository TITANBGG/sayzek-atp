Tüm talimatlar AGENTS.md içindedir.

@AGENTS.md

## Claude Code Notları
- Her göreve `AGENTS.md` içindeki "Oturum Başlangıcı" adımlarıyla başla.
- Proje becerileri `.agents/skills/<ad>/SKILL.md` altındadır ve Claude Code bunları kendiliğinden yüklemez. Görev uyuyorsa dosyayı oku ve uygula: `start-task`, `check`, `run-experiment`, `new-adr`, `phase-gate`.
- Görevlere başlamadan önce ilgili `docs/phases/faz-*.md` ve `docs/adr/` belgelerini kontrol et.
- İzin verilen test ve kontrol komutlarını (`make check` veya `uv run ...`) her değişiklik sonunda çalıştır.
