# SAYZEK-ATP — Ajan Talimatları (Tek Gerçek Kaynak)

## Proje Özeti
SAYZEK-ATP, Türkçe sorgular ve çok adımlı ajan hatları için zorluk temelli yönlendirme ve Türkçe morfolojiye duyarlı anlamsal önbellek sunan, açık kaynaklı, OpenAI uyumlu bir LLM ağ geçidi ve bunu kanıtlayan tekrarlanabilir deney setidir. Bu proje bir **araştırma prototipidir**, platform değildir; altyapı sade başlar, ihtiyaç kanıtlanınca büyür. Tek gerçek plan kaynağı `docs/kaynak/SAYZEK-ATP_Proje_Plani_v3.pdf` ve `docs/PLAN.md` belgeleridir.

## Oturum Başlangıcı (her görevde, sırayla)
1. **Güncel kopyadan başla.** `git fetch origin` ve `git status -sb` çalıştır. Belgeleri ve kodu güncel `origin/main`'den oku. Ana klasör eski bir dalda kalmış olabilir, oradaki belgelere dayanarak iş seçme.
2. **Ne durumdayız?** Önce `docs/proje-sahibi/25-ocak-takvimi.md` (teslim **15 Ocak 2027**, tarihlerde bu dosya geçerlidir), sonra `docs/proje-sahibi/21-ertelenen-kararlar.md` (verilmiş kararlar) ve `PREREG.md` §8. İşin kabul ölçütü `docs/phases/faz-*.md` içindedir.
3. **Kendi dalını aç.** Her görev, `origin/main`'den açılan ayrı bir dalda ve tercihen ayrı bir `git worktree`'de yapılır. `.env` ve `runs/` Git'te olmadığı için worktree'de bulunmaz: komutlara ana klasördeki yollarını ver, `.env` dosyasını kopyalama. Ana klasörü `main`'e veya dalsız duruma (`--detach`) geçirme: her akşam otomatik atılan "Daily sync" commit'i o an açık olan dala gider.
4. **Çakışmayı denetle.** `git worktree list` ve açık PR'lara bak. Aynı dosyada çalışan başka bir ajan varsa o işi alma. Başkasının dalına, worktree'sine veya `git stash` kaydına dokunma.

Hazır görev mesajları: `docs/runbooks/vscode-ajanlari.md`.

## Çalışma Düzeni ve Yetki
- **Sormadan yap:** planlanmış adımlar, dal ve PR açma, EVREN'in günlük ücretsiz kotasıyla train/val ve pilot koşuları. PR'ın CI'ı yeşilse ve değişiklik plandaki işse birleştir (merge commit) ve sıradaki işe geç (proje sahibinin tercihi, `2026-12-27`). Küçük kararlarda önerini uygula ve PR'da yaz.
- **Yalnızca proje sahibinin açık onayıyla:** test dosyasının dondurulması, ön kayıt etiketi, testin açılması, ücretli yargıç veya başka bir ücretli servis, `PREREG.md` hedeflerinin değişmesi, Hugging Face yayını, geri alınamayan silme. Toplu "devam et" onayı bunları kapsamaz.
- **İnsan işini taklit etme.** D1/D2 etiketlerini, form yanıtlarını, bağımsız tuzakları ve pilotun kör etiketlerini ajan üretemez. Veri gelmediyse işi "bekliyor" olarak bırak ve beklemeyen bir işe geç.
- **Açma, yazdırma, özetleme:** `blind_key.jsonl`, sabitlenmeden önce tuzak dosyaları (`D1.csv`–`D8.csv`), pilotun kör etiketleri bitmeden otomatik tahminleri. `rater_analysis.py` gibi araçlara anahtarın yalnızca yolunu ver.
- **Test cevaplarını görme:** `runs/test-gold-audit-*`, `runs/human_validation/test_altin_kararlari.xlsx` ve dondurulmuş test dosyası test altınlarını içerir. Yönlendirici, eşik, puanlayıcı veya istem geliştiren oturum bunları açmaz. Bu dosyaları gerektiren iş ayrı bir oturumda yapılır.
- **Kota tek:** Aynı anda yalnızca bir EVREN toplama işi çalışır (en çok iki eşzamanlı istek).
- **`runs/` tek kopyadır:** Var olan dosyayı silme veya üzerine yazma, her koşuya yeni bir klasör aç.

