# Faz 1.4 · İki aşamalı yönlendiricinin AUROC ve maliyet sonuçları

> **Güncelleme (23 Aralık 2026):** Sayılar, yanlış sayısal altınlar içeren `v1_draft4` ile hesaplandı ve artık geçerli değil. Düzeltilmiş veride **kalite hedefi tutmuyor**; ayrıntı [yeniden hesap raporunda](../2026-12-23-1.4-yeniden-hesap/README.md).

17 Aralık 2026 · TR-RouteBench v1_draft4 · Puanlayıcı v1.4

**Doğrulamada AUROC 0,7480’den 0,7702’ye yükseldi.** Eğitimde seçilen 26 numaralı aday 0,80 hedefinin 0,0298 altında kaldı. Önceki iki aşamalı modele göre yanıt maliyeti %22,71 düştü ve makro skor 0,44 puan azaldı. Aday, önceden belirlenen seçim kuralıyla `B3c_two_stage` adıyla ana analize girdi.

## Doğrulama ve karar

| Politika | Makro skor | Yanıt maliyeti (CR) | B1'e göre düşüş | AUROC |
| --- | ---: | ---: | ---: | ---: |
| B1, hep büyük | 84,6402 | 2,164897 | — | — |
| kNN | 79,8296 | 0,141983 | %93,44 | 0,7571 |
| Önceki iki aşamalı model | 86,1635 | 0,886533 | %59,05 | 0,7480 |
| B3c, aday 26 | 85,7263 | 0,685229 | %68,35 | 0,7702 |

| Hedef | Bu doğrulamadaki sonuç | Karar |
| --- | --- | --- |
| AUROC ≥ 0,80 | 0,770236 | **Tutmadı** |
| Kalite kaybı ≤ 3 puan | B1 − B3c makro farkı −1,0862 puan. Eşleştirilmiş %95 güven aralığı [−5,2822, 2,9901] | **Tuttu** |
| Maliyet düşüşü ≥ %40 | Seçilen model yanıtlarında %68,35 | **Yanıt maliyetinde tuttu**. Yardımcı bileşenler dahil toplam henüz doğrulanamadı. |

Tasarım [40 adaylık listeyle](../../../superpowers/specs/2026-12-17-router-auroc-design.md) `4870f78` commit'inde sabitlendi. Eğitim uygulaması `e9c7d81`, doğrulama öncesi tek finalist kaydı `d7c01f8`. Listeye ekleme yapılmadı. 0,758 sınırını geçen tek aday 26 oldu. Diğer adaylar doğrulamada denenmedi. **Kümülatif doğrulama bakışı 2** (önceki 1 + bu görevde 1). Yeni modelin 244 kararı tek seferde kaydedildi. Ana tablo, duyarlılık ve maliyet hesapları aynı kararları kullandı.

312 doğrulama öğesinin 68'i `comparison` etiketi bekliyor. Kalan 244 öğeden 24'ü çözülemez. Yönlendirici 159 küçük, 34 orta, 51 büyük katman kararı verdi. Puanlanan dört paketin ağırlıkları geçici olarak yeniden ölçeklendi. Kalite aralığı 52 bağlı bileşende 10.000 eşleştirilmiş blok bootstrap tekrarıyla hesaplandı. Üst sınır marjın yalnız 0,0099 puan altında. Sonuçlar bu doğrulama kümesiyle sınırlı.

## Eğitim teşhisi

Mevcut modelin sınıf ağırlıklı lojistik kaybı L2 cezası dahil 0,693147'den başladı. Son on adımda en büyük düşüş 5 × 10⁻¹¹'in altında kaldı. 200 adımda amaç değeri beş katta da yakınsadı. İlk aşamanın katsayı normu 0,580–0,651 aralığındaydı.

| Kat | 100. adım | 200. adım | Son 10 adımdaki düşüş (× 10⁻¹¹) | L2 normu |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 0,673328179 | 0,673327991 | 2,87 | 0,5880 |
| 2 | 0,673981724 | 0,673981529 | 3,57 | 0,5798 |
| 3 | 0,671252109 | 0,671251940 | 1,24 | 0,6140 |
| 4 | 0,668446471 | 0,668446291 | 0,75 | 0,6513 |
| 5 | 0,671552085 | 0,671551876 | 5,00 | 0,6130 |

