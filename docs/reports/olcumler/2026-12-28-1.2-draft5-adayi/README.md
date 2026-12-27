# Faz 1 — Yeni puanlayıcı ve `draft5` veri sürümü adayı (1.2)

**Tarih:** 2026-12-28. **Kapsam:** eğitim ve doğrulama bölümü, 1.750 soru. Model çağrısı yapılmadı.

**Aday hazır, ama resmî değil.** [`PREREG.md`](../../../../PREREG.md) §8'in 3. notu, önce D1 ve D2'nin altın kontrol kitini bekliyor. Çelişki %10'u geçerse kabul listesi onların cevaplarıyla düzeltilip aday yeniden üretilecek. Resmî puanlayıcı `v1.4` ve eski veri dosyaları aynı kaldı, eski sorular eskisi gibi puanlanıyor.

## Ne değişti?

Soruya `accepted_answers` alanı eklendi. Alan doluysa yanıt doğru (100) ya da yanlış (0) sayılır:

| Paket | Kural | Altını değişen soru | Birden çok kabul edilen cevap |
| :--- | :--- | ---: | ---: |
| Bilgi çıkarma | Kelime örtüşmesi ≥ 80 ya da içerik kuralı | 4 | 2 |
| Sayısal | Aynı ±%1 tolerans | 0 | 48 |
| Sınıflandırma | Listedeki her etiket | 6 | 102 |
| Ajan | İlk adım listede olmalı; serbest metin ve sonraki adımların sırası aranmaz | 4 | 46 |
| Karşılaştırma | Yalnızca istenen maddeler ağırlık alır | 18 | – |

Karşılaştırmada 60 sorunun madde metni değişti, 153 soruda en az bir madde 0 ağırlık aldı.

## Doğru çalışıyor mu?

Saklanan 12.222 yanıt yeni puanlayıcıyla yeniden puanlandı ve [23 Aralık denetiminin](../2026-12-23-1.2-altin-kontrolu/README.md) toleranslı senaryosuyla karşılaştırıldı. Sayısal, sınıflandırma ve ajan paketlerindeki 7.794 yanıtın hepsinde sonuç aynı. Çıkarımda o senaryonun kararını okuyucu vermişti. Burada kararı kural veriyor ve 4.428 yanıtın 48'inde ayrılıyor: 47'sini fazladan reddediyor, 1'ini fazladan kabul ediyor.

Bu yanıtlar artık sunulmayan modellerindir ([not 12](../../../../PREREG.md)). Yeni modellerin yanıtları aynı kurallarla puanlanacak.

## Tekrar üretim

```powershell
$r = 'docs/reports/olcumler/2026-12-23-1.2-altin-kontrolu'; $q = 'data/routebench'; $n = 'runs/draft5-20261228'
uv run python -m scripts.build_draft5 build --data $q/train_val_1750_v1_draft4_numfix2.jsonl --audit $q/gold_audit_v1_draft4_numfix2.jsonl --second-look $r/ikinci_bakis.csv --comparison-audit $q/comparison_audit_v1_draft4_numfix2.jsonl --comparison-fixes $r/karsilastirma_oneriler_claude.csv --out $n/items.jsonl
uv run python -m scripts.build_draft5 measure --data $n/items.jsonl --labels runs/gold-scenarios-20261223/T/oracle_labels.jsonl --outputs-dir runs/release/tr-routebench-v1-draft4-trainval/outputs --out $n/measure.json
```

`items.jsonl` SHA-256: `7f76a307d94079df65ebeb50ceb667b188bace911d16d2251b0c67c826527fef`
