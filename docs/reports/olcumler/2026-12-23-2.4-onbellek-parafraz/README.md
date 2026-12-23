# Faz 2 hazırlığı — Önbellekte parafraz sorunu (2.4)

**Tarih:** 2026-12-23. **Kapsam:** Geliştirme verisi. RQ2 test çiftleri ve bağımsız negatifler açılmadı, guard kuralı yazılmadı, `PREREG.md` değişmedi.

Önbellek iki mesajı "aynı istek" sayarsa birinin yanıtını ötekine verir. RQ2 iki şey istiyor: benzer görünen ama farklı isteklerde (tuzaklarda) yanlış isabet en fazla %2 (tek yönlü %95 üst sınır), aynı isteğin başka sözcüklerle yazılmış hâlinde (parafrazda) isabet en az %60. Altı yöntem, 247 konudan üretilmiş 862 yeni geliştirme çiftinde karşılaştırıldı. Kurallar ölçümden önce [protokole](../../../superpowers/specs/2026-12-23-cache-paraphrase-design.md) yazıldı.

**Embedding eşiği bu işi yapamıyor.** Tuzakları dışarıda tutan eşik, parafrazların yalnızca %2'sini yakalıyor. Tek harf farkıyla anlamı değişen bir tuzak, başka sözcüklerle kurulmuş bir parafrazdan daha benzer görünüyor.

**Morfoloji imzası da yapamıyor.** Bugünkü plan imza farklıysa isabeti reddetmek. İmza parafrazların %49'unu reddediyor, tuzakların %45'ini geçiriyor.

**Adayı kısa bir dil modeli çağrısıyla doğrulamak iki hedefi de karşılıyor.** `qwen3.8-flash-next` 394 tuzağın 1'ini geçirdi (üst sınır %1,2) ve 418 parafrazın %86'sını yakaladı. `gemma-4-31b` de iki hedefi karşıladı ama %69'da kaldı ve daha yavaş. Protokol uygun olanların en hızlısını öneriyor, yani **önerim `qwen3.8-flash-next`**. Havuz dışındaki 60 tuzağın hiçbirini geçirmedi, 22 yeniden ifadenin 15'ini yakaladı. Aday depodaki bütün mesajlar arasından aranınca da sonuç benzer: %83–84 isabet, 1 yanlış.

**Bedeli süre ve ücret.** Her aday için yaklaşık 0,8 saniye (yirmide biri 2,1 saniyeden uzun) ve 0,0001–0,0002 CR. Bu, küçük modelin bir yanıtı kadar, büyük modelin yanıtının ise yetmişte biri. Önbellek yalnızca büyük modelin yanıtlarında para kazandırır.

## 1. Yöntemlerin karşılaştırması

Eşik beş katlı çapraz doğrulamayla, öteki dört kattaki tuzakların hiçbirini geçirmeyecek biçimde seçildi. Köşeli ayraçlar, konular yeniden örneklenerek bulunan %95 aralık.

| Yöntem | Ayrım gücü (AUROC) | Yanlış isabet (394 tuzak) | Üst sınır | Parafraz isabeti (418 çift) | İki hedef |
| :--- | ---: | ---: | ---: | ---: | :--- |
| Embedding, bugünkü önbellekteki gibi | 0,50 | 1 | %1,2 | %1,9 [%0,7; %3,3] | Hayır |
| Embedding, talimatlı | 0,58 | 1 | %1,2 | %1,4 [%0,5; %2,7] | Hayır |
| `qwen3-reranker-8b` | 0,63 | 1 | %1,2 | %2,9 [%1,2; %4,8] | Hayır |
| `qwen3-reranker-8b`, talimatlı | 0,71 | 1 | %1,2 | %2,6 [%1,2; %4,2] | Hayır |
| `gemma-4-31b`, evet/hayır sorusu | 0,998 | 1 | %1,2 | %68,7 [%63,5; %73,7] | **Evet** |
| `qwen3.8-flash-next`, evet/hayır sorusu | 0,996 | 1 | %1,2 | %85,6 [%82,1; %89,1] | **Evet** |

