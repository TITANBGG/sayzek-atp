# 09a — Karar 4 Ek Notu: `comparison` Rubriklerinde Ayrıntı Ödülü Etkisi (`Kart N`)

> **İlişki:** [09 — `comparison` Paketi Puanlama Seçenekleri](09-comparison-puanlama-secenekleri.md) (PR `#47`) için ek teknik nottur (`#47` dalına dokunmadan ayrı ek belge olarak hazırlanmıştır). Dayanak: [Kart N Ayrıntı Ödülü Raporu](../reports/olcumler/2026-12-07-comparison-rubrik-ayrinti-odulu/README.md).

---

## 1. Bulgunun Özeti

- Kart M tarafından `train + val` (`392` öğe) içinde bayraklanan `56` öğe soru metnine göre tek tek sınıflandırıldığında **`23` öğede (`%41,1`, ağırlıkla `easy` sorularda `18/23`)** rubriğin sorunun istemediği ayrıntıları (elenen seçenek değerleri, istenmeyen `Kaynak N` teyitleri, sorulmayan farklar) puanladığı (**B sınıfı — ayrıntı ödülü**) tespit edilmiştir; `1` öğede ise doğrudan çelişki (`rb1-cmp-050-03`, **A sınıfı**) vardır.
- Duman verisinde `large` (`glm-5.3`) yanıtları `small`'a (`gemma-4-31b`) göre **`2,53×` daha uzun** (`798,0` vs `315,3` karakter) çıkmıştır. B-benzeri madde içeren `rb1-cmp-113-02`'de kısa-öz yanıt veren `small` yalnızca `2/6` (`%33,3`) karşılarken uzun yanıt veren `medium` ve `large` `6/6` (`%100,0`) karşılamıştır *(uyarı: kesişim `n` çok küçüktür)*.
- Bu durum `ADR-010`'un *"rubrik uzunluğu ödüllendirmemeli"* şartını bozar ve RQ1'de kısa yanıt veren `small` katmanı yapay olarak başarısız göstererek oracle etiketini gereksiz biçimde `medium`/`large`'a kaydırır.

---

## 2. `09`'daki Seçeneklere Etkisi

| Seçenek (`09`) | Ayrıntı Ödülünün (B Sınıfı) Etkisi | Sonuç |
| :--- | :--- | :--- |
| **1b / 1c** (Yalnız insan puanlaması) | `D1` ve `D2` kör CSV'deki `R1..Rk` maddelerini kuralına göre `0/1` puanlar. Soruda istenmeyen elenen seçenek veya `Kaynak N` maddesi rubrikte durdukça insan değerlendirici de kısa `small` yanıtına `0` vermek zorundadır. | **Yüksek çarpıklık:** `easy` sorularda bile `small` başarısız sayılır. |
| **3** (EVREN dışı bağımsız yargıç + `≥ 100` insan kalibrasyonu) | Hem insan kalibrasyon seti hem harici LLM yargıç aynı rubrik maddelerini puanladığından **ikisi birden uzunluk yanlılığını paylaşır**. Dolayısıyla insan–yargıç uyumu **`κ ≥ 0,80` çıksa bile B sınıfı çarpıklık gizlenir ve RQ1 kalitesini bozar**. | **Yüksek gizli risk:** `κ ≥ 0,80` geçer ama `ADR-010` uzunluk kuralı ihlal edilir. |
| **4a** (`comparison` toplanıp saklanır, ana RQ1'den ayrılıp ek tablo verilir) | Ana RQ1 `4` paketlik Pareto ve `δ_max` testine girmez; ancak yayımlanacak ayrı `comparison` tablosunda katmanlar arası başarı kıyasını B sınıfı maddeler çarptırmaya devam eder. | **Orta risk:** Ana RQ1 korunur, ek tablo çarpık kalır. |
| **4b** (`comparison` Stage 3'te toplanmaz ve raporlanmaz) | Paket tümüyle çıkarıldığı için rubrik puanlaması yapılmaz. | **Etkisi yok.** |

---

## 3. Karar 4'ten Önce mi Sonra mı Ele Alınmalı?

1. **Seçenek `4b` dışındaki herhangi bir yol (`1b`, `1c`, `3` veya `4a`) seçilecekse:**
   - **Karar 4 netleştirildikten hemen sonra, ancak İNSAN PUANLAMASI (`D1`/`D2` kör CSV dağıtımı ve yargıç kalibrasyonu) BAŞLAMADAN ÖNCE** ele alınmalıdır (yani puanlama öncesi tek komutluk deterministik **`v1_draft4` / `rubric_weights`** temizliği yapılmalıdır).
   - Aksi hâlde `100` kalibrasyon öğesi (veya `900` yanıt) bozuk rubrikle puanlanmış olur ve düzeltme sonrası yeniden puanlama emeği gerekir.
2. **Stage 3 (`Kart I`) toplama takvimine etkisi (kritik kolaylık):**
   - Önerilen düzeltme **`prompt` metnine dokunmaz**, yalnızca rubrik madde ağırlıklarını (`rubric_weights`) ve `A` sınıfı çelişkiyi (`rb1-cmp-050-03`) günceller.
   - Bu nedenle Stage 3 EVREN toplama anahtarları değişmez (`0` ek EVREN tokenı): `Kart I` toplama ile rubrik temizliği birbirini **bloklamaz**; yeter ki `export_comparison_labeling_sheet.py` çıktısı insanlara/yargıca verilmeden önce temiz rubrik/ağırlık sabitlensin.

---

## 4. Raporlama

1. **Uyarılar:** Bu belge mevcut `09-comparison-puanlama-secenekleri.md` dosyasının üzerine yazmaz; PR `#47` ile çakışmayı önlemek için ayrı ek dosya olarak tutulmuştur.
2. **Doğrulayamadıklarım:** B sınıfı maddelerin `100` kalibrasyon öğesindeki kesin puan farkı (`Δ puan`) Stage 3 `comparison` yanıtları toplanıp iki sürüm arasında yeniden puanlanmadan ölçülemez.
3. **Test edilmeyen varsayımlar:** `v1_draft4` rubrik ağırlıklandırmasının insan–yargıç `κ ≥ 0,80` uyumunu koruyarak yalnızca uzunluk yanlılığını azaltacağı varsayılmıştır.
