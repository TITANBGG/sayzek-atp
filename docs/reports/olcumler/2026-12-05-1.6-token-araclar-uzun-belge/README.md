# Faz 1.6 — Araç Şemalı ve Uzun Belgeli İsteklerde Token Tahmini (`2026-12-05`)

`2026-12-04` pilot ölçümünün (`../2026-12-04-1.6-token-tahmini/`) açık bıraktığı iki durumu ölçer: `tools` JSON'u taşıyan istekler ve uzun belgeli istemler.

## Veri ve Yöntem
- **Öğeler:** `data/routebench/v1_draft.jsonl`, T03 bölünmesi (`seed 42`) içinde yalnızca **`train`**; `val` ve `test` öğeleri gönderilmedi.
  - Araç şemalı 40 `agent` öğesi: istek uzunluğuna göre sıralanıp eşit aralıklarla seçildi (en kısa ve en uzun dahil).
  - En uzun 40 `comparison` öğesi.
- **İstek:** Toplayıcının gövdesiyle birebir (`build_effective_request_body`, `configs/experiments/pilot-b0-b1.yaml`, katman `extra_body` dahil; `large`'da `enable_thinking: true`). Yalnız `max_tokens = 1` yapıldı ve `logprobs` istenmedi; ikisi de prompt token sayısını etkilemez.
- **Ölçüm:** Her öğe üç katmana birer kez (`240` istek), EVREN `usage.prompt_tokens`. Toplam **`187.658`** prompt token harcandı (günlük kotanın ~%1,9'u).
- **Komut:** `uv run python scripts/measure_token_estimate.py --out tests/fixtures/tools_long_prompt_token_counts.json`. Dosyada yalnızca sayılar var (öğe kimliği, paket, katman, revizyon, `messages` ve `tools` JSON karakter sayısı, tahmin, ölçülen token); metin yok. Betik kaldığı yerden devam eder: ilk koşu EVREN `503 model_capacity_exhausted` ile yarıda kaldı.
- **Tahminci:** `sayzek.tokens.estimate_request_input_tokens` = `ceil((messages JSON + tools JSON karakter) / 2) + 16`.

## Sonuç (ölçülen / tahmin; `> 1` = tahmin eksik saydı)
| Paket | Katman | n | İstek karakteri | Ölçülen token | Eksik sayılan | En kötü oran | Medyan oran |
| :--- | :--- | ---: | :---: | :---: | :---: | :---: | :---: |
| `agent` (araçlı) | `small` | 40 | `1.552–3.457` | `453–1.040` | 0 | `0,635` | `0,547` |
| `agent` (araçlı) | `medium` | 40 | `1.552–3.457` | `679–1.292` | 0 | **`0,899`** | `0,769` |
| `agent` (araçlı) | `large` | 40 | `1.552–3.457` | `532–1.179` | 0 | `0,729` | `0,631` |
| `comparison` (uzun) | `small` | 40 | `2.345–2.928` | `656–844` | 0 | `0,682` | `0,572` |
| `comparison` (uzun) | `medium` | 40 | `2.345–2.928` | `677–864` | 0 | `0,697` | `0,609` |
| `comparison` (uzun) | `large` | 40 | `2.345–2.928` | `785–987` | 0 | `0,733` | `0,682` |

Karakter başına token (en düşük / medyan): `small` `2,90 / 3,52`, `medium` `2,18 / 2,84`, `large` `2,69 / 2,97`.

## Karar ve Etkisi
- Tahminci **değiştirilmedi**: 240 ölçümün hiçbirinde eksik saymadı. Pilotla birlikte 540 (öğe, katman) çiftinde en kötü oran `0,899`.
- En dar marj araç şemalı isteklerde `medium` katmanda (`qwen3.8-flash-next`): JSON şemaları düz Türkçe metinden daha fazla token tutuyor (karakter başına `2,18`'e kadar). Tahminci 2 karakter/token varsaydığı için hâlâ üstte kalıyor, ama pay ~%10.
- Regresyon testi: `tests/unit/test_token_estimate.py::test_request_estimate_never_undercounts_tools_and_long_documents`.

## Sınırlar
- Veri kümesindeki en uzun istem `3.029` karakter; daha uzun belgeler (ör. 10.000+ karakter) **ölçülmedi**: `TODO(ölçülecek)`.
- Araç şemaları RouteBench taslağındaki `agent_spec.tools` ile sınırlı; çok sayıda veya derin iç içe şema ölçülmedi.
- Katman revizyonları ölçüm anındaki `configs/models.yaml` değerleridir; revizyon değişirse ölçüm tekrarlanmalı (Sert Kapı 8).
