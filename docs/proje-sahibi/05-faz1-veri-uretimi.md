# 05 — Faz 1.2 Veri Üretimi İçin Kararlar

> **Durum (`2026-12-03`):** Faz 1.1'in kuralı yazıldı (`PREREG.md` §4c, `PR #3`). TR-RouteBench üretimine (1.2) başlamak için aşağıdaki üç şey senden bekleniyor. 5.1 tek başına üretimi başlatmaya yeter; 5.2 ve 5.3 etiket doğrulama aşamasından önce gerekli.

## Senden şunları yapmanı istiyorum

### 5.1 Taslak (soru üretici) model
Kabul kriteri, soruları üreten modelin cevaplayan katmanlardan (`gemma-4-31b`, `qwen3.8-flash-next`, `glm-5.3`) **farklı** olmasını istiyor; aksi halde model kendi ürettiği soruyu kolay bulur ve yönlendirme sonuçları şişer. EVREN'de bugün (`2026-12-03`, `/v1/models`) bulunan metin modelleri arasından:

- [x] `deepseek-v4.1-flash` — katmanlardan farklı model ailesi **(önerilen; Proje Sahibi kararı `K10`, `2026-12-03`)**
- [ ] `qwen3-vl-30b` — Qwen ailesi; `medium` katmanla aynı aile, önerilmez
- [ ] `clef` / `laya` — ne olduklarını bilmiyorum; seçersen önce kısa bir deneme yaparım
- [ ] Başka: ________________________________

### 5.2 D1 ve D2'nin yayın onayı (eski 2.5, hâlâ açık)
`κ ≥ 0,80` ölçümü için iki kişinin aynı örnekleri bağımsız etiketlemesi gerekiyor. Veri açık yayımlanacağı için (K8) onayları şart. Ayrıntı ve mesaj metni: [02-kapsam-sorulari.md](02-kapsam-sorulari.md) §2.5.

- [ ] D1 onay verdi
- [ ] D2 onay verdi

### 5.3 Etiketleme kapasitesi (eski 2.6, hâlâ açık)
~2.930 öğenin altın cevabı doğrulanacak. Sayısal pakette doğrulama koddan yapılır (`m = 8`); çıkarım, karşılaştırma, sohbet ve ajan paketlerinde insan kontrolü gerekir. Haftalık saat bilgisi olmadan takvim çıkaramıyorum. Ayrıntı: [02-kapsam-sorulari.md](02-kapsam-sorulari.md) §2.6.

- Sen: haftada ____ saat
- D1: haftada ____ saat
- D2: haftada ____ saat

> **Kit hazır (`2026-12-23`):** 200 soruluk kör kontrol dosyaları üretildi, D1 ve D2'ye göndermeni bekliyor: [22-altin-kontrol-kiti.md](22-altin-kontrol-kiti.md).
>
> **Araçlar hazır (`2026-12-04`):** `5.2` ve `5.3` yanıtlanır yanıtlanmaz 200 soruluk kör doğrulama paketi ve ADR-010 yargıç kalibrasyon formu `scripts/routebench_review.py` (`export-blind`, `score-kappa`, `export-judge-cal`) ile tek komutta üretilebilir durumdadır.
