# Faz 3 · Tam Sistem ve Ablasyon (RQ3 + Koşullu RQ4)

- **Tarih aralığı:** 29 Mar – 7 May 2027
- **Bağlı SAYZEK teslimi:** 3. Rapor (7 May 2027)

## Amaç
Önbellek, morfoloji guard, yönlendirici ve cascade bileşenlerini tam sistemde birleştirerek RQ3 2×2 faktöriyel etkileşim deneyini, A–F ablasyon matrisini, vLLM online gecikme/yük testlerini ve (T09 kapısını geçtiyse) koşullu RQ4 adım düzeyi yönlendirme deneyini tamamlamaktır.

## Görev Tablosu
| ID | Görev | Kabul kriteri (DoD + test) | Bağımlılık | Durum |
| :--- | :--- | :--- | :--- | :--- |
| 3.1 | RQ3 2×2 faktöriyel deney (3 tekrar oranında, parametrik iş yükü üreteciyle) *(`2026-12-23` ön adım: [prova](../reports/olcumler/2026-12-23-3.1-rq3-provasi/README.md) kayıtlı tasarımın hipotezin açıklamasını sınayamadığını gösterdi. Önerilen değişiklikler [21 numaralı dosyada](../proje-sahibi/21-ertelenen-kararlar.md) sahip kararı bekliyor. `2026-12-24`: ağ geçidinde önbellek + yönlendirici birleşimi yazıldı (`tests/unit/test_gateway_routing.py`), gerçek modellerle denenmedi)* *(`2026-12-30`: prova bugünkü modellerle ve `PREREG.md` §8 not 9'un düzeniyle yinelendi, `scripts/rq3_design.py`. Önbellek yönlendirici açıkken masrafını çıkaramıyor, etkileşimin çoğu sabit bakış ücretinden geliyor. [Rapor](../reports/olcumler/2026-12-30-3.1-rq3-yeni-modeller/README.md). Kalan: gerçek parafrazlar, RQ2 eşiği, 16. karar)* | Etkileşim terimi GA ile ve tekrar oranına göre eğri olarak üretildi | 2.6, 2.10 | [ ] |
| 3.2 | Ablasyon A–F; istatistik (bootstrap 10.000, McNemar, Holm) ve 50 hatalı örnekle hata taksonomisi *(`2026-12-24` ön adım: [kod kitabı](../hata-taksonomisi.md) ve `scripts/error_taxonomy.py` hazır, eğitim bölümünde [denendi](../reports/olcumler/2026-12-24-3.2-hata-taksonomisi/README.md). Nihai 50 örnek test sonuçlarından sonra, tercihen 3. karardan sonraki puanlayıcıyla)* *(`2026-12-25`: C satırı (kural + cascade) train'de çapraz doğrulandı, puanı 0,47 artırdı [0,00; 1,20] ama "hep orta"dan pahalı. Ağ geçidine yazılmıyor. [Rapor](../reports/olcumler/2026-12-25-3.2-ablasyon-c/README.md))* | Tüm ablasyon tabloları + hata taksonomisi `make reproduce` ile üretiliyor | Faz 1, Faz 2 | [ ] |
| 3.3 | Online gecikme deneyleri (vLLM, ısınmış, 5 tekrar, 5–10 eşzamanlı, P50/P95/P99, yükseltilen/yükseltilmeyen ayrı, TTFT) *(`2026-12-24` ön adım: ölçüm aracı hazır, `scripts/load_test.py`; ısınma, tekrar ve P95 karşılaştırması protokoldeki gibi. Yalnızca sahte modelle denendi, ölçüm yok: `TODO(ölçülecek)`)* *(`2026-12-25`: kayıtlı yanıtlardan P50/P95 hesaplandı, ölçüt tutuyor ama katmanlar farklı günlerde toplandı. 5–10 eşzamanlı yük eldeki sunucularla ölçülemiyor, 14. karar bekliyor. [Rapor](../reports/olcumler/2026-12-25-3.3-kayitli-gecikme/README.md))* *(`2026-12-28`: 14. karar A. Ağ geçidi ve ölçüm aracı bugünkü modellerle [canlı denendi](../reports/olcumler/2026-12-28-3.3-canli-deneme/README.md), asıl ölçüm 9–12 Ocak'ta)* | Yükseltilmeyen P95 `≤` hep-büyük P95 doğrulandı veya fark analiz edildi | 3.2 | [ ] |
| 3.4 | Yük testi (Locust/k6, Faz 0 kriterlerine göre) ve prompt injection güvenlik senaryoları (yalnızca demo için gerekirse OTel/Langfuse) *(`2026-12-24` ön adım: otomatik yönlendirme için enjeksiyon ve kota testleri yazıldı ([tehdit modeli](../threat-model.md) T23–T26, `tests/security/test_routing_security.py`), sahte upstream ile. **Kalan:** ADR-011 kabul edilirse doğrulayıcı modele enjeksiyon testi, ajan döngüsü testi (3.5) ve yük testinin koşusu. Araç 3.3 ile ortak: `scripts/load_test.py`. Locust/k6 eklenmedi, çünkü yükseltilen istekleri ayırmak için ağ geçidinin telemetrisiyle eşleştirme gerekiyor ve eldeki `httpx` yetiyor)* | Yük testi raporu ve enjeksiyon testleri tamam | 3.3 | [ ] |
| 3.5 | RQ4 (T09 geçtiyse): LangGraph plan-and-execute, sorgu vs adım düzeyi | Görev başarı oranı ve adım başı maliyet, limitasyonlarıyla keşifsel raporlu | 1.9, 3.2 | [ ] |
| 3.6 | Tek dosyalık Streamlit demo (istek başına karar izi, Pareto grafiği) — en fazla 1 gün *(`2026-12-25`: `scripts/demo.py` hazır, val tablosuyla ve sahte modelle denendi ([kullanım](../runbooks/demo.md)). Kalan: gerçek modelle deneme ve test tablosu)* | Tek dosya çalışır demo; 1 gün bütçesi aşılmadı | 3.2 | [ ] |
| 3.7 | Hugging Face benchmark yayını (yalnızca yazılı fikri mülkiyet/yayın izni sonrası) ve gerekirse Docker Compose *(`2026-12-10` ön adım: `TR-RouteBench v1_draft4` train/val taslak paketi `scripts/build_trainval_release.py --release-label draft4` ile üretildi (draft3 paketinin yerini aldı); test bölümü hariç; yükleme proje sahibinde, [12-hf-trainval-yayini.md](../proje-sahibi/12-hf-trainval-yayini.md))* | Datasheet, lisans, sürüm ve SHA-256 doğrulanmış (izin yoksa yerel/gizli kalır) | 0.1, 2.10 | [ ] |

## Kapı (7 May 2027)
- RQ3 2×2 faktöriyel deneyi ve A–F ablasyon matrisi GA'larıyla tamamlandı.
- Online vLLM gecikme ve yük testleri raporlandı; 50 örneklik hata taksonomisi hazır.
- RQ4 (T09 kararına göre) tamamlandı ve konferans bildirisi taslağı hazır.

## Faz Sonunda Kesilecekler (Zaman Yetmezse, Sırayla)
1. Demo için OTel/Langfuse entegrasyonu (JSONL + DuckDB yeterlidir).
2. Tek dosyalık Streamlit demo (CLI/tablo çıktıları yeterliyse ertelenebilir).
3. RQ4 tam 100 görevlik koşu (T09'dan gelen 20+ genişletilmiş alt kümeyle keşifsel raporlama).