| Küçük modelin doğru tekrar sayısı | 0/3 | 1/3 | 2/3 | 3/3 |
| --- | ---: | ---: | ---: | ---: |
| Puanlanabilir eğitim öğeleri (1.132) | 270 | 13 | 17 | 832 |
| Model eğitimine uygun öğeler (1.014) | 153 | 12 | 17 | 832 |

Eğitimde 324 `comparison` öğesi ertelendi. 118 çözülemez öğe yalnızca kat dışı değerlendirmede yer aldı. Yumuşak hedef, eğitime uygun 1.014 öğenin 29'unda kesirli değer aldı. Ölçüm etiketi her durumda resmî oracle'ın `small` kararıydı. `em_f1` için 80 ve üzeri, diğer puanlanan görevlerde 100 doğru sayıldı.

## Paket bazında hata dağılımı

Her hata çifti sırasıyla **küçük model yetersizken küçük seçimi / küçük yeterliyken üst katmana çıkış** sayılarını verir. Çözülemezler ilk hata türüne girebilir. Paket bilgisi bu döküm ile makro ağırlık hesabında kullanıldı.

| Paket | Eğitim n | Eski OOF AUROC | Eski hatalar | 26 OOF AUROC | 26 hataları | Doğrulama n | 26 AUROC | 26 hataları | Çözülemez |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| agent | 160 | 0,4675 | 23 / 59 | 0,5196 | 20 / 61 | 36 | 0,7778 | 1 / 14 | 1 |
| classification | 244 | 0,4951 | 45 / 0 | 0,5367 | 41 / 6 | 52 | 0,6896 | 8 / 7 | 6 |
| extraction | 408 | 0,7518 | 40 / 1 | 0,7785 | 38 / 3 | 84 | 0,6694 | 6 / 3 | 5 |
| numeric | 320 | 0,5941 | 2 / 165 | 0,6561 | 24 / 117 | 72 | 0,6749 | 9 / 22 | 12 |

Sayısal sorularda eğitimde gereksiz yükseltme 165'ten 117'ye düştü. Küçük modelin yetersiz kaldığı hâlde seçildiği soru sayısı 2'den 24'e çıktı. Doğrulamadaki 24 yanlış küçük seçiminin 9'u ve 46 gereksiz yükseltmenin 22'si bu pakette görüldü.

## Eğitim çapraz doğrulaması

Beş kat, tohum 42. Her katın ortalama, ölçek, PCA eksenleri ve sınıf ağırlıkları yalnız o katın eğitim bölümündeki çözülebilir öğelerden öğrenildi. Şablon ve kaynak bağlantıları korundu. Kat dışında kalan tahminler birleştirilerek havuzlanmış AUROC hesaplandı. ± sütunu kat AUROC'larının ortalaması ve anakütle standart sapmasıdır. Z standartlaştırmayı, P sayısı PCA boyutunu, k / T komşu sayısı ve sıcaklığı gösterir. Eşik tüm satırlarda 0,50.

Depodan 1.132 × 3 × 3 = 10.188 puan ve maliyet çifti bir kez alındı. Ajanlar `first_step` ile puanlandı. Üç tekrarın yeterlilik etiketleri resmî etiketlerle eşleşti. Politika sonuçları ana analizdeki gibi öğenin kayıtlı tekrar indeksinden hesaplandı. B1 makro skoru 83,4466 ve toplamı 10,05764 CR idi. Tüm adaylar 80,4466 puan tabanını ve 6,03458 CR tavanını karşıladı.

