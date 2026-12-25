# Ablasyon C: yönlendirici ile cascade birlikte

25 Aralık 2026'da, hiçbir sonuç hesaplanmadan önce yazıldı. Planın ablasyon matrisinde C satırı "yönlendirici + cascade" ([PLAN](../../PLAN.md), bölüm 4). Bugünkü RQ1 tablolarında bu satır yok. Test bir kez koşulacağı için C'nin tanımı test dondurulmadan belli olmalı.

## Soru

Görev türü kuralının seçtiği katmandan başlayıp güven düşükse bir üst katmana geçmek, kuralın kendisinden iyi mi?

C hiçbir zaman kuraldan ucuz olamaz: aynı katmandan başlar ve yalnızca çağrı ekler. Bu yüzden tek kazanç puan olabilir.

## Kurallar

- **Veri:** Yalnızca 1.119 puanlanabilir train sorusu ve depodaki ilk yanıtlar. Val sonucu hesaplanmaz, çünkü beş kez kullanıldı. Test açılmaz. Yeni model çağrısı yok.
- **Katmanlar:** 12. karardan sonraki RQ1 katmanları.
- **Yönlendirici:** Görev türü kuralı. İki RQ1 karşılaştırmasını da geçen tek yönlendirici o.
- **Çapraz doğrulama:** Kaynak grupları bölünmeyen beş kat (`build_grouped_folds`, tohum 42). Kural, sıcaklıklar ve eşik her katta öteki dört kattan öğrenilir.
- **Güven:** B4'teki gibi, kalibre edilmiş logprob güveni. Eşik adayları 0,50'den 0,95'e 0,05 adımla.
- **Eşik seçimi:** B4'ün kayıtlı kuralı: B1'den en çok 3 puan düşük kalan en ucuz eşik.
- **Eğri:** On eşiğin hepsi ayrıca katların dışında puanlanır. Bu eğri betimleyicidir, eşik ondan seçilmez.
- **Aralık:** RQ1 tablolarındaki kümeli bootstrap (10.000 örnekleme, trafik ağırlıklı makro puan).

## Okuma

C, ancak şu ikisi birlikte tutarsa yararlı sayılır:

1. C − kural farkının %95 aralığının alt sınırı 0'ın üstünde.
2. C, "hep orta"dan ucuz.

Tutmazsa ağ geçidine bu birleşim yazılmaz ve C, 3. raporda olumsuz ablasyon sonucu olarak verilir. Tutarsa testte koşulacak tanım bir öneri olarak proje sahibine yazılır. İki durumda da `PREREG.md` değişmez.