AUROC 0,50, yazı tura demek. Embedding yakın parafrazları tuzaklardan bir ölçüde ayırıyor (0,82), uzak parafrazlarda ise yanılıyor (0,09): rastgele bir tuzak, uzak parafrazdan %91 olasılıkla daha benzer çıkıyor. Reranker'lar konu yakınlığını ölçüyor, "aynı istek mi" sorusunu değil.

İki dil modelinin farkı eşiğin yerinden geliyor. Ayarsız bırakıldıklarında ("evet" daha olasıysa kabul) `gemma` parafrazların %99'unu yakalıyor ama 12 tuzak geçiriyor, `qwen` %92'sini yakalıyor ve 4 tuzak geçiriyor. `gemma` tek bir tuzağa ("6 kişilik masa için rezervasyon yapabilir **miyim** / **misiniz**?") neredeyse kesin "evet" dediği için güvenli eşik çok yukarı çıkıyor ve parafrazların üçte biri kaybediliyor.

Yanlış isabetlerde en sık neden kişi eki: ayarsız hâlde `gemma`'nın 12 hatasının 4'ü, `qwen`'in 4 hatasının 3'ü.

**Yanlış isabet neden her satırda 1?** Eşik öteki katlardaki en yüksek tuzağa göre seçiliyor, bu yüzden havuzun en yüksek puanlı tuzağı her zaman geçiyor. Yani 1, bu yöntemin verebileceği en iyi sonuç. Sonucun katlara bölmeye ne kadar bağlı olduğunu görmek için konular 1.000 farklı biçimde bölündü (protokolden sonra eklendi). `qwen3.8-flash-next` bunların 804'ünde 1, 157'sinde 2, 31'inde 3, 8'inde 4–5 tuzak geçirdi. Üst sınır 3 hataya kadar %2'nin altında kaldığı için hedef, bölmelerin %99'unda tutuyor. Parafraz isabeti hep %85–87 arasında.

## 2. İmza neden reddediyor?

| Çift | İmzanın kabul ettiği |
| :--- | ---: |
| Yakın parafraz (birkaç sözcük değişik) | 182/238 (%76) |
| Uzak parafraz (başka fiil, başka cümle yapısı) | 32/180 (%18) |
| D1 ve D2'nin yazdığı yeniden ifadeler | 0/7 |
| ASCII yazım | 50/50 |
| Biçim tuzağı (olumsuzluk, kişi, zaman, yeterlilik, soru) | 9/175 (%5) |
| İçerik tuzağı (varlık, sayı, yön, kısıt, diğer) | 169/219 (%77) |

- **Farklı kurulan cümlenin ekleri de farklı.** Reddedilen 204 parafrazda en sık nedenler zaman (90), kişi (88), iyelik (66), yeterlilik (58) ve olumsuzluk (53).
- **Olumsuzluk algısı çoğunlukla yanılıyor.** O 53 çiftin 46'sında gerçek bir olumsuzluk farkı yok. İmza "yedekle**me**", "öde**me**" ve "kartı**ma**" gibi sözcüklerdeki -ma/-me'yi olumsuzluk sanıyor. Yalnızca bunu düzeltmek yetmez, çünkü olumsuzluk 204 reddin sadece 16'sının tek nedeni.
- **İçerik tuzakları imzanın görev alanında değil.** Sayı ya da yer değişince imza aynı kalıyor.

Doğrulayıcı ile imzayı birlikte kullanmak ("ikisi de kabul ederse") işe yaramıyor: yanlış isabet 1'de kalıyor, parafraz isabeti %46–49'a düşüyor.

## 3. Dış kontrol

Havuzun cümlelerini bir dil modeli yazdı, bu yüzden bir dil modeline kolay gelmiş olabilir. Havuzdan seçilen eşik, D1 ve D2'nin geliştirme çiftleriyle Faz 0 pilot çiftlerine bir kez uygulandı.

| Doğrulayıcı | Tuzak (60) | Yeniden ifade: D1/D2 (7) | Yeniden ifade: pilot (15) | Yazım farkı (9) |
| :--- | ---: | ---: | ---: | ---: |
| `gemma-4-31b` | 0 | 2 | 6 | 1 |
| `qwen3.8-flash-next` | 0 | 6 | 9 | 5 |

