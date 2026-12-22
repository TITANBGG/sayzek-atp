# Datasheet · TR-RouteBench v1 Taslak (`v1_draft4.jsonl`)

- **Görev:** Faz 1.2 (`TR-RouteBench v1`, `K2+K6+K3` planlama boyutu)
- **Taslak üretici model / revizyon:** `deepseek-v4.1-flash@deepseek/deepseek-v4.1-flash` (`K10`, değerlendirilen `gemma-4-31b`, `qwen3.8-flash-next`, `glm-5.3` katmanlarından farklı aile)
- **Toplam öğe / bağımsız bileşen:** `2944` öğe / `654` bileşen
- **Taslak SHA-256 (`v1_draft4.jsonl`):** `170cf5574ea9f300de6cfbc3dc479d954d49a5e74736fc8de9b1a8a14f88737f`
- **Arşivlenen önceki taslaklar:**
  - `v1_draft3.jsonl`: `26989d6196e03b58018bb5d47418aa38cf2b78c9e98ab38ebdbfbc97863350c7` *(silinmedi; Kart F sonrası, `routebench-v1-draft3-trainval-think` toplamasının veri kaynağı)*
  - `v1_draft2.jsonl`: `3b465a0739aa1eb22452dd11cc312d7b0cc02827645af9883f3afca73f07a635` *(silinmedi; `AUD-RES-07` sonrası tarihsel kayıt)*
  - `v1_draft.jsonl`: `21a291e3304a6a099b112048f492b3515f74d602bf6c42319199c8924732c725` *(silinmedi; ilk taslak tarihsel kayıt)*
- **Sayısal şablon özeti (`numeric_specs_v1.jsonl`):** `5af09c9f52412278e45bdbf500a6380625d8aaa3745d982ef5bfb98e8e2e510e`
- **Üretim maliyeti (`v1_draft4` en kısa kapsam önerileri: `41` çağrı, `82,169` girdi / `13,324` çıktı token, `deepseek-v4.1-flash`, sıcaklık `0`; `v1_draft3` ek `0` EVREN token — salt deterministik yerel biçim dönüşümü; tamamlanan önceki koşular):** `v1_draft2` seçici yenileme: ilk çalıştırma `18,847` girdi / `42,871` çıktı (`0.1057` CR) + devam `2,461` girdi / `5,081` çıktı (`0.0122` CR); `v1_draft` temel üretim `332,311` girdi / `872,429` çıktı (`2.1487` CR)
- **T03 bölünme sabitlemesi (`split_manifest_v1_draft4.json`):** `seed = 42` ile `train/val/test` = `1456 / 312 / 1176` (`49.5% / 10.6% / 40.0%`), `membership_sha256` değerleri `split_manifest_v1_draft3.json` ve `split_manifest_v1_draft2.json` ile birebir özdeş, tüm T03 `strict` kontrollerinde `0` sızıntı / `0` uyarı; `tests/unit/test_routebench_split_pin.py` (`v1_draft3`) ve `tests/unit/test_extraction_gold_v1_draft4.py` (`v1_draft4`) tarafından denetlenir.
- **Şema:** [`data/schema/route_item.schema.json`](../schema/route_item.schema.json) (`template_id` ve `source_group_id` zorunlu, Sert Kapı 4)
- **İnceleme durumu:** `draft` *(Altın cevap insan doğrulaması ve `κ ≥ 0,80` / 200 kör çift ölçümü `docs/proje-sahibi/05-faz1-veri-uretimi.md` 5.2–5.3 sonrası tamamlanır.)*

## Paket Dağılımı (K2 + K6 + K3)
| Paket | Puanlayıcı | Bileşen | Öğe (Pay) | Küme Boyutu |
| :--- | :--- | ---: | ---: | :---: |
| `extraction` | `em_f1` | 204 | 816 (27.7%) | `m=4` |
| `comparison` | `rubric` | 163 | 652 (22.1%) | `m=4` |
| `numeric` | `numeric` | 82 | 656 (22.3%) | `m=8` |
| `classification` | `label` | 123 | 492 (16.7%) | `m=4` |
| `agent` | `state_match` | 82 | 328 (11.1%) | `m=4` |

