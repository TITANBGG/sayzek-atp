# SAYZEK-ATP

Türkçe sorgular ve çok adımlı ajan hatları için zorluk temelli yönlendirme ve Türkçe morfolojiye duyarlı anlamsal önbellek sunan, açık kaynaklı, OpenAI uyumlu LLM ağ geçidi ve tekrarlanabilir deney seti.

> [!NOTE]
> Bu repo şu anda **Faz 0** aşamasındadır. Yönlendirici, cascade, önbellek ve morfoloji guard modülleri ilgili faz ve ön kapılar (ADR-004, ADR-006) kabul edildikten sonra eklenecektir.

## 5 Dakikada Çalıştır

> Kurulum ve çalışma iskeleti **Görev B** ile eklenecektir; aşağıdaki komutlar hedef sözleşmedir.

1. Ortamı ve geliştirme bağımlılıklarını kurun:
   ```bash
   make setup
   ```
2. Tüm statik kontrolleri ve GPU'suz test paketini çalıştırın:
   ```bash
   make check
   ```
3. Yerel ağ geçidini (`localhost`, Ollama profili) başlatın:
   ```bash
   make dev
   ```
4. L1 tekrarlanabilirlik (değişmez çıktı deposundan ve JSONL telemetriden tabloları GPU'suz üretme, ≤ 15 dk):
   ```bash
   make reproduce
   ```
5. EVREN üzerinden oracle yanıtı toplama (koşudan önce EVREN panelinden o gün kullanılan toplam token değerini girin; yerel `evren-quota.json` dosyasıyla karşılaştırılıp büyüğü kullanılır, TSİ 03:00 sıfırlamasından sonra kaldığı yerden devam eder):
   ```bash
   uv run sayzek eval collect configs/experiments/pilot-b0-b1-think.yaml --quota-used-today <EVREN_GUNLUK_KULLANILAN_TOKEN>
   ```

## Donmuş Test Kümeleri (SHA-256)

| Veri Kümesi | Sürüm | Dondurma Tarihi | SHA-256 | İlgili Faz |
| :--- | :--- | :--- | :--- | :--- |
| TR-RouteBench (`test/`) | `v1` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | Faz 1 (Görev 1.11) |
| TR-CacheBench bağımsız test negatifleri (`≥ %30`) | `v1` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | Faz 1 (Görev 1.10) |
| TR-CacheBench (`test/`) | `v1` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | Faz 2 (Görev 2.10) |

## Belgeler
- Ana Plan: [docs/PLAN.md](docs/PLAN.md) · Tek gerçek kaynak: `docs/kaynak/SAYZEK-ATP_Proje_Plani_v3.pdf`
- Ön Kayıt: [PREREG.md](PREREG.md) · Açık Sorular: [docs/OPEN_QUESTIONS.md](docs/OPEN_QUESTIONS.md)
- Mimari Kararlar (ADR): [docs/adr/README.md](docs/adr/README.md)
- Ajan Talimatları: [AGENTS.md](AGENTS.md)
