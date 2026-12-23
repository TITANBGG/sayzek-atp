# Faz 1.4 — Offline yönlendirici val raporu (2026-12-17)

> **Güncelleme (23 Aralık 2026):** Sayılar, yanlış sayısal altınlar içeren `v1_draft4` ile hesaplandı ve artık geçerli değil. Güncel tablo [yeniden hesap raporunda](../2026-12-23-1.4-yeniden-hesap/README.md).
>
> **Adlar (23 Aralık 2026):** `B3a` satırları bizim yönlendiricilerimizdir ve artık `B3c` ile başlar; `B3a` adı plandaki gibi hazır RouteLLM'e ayrıldı. `B2_random` yalnızca anahtar kelime kuralının katman oranını kopyalayan tek bir çekiliştir, öteki satırların rastgele karşılığı değildir. Kural bu raporda ve [maliyet raporunda](../2026-12-17-1.6-maliyet-v1/README.md) farklı eşiklerle koştuğu için `B2` de iki raporda farklıdır (83,68 ve 77,35). Her politikanın kendi rastgele karşılığı [temel çizgi raporunda](../2026-12-23-1.4-temel-cizgiler/README.md).
>
> İki aşamalı yönlendiricinin güncel sonuçları [AUROC taraması ve B3c raporunda](../2026-12-17-1.4-yonlendirici-auroc/README.md) yer alıyor.

## Kapsam ve yöntem

Bu rapor yalnızca v1_draft4 `train` ve `val` öğelerini kullanır. Güvenli split üyeliği `runs/release/tr-routebench-v1-draft4-trainval/items/train.jsonl` ve `validation.jsonl` dosyalarından alındı; 1.768 öğelik `train_val_1768_v1_draft4.jsonl` ile `item_id` üzerinden eşleştirildi. Oracle etiketleri scorer v1.4 dosyasından `item_id` ile birleştirildi. Test öğeleri okunmadı; doğrudan test-overlap denetimi yapılmadı.

Embedding tabanlı LR ve kNN için EVREN `qwen3-embedding-8b` çağrısı yalnızca bu train/val istemleri üzerinde yapıldı. API yanıtındaki `total_tokens=529.874`; embedding manifestinin tahmini üst sınırı `1.516.383` token, gece bütçe sınırı `2.000.000`. Ayrı weighted-token alanı kaydedilmedi; embedding API maliyeti doğrulanmadı. Tüm analizler yerel `runs/store-v1` ve bu embedding önbelleğiyle yürütüldü.

Önemli düzeltme: resmi v1.4 oracle `state_match` için `first_step` kullanıyor; simülatörün varsayılanı `full_trace`. Düzeltme koşusu 196 `state_match` öğesi × 3 katman × 3 tekrar için 1.764 skor override'ı üretti. Resmi etiketli 1.376 öğeyle oracle karşılaştırması 0 uyuşmazlık verdi.

RuleRouter eşikleri yalnızca train'de seçildi: `small=0.35`, `medium=0.40`, seçime giren `n=1.014` (`unsolvable` dışlandı; 324 comparison ertelendi). Val sonucu 312 öğe; 68 comparison puanlanamadığı için 244 öğe değerlendirildi. Comparison hariç tutuldu ve kalan paket ağırlıkları geçici olarak yeniden ölçeklendi. `unsolvable` dahil ana senaryo ve `unsolvable` hariç duyarlılık raporlandı.

## Val sonuçları

`B4` bu tabloda sabit `threshold=0.70`, `T=1.0` ile gösterilmiştir; kalibre edilmiş sonuç Adım 2 raporundadır. Toplam maliyet alanı model yanıt maliyetlerinin CR toplamıdır; embedding ve router çalıştırma maliyeti dahil değildir. `AUROC`, küçük katmanın yeterli olmasını ayırt etme metriğidir.

| Politika | Makro skor | Toplam yanıt maliyeti (CR) | AUROC | Paket skorları |
| :--- | ---: | ---: | ---: | :--- |
| B0_small | 77.05 | 0.027995 | — | agent 83.33; classification 76.92; extraction 95.15; numeric 51.39 |
| B1_large | 84.64 | 2.164897 | — | agent 80.56; classification 78.85; extraction 91.91; numeric 81.94 |
| B2_random | 83.68 | 1.667672 | — | agent 83.33; classification 80.77; extraction 92.52; numeric 75.00 |
| B3a_rule_router | 82.67 | 1.573962 | 0.4027 | agent 80.56; classification 80.77; extraction 91.91; numeric 73.61 |
| B3a_embedding_lr | 77.05 | 0.027995 | 0.7520 | agent 83.33; classification 76.92; extraction 95.15; numeric 51.39 |
| B3b_knn_embedding | 79.83 | 0.141983 | 0.7571 | agent 83.33; classification 76.92; extraction 95.15; numeric 61.11 |
| B4_cascade@0.70 | 79.43 | 0.390395 | — | agent 83.33; classification 76.92; extraction 95.15; numeric 59.72 |
| B6_oracle | 91.98 | 0.869420 | — | agent 97.22; classification 90.38; extraction 96.65; numeric 84.72 |

