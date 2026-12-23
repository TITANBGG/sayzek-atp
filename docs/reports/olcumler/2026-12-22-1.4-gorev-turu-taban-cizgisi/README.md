# Faz 1.4 / 1.1 — Görev türü taban çizgisi ve politika bazında test boyutu (2026-12-22)

> **Güncelleme (23 Aralık 2026):** Sayılar, yanlış sayısal altınlar içeren `v1_draft4` ile hesaplandı. Düzeltilmiş veride kural 89,23 puan ve %63,8 düşüş veriyor, B3c'nin kalite ölçütü ise tutmuyor. Test boyutu küçük–büyük farkıyla 3.154, B3c ile 1.311 (yeniden eğitilen) ya da 1.471 (17 Aralık kararları); ayrıntı [yeniden hesap raporunda](../2026-12-23-1.4-yeniden-hesap/README.md).

**Yalnızca görev türüne bakan bir kural, `val`'de B3c ile aynı kaliteyi verdi.** B3c'nin gözlenen avantajı maliyette. Ayrıca §4c formülü yönlendirici ile B1 arasındaki farka uygulanınca gereken test boyutu 2.816 yerine 1.192 çıkıyor. Bu ikinci sonuç bir duyarlılık analizidir. `PREREG.md` değiştirilmedi.

## Yöntem

- **Kural:** Her paket için, `train` ortalaması (üç tekrar) büyük katmanın en fazla 3 puan altında kalan en ucuz katman. Sonuç: `numeric → large`, `agent`, `classification`, `extraction → small`.
- **Veri:** `v1_draft4`, puanlayıcı v1.4, `first_step`. `train` 1.132, `val` 244 öğe. `comparison` ertelendiği için dışarıda, kalan paket ağırlıkları yeniden ölçekli.
- **Karşılaştırma:** İlk tekrar puanları, 52 bağlı bileşende 10.000 eşleştirilmiş blok bootstrap. B3c kararları kayıtlı `finalist.json` dosyasından okundu.
- Test bölümü okunmadı, model çağrısı yapılmadı.

## `val` sonuçları

| Politika | Makro skor | Yanıt maliyeti (CR) | B1'e göre düşüş | B1 − politika (%95 GA) |
| :--- | ---: | ---: | ---: | :--- |
| B0, hep küçük | 77,05 | 0,0280 | %98,7 | 7,59 [−0,16; 15,42] |
| B1, hep büyük | 84,64 | 2,1649 | — | — |
| Görev türü kuralı | 85,78 | 0,8770 | %59,5 | −1,14 [−4,76; 2,17] |
| B3c, iki aşamalı | 85,73 | 0,6852 | %68,3 | −1,09 [−5,28; 2,99] |

B3c − kural farkı **−0,06 puan** [−3,58; 3,46]. `train`'de kural 84,08 puan ve %65,1 düşüş verdi. Kural orada seçildiği için bu iyimser bir değerdir.

**Yorum.** Bu veriyle B3c'nin kalitede görev türünün ötesine geçtiği gösterilemiyor. Aralık geniş olduğundan eşdeğerlik de kanıtlanmış değil. Kural paket etiketini hazır bilir, gerçek ağ geçidi bilmez. Bu yüzden dağıtılabilir bir rakip değil, RQ1 tablosunda bulunması gereken bir referanstır.

## Politika bazında test boyutu

Aynı §4c formülü (`δ_max = 3`, `α = 0,05`, güç `%80`, ICC tabanı 0,25), büyük katmanla karşılaştırılan politikaya göre:

| B1 ile karşılaştırılan | Uyuşmazlık | Fark SD | Gereken test | Toplam veri |
| :--- | ---: | ---: | ---: | ---: |
| B0, hep küçük (§4c'nin kuralı) | 0,2131 | 42,58 | **2.816** | 7.040 |
| Görev türü kuralı | 0,0984 | 26,88 | 1.300 | 3.250 |
| B3c, iki aşamalı | 0,0902 | 26,60 | **1.192** | 2.980 |

RQ1'in iddiası yönlendirici ile B1 arasındadır. Yönlendirici birçok istekte zaten büyük katmanı seçtiği için fark daha az oynaktır. Mevcut test bölümü 1.176 öğedir, B3c hesabının 16 altındadır. `comparison` puanlanamazsa 916 öğe kalır ve bu da yetmez.

§4c sonuç görülmeden sabitlendi ve bağlayıcıdır. Karar için: [19 numaralı belge](../../../proje-sahibi/19-test-boyutu-karsilastirma-karari.md).

## Yeniden üretim

Depo kökünde, yerel `runs/` girdileriyle (yaklaşık 1 dakika):

```powershell
uv run python -m scripts.faz1_package_baseline --out-dir runs/<yeni-klasör>
```

## Uyarılar

- **Kümülatif `val` bakışı 3 oldu** (önceki 2 + bu kural). Kural `val`'e göre ayarlanmadı.
- 1.192, `val`'de değerlendirilmiş bir yönlendiriciden tahmin edildi ve iyimser olabilir. Yalnızca 52 bileşene dayanır.
- Maliyetler yalnızca yanıt maliyetidir. Embedding ve yönlendirici çalışma maliyeti dahil değildir.

## Doğrulayamadıklarım

- Embedding maliyeti eklendiğinde B3c'nin maliyet avantajının ne kadarının kalacağı.
- Test bölümündeki başarı.

## Test edilmeyen varsayımlar

- `comparison` etiketleri eklendiğinde iki sonucun da korunacağı.
- Yönlendirici–B1 farkının oynaklığının testte `val`'deki gibi olacağı.
