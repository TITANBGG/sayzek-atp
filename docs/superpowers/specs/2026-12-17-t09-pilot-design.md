# T09 · RQ4 fizibilite pilotunun tasarımı

17 Aralık 2026 · [Faz 1.9](../../phases/faz-1.md) · [ADR-008](../../adr/0008-agent-plan-and-execute-step-inference.md) taslak · **Eşikler ve bütçe 28 Aralık 2026'da onaylandı, `PREREG.md` §8**

20 görevlik asıl pilot ve kapsam kararı Ocak 2027'ye aittir. Eşikler ve bütçe önerileri [15 numaralı sahip görevinde](../../proje-sahibi/15-t09-pilot.md). Onaylı eşikler ve karar kuralı asıl pilot başlamadan önce yazılı olarak sabitlenmeli. Bu hazırlıkta `PREREG.md` korunur. Adım sınıflandırıcısı yalnız ölçüm içindir. Ağ geçidi saf geçişte kalır ve `agent/` kapısı açılmaz.

## 1. Örneklem ve yeniden üretim

Tek girdi `runs/release/tr-routebench-v1-draft4-trainval/items/train.jsonl`. Seçici bu dosyanın [sabit SHA-256 değerini](../../../data/t09/README.md), tüm satırların `train` olduğunu ve tekil kimlikleri denetler. `connected_component_ids` tüm 1.456 eğitim kaydında şablon ve kaynak grubu bağlarını geçişli olarak birleştirir. Ajan paketinde 160 görev, 40 bileşen var. Seçim ve bütçe hesabı val veya test üyelerini kullanmaz.

| Araç adımı | Eğitim | Eğitim oranı | Türetilebilen ve tam izden geçen | Pilot | Pilot oranı |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 | 36 | %22,50 | 26 | 5 | %25 |
| 3 | 44 | %27,50 | 21 | 5 | %25 |
| 4 | 58 | %36,25 | 17 | 7 | %35 |
| 5 | 22 | %13,75 | 4 | 3 | %15 |
| Toplam | 160 | %100 | 68 | 20 | %100 |

Kotalar eğitim oranlarından en büyük kalan yöntemiyle gelir. Eşit kalanda kısa iz önceliklidir. Her tabaka kimliğe göre sıralandıktan sonra tek bir `random.Random(42)` ile 5 → 4 → 3 → 2 sırasıyla karıştırılır. Daha önce kullanılan bileşen atlanır. Kota dolmazsa betik dosya yazmadan sonlanır. Küme, şablon ve kaynak bağlantısı olmayan 20 farklı bileşen içerir. Türetilebilirlik filtresi nedeniyle sonuçlar tüm ajan görevlerine genellenemez.

[Dondurulmuş JSONL](../../../data/t09/pilot_tasks_v1.jsonl) için SHA-256 değeri `ed60d1fa0ff2219342c22a61d6b40022b4d6aa7246fc21c54a15f5749fc158fb`. Dosyayı yenilemek yerine karşılaştırma kopyası üretmek için [veri kılavuzundaki](../../../data/t09/README.md) komutlar kullanılır.

## 2. Araçlar ve görev başarısı

- [Araç ortamı](../../../src/sayzek/sim/agent_tools.py) son durumun izlenen anahtarları için başlangıç değerlerini korur. Diğer başlangıç parametreleri son durumun parçası sayılmaz. Beklenen sonuçlar ve iz modele gönderilmez.
- Her aracın üretebildiği alanlar `_OUTPUTS` tablosundadır. Doğru çağrıda yalnız o araca ait alanlar sonuç olarak döner ve duruma işlenir. Örneğin stok sorgusu `stok_adedi` döndürür. Şube stokları istenen şubenin anahtarına göre ayrılır. Birden fazla durum güncellemesinde o adımın açık durum argümanı geçerlidir. Tarife değişecekse önceki sorgu yalnızca başlangıç tarifesini görebilir.
- Bir işlem için alan türetilemiyorsa, son durumda açıklanamayan alan kalıyorsa veya referans iz mevcut şema ve tam puan denetimini geçmiyorsa görev seçilmez. Eksik alanlar tahmin edilmez, görev elle düzeltilmez. Simülatör gerçek bir iş sistemi kurmaz. Bazı sorgularda eldeki tek doğrulanabilir çıktı kaydın kimliğidir.
- Beklenmeyen işlem veya yanlış argüman `unexpected_call`, bilinmeyen araç `unknown_tool`, şema ihlali `invalid_schema`, sınır aşımı `step_limit` üretir. Hatalı deneme durumu ilerletmez. Koşturucu, şema denetimini geçmeyen yanıtı çalıştırmadan `invalid_tool_calls` olarak sayar.
- `n` beklenen araç adımı sayısıdır. Hem LLM çağrıları hem araç denemeleri ayrı ayrı en fazla `2n` olur. Tek yanıtta birden fazla çağrı varsa sırayla işlenir. Şema hatası bölümü sonlandırır. Geçerli fakat beklenmeyen çağrıdan sonra kalan sınır içinde devam edilebilir.
- Başarı için hatasız tam iz ve son durum ayrı ayrı [`state_match_score`](../../../src/sayzek/scoring/state_match.py) ile 100 almalıdır. İlk hatadan sonra son duruma ulaşmak tek başına puan kazandırmaz. `first_step` bu ölçümde kullanılmaz.

