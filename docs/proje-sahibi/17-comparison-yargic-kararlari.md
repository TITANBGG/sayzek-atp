# 17 — Bağımsız comparison yargıcı için dört karar

İlk yargıç çağrısından önce senden şunu yapmanı istiyorum. Aşağıdaki dört kararı kaydet ve [ADR-010](../adr/0010-llm-judge-calibration.md) ile [yargıç yapılandırmasını](../../configs/judge.yaml) birlikte gözden geçir. Bu hazırlık tek başına kalibrasyonu başlatmaz.

**Asıl puanlamadan önce bir karar daha var (23 Aralık).** Puanlama maddelerinin bir kısmı kısa ve doğru cevabı cezalandırıyor. Düzeltme [21 numaralı dosyadaki](21-ertelenen-kararlar.md) 10. karara bağlı. Kalibrasyonu etkilemiyor.

## 1. Hangi κ kapı olacak?

Önerim `pass80`. Oracle etiketi için kullanılan 80 puan sınırındaki anlaşmayı ölçüyor. Madde bazında uyumu önceliyorsan `criterion`, büyük puan farklarını daha ağır değerlendirmek istiyorsan `quadratic` seç. ADR-010’daki **Karar** satırında ters tırnak içindeki değeri bu üç addan biriyle değiştir. Analizde aynı adı `--gate` ile ver. Eşik her üçü için de κ ≥ 0,80. Seçim yapılana kadar analiz karar vermez.

## 2. Uzunluk yanlılığını nasıl değerlendireceğiz?

Önerim **yalnız raporla**. ADR-010 uzunluk raporu istiyor ve sayısal bir sınır vermiyor. Uzunluk ile insan puanının, yargıç puanının ve aradaki farkın Spearman korelasyonlarını birlikte incele. Bir kabul eşiği istiyorsan hangi korelasyonu, hangi yönde ve hangi sınırla değerlendireceğini sonuçları görmeden ADR’ye yaz. Betiğin `passes` alanı otomatik bir uzunluk kararı içermez.

## 3. Hangi sağlayıcı, revizyon ve bütçe kullanılacak?

Tek bir bağımsız aile ve tarihli, sabit bir revizyon öneriyorum. Böylece yeniden başlatma sırasında değişen bir takma ad sonuçları karıştıramaz. Google/Gemma, Qwen, ZAI/GLM ve DeepSeek aileleri uygun değil. **Claude seçersen** veri ve rubrik üretimi, geliştirme desteği ve yargıçlık rollerini kimin üstlendiğini raporda ayrı ayrı beyan et. Manifestte `disclosure_required=true` görünür.

- `provider` için `openai-compatible` veya `anthropic` seç. `base_url` alanına ilkinde sohbet uç noktasından önceki HTTPS yolunu (genellikle `/v1` dahil), ikincisinde sağlayıcı kök adresini yaz. `model_id` istek adıdır. `pinned_model_revision` yanıtın `model` alanıyla birebir eşleşmelidir. Yeni revizyon için yeni bir `judge_version` seç.
- Sağlayıcının fiyat sayfasını ve kontrol tarihini `price_source_url` ve `price_checked_date` (YYYY-AA-GG) alanlarına kaydet. Milyon token başına USD giriş ve çıkış fiyatlarını ayrı yaz. `budget_usd_cap` için yalnız onayladığın tutarı kullan.
- Önce aşağıdaki çevrimdışı tahmini incele. Alt uç tek giriş ve sıfır çıktı, üst uç benzersiz istem başına tüm ayrıştırma denemeleri ve tam çıktı sınırı varsayar. Giriş sayısı `sayzek.tokens` tahminidir. Sağlayıcının gerçek sayacı farklı olabilir. Sağlayıcı destekliyorsa hesap tarafında da harcama sınırı koy.

```powershell
uv run python scripts/run_comparison_judge.py dry-run --sheet runs/comparison_calibration_blind_sheet.csv
```

Koşturucu yalnız kör sayfayı alır. `*_key.csv` dosyasını yalnız puanlama sonrasında analizcinin `--key-csv` seçeneğiyle kullan. `runs/judge/<judge_version>/` dizininde `calls.jsonl` denemeleri, `scores.jsonl` puanları, `invalid.jsonl` puanlanamayan satırları ve `manifest.json` toplamları saklar. Analizci `scores.jsonl` yanındaki `invalid.jsonl` dosyasını otomatik okur.

## 4. Anahtarı hangi oturumda kullanacaksın?

Önerim yalnız onaylı koşunun yapılacağı PowerShell oturumunu kullanman. Aşağıdaki komut değeri ekranda gizler ve komut geçmişine anahtarın kendisini yazmaz. Anahtarı dosyaya, YAML’a veya sohbet mesajına ekleme. Kuru koşu için bu adımı atla.

```powershell
$secret = Read-Host "Yargıç API anahtarı" -AsSecureString
try {
    $env:SAYZEK_JUDGE_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
    # Yalnız onaylı koşuyu bu blok içinde çalıştır.
} finally {
    Remove-Item -LiteralPath Env:SAYZEK_JUDGE_API_KEY -ErrorAction SilentlyContinue
    $secret.Dispose()
}
```
