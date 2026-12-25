# Yargıç puanlarının hatta bağlanması

23 Aralık 2026'da, hiçbir yargıç puanı yokken yazıldı. `PREREG.md`, resmî puanlayıcı ve bugünkü tablolar değişmez.

## Neden gerekiyor?

Karşılaştırma paketi trafik ağırlığının %22'si ve bugün hiçbir hesaba girmiyor. Yargıcın puanları ocak sonunda bekleniyor, test ise şubatta dondurulacak. İki adım eksik:

1. Yargıç her madde için 0 ya da 1 yazıyor, ama bunu puana çevirip hangi modelin yanıtı olduğuyla birleştiren bir adım yok.
2. Yönlendirici eğitimi, tablolar, test boyutu hesabı ve güç simülasyonu bu soruları türüne bakarak eliyor.

## Akış

| Adım | Araç | Durum |
| :--- | :--- | :--- |
| Kör sayfa: her soru × 3 katman × 3 tekrar | `export_comparison_labeling_sheet.py` | Var |
| Madde kararları | `run_comparison_judge.py` | Var |
| Kararlardan puana | `rubric_scores.py` | Yeni |
| Oracle etiketi | `rubric_scores.py --labels`, train ve val için | Yeni |
| Yönlendirici, tablolar, test boyutu, güç | Mevcut analizler | Etiket dosyasında puanı olan her soruyu sayacak |

## Puanlar gelmeden sabitlenen kurallar

1. **Puan** = 100 × karşılanan maddelerin ağırlığı / toplam ağırlık. 80 ve üstü geçer (ön kayıt §2).
2. **Ağırlık** veri dosyasındaki `rubric_weights` alanından okunur, alan yoksa bütün maddeler eşittir. Yargıç ağırlıkları görmez. [10. kararın](../../proje-sahibi/21-ertelenen-kararlar.md) üç seçeneği de bu alanla uygulanır.
3. **Eksik karar doldurulmaz.** Yargıca hiç sorulmamış bir yanıt varsa adım hata verip durur.
4. **Boş yanıt 0 alır**, yargıç ne yazmış olursa olsun. Geçerli karar da gerekmez. Train ve val'de böyle 23 yanıt var.
5. **Aynı metinler puanlanmış olmalı.** Yargıcın sayfasındaki maddeler veri dosyasındakilerle, puanlanan yanıt da resmî koşunun yanıtıyla aynı değilse adım durur.
6. **Yeniden eğitim aynı ayarlarla yapılır.** Yönlendirici (aday 26), tür kuralı ve cascade eşiği train'de aynı kurallarla yeniden hesaplanır. Val'e bakıp ayar değiştirilmez.
7. Paket girince trafik ağırlıkları ön kayıttaki beş paketlik hâline döner.
8. **Yargıcın puanlayamadığı soru dışarıda kalır.** Yargıç bir yanıta bütün denemelerde bozuk çıktı verirse o soru üç katmanda da hesaba girmez ve sayısı rapora yazılır. Soruların %5'inden fazlası böyle düşerse adım durur. Sınır ADR-010'un kalibrasyon sınırıyla aynı.

8. kural aynı gün, yine hiçbir yargıç puanı yokken eklendi. İlk hâlinde 3. kural bozuk çıktıda da adımı durduruyordu, yani okunamayan tek bir yanıt bütün paketi kilitleyecekti. 4. kuralın "geçerli karar da gerekmez" cümlesi de o zaman eklendi.

`label_oracle.py` etiketleri test sorularını da içeren bölünme dosyasını açarak yazıyor. O dosya kapalı kalsın diye train ve val etiketlerini `rubric_scores.py` dolduruyor. Kural aynı: üç yanıttan en az ikisi 80 ve üstüyse katman yeterli.

## Bitti ölçütü

- Etiket dosyasında karşılaştırma puanı yokken bütün tablolar bugünkülerle bayt bayt aynı.
- Ağ kullanmayan sahte bir yargıç gerçek sayfanın bütün satırlarını puanlıyor ve zincir tablolara kadar hatasız çalışıyor. Sahte puanların sonuçları yayımlanmaz.

## Sonuç (23 Aralık)

İki ölçüt de tuttu.

