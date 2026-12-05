# Datasheet · TR-RouteBench v1 Taslak (`v1_draft2.jsonl`)

- **Görev:** Faz 1.2 (`TR-RouteBench v1`, `K2+K6+K3` planlama boyutu)
- **Taslak üretici model / revizyon:** `deepseek-v4.1-flash@deepseek/deepseek-v4.1-flash` (`K10`, değerlendirilen `gemma-4-31b`, `qwen3.8-flash-next`, `glm-5.3` katmanlarından farklı aile)
- **Toplam öğe / bağımsız bileşen:** `2944` öğe / `654` bileşen
- **Taslak SHA-256 (`v1_draft2.jsonl`):** `3b465a0739aa1eb22452dd11cc312d7b0cc02827645af9883f3afca73f07a635`
- **Arşivlenen önceki taslak (`v1_draft.jsonl`):** `21a291e3304a6a099b112048f492b3515f74d602bf6c42319199c8924732c725` *(silinmedi; değişiklik öncesi tarihsel kayıt)*
- **Sayısal şablon özeti (`numeric_specs_v1.jsonl`):** `5af09c9f52412278e45bdbf500a6380625d8aaa3745d982ef5bfb98e8e2e510e`
- **Üretim maliyeti (seçici `v1_draft2` yenileme — tamamlanan EVREN koşuları toplamı):** ilk çalıştırma `18,847` girdi / `42,871` çıktı token (`0.1057` CR) + devam koşusu `2,461` girdi / `5,081` çıktı token (`0.0122` CR); `v1_draft` temel üretimi `332,311` girdi / `872,429` çıktı (`2.1487` CR)
- **T03 bölünme sabitlemesi (`split_manifest_v1_draft2.json`):** `seed = 42` ile `train/val/test` = `1456 / 312 / 1176` (`49.5% / 10.6% / 40.0%`), tüm 5 katmanda `0` sızıntı (EVREN `qwen3-embedding-8b` `0.90` dahil); `tests/unit/test_routebench_split_pin.py` tarafından denetlenir.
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
- **`numeric` (`m = 8`):** Taslak üretici yalnızca parametrik problem şablonu ve formül üretir; somut sayılar ve altın cevaplar AST-kısıtlı güvenli hesaplayıcı (`safe_eval_formula`) ile kodda deterministik hesaplanır (`numeric_specs_v1.jsonl`). Binlik ayırıcısız yazılır (`PREREG.md` §2b).
- **`extraction` (`em_f1`):** Her altın cevabın kurgusal metin içinde birebir (verbatim) geçtiği otomatik doğrulanır.
- **`comparison` (`rubric`):** Her soru 2–6 atomik olgusal rubrik maddesi içerir; uzunluğu ödüllendiren rubrik ifadeleri otomatik reddedilir (`ADR-010`).
- **`classification` (`label`):** Kapalı Türkçe etiket kümesi doğrulamalıdır.
- **`agent` (`state_match`):** OpenAI uyumlu araç şeması ve zorunlu argüman kapsamı doğrulanır (`ADR-008`).

## Bilinen Sınırlılıklar ve Uyarılar
- **ADR-010 Yargıç–Üretici Ayrımı:** `deepseek-v4.1-flash` burada taslak soru üretici olarak kullanıldığı için `comparison` paketindeki rubriklerin insan kalibrasyon setinde (≥ 100 öğe) uzunluk yanlılığı ve uyum açısından doğrulanması zorunludur.
- **Dondurma Kapısı:** `data/routebench/test/` henüz dondurulmamıştır; T03 `strict` bölünmesi ve nihai `ICC_val` test boyutu kontrolü (Faz 1.1 + Faz 1.3 + Faz 1.8) sonrasında dondurulacaktır.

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