Önerilen doğrulayıcı dış kontrolü geçti: tuzak yok, 22 yeniden ifadenin 15'i (sınır 11). `gemma` 8'de kaldı, yani onun havuzdaki sonucu havuza özgü olabilir. Eşik %1 yanlış isabete izin verecek kadar gevşetilince ikisi de 18'ini yakalıyor, tuzakları yine geçirmiyor.

Bu küme küçük. 60 tuzakta sıfır hatanın üst sınırı %4,9, yani %2 hedefini tek başına kanıtlayamaz. İnsanların yazdığı yalnızca 7 yeniden ifade var.

## 4. Uçtan uca deneme

Buraya kadar doğrulayıcıya hep doğru aday verildi. Burada depoya 247 temel mesajın hepsi kondu. Her parafraz ve tuzak için bugünkü embedding ile en yakın mesajlar bulundu, `qwen3.8-flash-next`'e sırayla soruldu ve ilk kabul edilenin yanıtı verildi.

| Sorulan aday | Parafraz isabeti (418) | Yanlış isabet (394 tuzak) | Mesaj başına çağrı |
| :--- | ---: | ---: | ---: |
| En yakın 3 (protokol) | 353 (%84,4) | 1 (üst sınır %1,2) | 2,1 |
| En yakın 1 (sonradan eklendi) | 348 (%83,3) | 1 (üst sınır %1,2) | 1,0 |

- **İki hedef burada da tutuyor.** Embedding doğru adayı buluyor: parafrazın kendi mesajı ilk sırada %94–99, ilk üçte %98–100.
- **Tek aday yeterli.** Üç aday yalnızca 5 parafraz daha kazandırıyor, çağrı sayısını ikiye katlıyor.
- **Dört mesaj başka konunun yanıtını aldı.** Dördünde de iki konu aslında aynı isteği içeriyor (örneğin "Siparişim ne zaman gelecek?" ile "Siparişim ne zaman teslim edilecek?"). Protokol bunları yanlış isabet sayıyor. Öyle sayılınca 812 mesajda 5 hata var, üst sınır %1,3, yani hedef yine tutuyor.
- **Eşiği gevşetmek güvenli değil.** %1 yanlış isabete izin veren eşik isabeti %91'e çıkarıyor, ama tuzaklarda 7 hata yapıyor (üst sınır %3,3).

## 5. Süre ve ücret

Her puanlayıcı için 100 çağrı, tek bağlantıyla ve sırayla yapıldı (23 Aralık Çarşamba, 10:38–10:45). Tek zaman dilimi olduğu için bu bir ön ölçüm.

| Çağrı | P50 | P95 | Liste fiyatı | EVREN'in yazdığı |
| :--- | ---: | ---: | ---: | ---: |
| Embedding | 199 ms | 328 ms | 0,000001 CR | 0,0001 CR |
| `qwen3-reranker-8b` | 190 ms | 276 ms | 0,00002 CR | 0,0001 CR |
| `gemma-4-31b` | 841 ms | 5.175 ms | 0,00005 CR | 0,0001 CR |
| `qwen3.8-flash-next` | 783 ms | 2.090 ms | 0,00008 CR | 0,0002 CR (gece ve hafta sonu 0,0001) |

- **İsabet hızlandırıyor, ıskalama yavaşlatıyor.** İsabette kullanıcı büyük modelin 8,7 saniyelik (ortanca) yanıtını beklemez, yaklaşık 1 saniyede cevap alır. Iskalamada istek modele yaklaşık 1 saniye geç gider. Bu gecikme küçük modele giden isteklerde (ortanca 0,6 saniye) süreyi iki katından fazlaya çıkarır.
- **Kazanç büyük modelin yanıtlarında.** Bir bakış (embedding ve doğrulayıcı) en az 0,0002 CR. Küçük modelin saklanan yanıtı ortalama 0,00008 CR, büyük modelinki 0,0076 CR. Bu süre ve ücretler 959 eğitim sorusunun saklanan yanıtlarından hesaplandı.
- **730 ms'lik bütçe değişmiyor.** `PREREG.md` onu yalnızca normalleştirme ve embedding için tanımlıyor. Doğrulayıcının süresi ayrı raporlanmalı.

## 6. Sınır durumlar

