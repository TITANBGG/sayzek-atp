# ADR-006: Önbellek Anahtarı, Uygunluk, Yazma Politikası ve Yaşam Döngüsü

## Bağlam
Çok turlu sohbetlerde, araç çağrılı ajan adımlarında veya uzun bağlamlı belge içeren isteklerde ham kullanıcı son mesajına göre önbellek araması yapmak sessiz yanlış isabetlere yol açar. Ayrıca kullanıcılar veya roller arası önbellek paylaşımı veri izolasyonu ihlali (anti-hedef) oluşturur.

## Karar
**Sert Kapı 2:** Bu ADR kabul edilmeden Faz 2 önbellek kodu yazılmaz. Tasarım kuralları:
1. **Uygunluk kuralı:** Önbelleğe yalnızca **tek bir kullanıcı mesajı** içeren (sistem promptu hariç), `tools` tanımsız ve `tool` rolü geçmeyen istekler bakar. Diğer tüm istekler (çok turlu, araçlı) bypass edilir (`%0` isabet hedefi).
2. **Belge içeren tek mesajda embedding kuralı:** Mesaj hem bağlam/belge hem soru içeriyorsa embedding'e yalnızca **soru kısmı** girer, **belge kısmı anahtara hash olarak** girer. Soru kısmı güvenilir biçimde ayrılamıyor ve mesaj **512 token'ı** aşıyorsa istek bypass edilir. *(Son N mesajın hash'iyle çalışan varyant yalnızca ablasyonda denenir.)*
3. **Kapsamlı anahtar:** `kiracı + kullanıcı/rol + sistem promptu hash'i + belge hash'i + örnekleme ve format parametreleri hash'i + model revizyonu`.
4. **Yazma politikası:** Yalnızca `finish_reason: stop` ile biten, `tool_calls` içermeyen, uygunluk kuralından geçmiş ve **(cascade kabulü VEYA orta/büyük katman)** koşulunu sağlayan yanıtlar yazılır. Cascade kapalıyken küçük katmanın yanıtı yazılmaz; istemci kopmasında tamamlanmamış yanıt yazılmaz.
5. **Yaşam döngüsü (T01) ve kaynak izi:** Her kayıt kaynak `request_id`, model, revizyon, zaman, `policy_version`/`schema_version` ve doğrulama durumu taşır. Kategori bazlı TTL, model revizyonu değişiminde geçersiz kılma, rol değişiminde kullanıcının kayıtlarının silinmesi, LRU tahliye, yanlış isabet tespiti durumunda ilgili kaydın ve aynı kaynaktan gelen kayıtların silinmesi, `schema_version` ile toplu geçersiz kılma uygulanır. Eşzamanlı özdeş istekler single-flight ile birleşir; tüm önbellek hataları fail-open'dır.

6. **Morfoloji guard (ADR-009, `2026-12-03`):** Embedding araması bir aday bulduğunda `lightweight_rule` (imza v2), ham metin üzerinde iki sorgunun imzalarını karşılaştırır. Uyuşmazlıkta isabet reddedilir, yani istek önbelleği atlar. Guard hatası da fail-open'dır ve isteği önbelleği atlayarak sürdürür. **Açık risk:** Bağımsız test kümesinde guard, yeniden ifade edilen çiftlerin 17/17'sini reddetti. Guard'ın hangi özellik farklarında veto vereceği, Faz 2'de embedding benzerliğiyle birlikte dev kümesinde belirlenecek.

## Alternatifler
- **Yalnızca son mesaj metniyle küresel önbellek:** Kiracı/rol sızıntısına, sistem promptu/parametre uyumsuzluğuna ve çok turlu bağlam hatalarına yol açar.
- **Tüm istekleri önbelleğe yazma:** Yarım veya kalitesiz küçük model yanıtlarıyla önbelleği zehirler.

## Sonuçlar
- Yaşam döngüsü ve izolasyon kurallarının her biri Faz 2'de otomatik birim ve güvenlik testine (T01, T04) bağlanır.
- Faz 1.10'da somut kategori TTL değerleri bu ADR'ye eklenerek kabul aşamasına getirilir.

## Durum
Taslak

## Tarih
2026-12-02

## Bağlantılar
- [docs/phases/faz-1.md](../phases/faz-1.md) (Görev 1.10)
- [docs/phases/faz-2.md](../phases/faz-2.md) (Görev 2.2, 2.3, 2.8)
- [ADR-009](0009-morphological-analyzer.md)
