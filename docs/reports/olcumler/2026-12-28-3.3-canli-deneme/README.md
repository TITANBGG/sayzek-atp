# Faz 3.3 ön adımı — Ağ geçidinin bugünkü modellerle canlı denemesi

**Tarih:** 28 Aralık 2026, öğle saatleri. **Kapsam:** eğitim bölümünden 20 soru (yük aracında 4 soru daha) ve gerçek EVREN. Test bölümü kullanılmadı. Bu bir çalışırlık denemesi, kalite ya da gecikme ölçümü değil.

**Ağ geçidi bugünkü modellerle çalışıyor.** 109 isteğin hepsi yanıt aldı. Üç katman akışlı ve akışsız, otomatik yönlendirme ve önbellek isabeti denendi.

**Deneme bir kör nokta ortaya çıkardı ve kapatıldı.** EVREN'e kaldırılan `glm-5.3` adıyla istek gidince yanıtı `deepseek-v4.1-flash` yazıyor, ama yanıtın `model` alanında yine `glm-5.3` duruyor. Ağ geçidi bunu fark etmiyor, telemetriye yanlış model sürümünü yazıyordu. Gerçek model yalnızca `usage.evren.routed_model` alanında görünüyor.

## Ne denendi?

| Deneme | İstek | Sonuç |
| :--- | ---: | :--- |
| Üç katman × dört görev türü, akışlı ve akışsız, iki koşu | 48 | Hatasız. Yanıtlayan model hep istenen modeldi |
| Otomatik yönlendirme (`sayzek-auto`), iki koşu | 32 | 31'i görev türüne uygun katmana gitti, 1'i zaman aşımından büyük modele |
| Önbellek, iki koşu | 10 | Akışsız sorulan sayısal soru, ikinci kez akışlı sorulunca 0,3 saniyede önbellekten geldi |
| Yük aracı (`scripts/load_test.py`) | 18 | Hatasız, telemetriyle eşleşti |
| Kaldırılmış model adı | 1 | Yanıt geldi, telemetri `upstream_model_mismatch` yazdı |

Yönlendirici artık görev türü kuralı: `runs/router-kural-20261228/router.json`, SHA-256 `699164f29db2f94f932e01ae99f14431ca53e8a87400cb27f6829a6caccdf720`. Yeni eğitim etiketleriyle üretildi. Sayısal soruları büyük, kalanını küçük modele gönderiyor ve dosyaya yazılıp geri okununca 307 val sorusunun hepsinde aynı kararı veriyor. Varsayılan ayar önceki modellerin öğrenen yönlendiricisini gösteriyordu, değiştirildi.

## Ne düzeltildi?

Yanıtı başka bir model yazdıysa ağ geçidi artık:

- telemetriye gerçek modeli ve `error = "upstream_model_mismatch"` yazıyor,
- yanıtı önbelleğe koymuyor,
- yanıtı istemciye yine veriyor ve sunucu günlüğüne uyarı düşüyor.

Akışlı, akışsız ve cascade yolları için testler `tests/unit/test_gateway_routing.py` içinde. Cascade'de yalnızca son yanıtı veren model denetleniyor. Bu alanı bildirmeyen sağlayıcılarda denetim yapılamaz.

## Bilinmesi gerekenler

- **Yeni başlayan ağ geçidinin ilk embedding çağrısı 730 ms sınırını aşabiliyor.** Önbellek denemesinin iki koşusunda da ilk istek böyle oldu ve önbelleksiz yanıtlandı. Otomatik yönlendirmede 43 isteğin 1'inde aynı nedenle büyük modele gidildi. İkisi de tasarlanan davranış, ama ölçümden önce ısınma şart. Yük aracı bunu zaten yapıyor.
- **Akışlı saf geçiş yanıtları önbelleğe yazılmıyor, küçük modelin yanıtları da.** İkisi de ADR-006'nın kuralı. Görev türü kuralıyla bu, önbelleğe pratikte yalnızca sayısal soruların girmesi demek. RQ3 deneyinde bunu hesaba katmak gerekir.
- **EVREN hafta içi gündüz iki kat ücret yazıyor** (`quota_weight: 2`). Telemetrideki maliyet liste fiyatıdır.
- Önbellek eşiği (0,99) yalnızca bu deneme için seçildi. Gerçek eşik Faz 2.5'te belirlenecek.

## Uyarılar

- Yük aracı 4 soru ve tek tekrarla koştu. Süreler rapora girmez. Asıl ölçüm [14. karardaki](../../../proje-sahibi/21-ertelenen-kararlar.md) düzenle 9–12 Ocak'ta yapılacak.
- İlk koşudaki ajan puanları, deneme betiğinin biçim hatası yüzünden geçersizdi. İkinci koşuda ajan yanıtlarının hepsi doğru puanlandı.

## Doğrulayamadıklarım

- Canlı puanların kayıtlı tablolarla uyumu. Bunun için val bölümüyle ayrı bir koşu gerekir.

## Test edilmeyen varsayımlar

- EVREN'in `routed_model` alanını her yanıtta doğru bildirdiği.

Ham kayıtlar: `runs/canli-yeni-modeller-20261228` ve `runs/canli-yeni-modeller-20261228-b` (Git'te değil).