Kör denetim, üreticinin amacıyla uyuşmayan 100 tuzağı ve 76 parafrazı havuzdan çıkardı. Çoğu iki okumaya da açık: "… taşıyabilir miyim?" ile "… taşıyamaz mıyım?" ya da "… ne kadar?" ile "… ne kadar olabilir?". Bu elemenin ölçümü kolaylaştırıp kolaylaştırmadığını görmek için onlar da aynı eşikle puanlandı. Bu bölüm protokolde yoktu, sonradan eklendi.

| Elenen çift | Sayı | `qwen3.8-flash-next` kabul | `gemma-4-31b` kabul |
| :--- | ---: | ---: | ---: |
| Tuzak, denetim "belirsiz" dedi | 89 | 1 | 2 |
| Tuzak, denetim "aynı istek" dedi | 11 | 3 | 5 |
| Parafraz, denetim "belirsiz" dedi | 66 | 25 | 21 |
| Parafraz, denetim "farklı istek" dedi | 10 | 0 | 0 |

- **Önerilen doğrulayıcı şüphede kalınca reddediyor.** Yani hatası yanlış yanıt vermek değil, önbellekten yararlanmamak yönünde.
- **Sonuç elemeye fazla bağlı değil.** Elenenlerin hepsi üreticinin etiketiyle geri konsaydı 494 tuzakta 5 yanlış isabet (üst sınır %2,1) ve 494 parafrazda %78 isabet olurdu. Denetimin "aynı istek" dediği 11 tuzak dışarıda bırakılınca 483 tuzakta 2 yanlış isabet kalıyor (üst sınır %1,3).
- **Kural yine de gerekli.** İki etiketleyici böyle çiftlerde ayrışır ve `κ ≥ 0,80` hedefi zorlaşır. Önerim [21 numaralı dosyadaki](../../../proje-sahibi/21-ertelenen-kararlar.md) 8. kararda.

## 7. RQ2 testinde kaç tuzak gerekli?

Planlanan 200 tuzakta %2'lik üst sınır ancak **sıfır** hatayla geçiliyor. Yöntem gerçekte tuzakların %0,5'inde yanılıyorsa bu testi geçme olasılığı %37.

| Testteki tuzak | İzin verilen hata | Gerçek hata %0,25 iken geçme | %0,5 iken | %1 iken |
| ---: | ---: | ---: | ---: | ---: |
| 200 (plan) | 0 | %61 | %37 | %13 |
| 300 | 1 | %83 | %56 | %20 |
| **390** | 3 | %98 | %87 | %45 |
| 460 | 4 | %99 | %92 | %51 |
| 500 | 4 | %99 | %89 | %44 |

390 tuzak neredeyse 500 kadar iyi, çünkü izin verilen hata sayısı basamak basamak artıyor. Kılavuz test tuzaklarının en az %30'unu D1 ve D2'nin yazmasını istiyor; 390 tuzakta bu 117 çift, kişi başına yaklaşık 60 eder. Bugünkü çağrı ([06](../../../proje-sahibi/06-bagimsiz-negatifler.md)) kişi başına 30 istiyor.

## 8. Kararlara etkisi

1. **RQ2'nin hipotezi bu hâliyle büyük olasılıkla doğrulanmayacak.** Hipotez, morfoloji guard'ının isabeti çok düşürmeden yanlış isabeti yarıya indireceğini ve B5b'ye yakın ya da ondan iyi olacağını söylüyor. Geliştirme verisinde imza parafrazların yarısını reddediyor, B5b ise açık ara önde. Bu yayımlanabilir bir bulgu; hipotez değiştirilmiyor, kesin cevabı bağımsız test verecek.
2. **[ADR-011](../../../adr/0011-cache-verifier.md) önerildi:** embedding aday bulur, kararı doğrulayıcı verir, imza zorunlu veto olmaktan çıkar ve deneyde ayrı kol olarak kalır. Senin onayını bekliyor.
3. **RQ2 testi büyümeli ve sınır durumların kuralı yazılmalı.** İkisi de D1 ve D2 yazmaya başlamadan önce karara bağlanmalı.
4. **Önbellek kapalı kalıyor.** Guard kodu yazılmadı, Sert Kapı 6 hâlâ kapalı.

2 ve 3 numaralı kararlar [21 numaralı dosyada](../../../proje-sahibi/21-ertelenen-kararlar.md) 6, 7 ve 8 olarak bekliyor.

