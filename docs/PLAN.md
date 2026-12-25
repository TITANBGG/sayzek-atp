# SAYZEK-ATP — Ana Proje Planı

**Tek gerçek kaynak:** [SAYZEK-ATP_Proje_Plani_v3.pdf](kaynak/SAYZEK-ATP_Proje_Plani_v3.pdf). *(Not: `docs/kaynak/SAYZEK-ATP_v1-v2_Denetim_Raporu.pdf` tarihsel bir v1–v2 denetim raporudur, görev kaynağı değildir; tek gerçek plan v3'tür.)*

## 1. Hedef
Türkçe sorgular ve çok adımlı ajan hatları için kaliteyi korurken maliyeti ve gecikmeyi düşüren, yerel öncelikli, OpenAI uyumlu açık kaynaklı bir LLM ağ geçidi (`SAYZEK-ATP`) ve bunu kanıtlayan tekrarlanabilir deney seti geliştirmek. Özgün üç katkı: (1) Türkçe morfolojiye duyarlı anlamsal önbellek ve **TR-CacheBench**, (2) Türkçe ve yerel küçük modellerde önbellek × yönlendirici etkileşiminin ölçülmesi, (3) adım düzeyi yönlendirmenin Türkçe ve yerel küçük modellerde yeniden değerlendirilmesi.

## 2. Araştırma Soruları ve Hipotezler
| # | Araştırma Sorusu | Yanlışlanabilir Hipotez | Temel Kanıt |
| :--- | :--- | :--- | :--- |
| **RQ1** | Türkçe sorgularda zorluk tahmini, kaliteyi koruyarak maliyeti ne kadar düşürür? | En iyi yönlendirici, "hep büyük" (B1) kalitesinin en fazla `δ_max = 3` puan altında kalarak maliyeti `≥ %40` düşürür (`δ_max` önceden sabittir). | Kalite–maliyet Pareto eğrisi, AUC farkları, paket bazında tablo |
| **RQ2** | Türkçe eklemeli morfoloji, anlamsal önbellekte yanlış isabeti nasıl etkiler? | Ham embedding eşikli önbellek olumsuzluk, kişi ve kip çiftlerinde yüksek yanlış isabet üretir; morfoloji guard bunu isabeti çok düşürmeden yarıya indirir ve B5b'ye yakın/daha iyi olur. | Kategori bazında precision–hit rate eğrisi, B5 vs B5b |
| **RQ3** | Yönlendirici, cascade ve önbellek birlikte nasıl etkileşir? | Etkiler toplanabilir değildir: önbellek kolay sorguları yuttuğu için yönlendiricinin marjinal kazancı düşer; etki tekrar oranıyla büyür. | Parametrik iş yükü üreteciyle 2×2 faktöriyel deney, etkileşim eğrisi |
| **RQ4** | Türkçe ve yerel küçük modellerde, adım düzeyi yönlendirme maliyet–başarı dengesini iyileştirir mi? | Plan-and-execute (planlama→büyük, araç çağrısı→orta, araç sonrası özet→küçük) görev başarısını koruyarak maliyeti düşürür (Ocak kapısına bağlı, keşifsel). | Görev başarı oranı, adım başı maliyet (küçük örneklem) |

## 3. Ölçülebilir Başarı Kriterleri (Plan v3)
| Alan | Metrik | Hedef | Nasıl Ölçülür |
| :--- | :--- | :--- | :--- |
| Maliyet | Hep-büyük modele göre düşüş (`$/1M` token ve GPU-sn ayrı) | `≥ %40`, iki görünümde de | Token sayaçları + GPU zaman damgaları (yardımcı modeller dahil) |
| Kalite | Hep-büyük modele göre fark (0–100 normalize skor, makro ort.) | GA üst sınırı `≤ δ_max = 3` puan | Eşleştirilmiş bootstrap (10.000), test boyutu güç analizinden (`≥ 400`) |
| Gecikme | P50 / P95 / P99 toplam süre (yükseltilen/yükseltilmeyen ayrı); SSE'de TTFT | Yükseltilmeyen P95 `≤` hep-büyük P95 | 5 tekrar, ısınma sonrası, vLLM, sabit yük (5–10 eşzamanlı) |
| Ek yük | Aşama bazında P95: normalleştirme, embedding, arama, guard, yönlendirme | Faz 0'da ölçülüp sabitlenir | Aşama zaman damgaları |
| Önbellek | Yanlış isabet (sert negatif, tek turlu) | Genel: tek yönlü %95 üst sınır `≤ %2`; kategori bazında nokta+GA | TR-CacheBench sert negatif test alt kümesi |
| Önbellek | İsabet (gerçek parafraz) | `≥ %60` | TR-CacheBench pozitif alt kümesi |
| Önbellek | Çok turlu veya araçlı isteklerde isabet | `%0` (bypass) | Entegrasyon testi |
| Önbellek | Kullanıcı A kaydının kullanıcı B'ye dönmesi | `%0` | Otomatik izolasyon testi |
| Yönlendirici | "Küçük katman yeterli mi?" ikili ayrımı AUROC | `≥ 0,80` | Oracle etiketli test kümesi |
| Ajan | Kullanıcıya dönen `tool_calls` çıktılarında şema geçerliliği | `%100` (üretilemezse OpenAI hatası + oranı raporlanır) | Şema doğrulama logu |
| Veri | Etiketleyiciler arası uyum | Cohen `κ ≥ 0,80` (sıralı etiketlerde ağırlıklı κ) | %20 bağımsız örneklem (yoksa 200 kör çift etiketleme) |
| Veri | Dev ve test arasında yakın kopya | Eşik üstü benzerlikte `0` çift | Embedding tabanlı sızıntı taraması |
| Simülatör | Offline ve online kalite farkı | GA içinde | Seçili 3 yapılandırmada online koşu |
| Tekrarlanabilirlik | Tez tablolarının yeniden üretilmesi | L1 `≤ 15 dk` (`make reproduce`); L2 GPU'da GA içinde (`make regenerate`) | Temiz makinede L1/L2 doğrulaması |
| Kod kalitesi | Çekirdek modüllerde (`gateway`, `cache`, `guard`, `router`, `cascade`, `stats/scoring`) kapsam | `≥ %85`, `mypy --strict` temiz (deney/analiz betikleri hariç) | CI raporu |

## 4. Temel Çizgiler (B0–B6) ve Ablasyon Matrisi
- **B0:** Hep en küçük model · **B1:** Hep en büyük model · **B2:** Aynı oranda rastgele · **B3a:** RouteLLM hazır eğitilmiş yönlendiriciler · **B3b:** kNN-embedding · **B4:** FrugalGPT tarzı cascade · **B5:** GPTCache tarzı tek eşikli önbellek · **B5b:** Embedding adayı + çok dilli cross-encoder/NLI doğrulayıcı · **B6:** Oracle yönlendirici (üst sınır).
- **Ablasyon (A–F):** **A** (`= B1`) · **B** (Yönlendirici) · **C** (Yönlendirici + Cascade) · **D** (Önbellek) · **D+** (Önbellek + Guard) · **E** (Önbellek + Guard + Yönlendirici + Cascade) · **F** (E + Adım düzeyi).
- **RQ3 2×2 Faktöriyel:** Önbellek+Guard `{açık, kapalı}` × Yönlendirici `{açık, kapalı}`, Cascade sabit; parametrik iş yükü üreteciyle 3 tekrar oranında.

## 5. Faz Zaman Çizelgesi ve SAYZEK Kontrol Noktaları

> **Takvim değişti (25 Aralık 2026).** Süreç 15 Ocak 2027'de bitiyor. Aşağıdaki tarihlerin yerine [25 numaralı dosyadaki](proje-sahibi/25-ocak-takvimi.md) günler geçerli.

| Faz | Tarih Aralığı | SAYZEK Teslimi | Ana Çıktı ve Kapı | Faz Dosyası |
| :--- | :--- | :--- | :--- | :--- |
| **Faz 0** | 29 Kas – 18 Ara 2026 | **1. Rapor (18 Ara 2026)** | Kapsam yazılı, katmanlar kilitli, B0/B1 `make reproduce`, RQ2 pilotu, PREREG etiketi | [faz-0.md](phases/faz-0.md) |
| **Faz 1** | 19 Ara 2026 – 26 Şub 2027 | **2. Rapor (26 Şub 2027)** | TR-RouteBench v1 dondurulur, RQ1 Pareto + GA hazır, Ocak RQ4 fizibilite kapısı (2 hf tampon) | [faz-1.md](phases/faz-1.md) |
| **Faz 2** | 27 Şub – 28 Mar 2027 | **Kış Kampı (Mart) · `v0.1`** | TR-CacheBench v1 dondurulur, RQ2 sonuçları (`≤ %2` yanlış isabet, `≥ %60` parafraz), `v0.1` | [faz-2.md](phases/faz-2.md) |
| **Faz 3** | 29 Mar – 7 May 2027 | **3. Rapor (7 May 2027)** | RQ3 2×2 tamam, ablasyon A–F, koşullu RQ4, yük/güvenlik testleri, demo, bildiri taslağı | [faz-3.md](phases/faz-3.md) |
| **Faz 4** | 8 May – 11 Haz 2027 | **Nihai Teslim (11 Haz 2027)** | Temiz makine L1/L2 doğrulaması, `v1.0`, tez ve konferans bildirisi finali | [faz-4.md](phases/faz-4.md) |

## 6. Kritik Bağımlılıklar (Sert Kapılar)
1. **ADR-004** (model sunucusu) kabul edilmeden cascade kodu yazılmaz.
2. **ADR-006** (önbellek anahtarı, uygunluk, yazma politikası, yaşam döngüsü) kabul edilmeden önbellek kodu yazılmaz.
3. **Faz 0 güç analizi** olmadan test kümesi boyutu kesinleşmez.
4. Veri şemasında **şablon ve kaynak grubu alanı** olmadan veri üretimi başlamaz.
5. **Değişmez çıktı deposu** olmadan B2–B6 koşulmaz.
6. **Bağımsız test negatiflerinin hash'i** sabitlenmeden guard kuralları yazılmaz.
7. **Test kümesi** her yapılandırma için bir kez koşulur; eşikler dev'de seçilir.
8. **Model revizyonu** değişirse yeni deney açılır, eskisinin üzerine yazılmaz.

## 7. Risk Özeti
- **Yüksek etki / yüksek olasılık:** Literatür çakışması → Faz 0 T06 matrisiyle Türkçe/yerel/etkileşim odağı; bozuk `tool_calls` → deterministik şema doğrulama + üst katmana yükseltme.
- **Yüksek etki / orta olasılık:** Kapalı ağ + yetersiz VRAM → donanıma göre 14B/32B 4-bit veya swap gecikmesi ayrı rapor; mentor alan/yayın kısıtı → alandan bağımsız çekirdek + yazılı kapsam notu; ajan adım çıkarımı tutmazsa → Ocak T09 kapısında keşifsel/orta-büyük karşılaştırmasına indirme; veri sızıntısı → T03 şablon/kaynak bölünmesi ve CI taraması.
- **Orta etki:** Gürültülü oracle (2/3 kuralı), ikinci etiketleyici yoksa 200 kör çift etiketleme, hesaplama bütçesi aşımında erken küçültme, final/mezuniyet tamponu (BERTurk, LLM-as-router, mentor paketi ilk kesilecekler), kapsam kaymasında `IDEAS.md`.