Ana senaryonun `[0,B1]` kalite-maliyet AUC'si `80.8037` (244 öğe). `unsolvable` öğeleri çıkaran duyarlılık senaryosunda `n=220` ve AUC `87.1538`.

## Karar ve sınırlılıklar

- `comparison` için puanlamayı dışarıda bırakıp kalan paket ağırlıklarını yeniden ölçeklemek veya insan/yargıç etiketleri gelene kadar global makro/AUC'yi yayımlamamak seçenekleri açık; senin kararın bekleniyor.
- `B6_oracle` referans çizgisidir; yönlendirici değildir.
- Model kayıt maliyetleri CR'dir; alan adındaki `usd` ifadesi USD dönüşümü anlamına gelmez.
- Embedding API maliyeti ve router çalışma maliyeti eklenmedi; GPU ölçümü yok.
- Test öğeleri, test etiketleri ve test sonuçları kullanılmadı. Doğrudan test-overlap kontrolü yapılmadı.

## Yeniden üretim

`uv run python scripts/faz1_val_analysis.py routing --out-dir runs/<yeni-klasör>` komutu router, calibration ve cost çıktılarının üçünü üretir. Yerel `runs/store-v1`, `runs/release/tr-routebench-v1-draft4-trainval/items/` ve `runs/faz1.4-router-val-20261217/embeddings.jsonl` önbelleği gerekir; API çağrısı yapmaz, test bölümünü okumaz ve var olan çıktı klasörünü yeniden kullanmayı reddeder. `routing` yaklaşık 10 dakika sürer. Bu raporun sayıları `runs/faz1-val-routing-20261217/` koşusunda birebir yeniden üretildi.

Detaylı JSON: `runs/faz1-val-routing-20261217/router/router_val_metrics.json`.

## İki aşamalı yönlendiricinin doğrulama sonuçları

İlk embedding LR puanlanan 244 isteğin tamamında küçük modeli seçti. Yeni yönlendirici önce küçük modelin yeterliliğini tahmin eder. Skor 0,50'nin altındaysa ikinci lojistik model orta ve büyük katmanı sıralar. İki aşamada da sınıflar dengeli ağırlıklandırıldı.

Özellik seçimi için 1.456 eğitim öğesi beş parçaya ayrıldı (`seed=42`). Aynı şablon veya kaynağa doğrudan ya da geçişli olarak bağlı öğeler birlikte tutuldu. Her turda yalnızca o turun eğitim bölümündeki küçük, orta ve büyük etiketleriyle katsayılar öğrenildi. Parça dışında kalan tahminler birleştirilerek küçük modelin yeterliliği için AUROC hesaplandı. Bu hesapta `unsolvable` negatif sınıfa dahil edildi, `comparison` ertelendi. Kural özellikleri **0,6807**, embedding **0,7476**, ikisi birlikte **0,7030** verdi. En yüksek eğitim AUROC'una sahip embedding seçeneği, doğrulama puanlanmadan önce 1.014 etiketli eğitim öğesiyle yeniden eğitildi.

| Politika | Doğrulama makro skoru | Küçük model yeterliliği AUROC | Toplam yanıt maliyeti (CR) |
| --- | ---: | ---: | ---: |
| Embedding LR | 77,05 | 0,7520 | 0,0280 |
| Embedding kNN | 79,83 | 0,7571 | 0,1420 |
| Her zaman büyük (B1) | 84,64 | — | 2,1649 |
| İki aşamalı, embedding | 86,16 | 0,7480 | 0,8865 |

Yeni yönlendirici 151 isteği küçük, 20 isteği orta, 73 isteği büyük modele gönderdi. Aynı 244 öğede B1'e göre makro skor farkı +1,52 puan, yanıt maliyeti düşüşü %59,05 oldu. Ayrım gücü kNN'nin ve 0,80 hedefinin altında kaldı. Bunlar doğrulama kümesindeki nokta tahminleridir. 68 `comparison` öğesi için etiketler bekleniyor. Maliyet yalnızca seçilen modellerin yanıtlarını kapsıyor.

Karşılaştırmayı yeniden üretmek için depo kökünde `uv run python -m scripts.faz1_router_improvement --out-dir runs/<yeni-klasör>` çalıştırılır. Betik yukarıdaki train/val girdilerini ve değişmez depoyu kullanır. `train_cv.json` seçim skorlarını, `router.json` öğrenilen katsayıları, `validation.json` paket skorlarını ve katman sayılarını içerir. İlk başarılı koşu `runs/faz1-two-stage-trainval-20261217-r2/` dizinindedir.

Windows üzerinde `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` ve `MKL_NUM_THREADS=1` ile ilk koşu 19 saniye sürdü. Tekrar koşusu 25 saniyede tamamlandı, Python işleminin tepe fiziksel belleği 700 MB oldu. Üç JSON dosyasının da SHA-256 özeti ilk koşuyla eşleşti.
