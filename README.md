# SAYZEK-ATP

Türkçe sorgular ve çok adımlı ajan hatları için zorluk temelli yönlendirme ve Türkçe morfolojiye duyarlı anlamsal önbellek sunan, açık kaynaklı, OpenAI uyumlu LLM ağ geçidi ve tekrarlanabilir deney seti.

> [!NOTE]
> Bu repo şu anda **Faz 1** aşamasındadır. Ağ geçidi, yönlendiriciler, cascade ve önbellek modülleri çalışıyor. Morfoloji guard'ı ve ajan modülü kendi ön kapılarını (Sert Kapı 6, ADR-008) bekliyor. Güncel sonuçlar: [nihai rapor taslağı](docs/reports/nihai-rapor-taslak.md), [bugünkü modellerin tabloları](docs/reports/olcumler/2026-12-28-1.4-yeni-modeller/README.md), `make reproduce` komutunun ürettiği, önceki modellere ait [RQ1 tabloları](docs/reports/olcumler/2026-12-24-1.4-orta-katman/README.md) ve [önbelleğin geliştirme ölçümü](docs/reports/olcumler/2026-12-23-2.4-onbellek-parafraz/README.md).

## 5 Dakikada Çalıştır

> `make` kurulu değilse (Windows) aynı işi yapan `uv run` komutları [AGENTS.md](AGENTS.md) içindedir.

1. Ortamı ve geliştirme bağımlılıklarını kurun:
   ```bash
   make setup
   ```
2. Tüm statik kontrolleri ve GPU'suz test paketini çalıştırın:
   ```bash
   make check
   ```
3. Ağ geçidini `127.0.0.1:8000` üzerinde başlatın (yanıtlar EVREN API'sinden gelir, anahtar `SAYZEK_UPSTREAM_API_KEY` ortam değişkeninden okunur):
   ```bash
   make dev
   ```
4. RQ1 tablolarını kayıtlı yanıtlardan yeniden üretin (GPU ve model çağrısı yok, ≤ 15 dk). Kayıtlı yanıtlar ve embedding'ler Git'te değildir; proje sahibinden alınan girdi paketi önce depo köküne açılır ([adım adım kılavuz](docs/runbooks/yeniden-uretim.md)). Komut girdilerin SHA-256 özetini denetler, tabloları yayımlanmış sürümle karşılaştırır ve fark varsa hata verir:
   ```bash
   make reproduce
   ```
5. EVREN üzerinden oracle yanıtı toplama (koşudan önce EVREN panelinden o gün kullanılan toplam token değerini girin; yerel `evren-quota.json` dosyasıyla karşılaştırılıp büyüğü kullanılır, TSİ 03:00 sıfırlamasından sonra kaldığı yerden devam eder):
   ```bash
   uv run sayzek eval collect configs/experiments/pilot-b0-b1-think.yaml --quota-used-today <EVREN_GUNLUK_KULLANILAN_TOKEN>
   ```

Tarayıcıda çalışan demo sayfası: [docs/runbooks/demo.md](docs/runbooks/demo.md).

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