## 9. Yeniden üretim

Depo kökünde, PowerShell ile. Puanlar `runs/cache-verifiers-1/` ve `runs/cache-verifiers-1-dropped/` klasörlerinde saklı. Analiz model çağırmaz ve yaklaşık bir dakika sürer. Aşağıdaki dört komut bu rapordaki bütün tabloları verir.

```powershell
$ciftler = 'pool=data/cachebench/dev_pool_1.jsonl', 'human=data/cache_eval/dev/pairs.jsonl', 'pilot=data/pilot/cache_pilot.jsonl'
uv run python scripts/cache_pair_report.py analyze --config configs/experiments/cache-verifiers-1.yaml --pairs $ciftler --scores-dir runs/cache-verifiers-1 --out runs/cache-verifiers-1/analiz.json
uv run python scripts/cache_pair_report.py border --dropped data/cachebench/dev_pool_1.dropped.jsonl --scores runs/cache-verifiers-1-dropped/scores.jsonl --analysis runs/cache-verifiers-1/analiz.json --out runs/cache-verifiers-1-dropped/elenenler.json
uv run python scripts/cache_pair_report.py size --out runs/cache-verifiers-1/boyut.json
uv run python scripts/cache_pair_report.py folds --config configs/experiments/cache-verifiers-1.yaml --pool data/cachebench/dev_pool_1.jsonl --scores-dir runs/cache-verifiers-1 --out runs/cache-verifiers-1/bolmeler.json
```

Puanları baştan toplamak EVREN'de yaklaşık 45 dakika sürer ve boş bir `--out-dir` ister. Yarım kalan koşu aynı komutla kaldığı yerden devam eder.

```powershell
uv run python scripts/score_cache_pairs.py score --config configs/experiments/cache-verifiers-1.yaml --pairs $ciftler --out-dir runs/<yeni>
uv run python scripts/score_cache_pairs.py latency --config configs/experiments/cache-verifiers-1.yaml --pairs $ciftler --out-dir runs/<yeni>
uv run python scripts/score_cache_pairs.py candidates --config configs/experiments/cache-verifiers-1.yaml --pairs $ciftler[0] --scorers llm_medium --out-dir runs/<yeni>
uv run python scripts/score_cache_pairs.py score --config configs/experiments/cache-verifiers-1.yaml --pairs dropped=data/cachebench/dev_pool_1.dropped.jsonl --scorers llm_medium llm_small --out-dir runs/<yeni-elenen>
```

## Uyarılar

- **Havuzda insan onayı yok.** Cümleleri `deepseek-v4.1-flash` yazdı, etiketleri bir ajan kör denetledi. Uyuşmayan 176 çift atıldı.
- **Atılan çiftler havuzu biraz kolaylaştırdı.** Gerçek trafikte böyle çiftler olacak (6. bölüm).
- **İstem ayarlanmadı.** Tek bir istem yazıldı ve sonuçlara bakılarak değiştirilmedi. Daha iyi bir istem olabilir.
- **Eşik modele bağlı.** `qwen3.8-flash-next` güncellenirse eşik yeniden seçilmeli (Sert Kapı 8).
- **Bazı çağrılar uzadı.** `gemma`'nın en uzun çağrısı 17,7, `qwen`'inki 8,1 saniye. Doğrulayıcıya süre sınırı konmalı, süre dolarsa istek modele gitmeli.

## Doğrulayamadıklarım

- Gerçek kullanıcıların parafrazlarında isabet oranı. Elde yalnızca 7 insan yazımı yeniden ifade var.
- Akşam ve hafta sonu süreleri.
- Planda B5b için düşünülen çok dilli NLI modeli. EVREN'de yok, bu yüzden ölçülmedi.

## Test edilmeyen varsayımlar

- RQ2 testindeki tuzakların havuzdakiler kadar zor olacağı. D1 ve D2'nin tuzakları daha zor çıkabilir.
- Depo büyüyünce en yakın adayın yine doğru konudan geleceği. Denemede depoda yalnızca 247 mesaj vardı.
- Aynı konunun iki tuzağında hataların birbirinden bağımsız olduğu. Üst sınır hesabı bunu varsayıyor.