- **Puan yokken:** bütün ara çıktılar ve tablolar eski kodunkilerle bayt bayt aynı. Tek fark, `policies.csv` dosyasına düşünme kipi aşamasıyla gelen sütun.
- **Sahte puanlarla:** 3.528 yanıtın hepsi puanlandı (3.320 ayrı istem). 1.500 çağrıdan sonra kesilen koşu kaldığı yerden sürdü. Tablolar, test boyutu hesabı ve güç simülasyonu 392 karşılaştırma sorusunu da saydı. Puanlar, etiketler ve tablodaki dört politikanın makrosu ayrı yazılmış bir hesapla aynı çıktı.
- **Provanın bulduğu hata:** yargıcın gerekçesinde U+2028 gibi bir satır ayırıcı geçerse koşu sürdürülemiyor ve puanlar okunamıyordu. Düzeltildi ve teste bağlandı.

Prova yargıcın doğru puanladığını göstermez. Onu D1 ve D2'nin kalibrasyonu ölçecek.

## Gerçek koşunun komutları

10. karar verildikten ve kalibrasyon geçtikten sonra. `$veri`, karara göre hazırlanan sürüm olacak.

```powershell
$veri = 'data/routebench/train_val_1750_v1_draft4_numfix2.jsonl'
$kosu = 'configs/experiments/routebench-v1-draft4-thinking-middle.yaml'
$katman = 'configs/models-thinking-middle.yaml'   # 12. karar
$eski = 'runs/oracle-labels-v1draft4-orta-katman-20261224/oracle_labels.jsonl'
$cikti = 'runs/comparison-scores'          # yeni klasör
$surum = '<judge_version>'                 # configs/judge.yaml içindeki, kalibrasyondan geçen sürüm

uv run python -m scripts.export_comparison_labeling_sheet --calibration $veri --config $kosu --models $katman --require-complete --out "$cikti/sayfa.csv" --key-out "$cikti/sayfa_key.csv"

# Anahtarı yalnızca proje sahibi girer, bkz. docs/proje-sahibi/17
uv run python -m scripts.run_comparison_judge run --sheet "$cikti/sayfa.csv" --out-root "$cikti/yargic"

uv run python -m scripts.rubric_scores --data $veri --config $kosu --models $katman --sheet "$cikti/sayfa.csv" --key "$cikti/sayfa_key.csv" --judge-dir "$cikti/yargic/$surum" --out "$cikti/puanlar.json" --labels $eski --labels-out "$cikti/oracle_labels.jsonl"
```

Yargıç ayarları kalibrasyondakiyle aynı kalmalı. Bu yüzden sayfaları `judge_version` değil `--out-root` ayırır. `budget_usd_cap` her sayfa için ayrı sayılır.

Bugünkü soru sürümü için sayfa ve anahtarı 25 Aralık'ta hazırlandı: `runs/comparison-scores-orta-katman-20261225/`. 10. karar soruları değiştirirse sayfa yeniden üretilir.

Sonra `configs/reproduce/faz1-trainval-thinking-middle.yaml` dosyasında şunlar değişir: etiket dosyasının yolu ve özeti, ana deneyin `packages` listesi (`comparison` eklenir), kayıt sayısı ve `l1_inputs check-store` komutunun yazdığı ortak özet. Tabloları `make reproduce` üretir.

### Düşünmesi kapalı B1 satırı

Bu yanıtlar yalnızca büyük modelde ve tek tekrarla toplanıyor. Bu yüzden ayrı bir sayfa ve ayrı bir yargıç koşusu gerekiyor:

```powershell
$kapali = 'configs/experiments/routebench-v1-draft4-numfix2-thinking-flip-comparison-1024.yaml'

uv run python -m scripts.export_comparison_labeling_sheet --calibration $veri --config $kapali --repeats 0 --tiers large --require-complete --out "$cikti/sayfa_kapali.csv" --key-out "$cikti/sayfa_kapali_key.csv"

uv run python -m scripts.run_comparison_judge run --sheet "$cikti/sayfa_kapali.csv" --out-root "$cikti/yargic_kapali"

uv run python -m scripts.rubric_scores --data $veri --config $kapali --sheet "$cikti/sayfa_kapali.csv" --key "$cikti/sayfa_kapali_key.csv" --judge-dir "$cikti/yargic_kapali/$surum" --repeats 1 --tiers large --out "$cikti/puanlar_kapali.json"
```

Planda iki ek gerekiyor. `tables` adımına `--flip-scores` ile bu puan dosyası, `--flip-comparison-config` ile `$kapali` verilir. `store.experiments` altında da hangi yanıtların bekleneceği yazılır:

```yaml
configs/experiments/routebench-v1-draft4-numfix2-thinking-flip.yaml:
  {repeats: 1, packages: [extraction, numeric, classification, agent]}
configs/experiments/routebench-v1-draft4-numfix2-thinking-flip-comparison-1024.yaml:
  {repeats: 1, packages: [comparison], tiers: [large]}
```
