# ADR-009: Türkçe Morfolojik Analizör Seçimi (Guard / Önbellek Ön İncelemesi)

- **Durum:** Önerilen (Pilot Yetersiz — Önceki `lightweight_rule` Önerisi Geri Çekildi)
- **Tarih:** 2026-12-02 (Revize edildi)
- **Faz / Görev:** Faz 0.12 (`RQ2` öncül pilotu)
- **İlgili Belgeler:** [docs/phases/faz-0.md](../phases/faz-0.md), [docs/OPEN_QUESTIONS.md](../OPEN_QUESTIONS.md), [scripts/bench_morph_analyzers.py](../../scripts/bench_morph_analyzers.py), [data/pilot/cache_pilot.jsonl](../../data/pilot/cache_pilot.jsonl)

---

## Bağlam

SAYZEK-ATP, Türkçe sorgularda anlamsal önbelleğin (Faz 2) benzer görünen ancak morfolojik olarak zıt niyet taşıyan sorguları (ör. *"sil"* vs. *"silme"*, *"gönderdim"* vs. *"gönderdin"*, *"açabilir miyim"* vs. *"açar mısın"*, *"çıktı"* vs. *"çıktı mı"*) birbirine çarpıştırmamasını hedefler. `AGENTS.md` ve Faz 0.12 uyarınca `guard/` ve `cache/` modülleri yazılmadan önce üç aday morfolojik analizörün incelenmesi gerekmektedir:

1. `lightweight_rule`: Sıfır ek bağımlılıklı kural ve ek tarayıcı taban çizgisi.
2. `zeyrek`: Saf Python morfolojik çözümleyici (`zeyrek==0.2.0`).
3. `zemberek`: Bağlamsal belirsizlik çözücülü analizör (`zemberek-python==0.2.3`).

---

## Önceki Önerinin Geri Çekilmesi ve Pilot Yetersizliği

ADR-009'un ilk taslağında, 60 çiftlik `data/pilot/cache_pilot.jsonl` kümesi üzerindeki sonuçlara (`lightweight_rule` 40/40, `zeyrek` 38/40, `zemberek` 40/40) dayanılarak `lightweight_rule` birincil aday olarak önerilmiş ve Faz 0.12 erken biçimde kapatılmıştı. Yapılan bağımsız denetimde bu kararın metodolojik olarak dayanaksız olduğu saptanmıştır:

1. **Döngüsel Üretim ve Ezberleme (Circularity & Overfitting):** `lightweight_rule` kuralları ile 60 çiftlik pilot küme aynı ajan tarafından birlikte yazılmıştır. Ayrıca kural kodunda pilot kümeden gelen `"sifirlama"`, `"baglanti"` ve `"odeme"` sözcükleri doğrudan istisna olarak sabitlenmişti.
2. **Görünmeyen (Out-of-Pilot) Çiftlerde Çöküş:** Denetçi tarafından pilot küme dışından yazılan 22 yeni çift (12 pozitif, 10 sert negatif) üzerinde raporlanan sonuçlarda sıralama tersine dönmüştür:
   - `lightweight_rule`: **3/10** sert negatif yakalama, 9/12 pozitif koruma (`değiştirmedim`, `yapmadık`, `gitmiyorum`, `almadım`, `yazmamalıyım` gibi kişi eki almış çekimli olumsuzlukları kaçırmıştır; çünkü kural sözcük sonu varsayımı yapıyordu).
   - `zeyrek`: **10/10** sert negatif yakalama, 8/12 pozitif koruma.
   - `zemberek`: **9/10** sert negatif yakalama, 9/12 pozitif koruma.
   - Bu durum `AGENTS.md`'deki *"test sonucuna göre kural/metrik uydurmama"* ve 6. sert kapının (*bağımsız test negatifleri sabitlenmeden guard kuralı yazılmaz*) ruhuyla çelişmektedir.
3. **Soru (`question`) Kategorisinde Noktalama Sızıntısı:** Önceki betikte her üç analizör de `"?" in text` kontrolü yaptığı için `question` kategorisi morfoloji yerine noktalama ölçümüne dönüşmüş ve analizörleri ayırt etmemişti.
4. **Zeyrek Sarmalayıcı Dezavantajı:** Önceki `ZeyrekAnalyzer` yalnızca `word_parses[0]` çözümlemesine baktığı için isim-fiil eşseslilerinde yapay olarak dezavantajlı ölçülmüştü.
5. **Küçük Kategori Örneklemi:** Kategoriler `n = 5..8` çift içerdiğinden güven aralığı verilmeden yapılan yüzdesel kıyaslamalar aşırı belirsizdir (`8/8` için %95 Wilson GA `[%67.6, %100.0]`).

---

