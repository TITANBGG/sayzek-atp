# 23 — RouteLLM karşılaştırmasını Kaggle'da bir kez çalıştır

> **Senden şunu yapmanı istiyorum:** Hazırladığım iki dosyayı Kaggle'a yükle, tek bir hücre çalıştır, çıkan dosyayı bana geri getir. Yaklaşık 15 dakika sürer (benim tahminim). Acil değil, 10 Şubat 2027'den önce olması yeterli: eşik, test açılmadan seçilmiş olmalı. Test istemleri için 16 Şubat dolayında aynı adımları bir kez daha isteyeceğim.

## Neden?

Plandaki `B3a` temel çizgisi, başkalarının eğittiği hazır bir yönlendirici: RouteLLM. Kendi yönlendiricimizin ondan iyi olup olmadığını söyleyebilmemiz için onu da aynı sorularda denememiz gerekiyor. Yerel bilgisayarda model çalıştırmama kararı aldığımız için bunu ben yapamıyorum. EVREN'de de bu model yok.

Model küçük (1,1 GB) ve soruları cevaplamıyor, her soru için yalnızca bir zorluk puanı veriyor.

## Adımlar

1. **Dosyaları bul.** Ana proje klasöründe `runs/routellm_kaggle/` içinde iki dosya var:
   - `questions.jsonl`: 1.750 train ve val sorusu. Doğru cevaplar ve test soruları içinde **yok**.
   - `routellm_scores.py`: puanlayan betik.
2. **Kaggle'a yükle.** kaggle.com → **Create → New Dataset** → iki dosyayı birlikte bırak. Adı `routellm-kit` olabilir. Görünürlük **Private** kalsın.
3. **Notebook aç.** **Create → New Notebook**. Sağ panelde:
   - **Add Input** ile `routellm-kit` veri setini ekle.
   - **Accelerator:** GPU T4 x2. **Internet:** On. (Internet için Kaggle telefon doğrulaması isteyebilir.)
4. **Şu hücreyi çalıştır:**

   ```
   !K=$(dirname "$(find /kaggle/input -name routellm_scores.py | head -1)"); python "$K/routellm_scores.py" score --questions "$K/questions.jsonl" --out-dir /kaggle/working/routellm && cd /kaggle/working && zip -r routellm.zip routellm && cat routellm/routellm_manifest.json
   ```

   Sonunda `"questions": 1750` yazan kısa bir özet görmelisin.
5. **İndir.** Sağdaki **Output** bölümünden `routellm.zip` dosyasını indir, `runs/routellm_kaggle/gelen/` klasörüne koy.

Hücreyi ikinci kez çalıştırırsan "dosya zaten var" hatası verir. Önce `!rm -r /kaggle/working/routellm` çalıştır.

Başka bir hata çıkarsa son satırlarını kopyalayıp bana gönder, düzeltmeye uğraşma.

## Durum

- [ ] Çalıştırdım, `routellm.zip` klasörde (tarih: ____)

Bitince bana "23 numaralı dosyayı doldurdum" de. Eşiği train sorularında ben seçerim, val'e yalnızca bir kez bakarım ve [tablodaki](../reports/olcumler/2026-12-23-1.4-temel-cizgiler/README.md) boş satırı doldururum. Sonuç ne çıkarsa çıksın yayımlanır.
