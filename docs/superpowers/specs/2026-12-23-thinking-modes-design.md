# 4. aşama · Fark modelden mi, düşünme modundan mı geliyor?

23 Aralık 2026 · Toplama başlamadan sabitlenen ölçüm protokolü

## Soru

Bugüne kadarki bütün karşılaştırmalarda küçük ve orta katman düşünmeden, büyük katman düşünerek yanıt verdi (`PREREG.md` §2, Karar K4). İki şey birlikte değiştiği için büyük katmanın üstünlüğünün modelden mi, düşünme modundan mı geldiği bilinmiyor. Küçük model düşünerek aynı kaliteye ulaşıyorsa pahalı katmana yönlendirmenin gerekçesi zayıflar.

## Kollar

| Katman | Düşünme kapalı, en çok 256 token | Düşünme açık, en çok 4.096 token |
| :--- | :--- | :--- |
| `small` (`gemma-4-31b`) | var | **toplanacak** |
| `medium` (`qwen3.8-flash-next`) | var | **toplanacak** (ikincil) |
| `large` (`glm-5.3`) | **toplanacak** | var |

"Var" olan yanıtlar `runs/store-v1` içindedir (soru başına 3 tekrar). Yeni kollarda yalnızca düşünme ayarı ve token sınırı değişir; istem, araçlar, `temperature = 0.7`, `top_p = 0.95` ve tohumlar aynıdır. Yapılandırma: `configs/experiments/routebench-v1-draft4-numfix2-thinking-flip.yaml`.

## Sorular ve sıra

- `numfix2` sürümünün puanlanabilir 1.358 sorusu: val 239, train 1.119; 295 bağlı bileşen. Henüz puanlanamayan 392 `comparison` sorusu yok. Test bölümü açılmaz.
- Önce val, sonra train; ikisi de 42 tohumuyla karıştırılır. Toplama yarıda kalırsa eldeki yanıtlar yine rastgele bir örneklem olur.
- Her yeni kolda önce **tek tekrar** (0 numaralı, tohum 42000) alınır. EVREN akış başına yaklaşık 15 token/sn hızla ve aynı anda en çok iki isteğe yanıt veriyor. Üç kolun üç tekrarı yaklaşık 36 saat, tek tekrarı 12 saat sürer. Kollar arasındaki fark için yeni soru, aynı sorunun yeni tekrarından daha çok bilgi verir.
- Katman sırası: `large`, `small`, `medium`.

## Ölçüler

1. **Puan.** Resmî puanlayıcı (`v1.4`, ajanlarda `first_step`) ve `numfix2` altınları. Bir kolun soru puanı, saklanan tekrarlarının ortalamasıdır (eski kollarda 3, yenilerde 1). Makro puan, dört pakete yeniden ölçeklenmiş `PREREG.md` §3 ağırlıklarını kullanır. Boş ve kesilmiş yanıtlar resmî puanlamadaki gibi 0 alır; çözülemeyen sorular dahildir.
2. **Farklar.** Eşleştirilmiş fark ve %95 güven aralığı. Aralık, bağlı bileşenleri 10.000 kez yeniden örnekleyen bootstrap ile bulunur (tohum 42).
   - **Birincil fark:** `small` açık − `large` açık, train ve val birlikte. Karşılaştırılan kolların hiçbirinde veriye göre ayarlanan bir şey yok; bu yüzden train soruları da val kadar geçerli. Val ve train ayrıca tek tek raporlanır.
   - **Düşünmenin etkisi:** her katmanda açık − kapalı.
   - **Modelin etkisi:** aynı düşünme ayarında `large` − `small` ve `large` − `medium`.
   - Paket bazında farklar betimseldir.
3. **Maliyet ve gecikme.** `configs/models.yaml` fiyatlarıyla istek başına CR (önbellek indirimi ve gündüz çarpanı yok), aynı paket ağırlıklarıyla. Gecikmede ortanca ve P95.
4. **Tanı.** Boş ve kesilmiş yanıt sayısı. Ayrıca biçim duyarlılığı: `numeric` ve `classification` için altın cevap yanıtın herhangi bir yerinde geçiyorsa doğru sayan bir üst sınır. Bu üst sınır, düşük puanın bilgi eksikliğinden mi yoksa istenen biçime uymamaktan mı geldiğini gösterir; sonuç olarak kullanılmaz.