| No | Hedef | Dönüşüm | L2 cezası | k / T | OOF AUROC | Kat ort. ± SS | Makro | Toplam CR |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | sert | L2 | 0,1 | — | 0,747572 | 0,7482 ± 0,0359 | 84,880 | 3,5180 |
| 2 | sert | L2 | 0,001 | — | 0,751497 | 0,7540 ± 0,0304 | 85,086 | 2,7234 |
| 3 | sert | L2 | 0,01 | — | 0,747831 | 0,7496 ± 0,0351 | 84,969 | 3,4609 |
| 4 | sert | L2 | 1 | — | 0,747448 | 0,7484 ± 0,0359 | 84,880 | 3,5197 |
| 5 | sert | L2 | 10 | — | 0,747377 | 0,7483 ± 0,0359 | 84,791 | 3,5188 |
| 6 | sert | Z | 0,001 | — | 0,755838 | 0,7567 ± 0,0239 | 84,640 | 2,5482 |
| 7 | sert | Z | 0,01 | — | 0,750195 | 0,7526 ± 0,0339 | 84,791 | 3,2738 |
| 8 | sert | Z | 0,1 | — | 0,749129 | 0,7512 ± 0,0348 | 84,969 | 3,3119 |
| 9 | sert | Z | 1 | — | 0,748625 | 0,7510 ± 0,0353 | 84,880 | 3,3866 |
| 10 | sert | P32 | 0,001 | — | 0,739581 | 0,7431 ± 0,0335 | 84,878 | 2,9773 |
| 11 | sert | P32 | 0,01 | — | 0,742640 | 0,7444 ± 0,0337 | 84,969 | 3,5231 |
| 12 | sert | P128 | 0,001 | — | 0,751489 | 0,7544 ± 0,0309 | 85,057 | 2,8449 |
| 13 | sert | P128 | 0,01 | — | 0,747851 | 0,7494 ± 0,0354 | 84,969 | 3,4606 |
| 14 | sert | P256 | 0,001 | — | 0,751818 | 0,7552 ± 0,0302 | 84,998 | 2,6453 |
| 15 | sert | P256 | 0,01 | — | 0,747860 | 0,7501 ± 0,0352 | 84,969 | 3,4609 |
| 16 | sert | L2 | 0,01 | 8 / 0,03 | 0,744001 | 0,7417 ± 0,0300 | 83,667 | 2,5632 |
| 17 | sert | L2 | 0,01 | 32 / 0,03 | 0,749162 | 0,7483 ± 0,0218 | 84,658 | 2,6654 |
| 18 | sert | L2 | 0,01 | 32 / 0,1 | 0,746723 | 0,7477 ± 0,0195 | 84,940 | 3,2745 |
| 19 | sert | L2 | 0,01 | 128 / 0,03 | 0,754090 | 0,7544 ± 0,0234 | 84,835 | 2,7846 |
| 20 | sert | L2 | 0,01 | 128 / 0,1 | 0,753195 | 0,7575 ± 0,0355 | 85,506 | 3,3693 |
| 21 | yumuşak | L2 | 0,1 | — | 0,748580 | 0,7501 ± 0,0355 | 84,880 | 3,5201 |
| 22 | yumuşak | L2 | 0,001 | — | 0,754615 | 0,7576 ± 0,0315 | 85,086 | 2,8851 |
| 23 | yumuşak | L2 | 0,01 | — | 0,749208 | 0,7513 ± 0,0350 | 84,969 | 3,4597 |
| 24 | yumuşak | L2 | 1 | — | 0,748492 | 0,7496 ± 0,0356 | 84,791 | 3,5188 |
| 25 | yumuşak | L2 | 10 | — | 0,748517 | 0,7496 ± 0,0357 | 84,791 | 3,5180 |
| 26 | yumuşak | Z | 0,001 | — | 0,760000 | 0,7608 ± 0,0256 | 84,640 | 2,7556 |
| 27 | yumuşak | Z | 0,01 | — | 0,752176 | 0,7544 ± 0,0338 | 84,880 | 3,2905 |
| 28 | yumuşak | Z | 0,1 | — | 0,750461 | 0,7529 ± 0,0346 | 84,969 | 3,4584 |
| 29 | yumuşak | Z | 1 | — | 0,749812 | 0,7523 ± 0,0349 | 84,880 | 3,5169 |
| 30 | yumuşak | P32 | 0,001 | — | 0,741471 | 0,7447 ± 0,0327 | 85,056 | 3,0749 |
| 31 | yumuşak | P32 | 0,01 | — | 0,743756 | 0,7455 ± 0,0339 | 84,969 | 3,5231 |
| 32 | yumuşak | P128 | 0,001 | — | 0,754673 | 0,7573 ± 0,0316 | 84,878 | 2,9280 |
| 33 | yumuşak | P128 | 0,01 | — | 0,749179 | 0,7507 ± 0,0349 | 84,969 | 3,4602 |
| 34 | yumuşak | P256 | 0,001 | — | 0,754898 | 0,7578 ± 0,0312 | 84,909 | 2,8883 |
| 35 | yumuşak | P256 | 0,01 | — | 0,749246 | 0,7515 ± 0,0351 | 84,969 | 3,4602 |
| 36 | yumuşak | L2 | 0,01 | 8 / 0,03 | 0,742819 | 0,7423 ± 0,0282 | 83,823 | 2,5788 |
| 37 | yumuşak | L2 | 0,01 | 32 / 0,03 | 0,750153 | 0,7499 ± 0,0207 | 84,568 | 2,6999 |
| 38 | yumuşak | L2 | 0,01 | 32 / 0,1 | 0,748359 | 0,7495 ± 0,0208 | 84,940 | 3,2864 |
| 39 | yumuşak | L2 | 0,01 | 128 / 0,03 | 0,755759 | 0,7569 ± 0,0226 | 84,656 | 2,8676 |
| 40 | yumuşak | L2 | 0,01 | 128 / 0,1 | 0,755135 | 0,7589 ± 0,0362 | 85,506 | 3,3688 |

