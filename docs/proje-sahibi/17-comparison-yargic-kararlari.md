# 17 — Bağımsız comparison yargıcı için dört karar

İlk yargıç çağrısından önce senden şunu yapmanı istiyorum. Aşağıdaki dört kararı kaydet ve [ADR-010](../adr/0010-llm-judge-calibration.md) ile [yargıç yapılandırmasını](../../configs/judge.yaml) birlikte gözden geçir. Bu hazırlık tek başına kalibrasyonu başlatmaz.

**Asıl puanlamadan önce bir karar daha var (23 Aralık).** Puanlama maddelerinin bir kısmı kısa ve doğru cevabı cezalandırıyor. Düzeltme [21 numaralı dosyadaki](21-ertelenen-kararlar.md) 10. karara bağlı. Kalibrasyonu etkilemiyor.

## 1. Hangi κ kapı olacak?

Önerim `pass80`. Oracle etiketi için kullanılan 80 puan sınırındaki anlaşmayı ölçüyor. Madde bazında uyumu önceliyorsan `criterion`, büyük puan farklarını daha ağır değerlendirmek istiyorsan `quadratic` seç. ADR-010’daki **Karar** satırında ters tırnak içindeki değeri bu üç addan biriyle değiştir. Analizde aynı adı `--gate` ile ver. Eşik her üçü için de κ ≥ 0,80. Seçim yapılana kadar analiz karar vermez.

## 2. Uzunluk yanlılığını nasıl değerlendireceğiz?

Önerim **yalnız raporla**. ADR-010 uzunluk raporu istiyor ve sayısal bir sınır vermiyor. Uzunluk ile insan puanının, yargıç puanının ve aradaki farkın Spearman korelasyonlarını birlikte incele. Bir kabul eşiği istiyorsan hangi korelasyonu, hangi yönde ve hangi sınırla değerlendireceğini sonuçları görmeden ADR’ye yaz. Betiğin `passes` alanı otomatik bir uzunluk kararı içermez.

## 3. Hangi sağlayıcı, revizyon ve bütçe kullanılacak?

Tek bir bağımsız aile ve tarihli, sabit bir revizyon öneriyorum. Böylece yeniden başlatma sırasında değişen bir takma ad sonuçları karıştıramaz. Google/Gemma, Qwen, ZAI/GLM ve DeepSeek aileleri uygun değil. **Claude seçersen** veri ve rubrik üretimi, geliştirme desteği ve yargıçlık rollerini kimin üstlendiğini raporda ayrı ayrı beyan et. Manifestte `disclosure_required=true` görünür.

