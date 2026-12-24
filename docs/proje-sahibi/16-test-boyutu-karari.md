# 16 · Faz 1.1 için test boyutu kararı

**20 Aralık 2026 · Karar bekleniyor · 2. rapor 26 Şubat 2027**

> **Güncelleme (23 Aralık 2026):** Sayısal altınlar düzeltilince geçici öneri **3.154** test öğesine çıktı (toplam 7.885); [rapor](../reports/olcumler/2026-12-23-1.4-yeniden-hesap/README.md). Aşağıdaki metin 17 Aralık'ın 2.816 sayısına göre yazıldı. Aynı yöntemle yeni karşılıkları:
>
> - **A:** 4.941 yeni öğe (1.978'i test), 55.053 çağrı, yaklaşık 28,16 milyon ağırlıklı token, 226,6 saat (seri çalışmada yaklaşık 9,4 gün).
> - **C:** Çağrı, token ve süre değişmez. 1.176 öğede güç, ikili hesapta %48,5'ten %45,0'a, sürekli hesapta %53,9'dan %50,4'e iner.
>
> Seçenekler ve öneri değişmedi. Sayı, `comparison` etiketleri gelince yine değişecek.

> **İkinci güncelleme (23 Aralık 2026): büyütme (A) RQ1 için gerekli görünmüyor.** Simülasyona göre mevcut 1.176 soru, RQ1'in kendi ölçütüyle yaklaşık %80 güç veriyor ([rapor](../reports/olcumler/2026-12-23-1.1-test-tasarimi/README.md)). Önce [19 numaralı dosyada](19-test-boyutu-karsilastirma-karari.md) karar ver. Orada B'yi seçersen boyut 1.176'da kalır, maliyeti aşağıdaki C satırıdır ve kalite iddiası yine kurulabilir. Daha fazla güç istersen 124 hedefli soru (çoğu ajan) gücü %79'dan %87'ye çıkarıyor. Aşağıdaki %48,5 ve %53,9'luk güç değerleri küçük–büyük farkı içindir.

> **Üçüncü güncelleme (25 Aralık 2026).** Orta katman değişince 1.176 sorunun gücü %68–75'e indi ([rapor](../reports/olcumler/2026-12-24-1.4-orta-katman/README.md)). Büyütmek yerine üç yanıtın ortalamasını puanlamak %76–83 veriyor ve ek çağrı istemiyor: [21 numaralı dosyada 13. karar](21-ertelenen-kararlar.md).

**Henüz onaylanmış bir test boyutu yok.** Bu belge, proje sahibinin A, B ve C yolları arasında seçim yapmasına yardımcı olmak için hazırlandı. [17 Aralık raporundaki](../reports/olcumler/2026-12-17-1.1-test-boyutu/README.md) **2.816** sayısı, 68 `comparison` öğesi hariç tutularak 244 doğrulama öğesiyle yapılan geçici hesaptır. Bu hesaba göre mevcut 1.176 öğe %80 güç için yetersiz kalır ve 1.640 ek test öğesi gerekir.

Nihai boyut, `comparison` etiketleri eklendikten sonra bu etiketleri de kullanan `test-size` komutu yeniden çalıştırılarak belirlenecek. Puanlama ve kalibrasyon süreci [09 · Puanlama seçenekleri](09-comparison-puanlama-secenekleri.md), [10 · Kalibrasyon kılavuzu](10-comparison-kalibrasyon-kilavuzu.md) ve [ADR-010](../adr/0010-llm-judge-calibration.md) belgelerinde açıklanıyor. Gereksinim 1.176 veya altına inerse ve yeterli sayıda öğe puanlanabiliyorsa büyütmeye gerek kalmaz. [Mevcut test bölümündeki 260 karşılaştırma öğesi](09-comparison-puanlama-secenekleri.md) puanlanamazsa yalnız 916 öğe kalır. Bu durumda paket karışımını kendiliğinden değiştiremeyiz. Aşağıdaki maliyetler 2.816 için planlama senaryosudur. Veri üretimi, test koşusu ve etiketleme izni vermez.

## Seçenekler

| Seçim | İddia ve kapsam | Bugünden sonraki oracle yükü | 26 Şubat açısından |
| --- | --- | --- | --- |
| A · Büyüt | 2.816 test, toplam 7.040 öğe. %80 güç hedefini korur. | 47.448 çağrı, yaklaşık 24,27 milyon ağırlıklı token, 195,3 saat | Seri çalışmada yaklaşık 8,1 gün. Üretim, denetim ve insan doğrulaması ayrıca gerekir. |
| B · Etkiyi veya gücü yeniden değerlendir | Yalnız çevrimdışı duyarlılık hesabı yapılabilir. Mevcut ön kayıt güç hedefini düşürmeye veya marjı genişletmeye izin vermiyor. | Hesap için 0 çağrı, 0 token, 0 EVREN saati | Karar süresi TODO(ölçülecek). Test yapılacaksa A veya C bütçesi ayrıca gerekir. |
| C · 1.176 ile sınırlı raporla | §4 yedek kuralıyla eşleştirilmiş fark ve %95 güven aralığı verilir. Aşağı kalmama iddiası kurulmaz. | 10.584 çağrı, yaklaşık 5,41 milyon ağırlıklı token, 43,6 saat | Seri çalışmada yaklaşık 1,8 gün. Mevcut verinin insan doğrulaması, puanlama ve dondurma işlemleri sürer. |

**Öneri.** Nihai gereksinim yüksek kalırsa önce A için insan kaynağını doğrulayalım. 68 takvim günü içinde insan doğrulaması, T03, dondurma ve raporlama için süre ayrılamıyorsa C, ön kaydın izin verdiği yedek yoldur. 12 Şubat'a kadar analizleri bitirmek rapora 14 gün bırakır. Bu planlama önerisinde 20 Aralık'tan itibaren 54 gün vardır. A'da seri oracle süresi çıkarılınca diğer işler için yaklaşık 46, C'de 52 gün kalır. Kapasite kesintileri ve tekrar denemeler bu süreleri azaltır.

### A · Büyütme kapsamı

- %40 test payında `⌈2.816 / 0,40⌉ = 7.040`. [Mevcut taslak](../../data/routebench/DATASHEET.md) 2.944 öğe. Yeni 4.096 öğenin 1.640'ı test, 2.456'sı eğitim ve doğrulama içindir. Yalnız test eklemek payı `2.816 / 4.584 ≈ %61,4` yapar. T03'ün %40 ±3 puan koşulunu ihlal eder.
- Yeni, bağımsız şablon ve kaynak gruplarıyla ayrı sürüm oluşturulur. Eski üyelikler korunur. Altın cevaplar doğrulanır, etiketleyici uyumu ölçülür. Son sürümde T03 `strict` ve [embedding yakın kopya taraması](../reports/olcumler/2026-12-06-1.2-routebench-v1-draft2/split_audit_report.md) yeniden çalışır. Sızıntı veya ihlal varsa dondurma yapılmaz. Bileşen boyutları nedeniyle gerçek sayı yukarı yuvarlanabilir.
- Yeni üretimin ilk taslak tahmini `4.096 × (332.311 + 872.429) / 2.944 ≈ 1.676.160` ham token. Yerel `runs/routebench-v1-checkpoints` içindeki 654 dosyanın ilk ve son yazımı arası 4 sa 6 dk 21 sn. Aynı hızla yaklaşık 5,7 saat. Bu aralık ilk çağrı ve son işlem maliyetini tam kapsamaz. Düzeltme maliyeti TODO(ölçülecek).
- Mevcut 1.768 öğenin 15.912 yanıtını yeniden kullanırsak yeni eğitim ve doğrulama için 22.104 çağrı, 11,31 milyon ağırlıklı token ve 91,0 saat gerekir. Test için 25.344 çağrı, 12,97 milyon ve 104,3 saat gerekir. C'ye göre ek oracle maliyeti 18,86 milyon ve 151,8 saattir. Model revizyonu değişirse yeni deney açılır.

### B ve C · Güç ve raporlama sınırı

[Güç hesabının](../../src/sayzek/stats/power.py) normal yaklaşımı tersine çevrildiğinde 1.176 puanlanabilir öğede ikili güç yaklaşık %48,5, sürekli güç %53,9 çıkar. Hesap `Φ(3 × √(1.176 / (DEFF × V)) − z₀,₉₅)` biçimindedir. İkili ölçütte `V = 10.000 × uyuşmazlık oranı`, sürekli ölçütte `V = SD²` kullanılır. Bunlar geçici doğrulama verisine dayalı duyarlılık tahminleridir. JSON'daki `non_inferiority` alanı [boyut kısıtı verilmeden](../../src/sayzek/sim/sizing.py) üretilir. 1.176 için yeterlilik kararı vermez.

Plan v3 yalnızca B6 üst sınırı hedefin altında kalırsa, testten önce doğrulama sonuçları, gerekçe, sahip kararı ve tarihli etiketle hedef güncellemesine izin verir. [Geçici maliyet tablosunda](../reports/olcumler/2026-12-17-1.6-maliyet-v1/README.md) B6'nın B1'e göre yanıt maliyeti kazancı `1 − 0,00348079 / 0,00876520 ≈ %60,3`. Bu dört paketlik ölçüm hedef değişikliğini desteklemiyor. GPU-saniye ve beş paketli sonuç TODO(ölçülecek). **δ_max = 3, maliyet hedefi %40, güç %80 ve paket ağırlıkları korunur.**

## Tahminlerin dayanağı ve açık maliyetler

- **Oracle.** [Yayın paketindeki](12-hf-trainval-yayini.md) `runs/release/tr-routebench-v1-draft4-trainval/outputs/{train,validation}.jsonl` dosyalarında 15.912 farklı çağrı var. Girdi 5.575.839, önbellekten okunan girdi 972.864, çıktı 3.508.159 token. `(5.575.839 − 0,97 × 972.864 + 3.508.159) / 1.768 = 4.604,25` ağırlıklı token/öğe. Toplam `latency_ms` 235.816.331 ms, dokuz çağrı başına 133,38 sn. Hesapta yuvarlama son adımda yapıldı.
- **Takvim.** Koşular her saatte yapılabilir (proje sahibi kararı, 23 Aralık 2026). Tablodaki günler `seri saat / 24` ile hesaplandı. Günde 10 milyon ağırlıklı token kotasıyla yalnız oracle yükü A'da 2,43, C'de 0,54 günlük kotaya denk gelir. Bu kota başka işlerle paylaşılır. §5'teki 1.776 token/öğe pilot tavanı ölçülen ortalamanın altındadır. [5.717 onayı](08-gece-kararlari.md) önceki eğitim ve doğrulama koşusuna aittir. Test bütçesi kesinleştirilmeden koşuya başlanmaz.
- **T03.** Yerel `strict` denetimi 0 EVREN token kullanır. Tam embedding taraması için `runs/faz1.4-router-val-20261217/embedding_manifest.json` içindeki 529.874 token / 1.768 istem ve [ortalama 351,7891 ms](../reports/olcumler/2026-12-03-0.8-evren-embedding/latency_summary.md) ile tekil istek varsayımında A için yaklaşık 2,11 milyon ham token ve 41 dk, C'de 2.944 öğe yeniden taranırsa 0,88 milyon ve 17 dk öngörülür. Gerçek toplu istek süresi ve kota ağırlığı TODO(ölçülecek). Ham tahminler ağırlıklı oracle tutarlarına eklenmedi.
- **İnsan emeği.** [Altın cevap doğrulama hızı ve haftalık kapasite](05-faz1-veri-uretimi.md) TODO(ölçülecek). [Yanıt başına 45–90 sn varsayımıyla](09-comparison-puanlama-secenekleri.md) yalnız testteki `comparison` yanıtlarını elle puanlamak C'de 260 × 9 yanıt için 29–59 saat, A'da yaklaşık `2.816 × 200 / 900 × 9` yanıt için 70–141 saat sürer. Bu bir ölçüm değildir. Yeni eğitim ve doğrulama yanıtları, ikinci etiketleme ve varsa bağımsız yargıç ayrıca bütçelenir. Yargıç tokenları ve süreleri TODO(ölçülecek).

## Karar kaydı ve etiket

- [ ] comparison etiketleri eklendikten sonra test-size yeniden koşuldu ve nihai sayı kaydedildi.
- [ ] Seçilen yol, gerekçesi, süre ve bütçe kararı kaydedildi.
- [ ] Nihai §4c kaydı ve ilgili commit doğrulandı. Sahip etiket için ayrıca onay verdi.

Önerilen açıklamalı etiket `prereg-test-size-v1-YYYY-MM-DD`. Aşağıdaki PowerShell taslağında tarih onay günüyle, `COMMIT_SHA` nihai §4c'yi içeren doğrulanmış commit kimliğiyle değiştirilir. Komut çalıştırılmadı. Testten önce etiket oluşturulduktan sonra Faz 1.1 kapatılabilir.

```powershell
git tag -a prereg-test-size-v1-YYYY-MM-DD -m "Preregister the Phase 1 test size and reporting decision" COMMIT_SHA
```

## Ek · Geçici hesabın yeniden üretimi (20 Aralık 2026)

[17 Aralık boyut raporunun](../reports/olcumler/2026-12-17-1.1-test-boyutu/README.md) çıktısı bayt düzeyinde yeniden üretildi. **Geçici gereksinim 2.816 test öğesi, %40 test payıyla 7.040 toplam öğedir.** Mevcut 1.176 öğe bu hesapta yetersizdir. Nihai boyut açık kalır. Bu sürümde `test-size`, 312 doğrulama öğesinden `rubric` türündeki 68 `comparison` öğesini dışarıda bırakır. Bu geçici hesap beş paketin tamamını kapsamaz.

İlk tekrarda 244 öğe ve 52 bileşen için `ICC_val = 0,18241170149205294`, kullanılan ICC `0,25`, ortalama bileşen boyutu `4,692308`, DEFF `1,923077` bulundu. Uyuşmazlık oranı `0,213115`, eşleştirilmiş farkın standart sapması `42,5813` puandır. İkili hesap 2.816, sürekli hesap 2.396 öğe gerektirir. [PREREG](../../PREREG.md) §4c kuralları ve §1 hedefleri korunur. Hesapta test bölümü okunmadı ve API çağrısı yapılmadı.

Kod sürümü `97d8bc68c9fedd77286a09c64f39a80ef87f5af4`, puanlayıcı `v1.4`, ajan değerlendirmesi `first_step`. Depo kökünde yerel `runs/store-v1` ve yayın paketiyle çalıştırılır. Her tekrar için yeni çıktı dizini gerekir.

```powershell
uv run python scripts/faz1_val_analysis.py test-size --out-dir runs/faz1-1-1-replay-20261220
```

| Girdi veya çıktı (metinlerde LF satır sonu) | SHA-256 |
| --- | --- |
| `scripts/faz1_val_analysis.py` | `673722b8931bd1309b519f1d310d9b7f31111f9abb19e797e513d2ed65a8432b` |
| `data/routebench/train_val_1768_v1_draft4.jsonl` | `4f365674ddfd74f37f4d3b08b28a9e3a6f33c4282af48560bfb4ebe4c582a10e` |
| `data/routebench/split_manifest_v1_draft4.json` | `76197130f1b14b33fed2df13fa70bb2a8bdb577885ea7c278c77de0d1f4069fb` |
| `configs/experiments/routebench-v1-draft4-trainval-think.yaml` | `69b58155692f45f42706c084af61a11b0779eef25f87e06b92237fae500cb6c8` |
| `configs/models.yaml` | `7125896de4afa1aaa1f2fd721a515a6379c2ec0fba6312348c0c8f09b97d5dd4` |
| `runs/release/tr-routebench-v1-draft4-trainval/items/train.jsonl` | `e32a0843255edd56b85727d6cd9bd45ce0a26c15cc20f148107cd6f41f72a710` |
| `runs/release/tr-routebench-v1-draft4-trainval/items/validation.jsonl` | `808e7f503565e34bb42b70f13d8f70f932c8bade679916c1acebf017433912bf` |
| `runs/store-v1` içinden puanlamada kullanılan 488 kayıt | `27fccfdd88a436f4c284b2ead28ab0dd3c0f03b76d1d0e5823dbf831b2d5c330` |
| Çıktı `sizing_report.json` (17 ve 20 Aralık özdeş) | `7eee23e2b59cbaef66e4d30b8c5a56ea7d1ed790df430b48fbf73d4f917f7043` |

Depo özeti için yalnız puanlanan öğelerin `small` ve `large` katmanlarındaki ilk tekrarları alınır. Her kayıt `(item_id, tier, repeat_idx, response_text, tool_calls_json)` sırasındadır. SHA-256 girdisi Python 3.12 ile `json.dumps(sorted(records), ensure_ascii=False, separators=(",", ":")).encode("utf-8")` olarak üretilir.
