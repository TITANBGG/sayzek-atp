# 3. aşama · Yönlendirici sonuçlarının düzeltilmiş altınlarla yeniden hesaplanması

23 Aralık 2026 · Hesaplama başlamadan sabitlenen protokol

## Neden

17–20 Aralık raporları (1.1 test boyutu, 1.4 yönlendiriciler, 1.5 cascade, 1.6 maliyet, 1.7 T02) ve PR #78'deki görev türü kuralı, sayısal sorularda 55 yanlış altın içeren `v1_draft4` ile hesaplandı. [`numfix2`](../../reports/olcumler/2026-12-23-1.3-sayisal-altin-duzeltme/README.md) 56 altını değiştirdi, tek cevabı olmayan 18 soruyu çıkardı. Etiketler de değiştiği için hem eğitim hem değerlendirme yenilenmeli.

## Girdiler

- `data/routebench/train_val_1750_v1_draft4_numfix2.jsonl`: train 1.443, val 307. Hiçbir soru bölüm değiştirmez. Üyelik `data/routebench/split_manifest_v1_draft4_numfix2.json` ile sabitlenir.
- Resmî kuralla yeniden üretilen etiketler: `runs/oracle-labels-v1draft4-numfix2-20261223/`.
- Model yanıtları `runs/store-v1` içindekilerdir. Embedding'ler ve eski yönlendirici kararları, kalan sorulara indirgenerek aynen kullanılır (`scripts/derive_trainval_inputs.py`).
- API çağrısı yapılmaz, test bölümü açılmaz.

## Hesaplar

1. **Aynı kararlar, doğru cevap anahtarı.** 17 Aralık'ta kaydedilen aday 26 kararları değiştirilmeden, kalan 239 val sorusunda yeniden puanlanır. Bu, yayımlanan B3c satırının düzeltmesidir.
2. **Baştan eğitim.** [17 Aralık protokolündeki](2026-12-17-router-auroc-design.md) 40 aday, beş kat ve seçim kuralı (kat dışı AUROC ≥ 0,758, makro ≥ B1 − 3, maliyet ≤ %60) yeni etiketlerle train üzerinde aynen tekrarlanır.
   - Aday 26 yine finalistse val'de yalnızca o değerlendirilir ve B3c olarak kalır.
   - Finalist değilse val'de iki aday değerlendirilir: aday 26 ve kurala göre birinci olan aday.
   - Hiçbir aday kuralı geçmezse yalnızca aday 26 değerlendirilir ve seçim kuralını geçemediği yazılır.
   - Val çalıştırılmadan önce train sonucu ve val'e girecek adaylar bu belgenin sonuna eklenip ayrı commit'lenir.
3. **Diğer politikalar.** Kural, embedding+LR, kNN, cascade kalibrasyonu ve maliyet tabloları `scripts/faz1_val_analysis.py routing` ile, test boyutu `test-size` ile üretilir.
4. **Görev türü kuralı.** PR #78'deki `faz1_package_baseline.py` aynı girdilerle çalıştırılır.
5. **T02.** 20 Aralık'ta kaydedilen canlı yanıtlar yeni altınlarla yeniden puanlanır. Yeni çağrı yapılmaz.

**Duyarlılık:** Şıklı kararla altını belirlenen 17 sorunun hepsi train'dedir. Baştan eğitim bir kez de bu sorular olmadan yapılır.

## Ölçütler

Eski raporlardaki ölçütler değişmez:

| İddia | Ölçüt | 17–20 Aralık sonucu |
| :--- | :--- | :--- |
| Yönlendirici ayrımı | AUROC ≥ 0,80 | 0,7702, tutmadı |
| Kalite kaybı | B1 − B3c farkının %95 GA üst sınırı ≤ 3 puan | −1,09 [−5,28; 2,99], tuttu |
| Maliyet | Yanıt maliyeti B1'den en az %40 düşük | %68,35, tuttu |
| Görev türü kuralına üstünlük | B3c − kural farkının GA'sı 0'ı içermez | −0,06 [−3,58; 3,46], gösterilemedi |
| T02 uyumu | Farkın %95 GA'sı [−3; 3] içinde | B1 ve B3c uyumsuz, B4 uyumlu |

Ana sonuç 2. hesaptır; 1. hesap eski iddianın düzeltmesidir. Ölçütü geçmeyen iddia "tutmadı" yazılır, eşik değiştirilmez.

## Bu belge yazılmadan önce görülenler

- 22 Aralık denetiminde yalnızca beş val altını düzeltilerek yapılan deneme: B1 − B3c = +0,10 [−5,10; 6,43]. Yani kalite iddiasının büyük olasılıkla tutmayacağı biliniyor.
- Yeni altınlarla val'de üç tekrarın makro ortalaması: `small` 77,97, `medium` 73,64, `large` 88,66.
- Val'e daha önce üç kez bakıldı (ilk iki aşamalı model, aday 26, görev türü kuralı). Bu aşama 4. bakıştır; ikinci bir aday girerse 5. olur.

## Neyi değiştirmez

`PREREG.md`, seçim eşikleri, test bölümü ve ağ geçidinin kullandığı yönlendirici dosyası değişmez. Yeni eğitilen yönlendiricinin ağ geçidine alınması ayrı bir karardır.

## Val çalıştırılmadan önce eklenen kayıt: eğitim sonucu

40 adayın hiçbiri AUROC ≥ 0,758 sınırını geçmedi. En yüksek kat dışı AUROC yine aday 26'da: 0,7435 (17 Aralık'ta 0,7600). Bütün adaylar makro ve maliyet koşullarını sağladı; aday 26 için makro 88,46 (B1 87,75), yanıt maliyeti 2,527 CR (B1 9,422 CR).

Protokole göre val'de **yalnızca aday 26** değerlendirilecek ve seçim kuralını geçemediği yazılacak. Eğitim çıktısı `runs/numfix2-auroc-train-20261223/cv.json`, SHA-256 `d436faa97fcc69499d07271db245ae799fbaaae330c275e9250964528ab0d4d6`.
