# Faz 2.4 — Önbellek doğrulayıcısının canlı denemesi

**Tarih:** 30 Aralık 2026. **Kapsam:** Geliştirme havuzundan (`dev_pool_1`) tohum 42 ile seçilen 12 parafraz ve 12 tuzak, gerçek EVREN. Test çiftleri ve bağımsız tuzaklar kullanılmadı. Bu bir çalışırlık denemesi, RQ2 sonucu değil.

**[ADR-011](../../../adr/0011-cache-verifier.md)'in doğrulayıcısı gerçek modelle çalışıyor.** Doğrulanan 11 tuzağın hepsi reddedildi, 12 parafrazın 8'i isabet aldı. Eşik adayı, 23 Aralık ölçümünün bütün havuzdan verdiği değerdi (0,983).

| Çift | Kabul | Ret | Süre aşımı | Önbelleği atladı |
| :--- | ---: | ---: | ---: | ---: |
| Parafraz (12) | 8 | 2 | 2 | 0 |
| Tuzak (12) | 0 | 11 | 0 | 1 (zaman ifadesi) |

Kaçan dört parafrazın ikisi 23 Aralık'ta da eşiğin altındaydı. Birini puanın oynaması, birini süre sınırı kaybettirdi.

## Eşik seçilirken hesaba katılacak iki bulgu

1. **Puan aynı çiftte aynı çıkmıyor.** 21 çiftte bugünkü puan 23 Aralık'takinden ortalama 0,47, en çok 1,00 farklı. Fark tek yöne kaymıyor (ortalaması −0,04). Tuzakların en yükseği −2,6, yani bu örnekte güvenlik payı geniş. Ama havuzun en zor tuzağı eşiğin tam üstünde durduğu için eşik tek bir ölçüme dayanmamalı. **Öneri (Faz 2.5):** eşik adayına yakın çiftler yeniden puanlansın ve eşiğin tekrarlar arasında ne kadar oynadığı yazılsın.
2. **Süre sınırı isabet kaybettiriyor.** 23 çağrının 2'si 3.135 ms sınırını aştı (ortanca 571 ms). Çevrimdışı ölçülen parafraz isabeti bu kaybı içermiyor. Örnek küçük, gerçek oran gecikme ölçümünde (3.3) belli olur.

Çağrı başına ortalama ücret, liste fiyatıyla 0,00008 CR. 23 Aralık'taki değerle aynı.

## Uyarılar

- 24 çift bir oran kestirmeye yetmez.
- Çağrılar sırayla ve tek zaman diliminde yapıldı.

## Doğrulayamadıklarım

- Puan farkının kaynağı (sunucudaki yığınlama, model güncellemesi ya da başka bir neden). EVREN'in bildirdiği model adı aynı.

## Test edilmeyen varsayımlar

- Puan oynamasının eşiğe yakın çiftlerde de bu büyüklükte olduğu.

Ham kayıt: `runs/onbellek-dogrulayici-canli-20261230/pairs.jsonl` (Git'te değil).
