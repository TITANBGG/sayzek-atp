# Faz 0 · Çekirdek ve Mikro Pilot

- **Tarih aralığı:** 29 Kas – 18 Ara 2026
- **Bağlı SAYZEK teslimi:** 1. Rapor (18 Ara 2026)

## Amaç
Donanımı, kapsamı ve deney kurallarını kilitleyerek sade ama tekrarlanabilir çekirdek altyapıyı (pass-through OpenAI ağ geçidi, Türkçe normalleştirici, JSONL telemetri, değişmez Parquet deposu, T05 koşu manifesti) ayağa kaldırmak. Mikro pilot verisiyle B0/B1 simülasyonunu, RQ2 öncül analizini ve güç/bütçe analizini tamamlayarak 1. raporu üretmektir.

## Görev Tablosu
| ID | Görev | Kabul kriteri (DoD + test) | Bağımlılık | Durum |
| :--- | :--- | :--- | :--- | :--- |
| 0.1 | Yazılı kapsam notu ve proje sahibi kararları (`docs/scope.md`, K1) | Alan, kapalı ağ/API izni, ham veri, fikri mülkiyet/yayın izni, ikinci etiketleyici ve istek karışımı yazılı *(K1–K9 işlendi; kalan: `D1`/`D2` yayın onayı ve Faz 1–2 etiketleme kapasitesi)* | – | [ ] |
| 0.2 | Repo iskeleti (`uv`, `ruff`, `mypy`, `pytest`, `pre-commit`, CI; Docker yok) | CI her PR'da yeşil; duman testi geçer *(GitHub Actions CI yeşil, `2026-12-03`)* | – | [x] |
| 0.3 | Hesaplama ortamı ve model katmanı seçimi (EVREN birincil, Kaggle 2× T4 yedek) → ADR-004 | EVREN uyumluluğu, `logprobs` desteği, model katalogu/revizyonlar ve kota yazılı; katmanlar `configs/models.yaml`'da kilitli *(`2026-12-03`: ADR-004 kabul edildi; revizyonlar sabit ve toplayıcıda zorunlu)* | 0.1 | [x] |
| 0.4 | ADR taslakları (ADR-001, 005, 006, 007, 008; ölçüm/pilot sonrası 004, 009) | `docs/adr/` altında taslak ve önerilen dosyaları güncel *(`2026-12-03` gözden geçirme: ADR-001/004/009 kabul; 003/005/006/007/008/010 güncel kararlara uyarlandı)* | – | [x] |
| 0.5 | Pass-through ağ geçidi (`/v1/chat/completions` SSE+araçlar, `/v1/models`, `/healthz`, auth, maskeleme, disconnect iptali) | Her istek tek JSONL satırı; auth/rate limit/bütçe/iptal testleri yeşil | 0.2 | [x] |
| 0.6 | OpenAI uyumluluk matrisi (`docs/compat-matrix.md`), `openai` SDK kontrat testleri, LangGraph tool-calling duman testi | SSE, tool-call delta birleştirme ve OpenAI hata biçimi kontrat testleri yeşil *(canlı LangGraph kesim kuralı #1 ile Faz 1.9'a)* | 0.5 | [x] |
| 0.7 | Türkçe normalleştirici (NFC, İ/I/i/ı casefold, sayı/tarih/para/URL/kod/JSON koruma; deasciifier/kök bulma ablasyon modunda kapalı) | Hypothesis idempotentlik ve koruma testleri yeşil | 0.2 | [x] |
| 0.8 | Aşama bazında gecikme ölçümü (embedding CPU ve GPU ayrı) | Ölçüm betiği hazır; donanım üzerinde ek yük bütçesi sabitlendi *(`2026-12-03`, seçenek A: EVREN `qwen3-embedding-8b`, pipeline P95 `486 ms` → bütçe `730 ms`; yerel CPU/GPU ayrımı bu seçenekte yok, ADR-003)* | 0.3, 0.7 | [x] |
| 0.9 | Veri şeması (`template_id`, `source_group_id` zorunlu) ve 100 soruluk mikro pilot (3 paket) | Şema dosyası ve 100 soruluk pilot kümesi doğrulanmış *(K1: 3 pilot paketi proje sahibi yetkisinde onaylı)* | 0.1 | [x] |
| 0.10 | **T05** Koşu manifesti şeması ve üreticisi | Pydantic + JSON Schema (`data/schema/run_manifest.schema.json`) + unit/drift testleri; kirli ağaç uyarısı aktif | 0.2 | [x] |
| 0.11 | **T07** Değişmez çıktı deposu v1 (Parquet, içerik hash'li) ve simülatörden B0/B1 | Üzerine yazma hata testi + simülatör birim testi yeşil | 0.9, 0.10 | [x] |
| 0.12 | RQ2 öncül pilotu ve ADR-009 analizör karşılaştırması (hafif kural / Zeyrek / Zemberek) | Kategori bazında doğruluk ve gecikme tablosu, ADR-009 kararı *(`2026-12-03`: `lightweight_rule`, test 60/60 tuzak)* | 0.7, 0.9 | [x] |
| 0.13 | **T06** Literatür matrisi (`docs/literature.md`) | ≥ 15 çalışma, her RQ için "en yakın çalışma ve fark" tek satır, RQ4 metni son hali | – | [x] |
| 0.14 | Metrik ve oracle tanımı (`docs/metrics.md`), skorlayıcı ve istatistik altın testleri | Türkçe EM/F1, sayısal tolerans, bootstrap, McNemar, Holm altın testleri CI'da yeşil *(GitHub Actions CI yeşil, `2026-12-03`)* | 0.2 | [x] |
| 0.15 | `PREREG.md` (`δ_max=3`, `%40`, karışım, 2/3 kuralı), güç analizi (%80) ve ~9.900 çağrı bütçe tahmini | Güç analizi + bütçe sınırı/durdurma kuralı yazılı; tarihli git etiketi atıldı *(`2026-12-03`: `prereg-v0-2026-12-03` yerel depoda kilitlendi)* | 0.9, 0.14 | [x] |
| 0.16 | `make reproduce` (L1) pilot tabloları ve `docs/reports/2026-12-18-rapor-1.md` | L1 komutu B0/B1 tablolarını üretir; 1. rapor teslim hazır *(`2026-12-03`: L1 doğrulandı ve Rapor-1 son haline getirildi; yalnızca `0.1` alt maddeleri 2.5–2.6 açık)* | 0.11, 0.12, 0.13, 0.15 | [x] |

## 0.12 Alt Adımları (K5, `PREREG.md` §6)
- [x] Görev A şablonları ve değerlendirici rehberi (`data/cache_eval/templates/`).
- [x] Görev A setleri alındı ve köken kaydı tutuldu (`D1`, `D2`; `data/cache_eval/incoming/PROVENANCE.md`, K7).
- [x] İçe aktarma ve doğrulama (`scripts/cache_eval.py import` → `data/cache_eval/pairs_v1.jsonl`; iki sette de hata/uyarı yok).
- [x] Görev B kör etiketleme sayfaları ve gizli anahtar (`data/cache_eval/blind/`).
- [x] Görev B etiketleri alındı (`2026-12-03`, PDF; köken `data/cache_eval/returned/PROVENANCE.md`) ve içe aktarıldı (`ingest-labels`).
- [x] Cohen κ / uyum raporu (`agreement`): `κ = 0,923`, ham uyum `116/120`; `ornek_ortusmesi` hariç `κ = 0,920` (`111/115`). Uyuşmayan 4 çiftin tamamı `yeniden_ifade` (`data/cache_eval/reports/agreement_v1.json`).
- [x] Dev/test bölünmesi ve test özetinin `PREREG.md` §6'ya sabitlenmesi: `dev = 31`, `test = 85` (dondurulmuş), dışlanan `4`.
- [x] Analizörlerin `dev`'de ayarlanması (imza v2) ve karar kuralının teste dokunmadan sabitlenmesi (`PREREG.md` §6 Aşama 4).
- [x] `test`'te tek seferlik ölçüm (`scripts/morph_eval.py --split test`, `data/cache_eval/reports/morph_test_v1.*`); ADR-009 kabul edildi (`lightweight_rule`).

## Kapı (18 Ara 2026)
- Kapsam (`docs/scope.md`) yazılı ve proje sahibi onaylı (K1).
- Model katmanları donanıma göre kilitli (`configs/models.yaml`, ADR-004).
- B0/B1 tablosu `make reproduce` (L1) ile tek komutta üretiliyor.
- RQ2 öncülü ve ADR-009 analizör karşılaştırması ölçüldü.
- `PREREG.md` tarihli git etiketiyle kilitli (`prereg-v0-2026-12-03`).

## Faz Sonunda Kesilecekler (Zaman Yetmezse, Sırayla)
1. LangGraph gerçek ajan duman testi yerine yalnızca sahte SDK kontrat testiyle kapıyı geçip ajanı Faz 1.9 pilotuna bırakmak.
2. Pilot soru sayısını 100 yerine 60 (paket başına 20) ile başlatıp tam 100'ü Faz 1 başında tamamlamak.
3. Literatür matrisini 15 çekirdek çalışmada kilitleyip ikincil taramaları Faz 1'e aktarmak.
