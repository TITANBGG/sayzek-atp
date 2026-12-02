# Açık Sorular ve Teknik Varsayılanlar

Plan v3 (s. 24) kapsamındaki açık sorular ile geliştirme ortamına özgü teknik karar/varsayılan kayıtları burada tutulur. Yanıtlar kesinleştikçe `docs/scope.md` veya ilgili ADR'ye aktarılır.

## 1. Proje Kapsamı, Donanım ve Ekip (Plan v3 Açık Sorular)

- [ ] **Konu başlığı ve mentor beklentisi:** Konu başlığının ilan metni ve mentorun beklentisi ne? Alanın hazır ham verisi var mı, yoksa sentetik mi üretilecek?
  - *Varsayılan:* Alan hazır verisi yoksa Türkçe açık/sentetik görev paketleriyle ilerlenir (`docs/scope.md`).
- [ ] **Fikri mülkiyet ve yayın izni:** Kod, benchmark, veri, model çıktıları ve Hugging Face yayını için fikri mülkiyet ve yayın izni var mı? Programın ya da mentor kurumunun şartı var mı? *(Cevap yazılı alınmalı.)*
  - *Varsayılan:* Yazılı izin alınana kadar Hugging Face yayını yapılmaz; kurumsal alan paketi gerekirse ayrı ve gizli tutulur.
- [ ] **Ağ erişimi:** Harici API'lere ve Hugging Face indirmelerine izin var mı, yoksa tamamen kapalı ağ mı?
  - *Varsayılan:* Yerel öncelikli mimari; kapalı ağ şartında yerel model ve wheel aynası esas alınır.
- [x] **Hesaplama ortamı (2026-12-02):** Yerel donanım kullanılmaz. Birincil EVREN API (günlük 10M token), yedek Kaggle 2× T4 (ADR-004).
- [ ] **EVREN API ayrıntıları:** OpenAI uyumluluğu (SSE, `tools`, `usage`), `logprobs` desteği, model katalogu ve revizyon sabitleme, kota sıfırlama saati ve dakikalık hız limiti.
  - *Varsayılan:* Doğrulanana kadar `configs/models.yaml` alanları `TODO(ölçülecek)`; ADR-004 `Önerilen` kalır ve cascade kodu yazılmaz.
- [x] **GPU-saniye görünümü (RQ1 — Onaylı 4A, 2026-12-02):** EVREN API üzerinde birincil RQ1 maliyet görünümü `$/1M` token/`CR` olarak sabitlendi; izole ve amorti GPU-saniye görünümleri Kaggle 2× T4 (vLLM) üzerinde ayrı profilleme koşusuyla ölçülecek (`PREREG.md` §1, ADR-005).
- [ ] **Ekip ve ikinci etiketleyici:** Ekip mi bireysel mi? İkinci etiketleyici kim, haftada kaç saat ayırabilir ve hangi görevleri etiketleyecek?
  - *Varsayılan:* İkinci etiketleyici bulunamazsa 200 öğelik kör çift etiketleme yapılır ve kısıt tezde raporlanır.
- [ ] **Tipik istek karışımı:** Mentorun kurumunda tipik istek karışımı ne? (`PREREG.md` görev karışımının ilanı için.)
  - *Varsayılan:* Mentor verisi gelene kadar `PREREG.md` içindeki karışım ağırlıkları `TODO(ölçülecek)` bırakılır.

## 1b. Ölçüm ve Puanlama

