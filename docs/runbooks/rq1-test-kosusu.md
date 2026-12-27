# RQ1 test koşusu: adım adım

> **Bu belge ne için?** Test bölümü yalnızca bir kez koşulacak. Burada o koşunun günü, sırası, komutları ve durma kuralları yazıyor. 23 Aralık 2026'da, test açılmadan yazıldı. Kuralların gerekçesi [tasarım notunda](../superpowers/specs/2026-12-23-test-run-design.md).

Zincirin tamamı 23 Aralık'ta, yeni orta katmanla da 25 Aralık'ta denendi: val soruları test yerine geçti ve aynı tablolar çıktı. Test dosyası açılmadı.

## Takvim

28 Aralık 2026'da [25 numaralı takvime](../proje-sahibi/25-ocak-takvimi.md) göre yenilendi. Teslim 15 Ocak 2027'de. Modeller aynı gün değişti (`PREREG.md` §8, 12. not). Aşağıdaki süre ve token tahminleri eski modellerle yapılmıştı, train ve val toplaması bitince yenilenecek. Geriye doğru sayınca:

| Son gün | Ne bitmiş olmalı | Kim |
| :--- | :--- | :--- |
| 31 Aralık | D1 ve D2'nin dolu dosyaları gelmiş | Sen |
| 3 Ocak | [21 numaralı dosyadaki](../proje-sahibi/21-ertelenen-kararlar.md) 1–4., 10., 11. ve 13. kararlar, [19](../proje-sahibi/19-test-boyutu-karsilastirma-karari.md) ve [16](../proje-sahibi/16-test-boyutu-karari.md), yargıç kararları ([17](../proje-sahibi/17-comparison-yargic-kararlari.md)) | Sen |
| 3 Ocak | Train ve val karşılaştırma puanları, son veri sürümü, test altınlarının denetimi (2. karar) | Ben, denetimi ayrı bir oturum |
| 4 Ocak Pazartesi | Dondurma, ön kayıt notu, etiket (1–3. adımlar) | Notu ben yazarım, onay ve etiket senden |
| 4–7 Ocak | Yanıtların toplanması (4. adım) | Ben |
| 7 Ocak Perşembe | Embedding, yargıç, RouteLLM (5. adım) | Ben, RouteLLM'i ve yargıcı sen |
| 8–9 Ocak | Açılış ve tablolar (6. adım) | Ben |
| 13–14 Ocak | Rapor | Birlikte |

