# Hata taksonomisi: eğitim bölümünde deneme

**24 Aralık 2026 · Faz 3.2 ön adımı.** Amaç, [kod kitabının](../../../hata-taksonomisi.md) işlediğini test açılmadan görmek. Yeni model çağrısı yapılmadı; val ve test kullanılmadı.

## Sonuç
**Resmî puanlayıcının "yanlış" dediği yanıtların kabaca üçte biri (%38) model hatası gibi görünmüyor.** Sayısal sorularda 12 yanlışın hepsi gerçek hata. Metin çıkarmada 12 yanlışın 11'i, ajan sorularında 13'ün 9'u ölçümden kaynaklanıyor.

| Paket | Yanlış yanıt | Okunan | Model hatası | Ölçüm hatası |
| :--- | ---: | ---: | ---: | ---: |
| Sayısal | 328 | 12 | 12 | 0 |
| Metin çıkarma | 150 | 12 | 1 | 11 |
| Sınıflandırma | 149 | 13 | 7 | 6 |
| Ajan (ilk adım) | 97 | 13 | 4 | 9 |
| **Toplam** | **724** | **50** | **24** | **26** |

Yüzde 38, paketler gerçek hata sayılarıyla ağırlıklandırılınca çıkıyor. Okunan 50 örnekte oran %52'dir, çünkü örneklem paketlere eşit dağıtıldı.

## Kodlar
| Kod | Örnek | Ağırlıklı pay |
| :--- | ---: | ---: |
| `sayi` | 12 | %45,3 |
| `belirsiz` | 14 | %18,4 |
| `puanlayici` | 11 | %17,6 |
| `sinif` | 6 | %9,5 |
| `kesik` | 4 | %4,7 |
| `altin` | 1 | %1,7 |
| `bilgi` | 1 | %1,7 |
| `arguman` | 1 | %1,0 |

## Ne anlama geliyor?
- [Altın denetimi](../2026-12-23-1.2-altin-kontrolu/README.md) aynı sorunu soruların tamamında göstermişti. Bu deneme yeni bir kusur bulmadı, aynı sonuca yanlış yanıtlardan bakarak ulaştı.
- 3. karar ([21 numaralı dosya](../../../proje-sahibi/21-ertelenen-kararlar.md)) verilmeden nihai 50 örnek çekilirse yaklaşık yarısı ölçüm hatasına gider ve modelin zayıflıklarına az örnek kalır.
- Kodlarken üç durumda kural eksikti. Kod kitabına eklendi: doğru cevaba eklenmiş fazladan bilgi, sırası farklı ama makul araç çağrıları, serbest metin argümanları.

## Yöntem
- **Havuz:** Eğitim bölümünün 1.119 puanlanabilir sorusunda üç katmanın ilk yanıtı. Resmî puanlayıcının kabul etmediği 724 yanıt. Karşılaştırma paketi yargıç beklediği için yok.
- **Örneklem:** 50 yanıt, tohum 42, paketlere eşit, soru ailesi başına en çok bir örnek.
- **Kodlayan:** Claude, tek başına. Hangi modelin yanıtladığı gizliydi. Kodlar [kodlar.csv](kodlar.csv) dosyasında.

```text
uv run python -m scripts.error_taxonomy sample --out-dir runs/hata-taksonomisi-egitim
```

## Sınırlar
- Kodlayan tek bir modeldir; insan onayı ve `κ` yok. Altın denetimini de Claude yaptı, yani iki sonuç birbirinden tam bağımsız değil.
- Paket başına 12–13 örnek var. Paylar kabacadır; katmanlar arasında karşılaştırma yapılmadı.
- Resmî puanlar, etiketler ve ön kayıt değişmedi.