## Ölçüm Metodolojisi Düzeltmeleri Sonrası Ön Ölçüm (Karar Dayanağı Değildir)

Metodoloji hatalarını gidermek amacıyla `scripts/bench_morph_analyzers.py` güncellenmiştir:
- `"?" in text` noktalama sızıntısı üç analizörden de kaldırıldı (yalnızca morfolojik soru eki/edatı `mI` / `Ques` tespiti bırakıldı).
- Pilot kümeden ezberlenmiş `{"sifirlama", "baglanti", "odeme"}` istisna listesi `lightweight_rule` içinden çıkarıldı; buna karşılık yeni çekimli olumsuzlukları geçecek biçimde kural ezberletmesi **yapılmadı**.
- `ZeyrekAnalyzer` (`_select_zeyrek_parse`) deterministik biçimde `Ques` ve çekimli `Verb` çözümlemelerini (`_TENSE_TAGS`, kişi, `Neg`, `Able`) eşsesli ad çözümlemelerine tercih edecek biçimde güncellendi.
- Tüm oranlara %95 Wilson skor güven aralıkları (`wilson_ci`) eklendi.

Düzeltilmiş betiğin aynı (döngüsel) 60 çiftlik pilot üzerindeki çıktısı (`runs/morph-pilot/morph_benchmark.json`) yalnızca referans amaçlı **ön ölçüm**dür:

| Analizör | Init (ms) | Ort (ms/çift) | P50 (ms) | P95 (ms) | Sert Negatif Yakalama (%95 GA) | Pozitif Yanlış Red (%95 GA) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `lightweight_rule` | 0.00 | 0.0396 | 0.0360 | 0.0560 | 40/40 (%100.0, [%91.2, %100.0]) | 2/20 (%10.0, [%2.8, %30.1]) |
| `zeyrek` | 1213.86 | 3.3950 | 3.2331 | 5.4786 | 40/40 (%100.0, [%91.2, %100.0]) | 7/20 (%35.0, [%18.1, %56.7]) |
| `zemberek` | 5955.55 | 29.3514 | 22.6230 | 68.9815 | 40/40 (%100.0, [%91.2, %100.0]) | 6/20 (%30.0, [%14.5, %51.9]) |

| Kategori (`n`) | `lightweight_rule` | `zeyrek` | `zemberek` |
| :--- | ---: | ---: | ---: |
| `ability_permission` (8) | 8/8 (%100.0, [67.6, 100.0]) | 8/8 (%100.0, [67.6, 100.0]) | 8/8 (%100.0, [67.6, 100.0]) |
| `ascii_mixed` (5) | 5/5 (%100.0, [56.6, 100.0]) | 2/5 (%40.0, [11.8, 76.9]) | 3/5 (%60.0, [23.1, 88.2]) |
| `negation` (8) | 8/8 (%100.0, [67.6, 100.0]) | 8/8 (%100.0, [67.6, 100.0]) | 8/8 (%100.0, [67.6, 100.0]) |
| `paraphrase` (15) | 13/15 (%86.7, [62.1, 96.3]) | 11/15 (%73.3, [48.0, 89.1]) | 11/15 (%73.3, [48.0, 89.1]) |
| `person` (8) | 8/8 (%100.0, [67.6, 100.0]) | 8/8 (%100.0, [67.6, 100.0]) | 8/8 (%100.0, [67.6, 100.0]) |
| `question` (8) | 8/8 (%100.0, [67.6, 100.0]) | 8/8 (%100.0, [67.6, 100.0]) | 8/8 (%100.0, [67.6, 100.0]) |
| `tense_mood` (8) | 8/8 (%100.0, [67.6, 100.0]) | 8/8 (%100.0, [67.6, 100.0]) | 8/8 (%100.0, [67.6, 100.0]) |

**Önemli gözlemler:**
- `ZeyrekAnalyzer` (`_select_zeyrek_parse` düzeltmesiyle) bu kümede 40/40 yakalama oranına ulaşmış ve pozitif yanlış reddi 8/20'den 7/20'ye inmiştir; `P95 = 5.4786 ms/çift` gecikmesi `zemberek` (`68.9815 ms/çift`) ile karşılaştırıldığında ağ geçidi guard bütçesi açısından anlamlı biçimde daha uygundur.
- Buna rağmen 60 çiftlik küme `lightweight_rule` ile aynı taraftan üretildiği için karar verdirici kanıt değildir; bu nedenle **analizör seçimi henüz yapılmamıştır**.

---

## Kabul Koşulları (Faz 0.12'nin Kapatılması İçin Zorunlu)

ADR-009'un `Kabul Edildi` durumuna geçebilmesi ve `guard/` kodunun yazılabilmesi (Sert Kapı 6) için şu koşullar sağlanmalıdır:

