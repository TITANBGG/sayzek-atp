# ADR-009: Türkçe Morfolojik Analizör Seçimi

## Bağlam
Türkçe eklemeli bir dil olduğu için embedding benzerliği yüksek olan sorgular olumsuzluk (`sil` / `silme`), kişi eki (`gönderdim` / `gönderdin`), zaman/kip (`geldi` / `gelecek`), soru veya yeterlilik/izin (`açar mısın` / `açabilir miyim`) ekleriyle tamamen zıt niyet taşıyabilir. Morfoloji guard'ın bu farkları yakalaması için ham metin (kök bulma kapalı) üzerinde çalışan hızlı ve doğru bir Türkçe morfolojik analizöre ihtiyaç vardır.

## Karar
**Faz 0.12 pilotu ölçüldü (proje sahibi onayıyla `Kabul Edildi` durumuna geçecek öneri):**
1. **Birincil guard analizörü:** **`lightweight_rule`** (sıfır dış bağımlılık, `P95 = 0,0573 ms`, `40/40 (%100,0)` sert negatif yakalama ve ASCII Türkçe dahil `%10,0` pozitif yanlış red).
2. **İkincil / ablasyon referansı:** **`zemberek`** (`zemberek-python`, `40/40 (%100,0)` sert negatif yakalama, ancak `P95 = 77,16 ms` gecikme ve `setuptools<81` (`pkg_resources`) bağımlılığı nedeniyle çevrimiçi varsayılan yolda kullanılmaz).
3. **Not:** Pilot ölçümü 60 çiftlik kontrollü küme (`data/pilot/cache_pilot.jsonl`) üzerinde yapılmıştır; kapsamlı genelleme Faz 2 `TR-CacheBench v1` (1.000 çift ve ikinci kişinin ürettiği bağımsız negatifler) üzerinde sınanacaktır.

## Faz 0.12 Pilot Ölçüm Sonuçları (`2026-12-02`)
Araç: `scripts/bench_morph_analyzers.py` · Veri: `data/pilot/cache_pilot.jsonl` (`60` çift: `20` pozitif, `40` sert negatif; `warmup=1`, `repeats=3`).

| Analizör | Init (ms) | Ort (ms/çift) | P50 (ms) | P95 (ms) | Sert Negatif Yakalama | Pozitif Yanlış Red |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `lightweight_rule` | `0,00` | `0,0418` | `0,0381` | `0,0573` | **`40/40 (%100,0)`** | **`2/20 (%10,0)`** |
| `zeyrek` (`0.2.0`) | `1.263,60` | `3,6572` | `3,4832` | `5,8010` | `38/40 (%95,0)` | `8/20 (%40,0)` |
| `zemberek` (`0.2.3`) | `5.820,31` | `28,9041` | `22,5828` | `77,1626` | `40/40 (%100,0)` | `6/20 (%30,0)` |

### Kategori Bazında Doğruluk
| Kategori | `lightweight_rule` | `zeyrek` | `zemberek` |
| :--- | ---: | ---: | ---: |
| `negation` (sert negatif) | `8/8 (%100,0)` | `8/8 (%100,0)` | `8/8 (%100,0)` |
| `person` (sert negatif) | `8/8 (%100,0)` | `8/8 (%100,0)` | `8/8 (%100,0)` |
| `tense_mood` (sert negatif) | `8/8 (%100,0)` | `6/8 (%75,0)` | `8/8 (%100,0)` |
| `ability_permission` (sert negatif) | `8/8 (%100,0)` | `8/8 (%100,0)` | `8/8 (%100,0)` |
| `question` (sert negatif) | `8/8 (%100,0)` | `8/8 (%100,0)` | `8/8 (%100,0)` |
| `ascii_mixed` (pozitif koruma) | `5/5 (%100,0)` | `2/5 (%40,0)` | `3/5 (%60,0)` |
| `paraphrase` (pozitif koruma) | `13/15 (%86,7)` | `10/15 (%66,7)` | `11/15 (%73,3)` |

## Alternatifler
- **Hafif kural / ek sözlüğü (`lightweight_rule`):** Sıfır dış bağımlılık, mikrosaniye düzeyinde gecikme ve ASCII Türkçe desteği; çekim/isim-fiil ayrımı istisnaları Faz 2'de regresyon testleriyle büyütülebilir.
- **Zeyrek (saf Python):** Belirsizlik çözümü (disambiguation) olmadığı için `tense_mood` ve ASCII çiftlerinde hata oranı yüksek (`%40` pozitif yanlış red).
- **Zemberek (`zemberek-python`):** Tam `40/40` negatif yakalama sağlar, ancak çift başına `~29 ms` (`P95 77,16 ms`), `~5,8 sn` başlatma süresi ve Python 3.12'de `setuptools<81` (`pkg_resources`) gereksinimi nedeniyle birincil çevrimiçi guard için ağırdır.

## Sonuçlar
- Faz 2'de (`guard/`, Görev 2.4) `lightweight_rule` ile başlanır; ek yük bütçesini (`< 0,1 ms`) korur.
- Opsiyonel `pilot` grubundaki `zeyrek` ve `zemberek-python` ablasyon karşılaştırmaları için korunur; çekirdek bağımlılıklara eklenmez.

## Durum
Önerilen *(Faz 0.12 ölçümü tamamlandı; onay bekliyor)*

## Tarih
2026-12-02

## Bağlantılar
- [docs/phases/faz-0.md](../phases/faz-0.md) (Görev 0.12)
- [docs/phases/faz-2.md](../phases/faz-2.md) (Görev 2.4)
- `scripts/bench_morph_analyzers.py`, `data/pilot/cache_pilot.jsonl`
