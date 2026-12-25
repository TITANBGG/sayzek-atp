# Üç yanıtın ortalamasıyla RQ1 tabloları (val)

**Tarih:** 25 Aralık 2026. **Görev:** 1.4, [13. kararın](../../../proje-sahibi/21-ertelenen-kararlar.md) hazırlığı. Yeni model çağrısı yok, test bölümü açılmadı. Kayıtlı kural hâlâ ilk yanıtı puanlıyor; bu tablolar onun yerine geçmez.

**Sonuç:** Üç yanıtın ortalaması 239 val sorusunda hangi politikaların kalite ölçütünü geçtiğini değiştirmedi. Görev türü kuralının güven aralığı %19 daraldı, puan farkı da B1'e yaklaştı.

| Politika | B1 − politika, ilk yanıt | B1 − politika, üç yanıt | Ölçüt (üst sınır ≤ 3) | B1'e göre düşüş, ilk → üç yanıt |
| :--- | ---: | ---: | :--- | :--- |
| Görev türü kuralı | −1,14 [−5,36; 2,65] | −0,40 [−3,75; 2,70] | ikisinde de tutuyor | %94,8 → %94,7 |
| Hep orta | −1,31 [−5,48; 2,54] | −0,49 [−3,88; 2,87] | ikisinde de tutuyor | %91,5 → %91,5 |
| B3c, iki aşamalı | −0,26 [−5,19; 4,92] | 0,37 [−3,71; 4,81] | ikisinde de tutmuyor | %80,2 → %82,9 |

- **Üst sınır aşağı inmedi.** Aralık daralırken B1'in ortalaması 88,09'dan 88,66'ya çıktı, kuralınki 89,23'ten 89,06'ya indi. İki etki birbirini götürdü. 13. karardaki güç artışı benzetimden geliyor; bu tek val örneği onu ne doğruluyor ne çürütüyor.
- **Kural "hep orta"dan ucuz kalıyor:** 0,109'a karşı 0,172 CR, puan farkı −0,09 [−1,90; 1,87].

## Nasıl hesaplandı?

`scripts/rq1_table.py --three-answers`, ilk yanıt tablolarının yanına iki tablo daha yazar: [politikalar](tablolar/policies_three_answers.csv) ve [farklar](tablolar/differences_three_answers.csv). Puan da maliyet de üç yanıtın ortalamasıdır, politikaların seçtiği katmanlar aynıdır. Seçenek açıkken kayıtlı yedi CSV, [yayımlanan koşunun](../2026-12-24-1.4-orta-katman/README.md) dosyalarıyla bayt bayt aynı çıktı.

İki politika bu tablolarda yok:

- **B4, cascade:** hangi katmanda duracağı ilk yanıtın metnine bağlı. Öteki yanıtlarla puanlamak için cascade'in yeniden çalıştırılması gerekir.
- **B1, düşünmesiz:** soru başına tek yanıtı var.

## 13. kararda A seçilirse

1. `configs/reproduce/faz1-test.yaml` dosyasının `tables` adımına `--three-answers` eklenir.
2. `PREREG.md`'ye test açılmadan tarihli bir not yazılır: ana sonuç üç yanıtın ortalaması, ilk yanıt yanında verilir.

Karar gelmezse ikisi de yapılmaz ve ilk yanıt geçerli kalır.
