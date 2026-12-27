# 06 — Faz 1.10: Bağımsız Önbellek Test Negatifleri

> **Güncel yol (`2026-12-28`):** Tuzakları artık [26 numaralı dosyadaki](26-formlar.md) form topluyor: 6 kişi, kişi başına 20 çift. Kılavuz ve şablon göndermen gerekmiyor. Bu dosyadan sana kalan, form yanıtlarını içe aktarıp sabitlemek (6.3). Son gün 30 Aralık. Guard kodu bundan önce yazılamaz (Sert Kapı 6, `make test` denetliyor).

## Neden ben yazmıyorum
Guard kurallarını (Faz 2.4) muhtemelen ben yazacağım. Kuralların yakalayacağı örnekleri de ben yazarsam ölçüm iyimser çıkar; ADR-009'un ilk kararı bu yüzden geri çekilmişti. Bu yüzden bu çiftleri başka insanlar yazmalı, dosyayı da **ben açmadan** sen sabitlemelisin.

## Senden şunu yapmanı istiyorum

### 6.1 ADR-006'yı kabul et (5 dk)
TTL kararını (zamana duyarlı: önbellek yok · belgeli: 7 gün · genel: 30 gün) ve yaşam döngüsü kurallarını [ADR-006](../adr/0006-cache-key-eligibility-lifecycle.md)'ya yazdım; durumu `Önerilen`. Kabul edersen bana "ADR-006'yı kabul ediyorum" de. Kabul, Faz 2 önbellek kodunu açar (Sert Kapı 2).

- [x] ADR-006 kabul edildi (`2026-12-04`)

### 6.2 Tuzakları topla
[26 numaralı dosyadaki](26-formlar.md) tuzak formunu 6 kişiye ayrı kodlarla (`D1`–`D6`) gönder. 6 × 20 = 120 çift, 390 tuzaklık bir testin %30'undan fazlası ([7. kararda](21-ertelenen-kararlar.md) önerdiğim boyut). Daha az çift gelirse testin büyüklüğünü gelen sayıya göre yeniden hesaplarım. En az 60 çift gerekir.

- [ ] Yanıtlar geldi, `tuzaklariDisaAktar` çalıştı

### 6.3 Dosyaları içe aktar ve sabitle (10 dk, sen çalıştırırsın)
Dosyaları **bana göstermeden** depo kökünde şu iki komutu çalıştır (klasörü kendi klasörünle değiştir, yanıt vermeyen kişinin kodunu çıkar):

```powershell
uv run python scripts/independent_negatives.py import-csv --csv D1=C:\yol\D1.csv --csv D2=C:\yol\D2.csv --csv D3=C:\yol\D3.csv --csv D4=C:\yol\D4.csv --csv D5=C:\yol\D5.csv --csv D6=C:\yol\D6.csv
uv run python scripts/independent_negatives.py pin
```

İlk komut hata verirse mesajda hangi satırın sorunlu olduğu yazar (bilinmeyen kategori, boş hücre, iki cümle aynı vb.); düzeltip tekrar çalıştır (önce oluşan `data/cachebench/independent_negatives_v1.jsonl` dosyasını sil). İkisi de geçince:

```powershell
git checkout -b data/cachebench-independent-negatives
git add data/cachebench/independent_negatives_v1.jsonl data/cachebench/independent_negatives_v1.sha256
git commit -m "data(cachebench): pin independent test negatives (Hard Gate 6)"
git push -u origin data/cachebench-independent-negatives
```

Sonra bana "06 numaralı dosyayı tamamladım, hash'i sabitledim" de. PR'ı ben açarım; dosyanın içeriğini okumam, yalnızca hash ve sayı kontrolü yaparım.

- [ ] İçe aktarıldı ve sabitlendi
- [ ] Commit `main`'e birleşti