## Altın Cevap Kaynağı ve Doğrulama
- **`numeric` (`m = 8`):** Taslak üretici yalnızca parametrik problem şablonu ve formül üretir; somut sayılar ve altın cevaplar AST-kısıtlı güvenli hesaplayıcı (`safe_eval_formula`) ile kodda deterministik hesaplanır (`numeric_specs_v1.jsonl`). Binlik ayırıcısız yazılır (`PREREG.md` §2b). Hesap deterministiktir, ama formülün soruyu doğru yanıtladığı `v1_draft4`'e kadar denetlenmedi (bkz. `numfix1` değişiklik notu).
- **`extraction` (`em_f1`):** Her altın cevabın kurgusal metin içinde birebir (verbatim) geçtiği otomatik doğrulanır. `v1_draft4` itibarıyla altın cevap, soruyu yanıtlayan en kısa birebir kapsamdır (sondaki hâl/iyelik ekleri ve soruyu tekrar eden yüklemler atılır; `kaç X` sorularında sayılan ad `X` korunur).
- **`comparison` (`rubric`):** Her soru 2–6 atomik olgusal rubrik maddesi içerir; uzunluğu ödüllendiren rubrik ifadeleri otomatik reddedilir (`ADR-010`).
- **`classification` (`label`):** Kapalı Türkçe etiket kümesi doğrulamalıdır.
- **`agent` (`state_match`):** OpenAI uyumlu araç şeması ve zorunlu argüman kapsamı doğrulanır (`ADR-008`).

## Bilinen Sınırlılıklar ve Uyarılar
- **ADR-010 Yargıç–Üretici Ayrımı:** `deepseek-v4.1-flash` burada taslak soru üretici olarak kullanıldığı için `comparison` paketindeki rubriklerin insan kalibrasyon setinde (≥ 100 öğe) uzunluk yanlılığı ve uyum açısından doğrulanması zorunludur.
- **`rb1-ext-055-03` sorusu metinden yanıtlanamaz:** Metin Selin Yıldırım'ın test seçeneğini hangi tarihte onayladığını söylemiyor; altın cevap `17 Mart` imha seçeneğinin tarihidir. Uydurma bir düzeltme yerine öğe olduğu gibi bırakıldı; `v1` dondurulmadan önce yeniden yazılmalı ya da çıkarılmalıdır (`train` bölünmesinde).
- **Sayısal altın hataları (`2026-12-23`):** `v1_draft4` train+val bölümündeki `392` sayısal altının `55`'i yanlıştır. `39`'u `numfix1` sürümünde düzeltildi; `35` soru (`16` yanlış altın, `19` belirsiz soru) proje sahibinin kararını bekliyor. Test bölümündeki `33` sayısal şablon (`264` soru) denetlenmedi; dondurmadan önce model yanıtı üretilmeden ayrı bir kör denetim gerekir.
- **Dondurma Kapısı:** `data/routebench/test/` henüz dondurulmamıştır; T03 `strict` bölünmesi ve nihai `ICC_val` test boyutu kontrolü (Faz 1.1 + Faz 1.3 + Faz 1.8) sonrasında dondurulacaktır.

## Değişiklik Notu (`train_val_1768_v1_draft4` → `train_val_1768_v1_draft4_numfix1`, sayısal altın cevaplar, `2026-12-23`)
- **Kapsam:** Yalnızca train+val için ara geliştirme sürümü. `v1_draft4.jsonl`, `train_val_1768_v1_draft4.jsonl` ve test bölümü değişmedi.
- **Gerekçe:** Formülleri şablonla birlikte dil modeli yazmıştı ve soruyla karşılaştırılmamıştı. `392` sayısal soru metninden yeniden çözüldü (`scripts/numeric_gold_solutions.py`).
- **Değişen:** `39` `numeric` öğesinin yalnızca `gold_answer` alanı; diğer `1.729` satır bayt düzeyinde aynıdır. İstemler aynı kaldığı için saklanan yanıtlar yeniden kullanılır.
- **Bekleyen:** `35` soru eski altınını taşır ve kararlar (`docs/proje-sahibi/20-sayisal-altin-kararlari.md`) işlenene kadar analizlerin dışında tutulmalıdır.
- **Dosyalar:** `train_val_1768_v1_draft4_numfix1.jsonl` (SHA-256 `1c92a0954032dbb9f09144ae903c5ee4f168b191cf29b7a1d79a680ad630a484`) ve her sorunun denetim kaydı `numeric_gold_audit_v1_draft4_numfix1.jsonl` (SHA-256 `90c12c5dbb31c26ce0bcfa299b6d42c89d41b73e0e279a51d4128a61f9b7dfae`).
- **Rapor:** `docs/reports/olcumler/2026-12-23-1.3-sayisal-altin-duzeltme/README.md`

