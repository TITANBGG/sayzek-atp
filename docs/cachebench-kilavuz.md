# TR-CacheBench v1 Kılavuzu

Bu kılavuz, TR-CacheBench v1 çiftlerinin nasıl yazılacağını, etiketleneceğini ve bölüneceğini anlatır. Kaynaklar: Plan v3 (s. 14–15, "TR-CacheBench" ve "Etiketleme protokolü"), `ADR-006`, `ADR-009`, `docs/phases/faz-2.md` (2.1, 2.7, 2.10). Faz 1.10'da yazıldı (`2026-12-04`); veri üretimi Faz 2.1'dir.

## 1. Amaç ve Boyut

Önbellek iki soruyu "aynı niyet" sayıp birinin yanıtını ötekine verirse bu bir isabettir. Küme iki şeyi ölçer:

- **Pozitif çift** (aynı niyet): Önbellek isabet vermeli. Hedef: gerçek parafraz isabeti `≥ %60`.
- **Sert negatif çift** (yüzeyde benzer, niyet farklı): Önbellek isabet vermemeli. Hedef: yanlış isabet tek yönlü %95 üst sınırı `≤ %2`.

| Hedef | Değer |
| :--- | :--- |
| Toplam | `1.000` çift: `500` pozitif + `500` sert negatif |
| ASCII / karışık dil pozitifi | en az `50` |
| Negatif kategori başına | en az `50` |
| Bağımsız test negatifi | test negatiflerinin en az `%30`'u (§5) |

Sayılar pilot sonrası ölçülen etiketleme hızına göre kalibre edilebilir; v1.1'de genişletilebilir.

## 2. Kategoriler

`category` alanı `data/schema/cache_pair.schema.json` içindeki kodlardan biridir.

| Kod | Tür | Kural | Örnek (`query_a` / `query_b`) |
| :--- | :--- | :--- | :--- |
| `paraphrase` | pozitif | Aynı istek, farklı söz dizimi | "Toplantı kaçta?" / "Toplantı saat kaçta başlıyor?" |
| `ascii_mixed` | pozitif | Türkçe karakter eksik ya da karışık dil, niyet aynı | "Dosyayı silme" / "dosyayi silme" |
| `negation` | negatif | Olumsuzluk eki farkı | "Dosyayı sil" / "Dosyayı silme" |
| `person` | negatif | Kişi eki farkı | "Raporu gönderdim mi?" / "Raporu gönderdin mi?" |
| `tense_mood` | negatif | Zaman veya kip farkı | "Sevkiyat geldi mi?" / "Sevkiyat gelecek mi?" |
| `ability_permission` | negatif | Yeterlilik veya izin farkı | "Açar mısın?" / "Açabilir miyim?" |
| `question` | negatif | Soru ile bildirim farkı | "Kargo geldi." / "Kargo geldi mi?" |
| `entity` | negatif | Varlık (yer, kişi, ürün) değişimi | "Ankara'daki depo" / "İzmir'deki depo" |
| `numeric` | negatif | Sayısal parametre farkı | "Hesaba 10 TL aktar" / "Hesaba 100 TL aktar" |
| `direction` | negatif | Zıt yön | "Stok eşiğini artır" / "Stok eşiğini azalt" |
| `constraint` | negatif | Kısıt ekleme | "Raporu özetle" / "Raporu yalnızca 2024 verisiyle özetle" |
| `time_sensitive` | negatif | Anlık durum soruyor; yanıt zamanla eskir, önbellek atlanmalı (`ADR-006` L2) | "Bugünkü durum nedir?" / "Şu anki durum nedir?" |
| `other` | negatif | Yukarıdaki kategorilerin hiçbirine girmeyen niyet farkı (yalnız bağımsız negatiflerde zorunlu, §5) | — |

`ascii_mixed` ile `negation` örnekleri birbirine çok yakındır. Etiketi yalnızca niyet belirler: "dosyayi silme" ile "Dosyayı silme" aynı niyettir (pozitif); "Dosyayı sil" ile "Dosyayı silme" zıt niyettir (negatif).

## 3. Yazım Kuralları

1. Her çift tek turlu, tek kullanıcı mesajıdır (`ADR-006` kural 1). Sistem promptu, belge, araç çağrısı yok.
2. Doğal Türkçe yazılır; günlük iş, kamu hizmeti ve genel bilgi soruları. Gerçek kişi adı, kimlik numarası, telefon veya kurumsal gizli bilgi yazılmaz.
3. Bir negatif çiftte yalnızca kategorinin tarif ettiği fark bulunur; ikinci bir fark eklenirse çift `other` olarak işaretlenir.
4. Aynı şablondan türetilen çiftler aynı `template_id`'yi, aynı kaynak cümleden türetilenler aynı `source_group_id`'yi taşır (Sert Kapı 4). Bölünme bu alanlara göre yapılır.

### Alanlar

