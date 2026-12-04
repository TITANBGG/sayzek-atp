# Faz 1 · Yönlendirici ve Cascade (RQ1)

- **Tarih aralığı:** 19 Ara 2026 – 26 Şub 2027 *(2 haftalık final/mezuniyet tamponu dahil)*
- **Bağlı SAYZEK teslimi:** 2. Rapor (26 Şub 2027)

## Amaç
TR-RouteBench v1'i (oransal taban 900 soru; nihai boyut `PREREG.md` §4b `K3` ile, planlama ~2.930) üretip 2/3 oracle kuralıyla değişmez depoya kaydetmek, tek arayüzlü zorluk yönlendiricilerini (kural, embedding+LR, kNN) ve ADR-004 sonrası cascade mekanizmasını geliştirip online simülatör doğrulamasını (T02) tamamlamaktır. Ocak sonu RQ4 fizibilite kapısı (T09) ve RQ1 Pareto/GA sonuçlarıyla 2. raporu teslim etmektir.

## Görev Tablosu
| ID | Görev | Kabul kriteri (DoD + test) | Bağımlılık | Durum |
| :--- | :--- | :--- | :--- | :--- |
| 1.0 | **(Ek, `2026-12-03`)** Faz 0 gateway ve veri hattı denetimi (`audit/faz0-gateway`): güvenlik, toplayıcı hata toleransı, depo bütünlüğü, gateway dayanıklılığı, sahte upstream ile performans; bulgular → düzeltme → regresyon | Aşama 1 baseline kayıtlı (`docs/reports/audit/faz0-gateway/01-baseline.md`); her bulgu tekrarlanabilir testle kanıtlı; açık P0/P1 yok ya da gerekçeli olarak kayıtlı; final denetim raporu *(`2026-12-03`: PASS, 1 P0 + 9 P1 kapatıldı, açık P0/P1 yok; `docs/reports/audit/faz0-gateway/07-final.md`)* | Faz 0 kapısı | [x] |
| 1.1 | Güç analizi → test boyutu (`≥ 400`) ve test öncesi ön kayıt git etiketi | Test boyutu `PREREG.md`'ye işlendi ve git etiketi atıldı *(`2026-12-03`: `ICC_val` tahmincisi ve nihai boyut kuralı `PREREG.md` §4c'ye yazıldı ve kodlandı (`sim/sizing.py`); üretim §4b planlama boyutuyla (~2.930) başlayabilir. **Kalan:** 1.3 `val` oracle puanları gelince hesap + git etiketi)* | Faz 0 | [ ] |
| 1.2 | TR-RouteBench v1 (5 paket, oran 250/200/200/150/100; boyut `K3` ile ~2.930, ~654 bağımsız bileşen) + datasheet + günlük yedek | Taslak modeli katmanlardan farklı; `template_id`/`source_group_id` tam; `κ ≥ 0,80` (veya 200 kör çift) *(`2026-12-04`: `deepseek-v4.1-flash` (`K10`) ile 654 bileşen / 2.944 öğelik taslak (`data/routebench/v1_draft.jsonl`, `sha256: 21a291e3...c725`), 82 sayısal formül şablonu (`numeric_specs_v1.jsonl`), `DATASHEET.md` ve günlük sıkıştırılmış yedek (`runs/backups/routebench/2026-12-04/`) üretildi; T03 `strict` denetiminde char n-gram (`0.85`) ve EVREN `qwen3-embedding-8b` (`0.90`) dahil 5 katmanda 0 sızıntı / 0 uyarı ile geçti. **Kalan:** `05-faz1-veri-uretimi.md` 5.2–5.3 sonrası altın cevap insan doğrulaması ve `κ ≥ 0,80` / 200 kör çift ölçümü)* | 1.1 | [ ] |
| 1.3 | Oracle etiketleme (3×/katman, 2/3 kuralı, çözülemez ve monoton olmayanlar işaretli) | Tüm çıktılar değişmez Parquet deposunda; üzerine yazma koruması doğrulanmış | 1.2 | [ ] |
| 1.4 | Yönlendiriciler (`score(sorgu, bağlam) → katman dağılımı`, yetenek filtresi): kural, embedding+LR, kNN; B0–B4, B6 offline | Yetenek filtresi birim testi; yeni yönlendirici tek sınıf *(`2026-12-04`: `src/sayzek/router/` (`BaseRouter`, `CapabilityFilter`, `RuleRouter`, `EmbeddingLogisticRouter`, `KnnEmbeddingRouter`) ve `src/sayzek/sim/baselines.py` (offline B0–B4/B6, `binary_auroc`, Pareto/AUC) eklendi; birim testleri yeşil. `2026-12-04` denetim PR-C: `RuleRouter` ipuçları artık ASCII'ye katlanmış metinde aranıyor (Türkçe harfler ve `TL`/`USD` sayılıyor, `karşılaştır` içindeki sahte `kar` vuruşu yok; AUD-ENG-01), karar sınırları eşiklerle birebir (AUD-ENG-06), `B6_oracle` Pareto/AUC dışında ayrı referans (AUD-RES-03). Eşikler değişmedi; `v1_draft` (`2944` öğe) üzerinde kural yönlendiricisinin seçimi `small/medium/large` `1261/1008/675` → `810/1264/870` oldu, bu yüzden önceki B3a sayıları karşılaştırma için kullanılmaz. Sabit AUC maliyet aralığı ve makro ağırlık `TODO(karar)`. **Kalan:** 1.2/1.3 sonrası TR-RouteBench v1 `dev`/`val` Parquet çıktıları üzerinde kalibrasyon ve tam koşu)* | 1.3 | [ ] |
| 1.5 | Cascade (ADR-004 kabulünden sonra): log-olasılık/entropi, ECE, `tools` şema doğrulama, max 2 basamak, bütçe tavanı | Geçersiz `tool_calls` istemciye dönmez testi + ADR-007 tamponlu SSE testi *(`2026-12-04`: `src/sayzek/cascade/` (logprob+entropi güveni, ECE, sıcaklık kalibrasyonu, JSON Schema `tool_calls` doğrulama, `CascadeEngine` max 2 basamak + bütçe tavanı), `gateway` ADR-007 tamponlu SSE + S4 bütçe rezervasyonu ve entegrasyon testleri eklendi. **Kalan:** 1.3 sonrası dev/val üzerinde ECE/sıcaklık kalibrasyonu ve ADR-007 kabule alma)* | ADR-004, 1.4 | [ ] |
| 1.6 | Maliyet modeli v1, trafik karışımı ve fiyat oranı duyarlılık eğrisi | `$/1M token` ve iki `GPU-saniye` görünümü ayrı üretiliyor *(`estimate_tokens` ve `_estimate_untruncated_input_tokens` tahminlerini gerçek tokenizer sayılarıyla karşılaştır — Türkçe + `tools` JSON)* | 1.3, 1.4 | [ ] |
| 1.7 | **T02** Simülatör doğrulaması (seçili 3 yapılandırmada offline vs online) | Kalite farkı GA içinde raporu | 1.4, 1.5 | [ ] |
| 1.8 | **T03** Veri sızıntısı denetimi (RouteBench): 50/10/40 (±3 puan) grup bölünmesi, paket başına ≥ 25 (hedef 30) bağımsız bileşen, bileşen payı ≤ %8 + yakın kopya taraması | Bölünme bütünlük raporu (`0` sızıntı; gerçek kümede `strict` modda bileşen/pay/oran ihlali hata, pilotta uyarı) ve CI'da otomatik sızıntı testi yeşil | 1.2 | [ ] |
| 1.9 | **T09** RQ4 fizibilite kapısı (Ocak sonu): 20 görevlik pilot | Geçerli `tool_calls` + adım çıkarım doğruluğu eşiğe göre yazılı devam/keşifsel kararı (ADR-008) | 1.2, 1.5 | [ ] |
| 1.10 | **T01 (tanım)** Önbellek yaşam döngüsü kuralları ADR-006'ya yazılır; CacheBench kılavuzu ve bağımsız negatifler (`≥ %30`) hash'i | Bağımsız negatif hash'i guard ilk commit'inden önce sabitlendi | Faz 0 | [ ] |
| 1.11 | RouteBench test dondurma (SHA-256 `README.md`'de) ve RQ1 tek koşu (Pareto, AUC, GA, paket bazında, AUROC `≥ 0,80`) | Test kümesi tek kez koşuldu; 2. rapor tabloları `make reproduce` ile üretiliyor | 1.7, 1.8 | [ ] |

## Kapı (26 Şub 2027)
- RQ1 kalite–maliyet Pareto eğrisi (iki maliyet görünümünde ayrı) ve GA'lar hazır.
- TR-RouteBench v1 test kümesi donduruldu ve SHA-256 `README.md`'ye işlendi.
- RQ4 Ocak fizibilite kapısı (T09) yazılı kararı verildi.

## Faz Sonunda Kesilecekler (Zaman Yetmezse, Sırayla)
1. İsteğe bağlı ablasyon yönlendiricileri: **BERTurk** ve **LLM-as-router** (yalnızca ablasyondaydı, ilk kesilenler).
2. CacheBench taslak üretiminin bir kısmı Faz 2'nin ilk haftasına kaydırılır (ancak bağımsız test negatif hash'i kesinlikle Faz 1'de sabitlenir).