## Değişiklik Notu (`v1_draft3` → `v1_draft4`, en kısa `extraction` altın cevapları, `2026-12-10`)
- **Gerekçe:** Faz 1.3 oracle etiketlemesinde `extraction` paketindeki `80` `unsolvable` öğenin kök nedeni, altın cevapların metinden ek ve yüklemleriyle kopyalanmış olmasıydı (ör. `Emre Yalçın'a devredildi`); istem `Yalnızca cevabı yaz; cümle kurma.` dediği için modellerin doğru çıplak cevapları token F1 `< 80` alıyordu. Proje sahibi `2026-12-10` tarihinde **Seçenek 1**'i (altın cevapları düzelt; puanlayıcıyı değiştirme) seçti. Karar **hiçbir test koşusundan önce** alındı ve bölünmeden bağımsız olarak `816` `extraction` öğesinin tamamına (`test` dahil) aynı kuralla uygulandı; puanlayıcı (`em_f1`, eşik `80`) değişmedi.
- **Yöntem (`scripts/build_routebench_v1_draft4.py`):** (1) `propose`: üretici model `deepseek-v4.1-flash` (sıcaklık `0`, `20`'lik gruplar) her öğe için yalnızca soru ve eski altın cevaptan en kısa kapsam önerdi; değerlendirilen katmanların çıktıları kullanılmadı. (2) `build`: öneri yalnızca eski altın cevabın sözcük başında başlayan, istemde birebir geçen ve kesilen kalanı kesme işaretli ek ya da Türkçe hâl/iyelik/`-ki` eki olan bir parçasıysa kabul edildi (`0` red). (3) `335` önerinin tamamı elle gözden geçirildi; `20` öğede elle karar uygulandı.
- **Elle kararlar:** `3` metin düzeltmesi (yanlış altın): `rb1-ext-062-04` `30.09.2025` → `25.09.2025`, `rb1-ext-026-01` `15 Mayıs 2025` → `İlk revizyon`, `rb1-ext-147-04` `14 Mart'a kadar` → `bakım tamamlanana kadar`. `17` kapsam düzeltmesi: `kaç X` sorularında LLM'in tutarsız biçimde attığı birim adı korundu (`14` öğe, ör. `15 kişiye` → `15 kişi`; `3` öğede eski altın zaten `N X` biçiminde olduğu için değiştirilmedi), `rb1-ext-087-04` → `iptal edildi`, `rb1-ext-102-02` → `birinci revizyon`, `rb1-ext-151-03` → `ikinci ünite`.
- **Sonuç:** `332` öğede altın cevap değişti (`312` LLM kapsamı + `3` metin düzeltmesi + `17` kapsam düzeltmesi), `484` öğe aynı kaldı. `extraction` dışındaki `2.128` satır ve değişmeyen `extraction` satırları bayt düzeyinde korunmuştur; değişen satırlarda yalnızca `gold_answer` alanı farklıdır. Her kararın kaydı `extraction_gold_fixes_v1_draft4.jsonl` (`.meta.json` ile birlikte: öneri modeli revizyonu, istem şablonu SHA-256'sı, token sayıları) içindedir.
- **Toplama etkisi:** İstemler değişmediği için `v1` depo anahtarları aynıdır; `runs/store-v1` içindeki `15.912` çıktı yeniden kullanılır, yeni EVREN toplaması gerekmez. Yeniden etiketleme `configs/experiments/routebench-v1-draft4-trainval-think.yaml` ile yapılır.

## Değişiklik Notu (`v1_draft2` → `v1_draft3`, Kart F, `2026-12-07`)
- **Korunan paketler:** `extraction` (`816`), `comparison` (`652`), `numeric` (`656`) ve `agent` (`328`) toplam `2.452` öğe `v1_draft2.jsonl` içinden bayt düzeyinde birebir korunmuştur (`0` değiştirme).
- **Sınıflandırma istem biçimi düzeltmesi (`classification`, `492` öğe):** `scripts/format_classification_v1_draft3.py` ile tüm `classification` öğelerinin yalnızca `Seçenekler:` satırı deterministik olarak numaralı listeye (`Seçenekler: 1) ...  2) ...`) dönüştürüldü ve sonundaki `" veya "` bağlacı ayrıldı (ör. `rb1-cls-010-04`: `..., Onay veya Red.` → `...  4) Onay  5) Red`). `gold_answer`, `Metin:`, `template_id` ve `source_group_id` alanlarına dokunulmadı; `492/492` öğede `gold_answer` numaralı seçenekler içinde birebir doğrulanmıştır (`0` EVREN token'ı).
- **Yeniden toplanacak duman alt kümesi (`10` `classification` öğesi):** Duman koşusundaki kalan `40` öğe (`360` birincil çağrı) aynı `v1` içerik anahtarlarıyla `runs/store-v1`'de yeniden kullanılırken, istemi değişen `10` `classification` öğesi (`90` birincil çağrı; tahmin ~`41.947` ağırlıklı token) yeni anahtarlarla yeniden toplanacaktır (`docs/reports/olcumler/2026-12-07-1.2-routebench-v1-draft3/README.md`).

## Değişiklik Notu (`v1_draft` → `v1_draft2`, `AUD-RES-07`, `2026-12-06`)
- **Korunan paketler:** `extraction` (`816`), `comparison` (`652`) ve `classification` (`492`) öğeleri `v1_draft.jsonl` içinden bayt/içerik düzeyinde birebir korunmuştur (`0` değiştirme).
- **Sayısal paket onarımı (`numeric`, `82` bileşen / `656` öğe):** `validate_numeric_spec()` içine AST tabanlı değişken kullanım denetimi eklenmiş, `v1_draft`'taki kullanılmayan değişken içeren `20` bileşen (`33/246` varyant; `rb1_num_t005` easy dahil) ve belirsiz sıfır yanıtlı `rb1_num_t007`, `rb1_num_t052` bileşenleri `deepseek-v4.1-flash` (`seed=42`) ile yeniden üretilmiştir. Güncel `numeric_specs_v1.jsonl` dosyasında kullanılmayan değişken ihlali **`0/246`**'dır.
- **`gold_answer == "0"` incelemesi:**
  - *Eski `v1_draft.jsonl` (`6` öğe):* `rb1-num-052-01` aynı verim değerlerini (`0,2` vs `0,2`) kıyaslayarak bozuk `0` üretmekteydi; `rb1-num-007-08` ve `rb1-num-047-05` ise üst template'te kullanılmayan değişken/bozuk kurgu taşıyordu — tümü yeniden üretildi.
  - *Yeni `v1_draft2.jsonl` (`5` öğe — tamamı meşru):* `rb1-num-022-04`, `rb1-num-022-05` soru metninde açıkça *"yeterliyse 0 yazın"* kuralını verir (`max(0, ...)` altında kapasite yeterli); `rb1-num-047-01`, `rb1-num-047-02` konteyner sınırını aşmadığında ek navlun ücreti sormakta ve sınır altında meşru `0 TL` döndürmektedir; `rb1-num-047-04` her konteyner kapasitenin altında kaldığında ceza tutarını meşru biçimde `0 TL` hesaplamaktadır.
- **Ajan paketi onarımı (`agent`, `82` bileşen / `328` öğe):** Tüm `agent_spec.tools` tanımları OpenAI `{"type": "function", "function": {...}}` biçimine sarılmış; `initial_state == expected_final_state` olan no-op görev (`rb1-agn-045-04`) `agn-045` bileşeni yeniden üretilerek giderilmiştir (`0` no-op).

## Gizlilik ve Lisans
- Tüm kişi, kurum, yer ve kayıtlar kurgusal sentetiktir; gerçek kullanıcı verisi yok.
- Lisans: veri kümeleri `CC BY 4.0` (`data/LICENSE`), kod `Apache-2.0` (`LICENSE`).
