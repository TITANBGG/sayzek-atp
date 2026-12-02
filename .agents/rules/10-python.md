# Python Kodlama, Tip ve Test Kuralları

- **Python sürümü:** 3.12 (`uv` + `pyproject.toml`, `src/` düzeni).
- **Tip güvenliği:** Tüm fonksiyon ve metotlarda tip ipuçları zorunludur. Çekirdek modüllerde (`gateway`, `normalize`, `telemetry`, `store`, `stats`, `scoring`, `manifest`) `mypy --strict` temiz geçmelidir.
- **Asenkron I/O ve Loglama:** HTTP/dosya/ağ I/O işlemlerinde `async`/`await` kullanılır. `print()` yasaktır; stdlib `logging` ile yapısal log üretilir.
- **Tasarım ve Bağımlılıklar:** Saf fonksiyonlar tercih edilir. Yeni bir paket eklemeden önce neden gerektiği tek cümleyle yazılır.
- **Önce Test:** Kod yazmadan önce birim/özellik/kontrat/altın/güvenlik testlerini yaz. Testleri geçirmek için test silme, atlama veya gevşetme yasaktır.
- **Regresyon Kuralı:** Tespit edilen her yanlış önbellek isabeti ve her yönlendirme hatası mutlaka kalıcı bir regresyon testine dönüştürülür.
- **Dil Ayrımı:** Kod tanımlayıcıları, docstring'ler ve Conventional Commits mesajları İngilizce; dokümantasyon, ADR ve raporlar Türkçe yazılır.
