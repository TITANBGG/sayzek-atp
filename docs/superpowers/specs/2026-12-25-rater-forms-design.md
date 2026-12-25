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