## Yorum kuralları

Birincil farkın güven aralığına göre:

- **Alt sınır ≥ −3 puan:** Küçük model düşünerek büyük katmanın en çok 3 puan gerisinde. İstek başına maliyeti de büyük katmanın en çok %60'ıysa, katman tanımının değiştirilmesi proje sahibine yazılı öneri olarak sunulur.
- **Üst sınır < −3 puan:** Büyük modelin düşünmeden bağımsız, 3 puanı aşan bir üstünlüğü var. Katman tanımı bu açıdan savunulabilir.
- **Diğer durumlar:** Sonuç belirsizdir. Kalan iki tekrar toplanır ve analiz bir kez daha, aynı kurallarla yapılır.

3 puan ve %60, `PREREG.md`'deki `δ_max = 3` ve en az %40 maliyet düşüşü hedeflerinden alınmış ölçeklerdir. Bu ölçüm ön kaydı değiştirmez.

## Neyi değiştirmez

Bu aşamada katman tanımı, oracle etiketleri, yönlendiriciler ve `PREREG.md` değişmez. K4'ü değiştirmek ayrı bir karardır.

## Bu belge yazılmadan önce görülenler

- 6 Aralık duman koşusu (50 train sorusu, 10'u sayısal): sayısal puan `large` kapalı 23,3, `small` kapalı 46,7, `large` açık 90,0.
- 23 Aralık'taki altı çağrılık uygunluk denemesi (2 soru × 3 katman): EVREN düşünme ayarını üç katmanda da uyguluyor. `num-035-06` sorusunda `small` açık ve `medium` açık doğru, `large` kapalı yanlış; `agn-001-01` sorusunda üçü de aynı aracı çağırdı.

Kollar, farklar ve eşikler bu sonuçlara göre seçilmedi; tek tekrarla başlama kararı denemede görülen hız yüzünden alındı.

## Ek: karşılaştırma soruları (23 Aralık, toplama başlamadan)

`PREREG.md` K4, RQ1 raporunda "düşünmesi kapalı B1" satırını da istiyor. Karşılaştırma paketi yargıç puanlarıyla hesaba girince bu satır için paketin 392 sorusunun da `large` kapalı yanıtı gerekecek.

- Ayarlar yukarıdaki yeni kollarla aynı, tek tekrar (tohum 42000). Yapılandırma: `configs/experiments/routebench-v1-draft4-numfix2-thinking-flip-comparison.yaml`.
- Yalnızca `large` toplanır. `small` açık ve `medium` açık ancak bu aşamanın sonucu katman tanımını değiştirme önerisi olursa gerekir.
- Bu yanıtlar şimdi puanlanmaz. Yargıç onları resmî yanıtlarla aynı ayarlarla puanlar. Birincil fark ve yorum kuralları değişmez, onlar puanlanabilir 1.358 soruyla kalır.
- Tahmin: en çok 0,35 milyon ağırlıklı token, bir saatten kısa.

## Ek: RQ1 tablosundaki satırlar (23 Aralık, puanlar görülmeden)

Ters kiplerin üçü de RQ1 tablosuna tek başına birer politika olarak girer: "hep küçük, düşünerek", "hep orta, düşünerek" ve K4'ün istediği "B1, düşünme kapalı". Öteki satırlar gibi val'de ve ilk yanıtla hesaplanırlar. Her politikanın "hep küçük, düşünerek" ile eşleştirilmiş farkı da verilir.

Dördüncü satır "görev türü kuralı, kipler dahil". Bugünkü kural her pakette, train ortalaması B1'in en çok 3 puan gerisinde kalan en ucuz modeli seçiyor. Bu sürüm aynı kuralı altı kol arasından uygular, yani model yerine düşünme kipini de seçebilir. Ayar aranmaz.

Neden: küçük model düşünerek yeterince iyiyse yönlendirici gerekmez ya da modeli değil kipi seçmesi yeter. RQ1'i okuyan ilk bunu sorar. Bu satırlar birincil farkı ve yorum kurallarını değiştirmez.

Bu ek yazılırken yeni yanıtların yalnızca sayısı, süresi, token'ları ve bitiş nedenleri biliniyordu, puanları bilinmiyordu.

## Ek: kesilen yanıtlar çıkarılınca (23 Aralık, puanlar görülmeden)

Oracle etiketleri için 8 Aralık'ta sabitlenen [duyarlılık analizi](../../reports/olcumler/2026-12-08-1.3-oracle-etiketleri/README.md) bu farklara da uygulanır. Token sınırında kesilen yanıtlar çıkarılır, sorunun kalan yanıtlarının ortalaması alınır. Bir kolda hiç tam yanıtı kalmayan soru, o farkın iki tarafından da düşer. Bütün farklar bu hâliyle de verilir. Yorum kuralları yalnızca bütün yanıtlarla yapılan ana analize uygulanır.

Neden: kesilen yanıt çoğunlukla boştur ve 0 puan alır. Kesilme düşünen kollarda daha sık, bu yüzden iki okuma ayrışabilir.

Bu ek yazılırken yeni kollarda kaç yanıtın kesildiği biliniyordu (`large` kapalı 4, `small` açık 11, `medium` açık 34), puanlar bilinmiyordu. Eski kolların etkisi val'de hesaplanmıştı: 239 sorunun en çok 3'ü düşüyor, RQ1 tablosunda hiçbir sonuç değişmiyor.

## Ek: karşılaştırma yanıtlarının token sınırı (23 Aralık, akşam)

Büyük model düşünmeden verdiği ilk 116 karşılaştırma yanıtının 56'sını 256 token sınırında yarım bıraktı. Toplama durduruldu. Bu kolun karşılaştırma yanıtları 1.024 token sınırıyla baştan alınır; yapılandırma: `configs/experiments/routebench-v1-draft4-numfix2-thinking-flip-comparison-1024.yaml`.

- `PREREG.md` K4 bu satır için bir sınır yazmıyor. Yarım yanıtlar düşünmesi kapalı B1'i olduğundan zayıf gösterirdi.
- Testte aynı kol bütün paketlerde 1.024 kullanır. Kısa cevaplı paketlerde sınır zaten bağlamıyor: 1.358 yanıtın yalnızca 4'ü 256 token'a ulaştı.
- Eski 116 yanıt depoda kalır, hesaba girmez.

Bu ek yazılırken puanlanabilir 1.358 sorunun sonucu biliniyordu. Karşılaştırma yanıtlarının hiçbiri puanlanmamıştı ve okunmamıştı.

## Ek: sonuçtan sonra toplananlar (23 Aralık, akşam)

Birincil fark ilk okumada sonuç verdi ([rapor](../../reports/olcumler/2026-12-23-1.3-dusunme-kipi/README.md)), bu yüzden analiz tekrarlanmaz. Katman tanımını değiştirme önerisi için ([12. karar](../../proje-sahibi/21-ertelenen-kararlar.md)) şunlar toplanır:

1. `small` açık ve `medium` açık kollarının karşılaştırma yanıtları, tek tekrar.
2. `small` açık kolunun kalan iki tekrarı. Oracle etiketi soru başına üç yanıt istiyor.

İkinci maddedeki yanıtlar yeni etiketler içindir, birincil farkın yerine geçmez.

## Bütçe

Tek tekrarın tahmini: `large` kapalı 0,5 M, `small` açık 0,9 M, `medium` açık 1,0 M ağırlıklı token; toplam yaklaşık 2,4 M (günlük kota 10 M). Toplayıcı mevcut kota ve kapasite korumalarıyla çalışır, revizyon değişirse durur (Sert Kapı 8). Yanıtlar değişmez depoya eklenir; var olan kayıtların üzerine yazılmaz.