## 3. İki düzen ve ölçüler

Aynı 20 görev birer kez çalıştırılır. Her iki düzende planlayıcı `medium`, yürütücü sırasıyla `small` ve `medium`. Yürütücünün araçsız son özet isteği de kendi katmanında kalır. Planlayıcı ve yürütücü ayrı LangGraph düğümleridir. Yerel OpenAI SDK istemcisi yalnızca `http://127.0.0.1:8000/v1` adresine bağlanır. Akış, önbellek, cascade ve otomatik tekrar kapalıdır. Her rol için sıcaklık 0,7, top_p 0,95, tohum 42000, çıkış sınırı 256. Her yanıtın revizyonu kayıtla denetlenir.

[Adım çıkarımı](../../../src/sayzek/sim/agent_steps.py) ADR-008 sırasını izler. Araç listesi doluysa son rol `tool` olsa bile araç çağrısı önceliklidir. Boş liste araç sunmaz. Başlık gönderilmez. İpucu verilirse karar dışı bir alanda tutulur. Bu akışta `query` seyrek olabilir veya hiç gözlenmeyebilir. Sınıf bazında destek karışıklık matrisinden okunmalıdır.

1. **Şema geçerliliği** her yürütücü katmanında araç sunulan LLM yanıtları üzerinden hesaplanır. Bir yanıtın bütün çağrıları geçerli ve kimlikleri tekil olmalıdır. Eksik çağrı paydaya girer. Doğru biçimli yanlış araç seçimi şema hatasından ayrı sayılır.
2. **Adım doğruluğu** iki düzende doğru insan etiketiyle eşleşen tahminlerin tüm çağrılara oranıdır. Karışıklık matrisinde satır insan etiketi, sütun tahmindir. Boş katman paydası ölçülemeyen oran anlamına gelir.
3. Her görev için tam iz puanı, hata ve çağrı sayısı ayrı tutulur. Mesajların yalnızca SHA-256 özetleri ve rolleri kaydedilir. Kör sayfada görev metninin ilk 180 karakteri dondurulmuş kaynaktan alınır. Model içeriği, otomatik tahmin, katman ve planlayıcı/yürütücü etiketi gösterilmez. İnsan aynı yapısal ipuçlarını görebildiğinden bu doğruluk başka ajan mimarilerine genellenemez.

Önerilen karar kuralı henüz onaysızdır. İki geçerlilik oranı da ≥ %90 ve adım doğruluğu ≥ %85 ise tam kapsam, yalnızca orta katman ve adım doğruluğu geçerse orta–büyük, aksi durumda keşifsel raporlama önerilir. Eksik veriyle karar verilmez.

## 4. Asıl pilotun token tahmini

Kaynak `runs/store-v1`. [Faz 1 analizinin](../../../scripts/faz1_val_analysis.py) `build_store_context` ve `record` işlevleriyle yalnızca pilotun 20 kimliği, her katmanda 0, 1 ve 2 numaralı tekrarlar okundu. Anahtarlar `configs/experiments/routebench-v1-draft4-trainval-think.yaml` ile kuruldu. Kaynak tek turlu olduğu için çok turlu geçmişin boyu henüz bilinmiyor.

| Katman | Kayıt | Girdi | Önbellekten girdi | Çıktı | Ağırlıklı toplam |
| --- | ---: | ---: | ---: | ---: | ---: |
| small | 60 | 39.915 | 25.856 | 4.336 | 19.170,68 |
| medium | 60 | 54.213 | 0 | 6.278 | 60.491 |

