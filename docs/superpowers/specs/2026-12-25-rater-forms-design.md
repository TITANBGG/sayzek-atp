# İnsan formları: çift etiketleme ve tuzak yazma

25 Aralık 2026'da, hiçbir yanıt gelmeden yazıldı. Amaç, geliştirme havuzundaki etiketleri insanlara doğrulatmak ve bağımsız tuzakları daha çok kişiye dağıtmak.

> **Değişiklik (27 Aralık 2026, form dağıtılmadan ve hiçbir yanıt gelmeden).** Formlar yaklaşık 20 kişiye tek duyuruyla gidecek. Beş ayrı form yerine tek bağlantılı, üç gruplu bir form kullanılıyor ve çift sayısı 200'den 120'ye iniyor (60 "aynı", 60 tuzak, tuzak kategorisi başına 6). Değerlendirme kuralları 1–5 aynı kaldı; "form" sözcüğü artık grup anlamına geliyor.

## Etiketleme formu

- **Çiftler:** `dev_pool_1.jsonl` içinden 120 çift, tohum 42. 60'ı "aynı" (54 parafraz, 6 ASCII), 60'ı tuzak (on kategoriden altışar). Test verisi kullanılmaz.
- **Dağılım:** 3 grup, grup başına 40 çift. Bir grupta aynı soru ailesinden iki çift bulunmaz. Kişi, ayın kaçında doğduğuna göre (1–10, 11–20, 21–31) bir gruba gider.
- **Soru:** "Birinci mesaja verilen yanıt, tek kelimesi değişmeden ikinciye de gönderilebilir mi?" Seçenekler: Evet, Hayır, Emin değilim. Bu, 21 numaralı dosyadaki 8. kararın A seçeneğidir.
- **Hedef:** grup başına 5 geçerli yanıt. 3'ün altında kalan grup için yeni kişi davet edilebilir ve ona hangi aralığı seçeceği söylenir. Bu yalnızca yanıt sayısına bakılarak yapılır, uyuma bakılarak yapılmaz.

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

## 20 kişilik düzenin beklentisi (27 Aralık, yanıtlardan önce)

Uydurma yanıtlarla hesaplandı. Grup sayıları için 20.000, uyum için 200 tekrar yapıldı. Kişilerin gruplara doğum günüyle rastgele dağıldığı ve kontrol sorularından kimsenin elenmediği varsayıldı.

| Dolu yanıt | Bir grubun 3 yanıtın altında kalma olasılığı |
| ---: | ---: |
| 12 | %52 |
| 14 | %31 |
| 16 | %18 |
| 20 | %6 |

α beklentisi önceki tabloyla aynı: kişi başına doğruluk %90 ise 0,64, %95 ise 0,81, %97 ise 0,88.