**Önerim Mistral Large 4** (adayları 23 Aralık 2026'da sağlayıcıların kendi sayfalarından kontrol ettim). ADR-010 bağımsız bir aile istiyor, yargıç ayarı da `temperature: 0`. Baktığım güncel modellerden bu ikisine açıkça ters düşmeyen ve sayfasında kapanış tarihi olmayanlar Mistral'inkiler.

| Aday | Giriş / çıkış, milyon token | Sonuç |
| :--- | ---: | :--- |
| **Mistral Large 4**, `mistral-large-4-0` | [0,70 $ / 2,10 $](https://docs.mistral.ai/models/mistral-large-4-0) | Önerilen. Belgede sıcaklık için [0,0–0,7 aralığı](https://docs.mistral.ai/api/endpoint/chat) tavsiye ediliyor |
| Mistral Small 4, `mistral-small-4-0-26-03` | [0,15 $ / 0,60 $](https://docs.mistral.ai/models/mistral-small-4-0-26-03) | Ucuz yedek. İnsan puanlarıyla uyumunun daha düşük kalmasını beklerim, ölçmedim |
| Mistral Medium 3.5 ve Large 3 | – | Uygun değil, [30 Nisan 2027'de kapanıyor](https://docs.mistral.ai/models/overview) ve yerlerine Large 4 öneriliyor |
| GPT-4.1 ve GPT-4.1 mini | [2 $ / 8 $ ve 0,40 $ / 1,60 $](https://developers.openai.com/api/docs/pricing) | Uygun değil, [14 Ocak 2027'de kapanıyor](https://developers.openai.com/api/docs/deprecations). Şubattaki test puanlanamaz |
| GPT-6 Luna, `gpt-6-luna` | [0,10 $ / 0,50 $](https://developers.openai.com/api/docs/models/gpt-6-luna) | Önermiyorum, tarihli sürümü yok. Model haber verilmeden değişebilir |
| Claude Haiku 5.5 ve Sonnet 5.6 | [0,10 $ / 0,50 $ ve 2 $ / 10 $](https://platform.claude.com/docs/en/about-claude/pricing) | Bugünkü ayarla çalışmaz, `temperature: 0` isteğini [400 hatasıyla reddediyor](https://platform.claude.com/docs/en/build-with-claude/thinking/reference/configuration). Ayrıca rol beyanı gerekir |

Aşağıdaki token üst sınırlarına göre tek denemelik en yüksek bedel:

| Koşu | Large 4 | Small 4 |
| :--- | ---: | ---: |
| Kalibrasyon | 0,97 $ | 0,26 $ |
| Eğitim ve doğrulama | 10,78 $ | 2,82 $ |
| Test | 7,21 $ | 1,89 $ |
| Düşünmesi kapalı B1 | 2,17 $ | 0,57 $ |
| **Toplam** | **21,13 $** | **5,54 $** |

Kalibrasyon için **3 $** sınır öneriyorum. Large 4'te her satır üç kez sorulsa bile yeter. Öteki koşuların sınırını kalibrasyonda ölçülen gerçek bedelden hesaplayıp sana yazarım.

Large 4'ü seçersen `configs/judge.yaml` şöyle dolar:

```yaml
provider: openai-compatible
base_url: https://api.mistral.ai/v1/
model_id: mistral-large-4-0
pinned_model_revision: mistral-large-4-0
judge_version: mistral-large-4-0-v1
budget_usd_cap: 3
price_in_per_1m: 0.70
price_out_per_1m: 2.10
price_source_url: https://docs.mistral.ai/models/mistral-large-4-0
price_checked_date: 2026-12-23
reasoning_effort: none
```

Large 4 isteğe bağlı düşünen bir model, son satır düşünmeyi kapatmak için. Belgeler üç şeyi yazmıyor: bu modelin `reasoning_effort: none` değerini kabul edip etmediğini, `temperature: 0` ile gerçekten çalıştığını ve yanıtın `model` alanında aynı adın dönüp dönmediğini. Bunlar ancak senin anahtarınla yapılacak ilk çağrıda belli olur. Bir ayar reddedilirse ya da dönen ad farklıysa koşu ilk çağrıda durur ve en fazla bir çağrının bedeli yanar. O durumda hata satırını bana yaz. Ayar değişeceği için yeni bir `judge_version` da gerekir.

Sorular ve model yanıtları seçtiğin sağlayıcıya gider. Şubatta test soruları da gidecek. Anahtarı almadan önce hesap ayarlarında **verilerin model eğitiminde kullanılmasını kapat**.

- `provider` için `openai-compatible` veya `anthropic` seç. `base_url` alanına ilkinde sohbet uç noktasından önceki HTTPS yolunu (genellikle `/v1` dahil), ikincisinde sağlayıcı kök adresini yaz. `model_id` istek adıdır. `pinned_model_revision` yanıtın `model` alanıyla birebir eşleşmelidir. Yeni revizyon için yeni bir `judge_version` seç.
- Sağlayıcının fiyat sayfasını ve kontrol tarihini `price_source_url` ve `price_checked_date` (YYYY-AA-GG) alanlarına kaydet. Milyon token başına USD giriş ve çıkış fiyatlarını ayrı yaz. `budget_usd_cap` için yalnız onayladığın tutarı kullan.
- Önce aşağıdaki çevrimdışı tahmini incele. Alt uç tek giriş ve sıfır çıktı, üst uç benzersiz istem başına tüm ayrıştırma denemeleri ve tam çıktı sınırı varsayar. Giriş sayısı `sayzek.tokens` tahminidir. Sağlayıcının gerçek sayacı farklı olabilir. Sağlayıcı destekliyorsa hesap tarafında da harcama sınırı koy.

```powershell
uv run python scripts/run_comparison_judge.py dry-run --sheet runs/comparison_cal/cal100_r0_blind.csv
```

**Bütçeyi bütün koşulara göre seç.** Kalibrasyon işin küçük kısmı. Sayılar tek denemelik üst sınır. Yargıç bozuk çıktı verirse aynı yanıt en fazla iki kez daha sorulur.

| Koşu | Ne zaman | Yanıt | Giriş token'ı | Çıktı token'ı |
| :--- | :--- | ---: | ---: | ---: |
| Kalibrasyon | D1 ve D2 bitince | 300 | 0,46 milyon | 0,31 milyon |
| Eğitim ve doğrulama | Kalibrasyon geçince | 3.528 | 5,2 milyon | 3,4 milyon |
| Test | Şubat | 2.340 | yaklaşık 3,4 milyon | yaklaşık 2,3 milyon |
| Düşünmesi kapalı B1 (ön kaydın ikinci satırı), soru başına bir yanıt | Yukarıdaki iki koşuyla birlikte | 652 | yaklaşık 1,0 milyon | yaklaşık 0,7 milyon |

Yargıç madde başına bir satır yazdığı için gerçek çıktı bu sınırın çok altında kalmalı, ama ölçmedim. Gerçek sayıyı kalibrasyon verecek. Asıl koşuların bedelini ondan hesaplayıp sana yazarım.

**`budget_usd_cap` tek bir koşunun sınırıdır, toplamın değil.** Tablodaki her satır ayrı bir koşu ve sınır her birinde sıfırdan sayılır. Toplamı sağlayıcının hesabındaki harcama sınırıyla da kısıtla.

**Düşünmesi açık bir model seçersen bana söyle.** Düşünme token'ları da çıktı sınırına sayılıyorsa 1.024 token yetmeyebilir ve yanıt yarım kalır. Sınırı kalibrasyondan önce yükseltmek gerekir, çünkü ayar sonradan değişirse kalibrasyon baştan yapılır.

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

## Kalibrasyon geçince

Kör sayfayı ben hazırlarım, 21 numaralı dosyadaki 10. kararı da verdiysen. Sen 4. bölümdeki oturumda tek bir komut çalıştırırsın:

```powershell
uv run python scripts/run_comparison_judge.py run --sheet runs/comparison-scores/sayfa.csv
```

Kesilirse aynı komut kaldığı yerden sürer, yalnızca o anda yarım kalan çağrılar yinelenir. Bitince bana "yargıç bitti" yaz. Puanları etiketlere ve tablolara bağlayan adımlar hazır ve sahte puanlarla denendi ([kuralları ve komutları](../superpowers/specs/2026-12-23-comparison-scores-design.md)).