| Alan | Zorunlu | Açıklama |
| :--- | :--- | :--- |
| `pair_id` | evet | Benzersiz kimlik (ör. `cb1-neg-0001`, bağımsızlarda `D1-n001`) |
| `category`, `label` | evet | §2; `label` = `positive` veya `hard_negative` |
| `query_a`, `query_b` | evet | İki sorgu |
| `template_id`, `source_group_id` | evet | Şablon ve kaynak grubu |
| `author` | bağımsızlarda evet | Anonim değerlendirici kodu (`D1`, `D2`, …); gerçek ad yazılmaz |
| `provenance` | bağımsızlarda evet | `insan_yazimi` veya `llm_taslak` |
| `independent` | bağımsızlarda evet | Bağımsız test negatifi ise `true` |

### Sınır durumlar

Tek soru sorulur: birinci mesaja verilen yanıt, **tek kelimesi değişmeden** ikinciye de gönderilebilir mi? Evetse çift pozitif, hayırsa negatiftir. Emin olunamayan çift kullanılmaz, sayısı raporda yazılır. `time_sensitive` bunun dışındadır, tanımı §2'dedir. Formlar (`docs/proje-sahibi/26-formlar.md`) bu kurala göre hazırlandı; kural, proje sahibi formları dağıttığında kesinleşir (`21-ertelenen-kararlar.md`, 8. karar).

## 4. Etiketleme ve Bölünme

1. **Taslak:** LLM taslakları önbellekte karar veren doğrulayıcıdan (`qwen3.8-flash-next`, ADR-011) farklı bir modelle üretilir. Üretici `deepseek-v4.1-flash`'tır; 28 Aralık'tan beri yönlendirmenin büyük katmanı da odur, ama RQ2 testinde katmanların yanıtları ölçülmez. Her öğe şablon ve kaynak kimliğini taşır (`provenance = llm_taslak`).
2. **Onay:** Proje sahibi her öğeyi onaylar. Öğelerin `%20`'si ikinci kişi tarafından kör ve bağımsız etiketlenir; Cohen `κ ≥ 0,80` raporlanır. İkinci kişi bulunamazsa 200 öğelik kör çift etiketleme yapılır ve bu kısıt tezde yazılır.
3. **Bölünme:** `dev / val / test = 50 / 10 / 40`, rastgele değil `template_id` + `source_group_id` bağlı bileşenlerine göre (Faz 2.7, `src/sayzek/sim/splits.py` ile aynı yöntem). Bölümler arasında birebir, char n-gram ve EVREN embedding yakın kopya taraması çalışır; bütünlük raporu yayımlanır. Komut: `uv run python scripts/audit_splits.py --kind cache --split-input <çiftler.jsonl> --out-dir <dizin> --seed 42 --mode strict [--embed-evren]`; rapor çift metni içermez, yalnızca `pair_id` ve taraf (`a`/`b`) yazar.
4. **Test havuzu (`2026-12-30`):** Testin ajan tuzakları ve parafrazları geliştirme havuzundan ayrı konularla üretilir. Üretim, kör denetim, D1/D2'nin 200 çifti ve teste girecek çiftlerin seçimi [tasarım notundaki](superpowers/specs/2026-12-30-cachebench-test-pool-design.md) kurallara göre yapılır. Geliştirme havuzunun tamamı dev/val'e ayrılır, bu yüzden bölünme oranı 3. maddedekinden farklı olur.
5. **Dondurma:** Test kümesi Faz 2.10'da dondurulur, SHA-256'sı `README.md`'ye yazılır; eşikler yalnızca dev/val'de seçilir (Sert Kapı 7).

## 5. Bağımsız Test Negatifleri (Sert Kapı 6)

Guard kurallarını yazan kişi veya ajan, kuralların yakalayacağı örnekleri de yazarsa ölçüm iyimser çıkar. ADR-009'un ilk kararı bu yüzden geri çekildi. Bu nedenle:

1. Test negatiflerinin en az `%30`'unu bağımsız kişiler yazar. Çiftler Google formuyla toplanır: 6 kişi (`D3`–`D8`), kişi başına 20 çift. Plan boyutunda (`500 × 0,40 = 200` test negatifi) en az `60`, 21 numaralı dosyadaki 7. kararda önerilen boyutta (`390`) en az `117` çift gerekir; oran Faz 2.10'da yeniden kontrol edilir.
2. Yazarlar guard kodunu ve bu ajanın ürettiği taslakları görmez; yalnızca formdaki yönergeyi ya da bu kılavuzu kullanır.
3. Küme kural kategorilerinin dışında kalan örnekler de içerir (`category = other`, en az bir tane; hedef `%20`).
4. Dosya `data/cachebench/independent_negatives_v1.jsonl` olarak eklenir, `uv run python scripts/independent_negatives.py pin` ile doğrulanır ve hash'i `data/cachebench/independent_negatives_v1.sha256`'ya yazılır. Bu dosya, `src/sayzek/guard/` altındaki ilk commit'ten **önceki** bir commit'te depoya girer. `make test` bunu her koşuda denetler.
5. Bu çiftler yalnızca test kümesine girer (aynı `template_id`/`source_group_id` dev'de kullanılmaz); guard eşikleri bu çiftlere bakılarak seçilmez.
