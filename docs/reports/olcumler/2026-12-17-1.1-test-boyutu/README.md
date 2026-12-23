# Faz 1.1 — Val verisinden test boyutu önerisi (2026-12-17)

> **Güncelleme (23 Aralık 2026):** Bu hesap, yanlış sayısal altınlar içeren `v1_draft4` ile yapıldı. Düzeltilmiş veride öneri 2.816 değil **3.154** öğe; ayrıntı [yeniden hesap raporunda](../2026-12-23-1.4-yeniden-hesap/README.md).

Bu, etiket toplamaktan bağımsız bir güç hesabıdır. `PREREG.md` §4c'de val/test görülmeden önce sabitlenen kural aynen uygulandı: ilk oracle tekrarı, `δ_max=3`, `α=0.05`, güç `%80`, en az 400 test öğesi, `ICC_used=max(ICC_val,0.25)`, test payı `%40`.

Girdi, yalnızca güvenli validation item listesiyle eşleştirilen 312 val öğesidir. `comparison` scorer'ı ertelendiği için 68 öğe çıkarıldı; 244 öğe puanlandı. Skor farkı küçük−büyük model olarak, katman bazında ilk tekrar için hesaplandı. `state_match` puanları scorer v1.4 `first_step` ile üretildi.

| Ölçü | Değer |
| :--- | ---: |
| Puanlanan val öğesi | 244 |
| Bağımsız bileşen | 52 |
| Ortalama bileşen boyutu | 4.6923 |
| `ICC_val` | 0.182412 |
| Kullanılan ICC | 0.25 |
| Tasarım etkisi | 1.9231 |
| Uyuşmazlık oranı | 0.2131 |
| Eşleştirilmiş fark SD'si | 42.5813 puan |
| Önerilen test boyutu | **2.816 öğe** |
| `%40` test payında toplam veri | **7.040 öğe** |
| Raporlama modu | `non_inferiority` |

## Geçici olma nedeni ve sınırlar

Bu sayı **önerilen değerdir**; `comparison` etiketleri gelene kadar geçicidir. Test bölmesi dondurulmadı, test öğeleri veya etiketleri okunmadı, `PREREG.md` değiştirilmedi ve git etiketi atılmadı. Comparison öğelerini sonradan dahil etmek boyut tahminini değiştirebilir; yargıç ve bütçe kararını sen verirsin.

Yeniden üretim: `uv run python scripts/faz1_val_analysis.py test-size --out-dir runs/<yeni-klasör>` (yerel `runs/store-v1`; sıfır API çağrısı; test bölümünü okumaz; var olan çıktı klasörünü yeniden kullanmayı reddeder). Bu raporun sayıları `runs/faz1-val-test-size-20261217/` koşusunda birebir yeniden üretildi.

Ayrıntılı JSON: `runs/faz1-val-test-size-20261217/sizing_report.json`.