Toplama, etiket konur konmaz başlar ve gece gündüz sürer. 10.584 çağrının tahmini süresi tek sırada yaklaşık 61, iki sırada 31 saat (orta katman 24 Aralık'tan beri düşünen `gemma-4-31b`). Gecikirse açılış kayar ve 9–12 Ocak'ın işleri (RQ3, RQ4, gecikme) kısalır.

## Başlamadan önce

- [ ] Bütün PR'lar birleşmiş ve CI yeşil.
- [ ] `runs/` klasörünün yedeği güncel ([24](../proje-sahibi/24-yedek.md)).
- [ ] Kararlara göre son train/val sürümü hazır ve tabloları yayımlanmış. Dosya adı değiştiyse `configs/reproduce/faz1-test.yaml` içinde de değişmiş.
- [ ] Düşünme kipi kararı katman ayarlarını değiştirdiyse iki test deneyinin ayarları da aynı şekilde değişmiş. Birim testi bunu denetliyor.
- [ ] Ağ geçidinin yönlendirici dosyası son etiketlerle yenilenmiş ve `configs/gateway.yaml` içindeki yol güncellenmiş. Etiketten sonra ayar değişirse açılış reddedilir. Komutu aşağıda.
- [ ] Ana klasörün diskinde en az 2 GB boş yer var. Koşu ayrı bir klasörde yapılacak (4. adım).

Yönlendirici dosyası, son train/val tablolarının çıktı klasöründen (`$tablo`) üretilir. Komut, tablodaki val kararlarını birebir tekrarlayamazsa dosyayı yazmaz. 1. kararda ana politika basit kural olursa iki `--finalist` seçeneğinin yerine `--policy task_type_rule` yazılır:

```powershell
$env:OPENBLAS_NUM_THREADS = '1'; $env:OMP_NUM_THREADS = '1'; $env:MKL_NUM_THREADS = '1'
$tablo = 'runs/<tabloların çıktı klasörü>'
$karar = "$tablo/decisions/finalist.json"
$ozet = (Get-FileHash $karar).Hash.ToLower()

uv run python -m scripts.export_finalist --data <son veri> --split-manifest <son bölünme dosyası> --labels <son etiketler> --release-items-dir "$tablo/inputs/items" --embeddings "$tablo/inputs/embeddings.jsonl" --embedding-manifest "$tablo/inputs/embedding_manifest.json" --finalist $karar --finalist-sha256 $ozet --config configs/experiments/routebench-v1-trainval-models-20261228.yaml --models configs/models-2026-12-28.yaml --out-dir runs/router-<sürüm>
```

## 1. Test dosyasını dondur

Yalnızca proje sahibinin yazılı izniyle. `$soru`, 2. karara göre denetlenmiş test soruları.

```powershell
$veri = 'data/routebench/train_val_1750_v1_draft4_numfix2.jsonl'   # son sürümün adı
$soru = 'runs/rq1-test/denetlenmis_sorular.jsonl'

uv run python -m scripts.frozen_test freeze --questions $soru --parent data/routebench/v1_draft4.jsonl --train-val $veri --release-items-dir runs/release/tr-routebench-v1-draft4-trainval/items --split-manifest data/routebench/split_manifest_v1_draft4.json
```

Araç kaç sorunun düştüğünü, kaçının isteminin ve kaçının altınının değiştiğini yazar. **İstemi değişen soru 0 olmalı**, aksi hâlde dur ve nedenini bul. Kendi puanlayıcısından tam puan alamayan bir altın varsa araç sorunun adını verir ve dosyayı yazmaz. Yazdığı SHA-256'yı `README.md` içindeki "Donmuş Test Kümeleri" tablosuna, TR-RouteBench satırına yaz.

## 2. Ön kayıt notunu yaz

`PREREG.md`'ye tarihli bir not eklenir. İçinde şunlar olmalı:

1. Etiketin adı, ters tırnak içinde: `prereg-rq1-2027-01-04`.
2. (PREREG §8'de yazıldı) Sınanacak iddianın sırası (1. karar) ve kabul ölçütü: B1 − politika farkının iki yönlü %95 aralığının üst sınırı en fazla 3 puan, maliyet en az %40 düşük.
3. Test boyutu ve nasıl seçildiği (19 ve 16 numaralı kararlar).
4. Train/val ve test dosyalarının özetleri, puanlayıcı sürümü, karşılaştırma maddelerinin ağırlıkları.
5. Yargıcın sağlayıcısı, sabit sürümü ve kalibrasyon sonucu.
6. Yeni modellerin yanıtlarıyla seçilen yönlendirici adayı ve yeniden eğitim kuralı: yalnızca train, ayar değişmeden.

## 3. Etiketi koy

Not birleştikten sonra, proje sahibi:

```powershell
git tag -a prereg-rq1-2027-01-04 -m "RQ1 test koşusunun ön kaydı"
git push origin prereg-rq1-2027-01-04
uv run python -m scripts.frozen_test check --tag prereg-rq1-2027-01-04
```

Son komut `may be used` yazmalı. `stays closed` yazarsa üstündeki satırlar neyin eksik olduğunu söyler. Bu etiket, 16 numaralı dosyada önerilen test boyutu etiketinin de yerini tutar.

## 4. Yanıtları topla

Etiketten sonra kod değişirse açılış reddedilir. Bu yüzden koşu, etiketin sürümünden açılan ayrı bir klasörde yapılır. Ana klasörde bir kez:

```powershell
git worktree add ..\SayzekProje-rq1 -b docs/rq1-test-sonucu prereg-rq1-2027-01-04
Set-Location ..\SayzekProje-rq1
$ana = '..\SayzekProje'
foreach ($k in 'store-v1', 'release', 'oracle-labels-modeller-20261228') {
    robocopy "$ana\runs\$k" "runs\$k" /E /R:1 /W:1 /NFL /NDL /NP
}
uv run python -m scripts.frozen_test check --tag prereg-rq1-2027-01-04
```

Sonra toplama. Bu adım puan hesaplamaz ve yazdırmaz. Aynı anda başka EVREN işi çalışmamalı.

```powershell
uv run python scripts/collect_resilient.py configs/experiments/routebench-v1-test-think.yaml --env-file "$ana\.env" --wait-for-quota-reset
uv run python scripts/collect_resilient.py configs/experiments/routebench-v1-test-large-off.yaml --env-file "$ana\.env" --tiers large --wait-for-quota-reset
```

İlki soru başına 9 yanıt toplar (1.176 soruda 10.584 çağrı, yaklaşık 6,7 milyon ağırlıklı token). İkincisi ön kaydın istediği "düşünmesi kapalı B1" satırı için soru başına tek yanıt. Kesilirse aynı komut kaldığı yerden sürer.

## 5. Puan için gerekenleri hazırla

**Embedding.** Train, val ve test istemleri tek koşuda. Vektörler koşudan koşuya çok az oynuyor, model sürümü değişirse çok oynar.

```powershell
uv run python -m scripts.embed_prompts --data $veri data/routebench/test/v1.jsonl --out-dir runs/rq1-test/embeddings --env-file "$ana\.env"
```

Koşu sırasında model sürümü değişirse betik hiçbir şey yazmadan durur.

**Yargıç.** Kalibrasyondan geçen `configs/judge.yaml` ile, [aynı komutlarla](../superpowers/specs/2026-12-23-comparison-scores-design.md). Farklar: `$veri` yerine test dosyası, `$kosu` yerine `routebench-v1-test-think.yaml`, `$kapali` yerine `routebench-v1-test-large-off.yaml`. `--labels` seçenekleri verilmez. Çıkan iki puan dosyası `runs/rq1-test/puanlar.json` ve `runs/rq1-test/puanlar_kapali.json` adını alır.

**RouteLLM.** Test istemleri de Kaggle'da puanlanır, adımlar [23 numaralı dosyadakiyle](../proje-sahibi/23-routellm-kaggle.md) aynı. Yüklenecek iki dosyayı şu komut hazırlar, içinde altın yoktur:

```powershell
uv run python scripts/routellm_scores.py export --data data/routebench/test/v1.jsonl --out-dir runs/rq1-test/routellm_kit
```

## 6. Testi aç ve tabloları üret

Önce `configs/reproduce/faz1-test.yaml` içindeki `TODO` değerlerini doldur. Aşağıdaki iki komut puan göstermez:

```powershell
uv run python scripts/reproduce.py --plan configs/reproduce/faz1-test.yaml --out-dir runs/rq1-test/ozetler
uv run python -m scripts.l1_inputs check-store --plan configs/reproduce/faz1-test.yaml
```

İlki, özeti `TODO` olan her dosyanın gerçek özetini yazar ve hiçbir adımı başlatmadan durur. İkincisi yanıt sayısını ve ortak özeti yazar. Rapor klasörünün adı elle yazılır.

Sonra, **bir kez**:

```powershell
uv run python -m scripts.frozen_test open --tag prereg-rq1-2027-01-04
uv run python scripts/reproduce.py --plan configs/reproduce/faz1-test.yaml --out-dir runs/rq1-test/tablolar
```

İlk çalıştırma "table not published" diyerek hata koduyla biter, çünkü karşılaştıracak yayımlanmış tablo henüz yok. Tablolar `runs/rq1-test/tablolar/tables` içindedir. Rapor klasörüne kopyalanıp komut yeni bir çıktı klasörüyle ikinci kez çalıştırılınca hatasız bitmeli.

`docs/reports/test-acilislari.csv` satırı ve tablolar aynı commit'e girer.

Son olarak yeni yanıtlar ana depoya eklenir. Bu komut var olan hiçbir dosyanın üstüne yazmaz:

```powershell
robocopy runs\store-v1 "$ana\runs\store-v1" /E /XC /XN /XO /R:1 /W:1 /NFL /NDL /NP
robocopy runs\rq1-test "$ana\runs\rq1-test" /E /XC /XN /XO /R:1 /W:1 /NFL /NDL /NP
```

## Durma kuralları

- **Bir adım hata verirse** açılıştan önceyse düzelt, yeniden etiketle. Açılıştan sonraysa hiçbir ayarı değiştirme, önce hatayı yaz.
- **Açılıştan sonra bir hata bulunursa** (yanlış altın, puanlayıcı hatası) düzeltme yeni bir etiket ve ikinci bir açılıştır. Raporda iki sonuç da verilir.
- **Model sürümü değişirse** toplayıcı durur (`RevisionDriftError`). Yanıtlar karıştırılmaz, yeni deney açılır.
- **Sonuç beklenenin tersi çıkarsa** olduğu gibi yayımlanır. Eşik, ağırlık ve hedef değişmez.
- **Yargıç soruların %5'inden fazlasını puanlayamazsa** puan adımı kendiliğinden durur.

## Raporda bulunması gerekenler

- Bütün politikalar, iki B1 satırı (düşünme açık ve kapalı) ve aradaki asimetri notu (`PREREG.md` §2).
- Paket bazında puanlar, çözülemeyen soruların sayısı (`packages.csv`), Pareto sınırı ve kalite–maliyet alanı (`summary.csv`).
- Fark, ön kayıtlı aralık ve yanında t aralığı (`differences.csv`).
- Açılış defteri: kaç kez, hangi etiketle.
- GPU-saniye görünümü (`cost_views.csv`), 11. karara göre.