## Ana analizle uyumluluk

`runs/faz1-val-routing-20261217/` ve `runs/auroc-routing-20261217/` altındaki dört JSON dosyası karşılaştırıldı. Önceki **2.171 sayısal alanın tamamı** ve diğer eski alanlar birebir eşleşti. Yeni satırın makro skoru, maliyeti, AUROC'u ve katman sayıları tek finalist kaydıyla aynı. Ana analizde 1.376 resmî etiketin tamamı depodaki çıktılarla tutarlıydı.

24 çözülemez öğeyi çıkaran duyarlılık senaryosunda 220 öğe için AUROC 0,8069, makro skor 92,64 ve maliyet 0,3768 CR oldu. Hedef kararı, çözülemezleri içeren 244 öğelik ana senaryoya dayanır.

Ana raporun `results` dizisine hem ana senaryoda hem de çözülemezleri dışlayan duyarlılık senaryosunda `B3c_two_stage` eklendi. 1.6 tablosunda aynı kararlara ait çağrılar, trafik ağırlıkları ve B1 referansı kullanılır. İki aşamalı yönlendirici önceki Pareto ve AUC hesabının dışında ayrı bir karşılaştırma satırıdır. Böylece aynı politika kümesinin AUC'si zaman içinde izlenebilir.

Önceki JSON tüketicilerinin kullandığı `B3a_rule_router` ve `B3a_embedding_lr` anahtarlarının ortak `B3a` öneki korundu. İki satırı tam adları ayırt ediyor. Öneklerden birini değiştirmek geçmiş raporların anahtarlarını değiştirirdi. *(23 Aralık 2026: `B3a` adı plandaki RouteLLM'e ayrıldı; yeni koşularda bu iki satır `B3c_rule_router` ve `B3c_embedding_lr` adını taşıyor. Eski çıktı dosyaları değişmedi.)*

## Faz 1.6 maliyet görünümü

Kayıtlı model fiyatlarıyla trafik karışımındaki ortalama yanıt maliyeti B3c için 0,00272336 CR/öğe, B1 için 0,00876520 CR/öğe oldu. Paket ağırlıklı düşüş %68,93. Yukarıdaki %68,35 değeri, 244 öğenin doğrudan toplamından gelir. B3c için trafik karışımında ortalama 443,25 token/öğe ve 6,1441 CR/milyon token hesaplandı.

| Büyük/küçük birim fiyat oranı | B3c CR/öğe | B1 CR/öğe | Düşüş |
| ---: | ---: | ---: | ---: |
| 1 | 0,00032960 | 0,00066771 | %50,64 |
| 5 | 0,00112638 | 0,00333856 | %66,26 |
| 14 | 0,00291914 | 0,00934798 | %68,77 |
| 25 | 0,00511028 | 0,01669282 | %69,39 |

## Yeniden üretim

Depo kökünde PowerShell kullanılır. Kaynaklar `train_val_1768_v1_draft4.jsonl`, sürümün sabit üyelik listeleri, v1.4 oracle etiketleri, `runs/store-v1` ve `runs/faz1.4-router-val-20261217/` altındaki embedding önbelleğidir. Sayısal kütüphanelerin iş parçacıklarını sabitlemek için aşağıdaki üç değişken kullanıldı.

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
uv run python -m scripts.faz1_router_auroc --out-dir runs/auroc-train-repro
uv run python -m scripts.faz1_router_improvement --out-dir runs/auroc-legacy-repro
uv run python scripts/faz1_val_analysis.py routing --two-stage-replay runs/auroc-finalist-20261217/finalist.json --out-dir runs/auroc-routing-repro
uv run python scripts/compare_router_reports.py runs/faz1-val-routing-20261217 runs/auroc-routing-repro
```

Çıktı klasörleri her komutta yeni olmalı. Eğitim teşhisi ve arama sonuçları bu çalışmada `runs/auroc-train-20261217/` altına yazıldı. Tek doğrulama bakışı için kullanılan komut `uv run python -m scripts.faz1_router_auroc --validate --out-dir runs/auroc-finalist-20261217` idi. Yukarıdaki yeniden üretim akışı mevcut karar dosyasını kullanır. Dosyanın SHA-256 özeti `f4d31989330027bfa11a9c0794f24b3ba89b535b2e74f383eccfb9109f608ed6`. `routing` doğrudan çalıştırıldığında sabitlenmiş adayı eğitimden kurar.

Eski betiğin teknik tekrarında `router.json`, `train_cv.json` ve `validation.json` dosyalarının SHA-256 özetleri `runs/faz1-two-stage-trainval-20261217-r2/` ile aynı çıktı. İlk ve son dosyanın özetleri aşağıdadır.

| Dosya | SHA-256 |
| --- | --- |
| `router.json` | `2dbe2615dd44cebc8e064f56856aa50efa8f47ec62241e59e590a0fab2de5f3d` |
| `validation.json` | `83a14d59c8edb4b5b54b3c6971962b7884a1a52d24dd7d9ef502dd6f96ea3dd4` |

### Kalite aralığını kayıtlı kararlardan hesaplama

Her puan, ait olduğu paketin geçici makro ağırlığının gözlenen öğe payına oranıyla çarpıldı. Bu sabit çarpanlar sayesinde farkların ortalaması makro farka eşit olur. Yeniden örnekleme birimi şablon ve kaynak bağlantılı bileşendir. Aşağıdaki kod depo kökünde `uv run python` ile çalışır.

```python
import json
import logging
from collections import Counter
from pathlib import Path

from scripts.faz1_val_analysis import load_trainval_items, read_jsonl
from sayzek.sim.cost import PREREG_TRAFFIC_WEIGHTS, restrict_weights
from sayzek.sim.splits import connected_component_ids
from sayzek.stats.tests import paired_bootstrap_ci

path = Path("runs/auroc-finalist-20261217/finalist.json")
choices = json.loads(path.read_text(encoding="utf-8"))["decisions"]
_, val = load_trainval_items(
    Path("data/routebench/train_val_1768_v1_draft4.jsonl"),
    Path("runs/release/tr-routebench-v1-draft4-trainval/items"),
    Path("data/routebench/split_manifest_v1_draft4.json"),
)
oracle = Path("runs/oracle-labels-v1draft4-scorer14-20261210/oracle_labels.jsonl")
scores = {r["item_id"]: r["repeat_scores_by_tier"] for r in read_jsonl(oracle)
          if r["item_id"] in choices}
groups = connected_component_ids(val)
items = [it for it in val if it.item_id in choices]
counts = Counter(it.package for it in items)
weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, counts)
scale = {p: len(items) * w / counts[p] for p, w in weights.items()}

