# Kart J — `glm-5.3` ve Üç Katman EVREN Sağlık Kontrolü Raporu

## 1. Koşu Özeti ve İstek Parametreleri

- **Zaman (TSİ):** `2026-12-07T04:10:30.946498+03:00`
- **Zaman (UTC):** `2026-12-07T01:10:30.946498+00:00`
- **Amaç:** `configs/models.yaml` içindeki üç katmanın EVREN API üzerindeki erişilebilirliğini, gecikmesini ve `usage.evren.routed_model` sürüm dizelerinin Sert Kapı 8 ile uyumunu tek atımlık (yeniden denemesiz) sağlık kontrolüyle doğrulamak.
- **İstemci:** Mevcut `sayzek.gateway.upstream.UpstreamClient` ve `configs/models.yaml` (`sayzek.sim.b0_b1.load_tier_pricing`, `base_url: https://evren-llmapi.ssyz.org.tr/v1`, yeniden deneme `= 0`).
- **İstek yükü (üç katmanda özdeş):**
  - `messages`: `[{"role": "user", "content": "Merhaba"}]`
  - `max_tokens`: `16`
  - `temperature`: `0`
  - `chat_template_kwargs`: `{"enable_thinking": false}` (`large` katmanı için düşünme açıkça kapatıldı)
- **Toplam EVREN çağrısı:** `3` (katman başına `1`)
- **Toplam ağırlıklı token (`uncached_in + 0,03·cached_in + out`):** **`81.0`** (kart tavanı `≤ 2.000` sınırının `%4,05`'i)
- **Toplam kredi:** `0.0006 CR`

---

## 2. Katman Bazında Sağlık Kontrolü Sonuçları

| Katman | Model (`configs/models.yaml`) | HTTP Durum | Gecikme (ms) | Dönen `routed_model` | Sabitlenen Sürüm (`<model>@<routed_model>`) | Beklenen Sürüm | Sürüm Eşleşmesi | Girdi / Önbellekli / Çıktı | Ağırlıklı Token | Maliyet (CR) | `finish_reason` / Parmak İzi |
| :--- | :--- | :---: | ---: | :--- | :--- | :--- | :---: | :---: | ---: | ---: | :--- |
| `small` | `gemma-4-31b` | `200` | 8318.97 | `google/gemma-4-31b` | `gemma-4-31b@google/gemma-4-31b` | `gemma-4-31b@google/gemma-4-31b` | Evet | 14 / 0 / 9 | 23.0 | 0.0001 | `stop` / `vllm-0.28.0-tp2-5ac704fc` |
| `medium` | `qwen3.8-flash-next` | `200` | 583.99 | `qwen/qwen3.8-flash-next` | `qwen3.8-flash-next@qwen/qwen3.8-flash-next` | `qwen3.8-flash-next@qwen/qwen3.8-flash-next` | Evet | 15 / 0 / 11 | 26.0 | 0.0001 | `stop` / `vllm-0.31.0-tp4-ep-2dcbbedd` |
| `large` | `glm-5.3` | `200` | 826.21 | `zai/glm-5.3-fp8` | `glm-5.3@zai/glm-5.3-fp8` | `glm-5.3@zai/glm-5.3-fp8` | Evet | 16 / 0 / 16 | 32.0 | 0.0004 | `length` / `vllm-0.28.1rc1.dev580+g385dce36b-tp8-ep-1fdba6cd` |
| **Toplam** | — | **3/3 `200`** | — | — | — | — | **3/3** | **45 / 0 / 36** | **81.0** | **0.0006** | — |

---

## 3. Stage 3 ve Sert Kapı 8 Değerlendirmesi

- **`glm-5.3` (`large`) durumu:** HTTP `200` döndü (`826.21 ms`) ve `routed_model` değeri `zai/glm-5.3-fp8` geldi; sabitlenen sürüm dizesi **`glm-5.3@zai/glm-5.3-fp8`** olarak `configs/models.yaml` içindeki beklenen değerle birebir eşleşti (Sert Kapı 8 uyumlu, sürüm kayması yok).
- **Diğer katmanlar:** `small` (`gemma-4-31b@google/gemma-4-31b`) ve `medium` (`qwen3.8-flash-next@qwen/qwen3.8-flash-next`) de HTTP `200` ve beklenen sürümlerle yanıt verdi.
- **Stage 3 durumu:** Ölçüm anında `glm-5.3` üzerindeki `503`/kapasite engeli kalkmış görünmektedir; `configs/models.yaml` ve kod tabanında hiçbir değişiklik yapılmadı. Kart J kapsamı gereği Stage 3 bu kartın ardından başlatılmamıştır.

---

## 4. Raporlama

1. **Uyarılar:**
   - `small` (`gemma-4-31b`) ilk soğuk/tekli sağlık isteği `8318.97 ms` sürmüştür; `large` (`glm-5.3`) isteğinde `max_tokens: 16` verildiği için `finish_reason: "length"` ile `16` çıkış token'ında kesilmiştir.
   - Bu rapor kod, test veya yapılandırma değişikliği içermez (`docs`-only PR).
2. **Doğrulayamadıklarım:**
   - Tek atımlık sağlık kontrolü uzun süreli / çok öğeli Stage 3 yükü altında EVREN `429`/`503` oranını veya `large` katmanında `enable_thinking: true` modundaki kesilme/gecikme davranışını doğrulamaz.
3. **Test edilmeyen varsayımlar:**
   - EVREN yönlendirmesinin sağlık kontrolünden sonra Stage 3 başlatılana kadar `glm-5.3@zai/glm-5.3-fp8` revizyonunda ve erişilebilir durumda kalacağı varsayılmıştır (Stage 3 koşusunda toplayıcı her koşuda sürümü yeniden sabitleyip denetler).
