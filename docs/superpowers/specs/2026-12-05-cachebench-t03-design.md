# Faz 2.7 · T03 (CacheBench) Bölünme ve Sızıntı Denetimi — Kısa Tasarım

- **Tarih:** `2026-12-05` · **Durum:** proje sahibince onaylandı
- **Kaynaklar:** `docs/cachebench-kilavuz.md` §4–§5, `docs/phases/faz-2.md` 2.7, `src/sayzek/sim/splits.py` (Faz 1.8)

## Amaç ve Neden
TR-CacheBench v1 verisi (2.1) gelmeden önce bölünme ve sızıntı denetim aracını hazır etmek; veri geldiğinde 2.7 yalnızca bir komut koşusu ve CI bağlantısı olsun. RouteBench için 1.8'de aynı yol izlendi.

## Hedefler
- `CachePair` (şema `data/schema/cache_pair.schema.json`) için `template_id` + `source_group_id` bağlı bileşenlerine göre `dev / val / test = 50 / 10 / 40` bölünme, kategoriye göre katmanlı.
- `independent: true` çiftler ve bunlarla bileşen paylaşan tüm çiftler zorunlu olarak `test`'e (kılavuz §5.5).
- Bölümler arası denetim: `template_id` / `source_group_id` kesişimi, normalize birebir kopya, char 3–5 gram TF-IDF (`0,85`), isteğe bağlı EVREN embedding (`0,90`). Bir çiftin iki metni (`query_a`, `query_b`) ayrı ayrı taranır.
- `strict` modda oran (±3 puan) ve boş bölüm ihlali hata; `pilot` modda uyarı. Bağımsız negatifin `test` dışında olması her modda hata.
- Bölünme üyeliği `pair_id` hash'leriyle sabitlenebilir (manifest).

## Hedef Dışı / Anti-hedefler
- Bağımsız negatiflerin metni rapora, JSON'a veya loga yazılmaz; rapor yalnızca kimlik içerir (Sert Kapı 6, kör kalma kuralı).
- RouteBench denetimi (`splits.py` davranışı) değişmez.
- Gerçek CacheBench verisi bu işte üretilmez; CI bağlantısı veri gelince yapılır.

## Yaklaşımlar
1. **Seçilen — ayrı modül `sim/cache_splits.py`, `splits.py` yardımcılarını yeniden kullanır.** RouteBench kodu ve sabitlenmiş bölünmesi dokunulmadan kalır; n-gram/union-find/kosinüs tek yerde.
2. `splits.py`'yi öğe tipinde genelleştirmek: tek kod yolu ama 1.8'in sabitlenmiş manifest'ini riske atar, kapsam büyür.
3. Ayrı betik ve kopyalanmış kod: hızlı ama yinelenen mantık.

## Uygulayıcıya Bırakılan (benim kararlarım)
- Kategori başına bileşen sayısı / en büyük pay yalnızca raporlanır, zorlanmaz (CacheBench için plan bir alt sınır koymuyor).
- CLI: `scripts/audit_splits.py --kind cache`; çıktı dosyaları `dev.jsonl`, `val.jsonl`, `test.jsonl`, `split_manifest.json`, `split_audit_report.{json,md}`.
