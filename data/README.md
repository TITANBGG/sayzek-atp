# Veri Kümeleri ve Şema Kuralları (`data/`)

Bu klasör TR-RouteBench, TR-CacheBench ve Faz 0 mikro pilot verileri ile veri şemalarını içerir.

## Dizin Yapısı
- `schema/`: JSON Schema / doğrulama tanımları (`template_id` ve `source_group_id` alanları **zorunludur**).
- `pilot/`: Faz 0 100 soruluk mikro pilot verileri.
- `*/test/`: Dondurulmuş test kümeleri **salt okunurdur** ve SHA-256 hash'leri [README.md](../README.md) içinde yayımlanır.

## Zorunlu Veri Bütünlüğü Kuralları
1. **Şablon ve kaynak grubu zorunluluğu (Sert Kapı 4):** Şemada `template_id` ve `source_group_id` alanları tanımlanmadan veri üretimi başlamaz.
2. **Sızıntısız bölünme (T03):** Dev (`%50`) / Val (`%10`) / Test (`%40`) bölünmesi rastgele değil şablon ve kaynak grubuna göre yapılır; aynı gruptan iki öğe farklı kümelere düşemez.
3. **Bağımsız test negatifleri (Sert Kapı 6):** TR-CacheBench test negatiflerinin en az `%30`'u ikinci kişi tarafından, guard kuralları yazılmadan önce üretilir ve hash'i sabitlenir.
4. **Üretici–değerlendirici ayrımı:** Taslak üretim modeli değerlendirilen model katmanlarından farklı olmalıdır.
5. **Yedekleme ve gizlilik:** Etiket dosyaları günlük yedeklenir. Gerçek kullanıcı verisi veya gizli kurumsal veriler açık repoya eklenmez.

## Lisans ve Yayın İzni Notu
- Her veri kümesi sürümü için kaynak, lisans, bilinen yanlar ve bölünme yöntemini içeren bir **datasheet** tutulur.
- Hugging Face veya dış açık yayınlar **yalnızca** `docs/scope.md` içinde yazılı fikri mülkiyet ve yayın izni alındıktan sonra (Faz 3) yapılır; kapalı ağ veya kurumsal kısıt varsa yerel/gizli kopya esas alınır.