## Mimari Akış
```text
istek → normalleştirici → [önbellek + guard] → yönlendirici → model katmanı → [cascade] → yanıt
(telemetri her aşamada tek JSONL satırı olarak kaydedilir)
```

## Komutlar
- `make setup`: `uv` ile Python 3.12 sanal ortamını ve geliştirme bağımlılıklarını kurar.
- `make check`: `lint` + `typecheck` + `test` + `test-contract` + `test-pilot` + `test-leakage` çalıştırır.
- `make test-leakage`: T03 bölünme ve sızıntı denetimi (pilot + `TR-RouteBench v1` taslağı `strict`); herhangi bir sızıntıda çıkış kodu `1`.
- `make test`: GPU ve ağ gerektirmeyen tüm birim, özellik, altın ve güvenlik testlerini çalıştırır (`-m "not contract and not pilot"`); çekirdek modüllerde (`gateway`, `normalize`, `telemetry`, `store`, `stats`, `scoring`, `manifest`) dosya başına dal kapsamı `≥ %85` olmalıdır (`scripts/check_coverage.py`).
- `make dev`: `uv run uvicorn sayzek.gateway.app:app --host 127.0.0.1 --port 8000` çalıştırır (ağ geçidini `127.0.0.1:8000` üzerinde başlatır; birincil upstream EVREN API'sidir, anahtar `SAYZEK_UPSTREAM_API_KEY` ortam değişkeninden okunur).
- `make reproduce`: L1 tekrarlanabilirlik — `configs/reproduce/faz1-trainval-thinking-middle.yaml` planındaki girdileri doğrular, RQ1 tablolarını değişmez çıktı deposundan GPU'suz üretir ve yayımlanmış tablolarla karşılaştırır (`uv run python scripts/reproduce.py`, ≤ 15 dk; bu varsayılan plan eski modellerindir, bugünkü modeller için `--plan configs/reproduce/faz1-trainval-models-20261228.yaml --out-dir runs/<yeni-klasör>`; `runs/` altındaki girdiler Git'te değildir, `scripts/l1_inputs.py` paketler).
- **Windows (PowerShell) kullanıcıları:** Bu ortamda `make` kurulu değildir; doğrulama ve geliştirme için her zaman doğrudan şu `uv run` eşdeğerlerini kullanın:
  - `uv run ruff check src tests scripts`
  - `uv run ruff format --check src tests scripts`
  - `uv run mypy src/sayzek`
  - `uv run mypy --strict --explicit-package-bases scripts`
  - `uv run pytest -m "not contract and not pilot" -q --cov-branch --cov-fail-under=85 --cov-report=json:coverage.json`
  - `uv run python scripts/check_coverage.py coverage.json`
  - `uv run python scripts/audit_splits.py --split-input data/pilot/route_pilot.jsonl --out-dir $env:TEMP\sayzek-t03\pilot --seed 42 --mode pilot`
  - `uv run python scripts/audit_splits.py --split-input data/routebench/v1_draft3.jsonl --out-dir $env:TEMP\sayzek-t03\routebench-v1 --seed 42 --mode strict`
  - `uv run pytest tests/contract -q`
  - `$env:SAYZEK_REQUIRE_PILOT='1'; uv run pytest -m pilot --no-cov -q -rs` (pilot ekleri `uv sync --all-groups --extra pilot` ve `zeyrek` için `uv run python -m nltk.downloader punkt_tab` ile kurulur; atlanan pilot testi hata sayılır)
  - `uv run uvicorn sayzek.gateway.app:app --host 127.0.0.1 --port 8000`
  - `uv run python scripts/reproduce.py`

## Dizin Haritası ("Her Şey Nereye Gider")
- `src/sayzek/`: Çekirdek paket (`config.py`, `manifest.py`, `cli.py`, `gateway/`, `normalize/`, `telemetry/`, `store/`, `sim/`, `scoring/`, `stats/`).
  - **Önemli (modül açılış kapıları):** `router/` ve `cascade/` Faz 1'de açıktır (`ADR-004` kabul edildi); `cache/` `ADR-006` kabul edildiği için (`2026-12-04`, Sert Kapı 2) açıktır; `guard/` Sert Kapı 6 (bağımsız test negatiflerinin hash'inin sabitlenmesi, `scripts/independent_negatives.py check`) geçilmeden açılmaz; `agent/` T09 kapısı (`ADR-008`) geçilmeden açılmaz.
