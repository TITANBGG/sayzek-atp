# Yeni modellerle RQ1 tabloları: önceden yazılan kurallar

**Tarih:** 2026-12-28. Yeni modellerin 15.750 eğitim ve doğrulama yanıtı toplandı, eğitim etiketleri çıkarıldı. **Bu not, hiçbir yönlendirici ya da politika yeni yanıtlarla puanlanmadan yazıldı.** O ana kadar görülenler: katman başına kesilen ve boş yanıt sayısı ile 1.750 sorunun birleşik etiket dağılımı (küçük 1.003, orta 208, büyük 63, çözülemez 84, puansız karşılaştırma 392).

Çerçeve `PREREG.md` §8'in 12. notu. Bu not yalnızca oradaki "yönlendirici yalnızca yeni train ile yeniden seçilir" cümlesini uygulanabilir hâle getirir.

1. **Aday araması.** 17 Aralık'ta dondurulan 40 adayın hepsi yeni eğitim bölümünde, aynı beş katla yeniden denenir (`scripts/faz1_router_auroc.py`). Liste ve ayarlar değişmez.
2. **Seçim.** Var olan kural: kat dışı AUROC ≥ 0,758, puan B1'den en çok 3 düşük, maliyet B1'in en çok %60'ı. Geçenlerden kurala göre birinci olan alınır. Hiçbiri geçmezse 26 numaralı aday kalır ve kuralı geçemediği yazılır.
3. **Doğrulama bölümüne tek aday girer.** Sonuç kötü çıkarsa başka aday denenmez.
4. **Görev türü kuralı ve cascade eşiği** yeni eğitim bölümünden aynı yöntemle yeniden hesaplanır.
5. **Bilgi çıkarma, sayısal, sınıflandırma ve ajan** puanlanır. Karşılaştırma yanıtları yargıç olmadığı için yine dışarıda kalır.
6. **Resmî puanlayıcı `v1.4`** ve `numfix2` verisi kullanılır. `draft5` adayı bu tabloya girmez, çünkü kit henüz gelmedi.
7. Sonuç ne olursa olsun yayımlanır. Hedefler değişmez.