1. **Bağımsız Değerlendirme Kümesi ve İkili Çapraz Etiketleme (Karar K5 — `2026-12-03`):** Kural veya analizör sarmalayıcılarını yazan taraftan bağımsız iki değerlendirici (**`D1`**, **`D2`** anonim kodlarıyla; yapay zekâ kullanmadan, repoyu görmeden ve birbirleriyle konuşmadan) 60'ar çift (Görev A: `20` `ayni_anlam` + `40` `tuzak`; `diger` dahil, `soru` çiftlerinin yarısı `?` işaretsiz) üretir ve birbirlerinin çiftlerini kör etiketler (Görev B). Birincil `0.12` ölçümü yalnızca yazar ile etiketleyicinin uyuştuğu çiftler (%30 dev / %70 salt okunur test bölünmesiyle) üzerinde yürütülür; uyuşmayan çiftler birincil ölçümden dışarıda bırakılıp sayı/kategori olarak ayrı raporlanır (`PREREG.md` §6).
2. **Yeterli Kategori Gücü:** Her kategoride %95 Wilson güven aralığını karar verebilir düzeyde daraltacak örneklem boyutu kullanılmalıdır.
3. **Bağımsız Yeniden Ölçüm:** `lightweight_rule`, `zeyrek` ve `zemberek` (ve gerekirse mevcut `deasciifier` aç/kapat kolu) bu bağımsız küme üzerinde yeniden koşulup gecikme + doğruluk ödünleşimiyle karar bağlanmalıdır.
4. **Regresyon Kapsamı:** Görünmeyen çekimli olumsuzluk kontrast çiftleri (`Değiştirdim`/`Değiştirmedim`, `Yaptık`/`Yapmadık`, `Gidiyorum`/`Gitmiyorum`, `Aldım`/`Almadım`, `Yazmalıyım`/`Yazmamalıyım`) ve noktalama bağımsız soru tespiti `tests/unit/test_cache_pilot_and_morph.py` içine regresyon testi olarak eklenmiştir.

---

## Bağımsız Küme: Dev Ayarı ve Önceden Kayıtlı Karar Kuralı (`2026-12-03`)

Görev B tamamlandı (`κ = 0,923`). Uyuşan 116 çift `dev = 31` / `test = 85` olarak bölündü; test donduruldu (`PREREG.md` §6). Analizörler yalnızca `dev` üzerinde ayarlandı.

**İmza v2 (dev ayarı):** İlk dev koşusunda üç analizörün ortak kaçırdığı tuzaklar, imzada hiç bulunmayan genel özelliklerden kaynaklanıyordu. Eklenen özellikler:
- İyelik eki (`P1sg`/`P2pl` ...): "dekontumu / dekontunuzu".
- Zamirin kişisi ve hâli: yalın, ilgi ve diğer hâller ayrı tutulur ("benim / onun").
- `-sIz` yokluk eki ("hasarsız / hasarlı").
- Olumsuzluk sayısı: önceki ikili bayrak yerine kaç kez geçtiği tutulur.

Ayrıca `lightweight_rule` için:
- Kişi ekli olumsuz çekim ("yapmadım"): ADR'de önceden kayıtlı eksik.
- Olumsuz emir ("yapmayın").
- Bitişik yazılmış soru eki ("yaparmısınız").
- `-mısınız` ekinin `2pl` olarak okunması.

Hiçbir dev kelimesi kurala sabitlenmedi. Yeni testler genel örnek cümlelerle yazıldı (`tests/unit/test_morph_signature_v2.py`).

**Dev sonucu (ayar sonrası, karar dayanağı değildir):**

| Analizör | Tuzak yakalama | Yanlış veto (aynı anlam) | `yazim_farki` yanlış veto | P95 ms/çift |
| :--- | ---: | ---: | ---: | ---: |
| `lightweight_rule` | 20/20 | 7/11 | 0/4 | 0,11 |
| `zeyrek` | 20/20 | 10/11 | 3/4 | 8,7 |
| `zemberek` | 20/20 | 9/11 | 3/4 | 84,2 |

**Gözlemler:**
- Sözlük tabanlı analizörler, deasciifier olmadan ASCII yazılmış cümleleri çözümleyemiyor.
- Yeniden ifade edilen çiftlerin büyük çoğunluğu her üç guard tarafından da engelleniyor, çünkü farklı kelimeler doğal olarak farklı kişi ve zaman eki taşıyor. Bu bir güvenlik açığı değil, isabet maliyeti; Faz 2'de embedding eşiğiyle birlikte değerlendirilecek.

**Karar kuralı:** `PREREG.md` §6 Aşama 4'te teste dokunulmadan sabitlendi ve `scripts/morph_eval.py` içindeki `decide` işlevinde uygulandı. Test sonucu ve karar bu bölümün altına eklenecek.