Her adım için bir çağrı varsayımıyla düzen başına 20 plan, 68 araç isteği ve 20 özet, toplam 108 çağrı beklenir. İki düzende 128 orta ve 88 küçük çağrı eder. Planlama için de aynı tek turlu ortalama kullanıldı. Önbellek indirimi varsaymadan ilk yaklaşım `(128 × 60.491 + 88 × 44.251) / 60 ≈ 193.949` token.

Önceki yanıtların yeniden girdi olmasını yaklaşık hesaplamak için her düzende 88 kez planlayıcı yanıtını ve `Σ n(n+1)/2 = 160` kez yürütücü yanıtını ekledik. Ek yük `(176 × 6.278 + 160 × (6.278 + 4.336)) / 60 ≈ 46.719` token. **Toplam tahmin yaklaşık 240.668 token.** Araç sonuçlarının uzunluğu, şablon ek yükü, erken bitişler ve hatalar bu hesabın dışında. Bu bir üst sınır değildir. İleri tarihli pilot için her düzen başına 250.000 ağırlıklı token tavanı önerilir. Bu bütçe onaysızdır. Hazırlığın ayrı 200.000 token sınırı yalnız duman koşusuna aittir.

## 5. Durdurma ve çalıştırma

Dosya özeti değişirse, koşu dizini varsa veya dış izleme açıksa başlama. Yerel ağ geçidinin saf geçişte, maskelemenin açık ve EVREN adresinin [model kaydıyla](../../../configs/models.yaml) aynı olduğunu doğrula. İstemci kimliği için `SAYZEK_DEMO_API_KEY` kullan. Upstream anahtarını yalnız ağ geçidi sürecinde `SAYZEK_UPSTREAM_API_KEY` üzerinden sağla. Günlük ortak kotada yer olduğunu kontrol et.

Her çağrıdan önce kodlanmış gövdenin UTF-8 bayt sayısı, 1.024 token ihtiyat payı ve çıktı sınırı toplamı kadar yer aranır. Gerçek tüketimi `compute_quota_weighted_tokens` ile güncelle. Bütçe yetersizse, kullanım verisi eksikse, HTTP hatası veya revizyon sapması oluşursa koşuyu kes. Aynı kaydın üzerine yazma. Revizyon değişirse Sert Kapı 8 uyarınca yeni deney gerekir. Tamamlanmamış koşu veya duman koşusu etiket hesabına giremez.

Kurulum ve ağsız testler aşağıdaki gibidir.

```powershell
uv sync --all-groups --extra pilot --extra t09 --frozen
uv run pytest tests/unit/test_t09_tasks.py tests/unit/test_t09_pilot.py tests/unit/test_t09_labels.py --no-cov -q
```

İlk terminalde maskeleme açıkken `uv run uvicorn sayzek.gateway.app:app --host 127.0.0.1 --port 8000` çalıştırılır. Ağ geçidi 25 Aralık'tan beri varsayılan olarak yeni orta katmanla açılıyor, pilot ise eski katmanlarla kayıtlı. Bu yüzden aynı terminalde önce `$env:SAYZEK_GATEWAY_MODELS = 'configs/models.yaml'` yazılır. Ayrı akışlar için ayrı telemetri yolları kullanılır. İkinci terminalde yalnız yerel istemci anahtarı gerekir. Aşağıdaki asıl pilot komutları **yalnız yazılı onaydan sonra** uygulanır. Her iki rol için de `medium` kullanan iki görevlik duman kipi varsayılandır.

```powershell
$ms = "runs/t09-ms-20270108"
$mm = "runs/t09-mm-20270108"
uv run python -m scripts.t09_pilot --approved-pilot --planner medium --executor small --cap 250000 --out-dir $ms
uv run python -m scripts.t09_pilot --approved-pilot --planner medium --executor medium --cap 250000 --out-dir $mm
uv run python -m scripts.export_t09_labeling_sheet $ms $mm --output "$mm/blind.csv"
```

Yalnızca doldurulmuş, tekil ve eksiksiz `data/t09/labels/pilot_v1.csv` teslim edilince **bir kez** çalıştır.

```powershell
uv run python -m scripts.score_t09_labels $ms $mm
```

Hesap iki girdi yolundan alfabetik olarak ilkine `t09_agreement_v1.json` yazar. Mevcut sonuç varsa yeniden hesaplamaz. Etiket dosyasının SHA-256 değeri de sonuçta saklanır. Sınıf eşiği kodla uygulanmaz. [Hazırlık raporu](../../reports/olcumler/2026-12-17-1.9-t09-hazirlik/README.md) yalnız bağlantı ve kayıt kontrollerini bildirir.
