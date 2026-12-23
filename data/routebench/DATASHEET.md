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
- **`numeric` (`m = 8`):** Taslak üretici yalnızca parametrik problem şablonu ve formül üretir; somut sayılar ve altın cevaplar AST-kısıtlı güvenli hesaplayıcı (`safe_eval_formula`) ile kodda deterministik hesaplanır (`numeric_specs_v1.jsonl`). Binlik ayırıcısız yazılır (`PREREG.md` §2b). Hesap deterministiktir, ama formülün soruyu doğru yanıtladığı `v1_draft4`'e kadar denetlenmedi (bkz. `numfix2` değişiklik notu).
- **`extraction` (`em_f1`):** Her altın cevabın kurgusal metin içinde birebir (verbatim) geçtiği otomatik doğrulanır. `v1_draft4` itibarıyla altın cevap, soruyu yanıtlayan en kısa birebir kapsamdır (sondaki hâl/iyelik ekleri ve soruyu tekrar eden yüklemler atılır; `kaç X` sorularında sayılan ad `X` korunur).
- **`comparison` (`rubric`):** Her soru 2–6 atomik olgusal rubrik maddesi içerir; uzunluğu ödüllendiren rubrik ifadeleri otomatik reddedilir (`ADR-010`).
- **`classification` (`label`):** Kapalı Türkçe etiket kümesi doğrulamalıdır.
- **`agent` (`state_match`):** OpenAI uyumlu araç şeması ve zorunlu argüman kapsamı doğrulanır (`ADR-008`).

## Bilinen Sınırlılıklar ve Uyarılar
- **ADR-010 Yargıç–Üretici Ayrımı:** `deepseek-v4.1-flash` burada taslak soru üretici olarak kullanıldığı için `comparison` paketindeki rubriklerin insan kalibrasyon setinde (≥ 100 öğe) uzunluk yanlılığı ve uyum açısından doğrulanması zorunludur.
- **`rb1-ext-055-03` sorusu metinden yanıtlanamaz:** Metin Selin Yıldırım'ın test seçeneğini hangi tarihte onayladığını söylemiyor; altın cevap `17 Mart` imha seçeneğinin tarihidir. Uydurma bir düzeltme yerine öğe olduğu gibi bırakıldı; `v1` dondurulmadan önce yeniden yazılmalı ya da çıkarılmalıdır (`train` bölünmesinde).
- **Sayısal altın hataları (`2026-12-23`):** `v1_draft4` train+val bölümündeki `392` sayısal altının `55`'i yanlıştır. `numfix2` sürümünde `56` altın değişti, tek cevabı olmayan `18` soru çıkarıldı. Test bölümündeki `33` sayısal şablon (`264` soru) denetlenmedi; dondurmadan önce model yanıtı üretilmeden ayrı bir kör denetim gerekir.
- **Karşılaştırma maddeleri (`2026-12-23`):** Train+val'deki `392` karşılaştırma sorusunun `105`'inde doğru ve kısa bir cevap `80` puana ulaşamıyor, altınların `39`'u kusurlu. Her maddenin sınıfı ve önerilen ağırlığı `comparison_audit_v1_draft4_numfix2.jsonl` dosyasındadır, veri dosyası değişmedi. Okumayı bir yapay zekâ yaptı, insan doğrulaması bekleniyor. Test bölümündeki `260` soru denetlenmedi. Rapor: `docs/reports/olcumler/2026-12-23-1.2-altin-kontrolu/karsilastirma.md`
- **Dondurma Kapısı:** `data/routebench/test/` henüz dondurulmamıştır; T03 `strict` bölünmesi ve nihai `ICC_val` test boyutu kontrolü (Faz 1.1 + Faz 1.3 + Faz 1.8) sonrasında dondurulacaktır.

## Değişiklik Notu (`train_val_1768_v1_draft4` → `train_val_1750_v1_draft4_numfix2`, sayısal altın cevaplar, `2026-12-23`)
- **Kapsam:** Yalnızca train+val için geliştirme sürümü. `v1_draft4.jsonl`, `train_val_1768_v1_draft4.jsonl` ve test bölümü değişmedi.
- **Gerekçe:** Formülleri şablonla birlikte dil modeli yazmıştı ve soruyla karşılaştırılmamıştı. `392` sayısal soru metninden yeniden çözüldü (`scripts/numeric_gold_solutions.py`).
- **Değişen:** `56` `numeric` öğesinin yalnızca `gold_answer` alanı. `39`'u kesin hataydı; `17`'sinde cevap okumaya bağlıydı ve `docs/proje-sahibi/20-sayisal-altin-kararlari.md` dosyasındaki önerilen okuma uygulandı. İstemler aynı kaldığı için saklanan yanıtlar yeniden kullanılır.
- **Çıkarılan:** Metni düzelmeden tek cevabı olmayan `18` soru (`13` train, `5` val). Üyelik özetleri `split_manifest_v1_draft4.json` içinde hâlâ `1.768` öğeye göredir; çıkarılan öğeler denetim kaydında `excluded` durumundadır.
- **Dosyalar:** `train_val_1750_v1_draft4_numfix2.jsonl` (SHA-256 `430d76aeeb8669d5c403b13834dfe1c7c3dec6f9f2ea84fc2908f8e2ca57a13a`) ve her sorunun denetim kaydı `numeric_gold_audit_v1_draft4_numfix2.jsonl` (SHA-256 `2e3a9142eccffcaee170cfcdb28de79202ffb6d7a27548b9623f762548f5d00e`).
- **Rapor:** `docs/reports/olcumler/2026-12-23-1.3-sayisal-altin-duzeltme/README.md`
