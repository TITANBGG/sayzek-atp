# Faz 1.7 — T02, yeni orta katmanla canlı doğrulama

**Tarih:** 25 Aralık 2026. **Kapsam:** `TR-RouteBench` val bölümünün puanlanabilir 239 sorusu, gerçek ağ geçidi ve EVREN. Test bölümü açılmadı. Kurallar koşudan önce [protokole](../../../superpowers/specs/2026-12-17-t02-design.md) yazıldı (Değişiklik 2).

**Kayıtlı uyum ölçütü tutmadı.** Yönlendiricinin (B3c) canlı puanı, simülatörün aynı katmanlar için hesapladığından 1,17 puan düşük, aralık [−3,18; 0,58]. Aralığın tamamı ±3 içinde kalmalıydı; alt sınır 0,18 puan aştı. Bu, simülatörün yanlış olduğunu kanıtlamaz, ama uyumu da göstermiyor. Koşu tekrarlanmadı.

**Fark yeni orta katmandan gelmiyor.** Orta katmana giden 53 istekte canlı puan simülatörden yüksek (makro farka katkısı +0,57). Düşüşün çoğu büyük modelde (−1,20), kalanı küçük modelde (−0,53).

**Yönlendirme doğru çalışıyor.** 239 isteğin 235'i tablodaki katmana gitti, 239'u da yanıt aldı.

**Koşu bir ayar hatasını ortaya çıkardı.** Ağ geçidinin varsayılan 60 saniyelik yanıt sınırı düşünen katmanlara kısaydı. 600 saniyeye çıkarıldı (bölüm 4).

## 1. Sonuç

| Ölçü | Canlı | Simülatör |
| :--- | ---: | ---: |
| Puan (makro) | 87,12 | 88,29 |
| Fark, üç tekrarın ortalamasına göre (kayıtlı ölçüt) | −1,17 [−3,18; 0,58] | ölçüt: ±3, **tutmadı** |
| Fark, yalnızca ilk tekrara göre (duyarlılık) | −1,24 [−2,78; 0,00] | ±3 içinde |
| Yanıt maliyeti, 239 soru (CR) | 0,454 | 0,344 |
| Ham token | 134.344 | 135.901 |

Simülatör sütunu, üç kayıtlı yanıtın ortalaması. Duyarlılık satırı kayıtlı kararı değiştirmez.

## 2. Puan farkı nereden geliyor?

| Canlı katman | İstek | Makro farka katkısı |
| :--- | ---: | ---: |
| Küçük | 165 | −0,53 |
| Orta (düşünen `gemma-4-31b`) | 53 | +0,57 |
| Büyük | 21 | −1,20 |

Büyük modeldeki farkın tamamı dört sorudan geliyor. Üç ajan sorusunda canlı yanıt yanlış, kayıtlı üç yanıtın ikisi doğruydu. Bir sınıflandırma sorusunda model düşünürken 4.096 token sınırına takıldı. Yanıtlar her seferinde yeniden üretildiği için böyle oynamalar beklenir; 239 soruda birkaçı aralığı sınırın dışına taşımaya yetiyor.

## 3. Yönlendirme ve maliyet

- **Farklı katmana giden dört istek.** Üçünde embedding 730 ms bütçesini aştı ve istek kural gereği büyük modele gitti. Birinde yönlendirici skoru eşiğe çok yakındı (0,4996) ve embedding'deki küçük oynama kararı değiştirdi. Dördü de puanı değiştirmedi.
- **Embedding hızlı ama sınır dar.** Ortanca 256 ms, %95'i 367 ms altında. Zaman aşımı oranı %1,3.
- **Canlı koşu %32 pahalı çıktı.** 0,110 CR'lik farkın 0,073'ü aynı 18 soruda büyük modelin daha uzun yanıtlarından, 0,052'si yedek katmana giden üç istekten geliyor. Orta katman 0,007 ucuz çıktı. Büyük model sorulardan küçük bir pay alsa da maliyeti o belirliyor.
- **Hatasız koşu.** Kapasite yanıtları 12 kez beklenip yeniden denendi, toplam 405 saniye. Harcanan kota 183.871 ağırlıklı token.

## 4. Yanıt süresi sınırı

Ağ geçidi bir yanıtı varsayılan olarak 60 saniye bekliyordu, sonra 504 hatası dönüyordu. Bu koşu toplayıcı gibi 600 saniyeyle çalıştığı için etkilenmedi. Train ve val'in 1.358 sorusunda, soru başına üç kayıtlı yanıtta:

| Katman | Ortanca | %95 | En uzun | 60 saniyeyi aşan |
| :--- | ---: | ---: | ---: | ---: |
| Küçük | 0,8 sn | 5,4 sn | 52 sn | 0 / 4.074 |
| Orta | 9,6 sn | 55,8 sn | 330 sn | 178 / 4.074 (%4,4) |
| Büyük | 9,6 sn | 140,3 sn | 557 sn | 444 / 4.074 (%10,9) |

Canlı koşuda sunucu daha yavaştı: küçük ve orta katmana giden 218 isteğin 31'i, kapasite beklemeleri hariç, 60 saniyeyi aştı. `configs/gateway.yaml` artık 600 saniye bekliyor. Dolu bağlantı havuzunda bekleme 60 saniyede kaldı. Bir test iki değeri de denetliyor.

## 5. Yeniden üretim

Canlı koşu bir kez yapılır. Analiz kayıtlı yanıtlardan yinelenir:

```powershell
uv run python scripts/t02_analysis.py --run orta-katman --out-dir runs/<yeni-klasör>
```

Kayıtlar `runs/t02-orta-katman-20261225/`, analiz `runs/t02-orta-katman-analiz-20261225/`. `responses.jsonl` SHA-256: `86dda93ffba7bce84ba2d0e181e1be0b48f922789aeaf4ff7a3a11fef959323f`.

## Uyarılar

- **Kayıtlı ölçüt tutmadı.** RQ1 raporunda B3c için "canlı koşuyla doğrulandı" yazılamaz. Önceki koşuda B3c resmî altınlarla sınırı 0,02 aşmış, düzeltilmiş altınlarla uyumlu çıkmıştı.
- Koşunun ilk on dakikasında aynı bilgisayarda testler ve tablo hesapları da çalışıyordu. Üç zaman aşımı bunlar bittikten sonra oldu.

## Doğrulayamadıklarım

- Farkın ne kadarının şans olduğu. Bunun için aynı koşunun tekrarı gerekirdi; protokol tek koşu diyor.
- Sunucunun neden kayıtlı yanıtlardan yavaş olduğu.

## Test edilmeyen varsayımlar

- Basit görev türü kuralının canlı davranışı. Koşu yalnızca B3c ile yapıldı; kural aynı embedding yolunu kullanıyor ve büyük modele yalnızca yedek olarak gidiyor.
- Aynı anda çok sayıda kullanıcı varken yanıt süreleri.
