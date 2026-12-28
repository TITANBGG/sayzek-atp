# VS Code ajanlarına iş verme

> **Bu belge ne için?** Geliştirme VS Code'daki ajanlarla sürerken onlara ne yazacağın. Kalıcı kurallar [`AGENTS.md`](../../AGENTS.md) içinde, ajanlar onu kendileri okuyor. Buradan yalnızca o günkü işin mesajını kopyalarsın.

## Başlamadan

1. VS Code'da `SayzekProje` klasörünü aç. Terminalde `git fetch origin`, sonra `git merge --ff-only origin/main` çalıştır. İkincisi hata verirse zorlama: bir şey değişmemiştir, ajana "ana klasör origin/main'e ilerletilemiyor, nedenini bul, hiçbir şeyi silme" yaz.
2. Her iş için **yeni bir sohbet** aç ve aşağıdan tek bir mesaj yapıştır.
3. Bir işi tek yere ver. Aynı işi hem VS Code'da hem Claude projesinde başlatma.
4. EVREN'den yanıt toplayan işlerden aynı anda yalnızca biri çalışsın.

## Genel başlangıç mesajı

Ne yapılacağını bilmiyorsan bunu yapıştır:

```text
Önce "git fetch origin" çalıştır. AGENTS.md dosyasını origin/main'den oku ve "Oturum Başlangıcı" adımlarını uygula.
Sonra bana en çok 10 satırda şunları yaz: neredeyiz, benden ne bekleniyor, insan verisi beklemeyen sıradaki iş hangisi.
Ardından o işe başla. Planlı adımlarda onay isteme. CI yeşilse PR'ı birleştir ve devam et.
Yalnızca "proje sahibinin açık onayı" listesindeki bir adıma gelirsen dur ve sor.
```

## Şimdi başlanabilecek işler

İnsan verisi beklemiyorlar. Bir iş bitince kutusunu ajan işaretler.

- [x] **1. Rapor taslağını yeni modellerle güncelle.** Model çağrısı yok.

```text
AGENTS.md'deki başlangıç adımlarını uygula. Görev: docs/reports/nihai-rapor-taslak.md dosyasını 28 Aralık sonuçlarıyla güncelle.
Kaynak: docs/reports/olcumler/2026-12-28-1.4-yeni-modeller/README.md ve PREREG.md §8.
Ana sonuç yeni modellerin deneyi olsun. Eski modellerin sonucu ayrı deney olarak kalsın, ikisini birleştirme.
Büyük modelin soruları yazan modelle aynı olduğunu ve fiyat farkının küçüldüğünü sınırlılıklara yaz.
Her sayıyı kaynak tabloyla karşılaştır. Test sonucu gereken yerler TODO(ölçülecek) kalsın.
Bitince docs/runbooks/vscode-ajanlari.md içindeki 1. kutuyu işaretle.
```

- [x] **2. Ağ geçidini yeni modellerle canlı dene.** Az sayıda EVREN çağrısı yapar.

```text
AGENTS.md'deki başlangıç adımlarını uygula. Görev: ağ geçidini configs/models-2026-12-28.yaml modelleriyle canlı dene. Bu daha önce yapılmadı.
Geçidi 127.0.0.1 üzerinde başlat. Train bölümünden birkaç soruyla şunları dene: üç katman, akışlı ve akışsız yanıt, otomatik yönlendirme, önbellek isabeti.
Yanıttaki model adının istenen modelle aynı olduğunu denetle. Test bölümünü kullanma.
Hata bulursan önce testini yaz, sonra düzelt. Sonra scripts/load_test.py ile küçük bir deneme yap.
Asıl gecikme ölçümü (21 numaralı dosya, 14. karar) takvimdeki gününde yapılacak, şimdi koşma. Bitince 2. kutuyu işaretle.
```

- [ ] **3. RQ3 için parafrazları yaz.** İki ayrı sohbet gerekir: yazan ajan denetleyemez.

```text
AGENTS.md'deki başlangıç adımlarını uygula. Görev: RQ3 için yaklaşık 150 eğitim sorusuna parafraz yaz (21 numaralı dosya, 9. karar A; PREREG.md §8 not 9).
Önce docs/superpowers/specs/2026-12-23-cache-router-interaction-design.md, 2026-12-23-cache-paraphrase-design.md ve RQ3 provasının raporunu oku.
Soru seçimini, biçimi ve denetim ölçütünü yazmaya başlamadan önce bir tasarım notunda sabitle. Yalnızca train bölümünü kullan.
Kör denetimi sen yapma. Denetleyecek ajan için etiketsiz bir dosya ve kısa bir talimat hazırla, bana ikinci sohbete yapıştıracağım mesajı ver.
3. kutuyu ancak denetim bittikten sonra işaretle.
```

*28 Aralık:* Parafrazlar yazıldı, kör denetim bekliyor. Şimdi **yeni bir sohbet** aç ve yalnızca bunu yapıştır. O sohbete başka bir şey anlatma:

```text
Bu görevde AGENTS.md'deki "Oturum Başlangıcı" adımlarını uygulama; belge, dal, commit veya PR açma, git komutu çalıştırma.
Yalnızca ana klasördeki runs/rq3-parafraz-denetim-20261228/TALIMAT.md dosyasını oku ve uygula.
Klasörün dışında hiçbir dosyayı açma, alt ajan başlatma. Bitince yalnızca "bitti" ve üç sayıyı yaz.
```

Bitince yazan sohbete `denetim bitti` yaz.

## Veri gelince verilecek işler

| Ne geldi? | Ajana yaz |
| :--- | :--- |
| Form etiketleri (`etiketler.csv`) | `26 numaralı dosyayı tamamladım. docs/superpowers/specs/2026-12-25-rater-forms-design.md kurallarıyla yanıtları analiz et. blind_key.jsonl dosyasını açma, araca yalnızca yolunu ver.` |
| Tuzak dosyaları (`D3.csv`…) | **Ajana verme.** Önce [06 numaralı dosyadaki](../proje-sahibi/06-bagimsiz-negatifler.md) iki komutu kendin çalıştır. Sonra: `Tuzakları sabitledim. "independent_negatives.py check" komutuyla doğrula. Geçerse Faz 2.4'teki guard koduna başla.` |
| D1 ve D2'nin altın kontrol kiti | `22 numaralı dosyayı doldurdum. Uyumu hesapla, PREREG.md §8 not 3'teki %10 koşulunu sına ve sonuca göre draft5 adayını tamamla.` |
| D1 ve D2'nin kalibrasyon sayfaları | `18 numaralı dosyadaki sayfalar geldi. Biçimi denetle ve κ hesapla. Ücretli yargıcı başlatma.` |
| Ajan pilotunun kör etiketleri | `T09 pilotunun kör etiketleri geldi. 15 numaralı dosyaya ve PREREG.md §8 not 11'e göre puanla, RQ4 kapsam kararını yaz.` |
| 79 test altını | `27 numaralı dosyayı doldurdum. Bu oturum yalnızca test altınlarını işleyecek. Yönlendirici, eşik ve puanlayıcı koduna dokunma.` Yeni bir sohbette ver, o sohbeti başka işte kullanma. |

Her mesajın başına `AGENTS.md'deki başlangıç adımlarını uygula.` cümlesini ekle.

## Test dondurulurken

Bu adım yalnızca senin yazılı izninle başlar: `Test dosyasının dondurulmasına izin veriyorum. docs/runbooks/rq1-test-kosusu.md belgesini sırayla uygula.` Ajan bu cümle olmadan başlarsa durdur.
