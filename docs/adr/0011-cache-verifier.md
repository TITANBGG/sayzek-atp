# ADR-011: Önbellek Adayının Doğrulanması

## Bağlam
[ADR-006](0006-cache-key-eligibility-lifecycle.md) kural 6'ya göre embedding araması bir aday bulur, `lightweight_rule` imzası (v2) iki sorguda farklı çıkarsa isabet reddedilir. İmza bağımsız testte 60 tuzağın 60'ını yakaladı ama 17 yeniden ifadenin 17'sini de reddetti ([ADR-009](0009-morphological-analyzer.md)). Bu hâliyle RQ2'nin %60 parafraz isabeti hedefine ulaşılamaz.

[7. aşama ölçümü](../reports/olcumler/2026-12-23-2.4-onbellek-parafraz/README.md) 862 geliştirme çiftinde şunu gösterdi:

| Yöntem | Yanlış isabet (394 tuzak) | Parafraz isabeti (418 çift) |
| :--- | ---: | ---: |
| Embedding eşiği (B5) | 1 | %2 |
| İmza v2, tek başına | 178 | %51 |
| `qwen3-reranker-8b` | 1 | %3 |
| `gemma-4-31b` doğrulayıcı | 1 | %69 |
| `qwen3.8-flash-next` doğrulayıcı | 1 | %86 |

## Karar
**Proje sahibi 28 Aralık 2026'da kabul etti** (21 numaralı dosya, 6. karar). ADR-006 kural 6'nın yerine geçer.

1. **Aday:** Embedding araması yalnızca aday bulur, karar vermez. Yalnızca en yakın aday sorulur: üç aday sormak isabeti %83'ten %84'e çıkarıyor ama çağrıyı ikiye katlıyor. Bu sayı dev'de yeniden seçilebilir.
2. **Karar:** Adayı `qwen3.8-flash-next` (düşünme kapalı) doğrular. İstem `configs/experiments/cache-verifiers-1.yaml` içindeki sabit metindir, yanıt tek sözcüktür, eşik yalnızca dev'de seçilir.
3. **İmza v2** zorunlu veto olmaktan çıkar. RQ2 deneyinde ayrı kol olarak kalır.
4. **Hata:** Doğrulayıcı hata verir ya da süresi dolarsa sonuç ıskadır. İstek modele gider.
5. **Kayıt:** Depo bugün sorunun metnini saklamıyor, yalnızca vektörünü ve yanıtı tutuyor. Hem doğrulayıcı hem guard metne ihtiyaç duyar. `schema_version` artar, metin yanıtla aynı TTL ve silme kurallarına uyar.
6. **Ölçüm:** Telemetriye `stage_ms.verify` eklenir. Doğrulayıcının ücreti isteğin maliyetine yazılır (`PREREG.md` §1 yardımcı modelleri maliyete katıyor).
7. **Süre bütçesi:** 730 ms'lik bütçe yalnızca normalleştirme ve embedding içindir, değişmez. Doğrulayıcı için aynı kuralla (P95 × 1,5) ayrı bir bütçe konur.

## Alternatifler
- **Yalnızca embedding eşiği:** İki hedefi birlikte karşılayamıyor. Tuzaklar uzak parafrazlardan daha benzer görünüyor.
- **İmza v2 vetosu:** Parafrazların yarısını reddediyor; varlık, sayı ve kısıt tuzaklarını görmüyor.
- **Reranker:** Konu yakınlığını ölçüyor, eşanlamlılığı değil.
- **Doğrulayıcı ve imza birlikte:** Yanlış isabeti azaltmıyor, parafraz isabetini %46–49'a düşürüyor.
- **Yerel çok dilli NLI modeli (Kaggle):** Denenmedi, `IDEAS.md`'de.

## Sonuçlar
- Her aday için fazladan bir model çağrısı gerekir. Ölçülen süre P50 0,8 s ve P95 2,1 s, ücret çağrı başına 0,0001–0,0002 CR. İsabette kullanıcı büyük modelin yaklaşık 9 saniyesini beklemez, ıskalamada yaklaşık 1 saniye fazla bekler.
- Küçük modelin yanıtını önbellekten vermek para kazandırmaz: doğrulama çağrısı o yanıt kadar tutuyor. Kazanç büyük modelin yanıtlarında.
- Doğrulayıcı kullanıcı metnini okur, yani istem enjeksiyonuna açıktır. Kapsam anahtarı zararı aynı kullanıcıyla sınırlar. Uygulanırken tehdit modeline (T20) eklenmelidir.
- Doğrulayıcı yanıt puanlamaz, yalnızca iki kullanıcı mesajını karşılaştırır. Bu yüzden "aynı modelle üretip puanlama" yasağına girmez.
- `src/sayzek/guard/` Sert Kapı 6'ya bağlı olarak kapalı kalır. Bu ADR bir guard kuralı değildir.

## Durum
Kabul Edildi

## Tarih
2026-12-23 (öneri), 2026-12-28 (kabul)

## Bağlantılar
- [docs/phases/faz-2.md](../phases/faz-2.md) (Görev 2.4, 2.5)
- [docs/proje-sahibi/21-ertelenen-kararlar.md](../proje-sahibi/21-ertelenen-kararlar.md)
- [Ölçüm protokolü](../superpowers/specs/2026-12-23-cache-paraphrase-design.md)
