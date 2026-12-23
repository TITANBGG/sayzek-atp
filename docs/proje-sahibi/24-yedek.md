# 24 — `runs/` klasörünü bilgisayarın dışına kopyala

> **Senden şunu yapmanı istiyorum:** Harici bir disk tak ve tek bir komut çalıştır. Yaklaşık 5 dakika sürer.

## Neden?

Topladığımız bütün model yanıtları yalnızca bu bilgisayardaki `runs/` klasöründe. Git'e girmiyor ve bildiğim kadarıyla başka kopyası yok. Disk bozulursa yanıtları yeniden toplamak günlerce EVREN kotası ister. Modeller aynı yanıtları bir daha vermeyeceği için yayımladığımız tablolar da yeniden üretilemez.

## Ne zaman?

4. aşamanın PR'ı açıldıktan sonra bir kez. Sonra her büyük toplamadan sonra ben hatırlatırım.

## Adımlar

1. Ana proje klasörünü aç, boş bir yere sağ tıkla, **Terminalde Aç**'ı seç.
2. Aşağıdaki komutta `E:` yerine kendi diskinin harfini yaz ve çalıştır:

   ```powershell
   robocopy runs E:\sayzek-yedek\runs /E /XD tmp-router-unit /R:1 /W:1 /NFL /NDL /NP
   ```

3. Sondaki özet tabloda **FAILED** sütunu 0 olmalı. Değilse tabloyu kopyalayıp bana gönder.

Bu bilgisayarda aynı diske denedim: 18.670 dosya, 1,5 GB, hatasız. Harici disk daha yavaş olabilir. Aynı komutu sonra yeniden çalıştırırsan yalnızca yeni ve değişen dosyalar kopyalanır, eskiler silinmez. `tmp-router-unit` okunamayan eski bir geçici klasör, onu atlıyor.

Harici diskin yoksa kopyayı masaüstüne al, ZIP yap ve yalnızca senin erişebildiğin bir bulut klasörüne yükle.

**Kopyayı kimseyle paylaşma.** İçinde D1 ve D2'nin görmemesi gereken cevap anahtarları var.

## Durum

- [ ] Kopyaladım, FAILED 0 (tarih: ____)
