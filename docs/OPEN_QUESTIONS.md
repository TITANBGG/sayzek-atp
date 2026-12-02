# Açık Sorular ve Teknik Varsayılanlar

Plan v3 (s. 24) kapsamındaki açık sorular ile geliştirme ortamına özgü teknik karar/varsayılan kayıtları burada tutulur. Yanıtlar kesinleştikçe `docs/scope.md` veya ilgili ADR'ye aktarılır.

## 1. Proje Kapsamı, Donanım ve Ekip (Plan v3 Açık Sorular)

- [ ] **Konu başlığı ve mentor beklentisi:** Konu başlığının ilan metni ve mentorun beklentisi ne? Alanın hazır ham verisi var mı, yoksa sentetik mi üretilecek?
  - *Varsayılan:* Alan hazır verisi yoksa Türkçe açık/sentetik görev paketleriyle ilerlenir (`docs/scope.md`).
- [ ] **Fikri mülkiyet ve yayın izni:** Kod, benchmark, veri, model çıktıları ve Hugging Face yayını için fikri mülkiyet ve yayın izni var mı? Programın ya da mentor kurumunun şartı var mı? *(Cevap yazılı alınmalı.)*
  - *Varsayılan:* Yazılı izin alınana kadar Hugging Face yayını yapılmaz; kurumsal alan paketi gerekirse ayrı ve gizli tutulur.
- [ ] **Ağ erişimi:** Harici API'lere ve Hugging Face indirmelerine izin var mı, yoksa tamamen kapalı ağ mı?
  - *Varsayılan:* Yerel öncelikli mimari; kapalı ağ şartında yerel model ve wheel aynası esas alınır.
- [ ] **GPU ve VRAM envanteri:** Hangi GPU'lar ve toplam kaç GB VRAM erişilebilir (üniversite, FloLabs, kişisel)?
  - *Varsayılan:* `configs/models.yaml` yer tutucularla başlar; büyük katman VRAM'e göre 14B veya 32B (4-bit) olarak Faz 0.3'te kilitlenir.
- [ ] **vLLM ortamı:** vLLM için Linux/CUDA ortamı var mı?
  - *Varsayılan:* Geliştirme/duman testi için Windows/yerelde Ollama profili; deneyler ve `logprobs` için vLLM (ADR-004).
- [ ] **Ekip ve ikinci etiketleyici:** Ekip mi bireysel mi? İkinci etiketleyici kim, haftada kaç saat ayırabilir ve hangi görevleri etiketleyecek?
  - *Varsayılan:* İkinci etiketleyici bulunamazsa 200 öğelik kör çift etiketleme yapılır ve kısıt tezde raporlanır.
- [ ] **Tipik istek karışımı:** Mentorun kurumunda tipik istek karışımı ne? (`PREREG.md` görev karışımının ilanı için.)
  - *Varsayılan:* Mentor verisi gelene kadar `PREREG.md` içindeki karışım ağırlıkları `TODO(ölçülecek)` bırakılır.

## 2. Çalışma Alanı ve Araç Varsayılanları (Görev A/B)

- **Antigravity kural ve beceri klasörleri:** Güncel Antigravity kurulumunda `.agents/rules/*.md` ve `.agents/skills/<ad>/SKILL.md` (kullanımdan kaldırılan `.agent/workflows/` yerine) kullanılmaktadır; tüm kural ve beceriler bu yapıya yerleştirilmiştir.
- **Docker Compose zamanlaması:** Plan v3 (s. 19) Docker Compose'u Faz 2'de yalnızca gerekirse olarak konumlandırır; Faz 0–1'de eklenmez.
- **Kaynak PDF'lerin git durumu (`docs/kaynak/*.pdf`):** ~1,0 MB ve ~1,7 MB boyutundaki kaynak PDF'ler `docs/kaynak/` altında yerel referans olarak tutulur; varsayılan olarak git'e eklenmemiştir (`pre-commit` büyük dosya sınırını tetiklememek için). İstenirse `.gitignore` veya `.pre-commit-config.yaml` ayarıyla git takibine alınabilir.
- **Windows geliştirme ortamında `make` komutu:** `Makefile` Linux/macOS/CI için POSIX uyumlu yazılır; yerel Windows PowerShell'de `make.exe` kurulu olmadığından doğrulamalar eşdeğer `uv run ...` komutlarıyla yürütülür (isteğe bağlı olarak `make` kurulabilir).