- `configs/`: Model katmanı kaydı (`models.yaml`), ağ geçidi (`gateway.yaml`) ve deney YAML'ları (`experiments/`).
- `tests/`: `unit/`, `property/`, `contract/`, `golden/`, `security/`, `fixtures/`.
- `scripts/`: Yalnızca analiz ve L1/L2 yeniden üretim betikleri (`reproduce.py`).
- `data/`: Sürümlü veri kümeleri, şema (`schema/`), pilot (`pilot/`). `data/**/test/` **salt okunurdur**.
- `runs/`: Deney çıktıları (`manifest.json`, `telemetry.jsonl`, `tables/`) — git'e girmez.
- `docs/`: `PLAN.md`, `phases/`, `adr/`, `kaynak/`, `reports/`, `scope.md`, `metrics.md`, `literature.md`, `compat-matrix.md`, `OPEN_QUESTIONS.md`.

## Sabit Teknik Kararlar ve Anti-Hedefler
- **Hesaplama ortamı & sunucular (ADR-004):** Yerel donanım deney/model koşusu için kullanılmaz. Birincil upstream EVREN API'sidir (günlük 10M token); yetmezse Kaggle 2× T4 üzerinde vLLM. Yerelde yalnızca GPU'suz testler ve `make reproduce` çalışır. Ağ geçidi yalnızca `localhost` üzerinde dinler; upstream anahtarı yalnızca `SAYZEK_UPSTREAM_API_KEY` ortam değişkenindedir.
- **Güncel modeller (`2026-12-28`, `PREREG.md` §8 not 12):** `small` = `gemma-4-26b-moe` (düşünme kapalı), `medium` = aynı model düşünerek, `large` = `deepseek-v4.1-flash` düşünerek; kayıt `configs/models-2026-12-28.yaml`. EVREN eski adlara (`gemma-4-31b`, `glm-5.3`) gelen isteği hata vermeden başka modele yönlendirir: yeni koşuda kullanma, yanıttaki `usage.evren.routed_model` alanını denetle (`model` alanı eski adı tekrarlar). `configs/models.yaml` eski deneyin kaydıdır, değiştirme.
- **Ağ geçidi:** OpenAI uyumlu `/v1/chat/completions` (SSE dahil), `/v1/models`, `/healthz`. İstemciler yalnızca `base_url` değiştirir; `X-Agent-Step` ipucudur.
- **Embedding & Normalleştirme:** Kabul edilen Faz 0 kararı (ADR-003, Seçenek A): önbellek embedding'i EVREN API üzerinden `qwen3-embedding-8b` ile alınır (tek kalıcı HTTP bağlantısı, aşama bütçesi `730 ms`, fail-open). `multilingual-e5-small` (int8/ONNX, Kaggle) yalnızca tarihsel alternatif / Faz 2 karşılaştırması ve `BGE-M3` doğruluk üst sınırıdır. Kök bulma ve deasciifier varsayılan kapalıdır; guard ham metin üzerinde çalışır (ADR-009).
- **Önbellek & Cascade:** Önbellek yalnızca tek kullanıcı mesajlı, `tools` tanımsız, `tool` rolü olmayan isteklerde devrede ve kiracı+kullanıcı/rol kapsamlıdır (ADR-006, Faz 2). Cascade açıkken yanıt tamponlanır (ADR-007, Faz 1).
- **Maliyet & Telemetri:** Token bazında (`$/1M`) ve GPU-saniye (izole / amorti ayrı) raporlanır (ADR-005). İstek başına tek JSONL satırı, analiz DuckDB ile yapılır; `redact_payloads` varsayılan açıktır.
- **Fail-open & İptal:** Önbellek/embedding/indeks/guard hatası isteği durdurmaz; istemci koparsa upstream iptal edilir ve yarım yanıt yazılmaz.
- **Güvenlik:** API anahtarı → kiracı eşlemesi, anahtar başına rate limit + günlük bütçe, OpenAI hata gövdeleri (400/401/429/502/504).
- **Hedef dışı:** Docker/Hydra/MLflow/Langfuse/OTel/MkDocs/Redis/DB sunucusu ekleme; LLM ince ayarı yapma.
- **Anti-hedefler:** Sessiz yanlış önbellek isabeti, yarım/hatalı yanıt yazımı, kullanıcılar arası sızıntı, şemaya uymayan `tool_calls`, aynı modelle üretip puanlama, tek koşulu gecikme raporu, test sonucuna göre metrik/`δ_max`/karışım değiştirme, dev–test şablon/kaynak sızıntısı.

