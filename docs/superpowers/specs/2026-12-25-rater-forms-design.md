# İnsan formları: çift etiketleme ve tuzak yazma

25 Aralık 2026'da, hiçbir yanıt gelmeden yazıldı. Amaç, geliştirme havuzundaki etiketleri insanlara doğrulatmak ve bağımsız tuzakları daha çok kişiye dağıtmak.

## Etiketleme formları

- **Çiftler:** `dev_pool_1.jsonl` içinden 200 çift, tohum 42. 100'ü "aynı" (90 parafraz, 10 ASCII), 100'ü tuzak (on kategoriden onar). Test verisi kullanılmaz.
- **Dağılım:** 5 form, form başına 40 çift. Bir formda aynı soru ailesinden iki çift bulunmaz.
- **Soru:** "Birinci mesaja verilen yanıt, tek kelimesi değişmeden ikinciye de gönderilebilir mi?" Seçenekler: Evet, Hayır, Emin değilim. Bu, 21 numaralı dosyadaki 8. kararın A seçeneğidir.
- **Hedef:** form başına 5 geçerli yanıt.

Değerlendirme kuralları:

1. Her formda cevabı belli 4 kontrol sorusu var. İkisini ya da daha fazlasını yanlış yapan ("Emin değilim" yanlış sayılır) formun bütün yanıtları çıkarılır. Kaç formun çıkarıldığı yazılır.
2. Geçerli yanıtların hepsi kullanılır, 5'ten fazlası atılmaz. Üçten az geçerli yanıtı olan çift sonuçsuz sayılır.
3. Çiftin insan etiketi, geçerli yanıtların yarısından fazlasının verdiği yanıttır. "Emin değilim" de bir yanıttır. Çoğunluk yoksa ya da çoğunluk "Emin değilim" ise çift belirsizdir.
4. İnsan etiketi havuzdakinden farklı ya da belirsiz olan çift geliştirme havuzundan çıkarılır ve sayısı yazılır.
5. Uyum, Krippendorff α ile verilir (nominal, çiftler üzerinden bootstrap %95 aralığı). Hedef 0,80. Altında kalırsa sonuç öyle raporlanır, yeni yanıt toplanarak yükseltilmez.

Bu ölçüm geliştirme havuzu içindir. RQ2 testinin çiftleri ayrıca etiketlenir.

## Tuzak yazma formu

- 6 kişi, kişi başına 20 çift. Kişiler `D1`–`D12` kodlarından birini kullanır. Ad ve e-posta sorulmaz.
- Yanıtları yalnızca proje sahibi görür (Sert Kapı 6). Betiğin dışa aktardığı `D1.csv` gibi dosyalar `independent_negatives.py import-csv` komutunun biçimindedir.
- Tuzak yazan kişi etiketleme formunu da doldurabilir, çünkü orada kendi çiftleri yoktur.

## Beklenti (25 Aralık, yanıtlardan önce)

Değerlendirme `scripts/rater_analysis.py` ile yapılır. Araç uydurma yanıtlarla, form başına 5 kişiyle 200'er kez denendi. Kişilerin her çiftte aynı olasılıkla ve birbirinden bağımsız yanıldığı varsayıldı:

| Bir kişinin doğruluğu | Ortalama α | α ≥ 0,80 olma sıklığı | Çoğunluğun yanlış ya da belirsiz kaldığı çift (200'de) |
| ---: | ---: | ---: | ---: |
| %85 | 0,49 | %0 | 5,6 |
| %90 | 0,64 | %0 | 1,9 |
| %93 | 0,74 | %2 | 0,6 |
| %95 | 0,81 | %71 | 0,2 |
| %97 | 0,88 | %100 | 0,0 |

α tek tek kişilerin uyumunu ölçer, çoğunluğun doğruluğunu değil. Bu yüzden α 0,80'in altında kalırken çoğunluk etiketleri yine güvenilir olabilir. Hedef ve kurallar değişmedi; raporda α'nın yanında bu tablo da verilir.
