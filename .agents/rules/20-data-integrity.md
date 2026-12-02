# Veri Bütünlüğü ve Tekrarlanabilirlik Kuralları

- **Salt okunur test kümeleri:** `data/**/test/` altındaki dosyalar ve dondurulmuş hash'li veri dosyaları asla değiştirilmez.
- **PREREG koruması:** `PREREG.md` içinde sabitlenmiş değerler (`δ_max = 3`, `%40`, görev karışımı, oracle 2/3 kuralı) test sonuçlarına bakılarak değiştirilmez. Yalnızca Plan v3'teki tek kurala göre (oracle üst sınırı B6 hedefin altında kalırsa, val sonuçlarıyla ve test koşulmadan önce) güncellenir.
- **Değişmez çıktı deposu:** İçerik hash'li Parquet deposunda mevcut kaydın üzerine yazmak yasaktır (hata üretmelidir).
- **Veri sızıntısı:** Dev/val/test bölünmesi şablon ve kaynak grubuna (`template_id`, `source_group_id`) göre yapılır; aynı gruptan iki öğe farklı kümelere düşemez.
- **Dürüstlük:** Test sonucu, ölçüm, κ değeri, GPU verisi veya literatür kaynağı uydurulmaz; bilinmeyenler `TODO(ölçülecek)` olarak bırakılır.
