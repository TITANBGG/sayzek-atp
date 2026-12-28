# Faz 4 · Tez, Bildiri ve Nihai Doğrulama

- **Tarih aralığı:** 8 May – 11 Haz 2027
- **Bağlı SAYZEK teslimi:** Nihai Teslim (11 Haz 2027)

## Amaç
Tüm deney çıktılarının temiz bir makinede hem L1 (`make reproduce`, ≤ 15 dk) hem L2 (`make regenerate`) düzeyinde yeniden üretilebilir olduğunu kanıtlamak, `v1.0` sürümünü (dokümantasyon, ADR'ler, imaj/PyPI) yayımlamak ve tez ile konferans bildirisini nihai haline getirmektir. *(Medium yazısı ve YouTube videosu 11 Haziran sonrasına bırakılır.)*

## Görev Tablosu
| ID | Görev | Kabul kriteri (DoD + test) | Bağımlılık | Durum |
| :--- | :--- | :--- | :--- | :--- |
| 4.1 | Temiz makinede L1 ve L2 provası (`make reproduce` ≤ 15 dk bayt eşleşmesi; `make regenerate` GPU'da GA içinde) *(`2026-12-25` ön adım: GitHub'dan yeni indirilen kopya ve girdi paketiyle RQ1'in train/val tabloları 265 saniyede birebir üretildi, aynı bilgisayarda. [Kılavuz](../runbooks/yeniden-uretim.md). Kalan: test tabloları, başka biri, başka bilgisayar; L2)* | Yabancı biri README ile L1'i ≤ 15 dk'da çalıştırıp tabloları birebir üretiyor | Faz 3 | [ ] |
| 4.2 | `v1.0` sürümü (imaj + PyPI, Trivy + SBOM sürüm etiketinde), `README.md` ve tüm ADR'lerin finali | CI sürüm etiketi yeşil, tüm 10 ADR güncel ve tutarlı | 4.1 | [ ] |
| 4.3 | Tez (kapı raporları + hata taksonomisi) ve konferans bildirisi (SIU/ASYU; hedef ACL/EMNLP atölyesi) finali *(`2026-12-25` ön adım: [nihai rapor taslağı](../reports/nihai-rapor-taslak.md) train/val sonuçlarıyla yazıldı, testten gelecek yerler `TODO(ölçülecek)`; `2026-12-28`: ana sonuç bugünkü modellerin deneyi oldu, önceki deney ayrı duruyor)* | Tez ve bildiri son kontrollerden geçmiş, tüm sayılar analiz kodundan üretilmiş | 4.1, 4.2 | [ ] |

## Kapı (11 Haz 2027)
- Temiz makinede `make reproduce` ≤ 15 dakikada tüm tez tablolarını yeniden üretiyor.
- Repo `v1.0` etiketlendi, tüm ADR'ler eksiksiz.
- Tez ve bildiri final teslimi tamamlandı.

## Faz Sonunda Kesilecekler (Zaman Yetmezse, Sırayla)
1. PyPI paket yayını ve Trivy/SBOM otomasyonu (GitHub release + Docker imajı öncelikli).
2. Ek atölye/konferans biçimlendirmeleri (SIU/ASYU tek şablonla teslim).