- [x] **Sayısal puanlayıcıda Türkçe binlik ayırıcı ve son-sayı kuralı (`scoring/metrics.py`):** `parse_turkish_number` son geçerli sayısal belirteci alacak, yapışık/bozuk gruplamalı sayıları (`103575.395.879,50`, `2.2.4400`) eleyecek ve `[1-9]\d{0,2}(?:\.\d{3})+` Türkçe binlik ayırıcıları tanıyacak biçimde sabitlendi; İngilizce 3 ondalık ödünleşimi (`2.125` → `2125.0`) `docs/metrics.md` ve `PREREG.md`'ye işlendi (`test_parse_turkish_number_last_valid_and_malformed_regression`).
- [x] **Oracle doğruluk eşiği (kısmi puan — Onaylı 3A, 2026-12-02):** Görev türüne göre sabit eşik benimsendi: ikili puanlayıcılar (`numeric`, `label`) için `skor == 100`, kısmi/sürekli puanlayıcılar (`em_f1`, ADR-010 `rubric`) için `skor ≥ 80` (`src/sayzek/scoring/oracle.py`, `scripts/pilot_report.py`, `PREREG.md` §2).
- [x] **Oracle örnekleme ayarı (Onaylı 2A, 2026-12-02):** `temperature 0.7`, `top_p 0.95`, tekrar başına `seed = 42·1000 + tekrar`; `small`/`medium` için `enable_thinking: false`, `max_tokens: 256`; `large` için `enable_thinking: true`, `max_tokens: 4096` olarak `PREREG.md` §2'de sabitlendi.
- [x] **Büyük katmanda düşünme modu (Onaylı 2A, 2026-12-02):** Koşu 1 (`134026`, `n=100`, düşünme kapalı) yeniden hesaplanan son-sayı puanlayıcısıyla `glm-5.3` tekrar-0 **%73,0** (sayısal **%48,5**) ve küçük katmanın (%92,0) altında kaldı (`small=93, large=1, unsolvable=6`); yanıtlarda düşünce sızıntısı ve hesap hataları görüldü. Koşu 2 (`185839`, `n=81` tam / `19` eksik öğe `503`/`429`) `large` katmanda `enable_thinking: true`, `max_tokens: 4096` ile **%93,8** yeterliliğe (sayısalda **%100,0**, `41.234` çıktı tokenı, `P50=11.965 / P95=140.283 ms`, `21` `503`/`429`) ulaştı. Katman başına bu ayar `2A` ile `PREREG.md` §2 ve `ADR-004`'te kilitlendi.
- [ ] **Çıkarım şablonunda belirsiz soru:** `ext_contract_v1` "teslim edilecek ürün nedir?" sorusunda üç model de "351 adet dizüstü bilgisayar" yazıyor; altın "dizüstü bilgisayar" olduğundan katı eşikte yanlış sayılıyor. Soru ifadesi veya altın kabul kümesi pilot-v1'de düzeltilmeli (test kümesi değil, pilot olduğu için bu düzeltme sonuca göre metrik değiştirme sayılmaz; yine de gerekçesiyle kaydedilir).
- [ ] **Pilot zorluk dağılımı ve katman hiyerarşisi:** Koşu 1'de öğelerin %93'ü, Koşu 2'de (`n=81`) %93,8'i (`76/81`) küçük (`gemma-4-31b`) katmanla çözüldü; `medium` (`qwen3.8-flash-next`, `%81,5`) `small`'ın altında kaldığı için oracle `medium=0`, `large=3` çıktı (`10` monoton olmayan örnek). RQ1 için ya daha zor sorular eklenmeli ya da küçük/orta/büyük katmanları arasında net kalite farkı olan model seçimi (ADR-004) yapılmalıdır.
- [ ] **Pilot paket seçimi:** Faz 0.9 "3 paket" için mevcut üç puanlayıcıya karşılık gelen bilgi çıkarma / sayısal / sınıflandırma seçildi (mentor ve ajan paketleri Faz 1'e). Mentor onayı bekliyor.
- [ ] **ADR-009 bağımsız morfoloji değerlendirmesi (Faz 0.12):** İlk 60 çiftlik pilot (`data/pilot/cache_pilot.jsonl`) ile `lightweight_rule` kuralları aynı ajan tarafından üretildiği için karar geri çekildi ve Faz 0.12 `[ ]` durumuna açıldı. Kural/sarım yazarından bağımsız ikinci bir üretici/etiketleyici tarafından oluşturulacak değerlendirme çiftleri ve güçlendirilmiş örneklem boyutu olmadan ADR-009 kabul edilmeyecek.
- [ ] **Güç analizinde şablon kümelenmesi (design effect / DEFF, PREREG kararı):** `paired_non_inferiority_power` (`src/sayzek/stats/power.py`) ve `paired_bootstrap_ci` (`src/sayzek/stats/tests.py`) öğe düzeyinde i.i.d. varsayımıyla çalışmaktadır; `template_id` içi korelasyonu (DEFF) henüz hesaba katmaz. Pilotta eşleştirilmiş farklar (`small[0] - large[0]`) üzerinde ölçülen ANOVA ICC ve Kish DEFF değerleri (`DEFF = 1 + (m₀ - 1)·ICC`): Koşu 2 (`185839`, `n=81`, `k=10` şablon, `m₀=8,00`) için `ICC=0,2567`, `DEFF_pilot=2,80` (Faz 1.8 hedefindeki `m=6,67–8,00` için `DEFF ≈ 2,45–2,80` → Koşu 2'deki i.i.d. `594` ikili / `363` sürekli gereksinimi kabaca `~1.455–1.663` ikili / `~890–1.016` sürekli düzeyine çıkar); Koşu 1 (`134026`, `n=100`, `k=10`, `m₀=9,97`) için `ICC=0,0553`, `DEFF_pilot=1,50`. Şu an `planned_test_size=440` için `diff_plus_ci` yedek kuralı zaten devrede olup, Faz 1 öncesi `power.py` ve `paired_bootstrap_ci` için kümeleme/blok-bootstrap eklenip eklenmeyeceği `PREREG.md` kararı beklemektedir (`power.py` kodu karar verilene kadar değiştirilmedi).

## 2. Çalışma Alanı ve Araç Varsayılanları (Görev A/B)

- **Antigravity kural ve beceri klasörleri:** Güncel Antigravity kurulumunda `.agents/rules/*.md` ve `.agents/skills/<ad>/SKILL.md` (kullanımdan kaldırılan `.agent/workflows/` yerine) kullanılmaktadır; tüm kural ve beceriler bu yapıya yerleştirilmiştir.
- **Docker Compose zamanlaması:** Plan v3 (s. 19) Docker Compose'u Faz 2'de yalnızca gerekirse olarak konumlandırır; Faz 0–1'de eklenmez.
- **Kaynak PDF'lerin git durumu (`docs/kaynak/*.pdf`):** ~1,0 MB ve ~1,7 MB boyutundaki kaynak PDF'ler `docs/kaynak/` altında yerel referans olarak tutulur; varsayılan olarak git'e eklenmemiştir (`pre-commit` büyük dosya sınırını tetiklememek için). İstenirse `.gitignore` veya `.pre-commit-config.yaml` ayarıyla git takibine alınabilir.
- **Windows geliştirme ortamında `make` komutu:** `Makefile` Linux/macOS/CI için POSIX uyumlu yazılır; yerel Windows PowerShell'de `make.exe` kurulu olmadığından doğrulamalar eşdeğer `uv run ...` komutlarıyla yürütülür (isteğe bağlı olarak `make` kurulabilir).
