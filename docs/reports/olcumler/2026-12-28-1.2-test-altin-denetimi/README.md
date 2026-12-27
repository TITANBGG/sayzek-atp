# Faz 1 — Test altınlarının kör denetimi (1.2)

**Tarih:** 2026-12-28. **Kapsam:** `v1_draft4` test bölümünden 852 soru. Model yanıtı toplanmadı, puan hesaplanmadı, veri dosyası değişmedi. Kurallar [protokolde](../../../superpowers/specs/2026-12-28-test-gold-audit-design.md) sorular okunmadan önce yazıldı.

**Test altınları, eğitim ve doğrulama altınlarıyla aynı oranda kusurlu.** Sayısal sorularda her sekiz altından biri yanlış görünüyor. Bu hâliyle dondurulursa RQ1 puanları bozulur. Önce 79 altına insan bakmalı ([27 numaralı dosya](../../../proje-sahibi/27-test-altin-kararlari.md)).

**Bu bir yapay zekâ okumasıdır.** Beş ayrı ajan soruları altınları görmeden cevapladı, cevaplar altınlar açılmadan commit'lendi (`9b9ae3c`). Geliştirmeyi yürüten oturum yalnızca buradaki sayıları gördü.

## Altınların durumu

| Paket | Soru | Tek doğru cevap | Belirsiz | Yanlış | Kusurlu | Eğitim ve doğrulamada kusurlu |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sayısal | 264 | 194 | 37 | 33 | %26,5 | %18,9 (74/392; yanlış %14,0) |
| Sınıflandırma | 196 | 106 | 88 | 2 | %45,9 | %36,1 |
| Ajan (ilk adım) | 132 | 107 | 18 | 7 | %18,9 | %25,5 |
| Karşılaştırma | 260 | 216, ayrıca 9 eksik | 23 | 12 | %13,5 | %9,9 |

**Belirsiz**, altının savunulabilir ama tek cevap olmadığı anlamına gelir. Sayısal paketin eğitim ve doğrulama oranı düzeltmeden önceki altınlaradır: 55 yanlış ve altını olası cevaplardan biri olan 19 soru. Test okuyucusu yuvarlama farklarını da ayrı cevap saydığı için iki sayısal belirsiz oranı tam karşılaştırılamaz. Yanlış oranları karşılaştırılabilir: %12,5 ve %14,0.

- **Sayısal.** 33 yanlışın 5'ini resmî ±%1 toleransı gizliyordu. Okuyucu fark etti ve bunlara ayrıca bakıldı.
- **Ajan.** 7 yanlışın 6'sında altın, bilgisi zaten verilmiş bir ön kontrolle başlıyor. Daha gevşek bir ölçütle bunlar belirsiz sayılabilir. 12 belirsiz sorunun 7'si yalnızca görevde geçmeyen serbest metin ya da kimlik yüzünden öyle.
- **Karşılaştırma.** 958 maddenin 755'i gerekli, 97'si destek, 50'si istenmeyen, 48'i tartışmalı, 8'i yanlış. Doğru ve dayanağıyla yazılmış kısa bir cevap 260 sorunun 76'sında (%29) 80 puan sınırının altında kalıyor. Eğitim ve doğrulamada bu oran %27'ydi.

Karşılaştırma paketi için 81 düzeltme önerisi yazıldı: 21 altın, 41 madde metni ve 19 yeni madde. Hepsi biçim denetiminden geçti (`scripts/comparison_fixes.py`), içeriklerine başka kimse bakmadı.

## Sırada ne var?

1. 79 altının insan kararı.
2. Kararlarla ve [21 numaralı dosyadaki](../../../proje-sahibi/21-ertelenen-kararlar.md) 3. ve 10. kararların kurallarıyla test soruları `draft5` biçiminde hazırlanır (`scripts/build_draft5.py`).
3. Test, D1 ve D2'nin kiti 3. kararın koşulunu sağlamadan dondurulmaz.

## Okumanın sınırları

- Her soruyu tek bir ajan okudu. İkinci bakışı da aynı ajan yaptı, bu yüzden kendi cevabını kayırmış olabilir. Son karar bu yüzden insanındır.
- İki açık boşluk: bir karşılaştırma sorusunda ağırlığı sıfırlanan bir madde, sorunun istediği bir parçayı tek başına ölçüyor (`rb1-cmp-021-04`). Altını eksik üç soruda da eklenen parçayı hiçbir madde sormuyor.
- Okuyuculardan ikisi geçici dosyalarını ortak klasörde tuttu ve biri ötekinin betiğini çalıştırdı. Başka paketin sorusunu ya da altını görmediğini bildirdi. Bütün çıktıların kendi paketine ait olduğu denetlendi.

## Dosyalar

| Dosya | İçerik |
| :--- | :--- |
| `okuma_*.csv` | Dondurulmuş kör cevaplar |
| `denetim_*.jsonl` | Cevapların altınla karşılaştırması |
| `ikinci_bakis_*.csv` | Altını görerek verilen kararlar |
| `kararlar_comparison.csv`, `oneriler_comparison.csv` | Karşılaştırma sınıfları ve düzeltme önerileri |

**Bu klasör test cevaplarını içerir.** Yönlendirici geliştiren oturum açmamalı.