def values(baseline: bool) -> list[float]:
    return [
        scale[it.package] * scores[it.item_id]["large" if baseline else choices[it.item_id][0]][it.repeat_idx]
        for it in items
    ]

logging.basicConfig(level=logging.INFO)
logging.info("%s", paired_bootstrap_ci(
    values(True), values(False), seed=42, n_resamples=10_000,
    cluster_ids=[str(groups[it.item_id]) for it in items],
))
```

## Proje sahibinin kararları

- `comparison` için insan değerlendirmesi veya bağımsız yargıç seçimi ve bütçesi.
- Etiketler gelene kadar dört paketle yeniden ölçeklenen makro skorun ve AUC'nin yayınlanması ya da bekletilmesi.

## Uyarılar

- AUROC hedefi tutmadı. Kalite aralığının üst sınırı 3 puanlık marja yakın.
- Küçük pilotta bileşen sayısı, en büyük bileşen payı ve bölünme oranları için dokuz uyarı alındı. Sıkı RouteBench denetiminde ihlal ve uyarı sayısı sıfır.
- Bir bilinen denetim testi beklenen başarısızlık durumunda. Zemberek 57 kullanım dışı API uyarısı verdi. Betik tip kontrolünde mypy, `sayzek.cli` bölümünün kullanılmadığını bildirdi.

## Doğrulayamadıklarım

Embedding ve yönlendirici maliyeti dahil uçtan uca tasarruf, GPU-saniye ve bağımsız test başarısı. Bu görevde EVREN tüketimi sıfır token. Test kümesi model seçimi ve puanlama dışında tutuldu.

## Test edilmeyen varsayımlar

Dört paketle yapılan geçici hesaplamanın `comparison` etiketleri eklendiğinde de geçerli kalacağı sınanmadı.
