# Datasheet · TR-RouteBench v1 Taslak (`v1_draft.jsonl`)

- **Görev:** Faz 1.2 (`TR-RouteBench v1`, `K2+K6+K3` planlama boyutu)
- **Taslak üretici model / revizyon:** `deepseek-v4.1-flash@deepseek/deepseek-v4.1-flash` (`K10`, değerlendirilen `gemma-4-31b`, `qwen3.8-flash-next`, `glm-5.3` katmanlarından farklı aile)
- **Toplam öğe / bağımsız bileşen:** `2944` öğe / `654` bileşen
- **Taslak SHA-256 (`v1_draft.jsonl`):** `21a291e3304a6a099b112048f492b3515f74d602bf6c42319199c8924732c725`
- **Sayısal şablon özeti (`numeric_specs_v1.jsonl`):** `ef19f3c8b21f0374cd56abb26087144ee39f57f0c71cde5992f655344216e5e7`
- **Üretim maliyeti (taslak koşusu):** `332,311` girdi / `872,429` çıktı token (`2.1487` CR)
- **T03 bölünme sabitlemesi (`split_manifest_v1_draft.json`):** `seed = 42` ile `train/val/test` = `1456 / 312 / 1176`; her bölünmenin sıralı `item_id` listesinin SHA-256'sı sabitlendi. `tests/unit/test_routebench_split_pin.py` bir öğe bölünmeler arasında yer değiştirirse başarısız olur (Faz 1.8).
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

## Gizlilik ve Lisans
- Tüm kişi, kurum, yer ve kayıtlar kurgusal sentetiktir; gerçek kullanıcı verisi yok.
- Lisans: veri kümeleri `CC BY 4.0` (`data/LICENSE`), kod `Apache-2.0` (`LICENSE`).
