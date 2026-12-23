# Yargıç puanlarının hatta bağlanması

23 Aralık 2026'da, hiçbir yargıç puanı yokken yazıldı. `PREREG.md`, resmî puanlayıcı ve bugünkü tablolar değişmez.

## Neden gerekiyor?

Karşılaştırma paketi trafik ağırlığının %22'si ve bugün hiçbir hesaba girmiyor. Yargıcın puanları ocak sonunda bekleniyor, test ise şubatta dondurulacak. İki adım eksik:

1. Yargıç her madde için 0 ya da 1 yazıyor, ama bunu puana çevirip hangi modelin yanıtı olduğuyla birleştiren bir adım yok.
2. Yönlendirici eğitimi, tablolar, test boyutu hesabı ve güç simülasyonu bu soruları türüne bakarak eliyor.

## Akış

| Adım | Araç | Durum |
| :--- | :--- | :--- |
| Kör sayfa: her soru × 3 katman × 3 tekrar | `export_comparison_labeling_sheet.py` | Var |
| Madde kararları | `run_comparison_judge.py` | Var |
| Kararlardan puana | `rubric_scores.py` | Yeni |
| Oracle etiketi | `label_oracle.py --score-overrides` | Var |
| Yönlendirici, tablolar, test boyutu, güç | Mevcut analizler | Etiket dosyasında puanı olan her soruyu sayacak |

## Puanlar gelmeden sabitlenen kurallar

1. **Puan** = 100 × karşılanan maddelerin ağırlığı / toplam ağırlık. 80 ve üstü geçer (ön kayıt §2).
2. **Ağırlık** veri dosyasındaki `rubric_weights` alanından okunur, alan yoksa bütün maddeler eşittir. Yargıç ağırlıkları görmez. [10. kararın](../../proje-sahibi/21-ertelenen-kararlar.md) üç seçeneği de bu alanla uygulanır.
3. **Eksik karar doldurulmaz.** Bir yanıtın geçerli kararı yoksa adım hata verip durur.
4. **Boş yanıt 0 alır**, yargıç ne yazmış olursa olsun.
5. **Aynı metinler puanlanmış olmalı.** Yargıcın sayfasındaki maddeler veri dosyasındakilerle, puanlanan yanıt da resmî koşunun yanıtıyla aynı değilse adım durur.
6. **Yeniden eğitim aynı ayarlarla yapılır.** Yönlendirici (aday 26), tür kuralı ve cascade eşiği train'de aynı kurallarla yeniden hesaplanır. Val'e bakıp ayar değiştirilmez.
7. Paket girince trafik ağırlıkları ön kayıttaki beş paketlik hâline döner.

## Bitti ölçütü

- Etiket dosyasında karşılaştırma puanı yokken bütün tablolar bugünkülerle bayt bayt aynı.
- Ağ kullanmayan sahte bir yargıç gerçek sayfanın bütün satırlarını puanlıyor ve zincir tablolara kadar hatasız çalışıyor. Sahte puanların sonuçları yayımlanmaz.
