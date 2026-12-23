# 06 — Faz 1.10: Bağımsız Önbellek Test Negatifleri

> **Durum (`2026-12-04`):** Kılavuz, şablon ve hash sabitleme aracı hazır. Faz 2'deki guard kodu bu dosyadaki iş bitmeden yazılamaz (Sert Kapı 6, `make test` bunu denetliyor). Acil değil; ama Faz 2 başlangıcı (27 Şubat) öncesinde bitmeli.

> **Göndermeden önce (`2026-12-23`):** [21 numaralı dosyadaki](21-ertelenen-kararlar.md) 7. ve 8. kararları ver. Kişi başına çift sayısı (30 ya da 60) ve "ne aynı ne farklı" denebilen çiftlerin kuralı bunlara bağlı. Kararından sonra bu dosyayı, mesajı ve kılavuzu ben güncellerim.

## Neden ben yazmıyorum
Guard kurallarını (Faz 2.4) muhtemelen ben yazacağım. Kuralların yakalayacağı örnekleri de ben yazarsam ölçüm iyimser çıkar; ADR-009'un ilk kararı bu yüzden geri çekilmişti. Bu yüzden bu çiftleri D1 ve D2 yazmalı, dosyayı da **ben açmadan** sen sabitlemelisin.

## Senden şunu yapmanı istiyorum

### 6.1 ADR-006'yı kabul et (5 dk)
TTL kararını (zamana duyarlı: önbellek yok · belgeli: 7 gün · genel: 30 gün) ve yaşam döngüsü kurallarını [ADR-006](../adr/0006-cache-key-eligibility-lifecycle.md)'ya yazdım; durumu `Önerilen`. Kabul edersen bana "ADR-006'yı kabul ediyorum" de. Kabul, Faz 2 önbellek kodunu açar (Sert Kapı 2).

- [x] ADR-006 kabul edildi (`2026-12-04`)

### 6.2 D1 ve D2'ye negatif yazdır (onların ~1–1,5 saati)
Her birine şunları gönder:
1. [`docs/cachebench-kilavuz.md`](../cachebench-kilavuz.md) (yalnızca §2, §3 ve §5 yeterli)
2. [`data/cachebench/templates/bagimsiz_negatif_sablonu.csv`](../../data/cachebench/templates/bagimsiz_negatif_sablonu.csv) (40 satır; Excel'de açılır)

Her biri **en az 30 çift** yazsın (toplam en az 60). `kategori` sütununa şu kelimelerden biri yazılır: `olumsuzluk`, `kisi`, `zaman_kip`, `yeterlilik_izin`, `soru`, `varlik`, `sayi`, `zit_yon`, `kisit`, `zamana_duyarli`, `diger`. Çiftlerin yaklaşık beşte biri `diger` olsun: kategorilere uymayan ama anlamı farklı iki cümle.

Gönderilecek kısa mesaj:

> Merhaba, önbellek testimiz için "yüzeyde benzeyen ama anlamı farklı" Türkçe soru/istek çiftlerine ihtiyacım var. Ekteki kılavuzun 2., 3. ve 5. bölümlerine göre şablona en az 30 çift yazar mısın? Her satırda iki cümle, farkın türü (kategori) ve istersen kısa bir not. Gerçek kişi adı veya kişisel bilgi yazma. Başka kimseye (yapay zekâ araçları dahil) yazdırma; kendin yaz. Teşekkürler!

- [ ] D1 dosyasını gönderdi
- [ ] D2 dosyasını gönderdi

### 6.3 Dosyaları içe aktar ve sabitle (10 dk, sen çalıştırırsın)
Dosyaları **bana göstermeden** depo kökünde şu iki komutu çalıştır (dosya adlarını kendi dosyalarınla değiştir):

```powershell
uv run python scripts/independent_negatives.py import-csv --csv D1=C:\yol\D1.csv --csv D2=C:\yol\D2.csv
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