## Sert Kapılar (Kritik Bağımlılıklar)
1. ADR-004 (model sunucusu) kabul edilmeden cascade kodu yazılmaz.
2. ADR-006 (önbellek anahtarı, uygunluk, yazma politikası, yaşam döngüsü) kabul edilmeden önbellek kodu yazılmaz.
3. Faz 0 güç analizi olmadan test kümesi boyutu kesinleşmez.
4. Veri şemasında şablon ve kaynak grubu alanı olmadan veri üretimi başlamaz.
5. Değişmez çıktı deposu olmadan B2–B6 koşulmaz.
6. Bağımsız test negatiflerinin hash'i sabitlenmeden guard kuralları yazılmaz.
7. Test kümesi her yapılandırma için bir kez koşulur; eşikler dev'de seçilir.
8. Model revizyonu değişirse yeni deney açılır, eskisinin üzerine yazılmaz.

## Kodlama Kuralları
- Python **3.12+**, tüm fonksiyonlarda tip ipuçları zorunludur.
- Çekirdek modüllerde (`gateway`, `normalize`, `telemetry`, `store`, `stats`, `scoring`, `manifest`) `mypy --strict` hatasız geçmelidir.
- Ağ ve I/O işlemlerinde `async`/`await` kullanılır.
- `print()` yasaktır; stdlib `logging` üzerinden yapısal log kullanılır.
- Saf fonksiyonlar tercih edilir; yeni bir bağımlılık eklemeden önce neden gerektiği tek cümleyle yazılır.
- **Regresyon kuralı:** Her yanlış önbellek isabeti veya yönlendirme hatası bir regresyon testine dönüştürülür.

## Dil Kuralları
- Kod tanımlayıcıları, docstring'ler ve commit mesajları (Conventional Commits) **İngilizce** yazılır.
- `docs/`, raporlar, ADR'ler, kurallar ve `PREREG.md` **Türkçe** yazılır.

## Veri ve Gizlilik Kuralları
- `data/**/test/` ve dondurulmuş dosyalar asla değiştirilmez; değişmez çıktı deposunda var olan kaydın üzerine yazılmaz.
- `PREREG.md`'deki sabitlenmiş hedefler (`δ_max = 3`, `%40`) yalnızca Plan v3'teki tek kurala göre (oracle B6 hedefin altında kalırsa, val sonuçlarıyla) ve **test koşulmadan önce** güncellenir.
- Gerçek kullanıcı verisi, ham gizli metin ve API sırları repoya girmez. Ölçüm/κ/GPU/literatür verisi asla uydurulmaz; bilinmeyenler `TODO(ölçülecek)` bırakılır.

## Bitti Tanımı (DoD) ve Kapsam Kayması
- Bir görev ancak şu koşullarla biter: `make check` yeşil, ilgili testler (önce test) eklendi, ilgili ADR/plan dosyası güncellendi, `docs/phases/faz-*.md` içindeki `[ ]` işaretlendi.
- Yeni fikirler veya kapsam dışı öneriler koda değil `IDEAS.md` dosyasına yazılır.

## Raporlama Kuralı
- Her görev özetinin sonunda aşağıdaki üç alt başlık **zorunludur**; ilgili madde yoksa açıkça `yok` yazılır:
  1. **Uyarılar:** Araçların ürettiği uyarılar ve hedeften sapmalar.
  2. **Doğrulayamadıklarım:** Kontrol edilmeyen iddialar ve erişilemeyen kaynaklar.
  3. **Test edilmeyen varsayımlar.**
