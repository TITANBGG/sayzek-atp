# 4 — Faz 0 Kapanış Planı (takip için)

Bu dosya senin değil benim yapacaklarım; ilerlemeyi buradan izleyebilirsin. Faz 0 kapısı: **18 Aralık 2026**.

| # | Madde | Ne yapılacak | Neyi bekliyor | Durum |
| :--- | :--- | :--- | :--- | :--- |
| 1 | 0.1 Kapsam | Cevaplarını `docs/scope.md`'ye işle, 0.1'i kapat | Dosya 2 | [ ] |
| 2 | 0.8 Gecikme | Seçilen yolla ölç, ek yük bütçesini ADR-003 kuralıyla sabitle *(tamam: bütçe `730 ms`)* | — | [x] |
| 3 | 0.3 / 0.4 ADR'ler | Model revizyon sabitlemesini yaz; ADR-004'ü "Kabul"e hazırla; diğer ADR taslaklarını kontrol et | — (hemen) | [x] |
| 4 | 0.12 RQ2 / ADR-009 | Görev B etiketlerini içe aktar → κ → dev/test bölünmesi ve dondurma → analizörleri yalnız dev'de ayarla → test'te tek ölçüm → ADR-009 kararı *(tamam: `κ = 0,923`; ADR-009 → `lightweight_rule`)* | — | [x] |
| 5 | 0.15 Ön kayıt | Nihai `prereg-v0-<tarih>` etiketi *(tamam: `prereg-v0-2026-12-03`)* | 2, 4'ün kuralları | [x] |
| 6 | 0.16 Rapor-1 | Ölçüm sonuçlarını rapora işle, son hali *(tamam: L1 `reproduce.py` doğrulandı ve `Rapor-1` son haline getirildi)* | 5 | [x] |

## Faz 0 sonrası: Denetim
Faz 0 kapandıktan sonra `audit/faz0-gateway` branch'inde gateway ve veri hattı denetimine devam edilecek (Aşama 1 baseline tamam; Aşama 2 güvenlikten başlanacak). Plana Faz 1'in ilk görevi (`1.0`) olarak eklendi (`docs/phases/faz-1.md`).

Denetim için şimdiden not edilen şüpheler (henüz test edilmedi):
- Gömülü yedek API anahtarı (`sk-sayzek-dev-placeholder`).
- `models.yaml` dışındaki model adlarıyla günlük bütçenin atlatılması: EVREN kataloğunda 15 model var, kayıtta 3; kayıtsız modellerde maliyet 0 sayılıyor.
- Akış ortasında istemci kopmasında upstream iptali.
- Toplayıcıda ağ hataları ve 200 + bozuk JSON.
