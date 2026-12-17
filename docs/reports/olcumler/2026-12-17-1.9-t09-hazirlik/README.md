# Faz 1.9 · T09 hazırlık raporu

17 Aralık 2026 · **Ölçüm araçları hazır. T09 açık.** [Tasarım](../../../superpowers/specs/2026-12-17-t09-pilot-design.md) ve [sahip karar formu](../../../proje-sahibi/15-t09-pilot.md)

20 farklı eğitim bileşeninden alınan [görevlerin](../../../../data/t09/README.md) SHA-256 değeri `ed60d1fa0ff2219342c22a61d6b40022b4d6aa7246fc21c54a15f5749fc158fb`. Araç simülatörü 20 referans iziyle doğru son durumu ve tam iz puanını verdi. Bu kontrolün girdisi görevlerin kendi beklenen çağrılarıydı.

## İki görevlik bağlantı kontrolü

Windows'ta `t09` ek grubu kuruldu. LangGraph 1.3.4, OpenAI SDK 3.62.2. Planlayıcı ve yürütücü `medium` kullandı. Ağ geçidi yalnızca `127.0.0.1:8000` adresinde dinledi. 12 isteğin tamamı saf geçişten HTTP 200 ile döndü. Hepsinde telemetri maskelemesi açıktı.

| Eğitim görevi | Çağrı | Gözlenen davranış |
| --- | ---: | --- |
| `rb1-agn-001-03` | 6 | Beklenmeyen çağrının ardından araç beklenen yanıtta çağrı gelmedi. Bölüm durdu. |
| `rb1-agn-003-01` | 6 | İlk beklenmeyen işlemden sonra beklenen iz tamamlandı ve özet çağrısı yapıldı. Fazladan işlem tam iz puanını engelledi. |

İki görevin de tam iz puanı 0 oldu. Bu gözlemlerden eşik, geçerlilik oranı veya RQ4 kararı çıkarılmadı. **11.976 girdi + 1.074 çıktı, 0 önbellek girdisiyle 13.050 ağırlıklı token** kullanıldı. Tavan 200.000 idi. Koşturucu toplamı ağ geçidinin 12 telemetri kaydıyla eşleşti.

- `runs/t09-smoke-20261217/` içinde `trace.jsonl`, `summary.json` ve 12 satırlık kör CSV denemesi bulunur. Etiket hücreleri boş. Gerçek etiket hesabı yapılmadı.
- Ağ geçidi telemetrisi `runs/t09-gateway-20261217/telemetry.jsonl` yolundadır. Ham yanıtlar repoya alınmadı.
- Aynı hazırlığı denemek için tasarımdaki kurulumu ve yerel ağ geçidini kullanarak `uv run python -m scripts.t09_pilot --out-dir runs/t09-smoke-YYYYMMDD` çalıştırılabilir. Her yeni canlı çağrı için ayrıca bütçe gerekir.

## Karar bekleyenler

Sahip, eşikleri ve yazılı kapsam kuralını pilot öncesi sabitlemeli, bütçeyi onaylamalı ve kör etiketleyiciyi atamalı. İki düzenin çalıştırılması, kör etiketlerin toplanması, tek hesap ve yazılı karar Ocak 2027 planında. Son tarih 31 Ocak. Asıl pilotun oranları ve karışıklık matrisi `TODO(ölçülecek)`.

## Uyarılar

- Çalışma sırasında ayrı bir işlem `bee4a80` commit'ini oluşturup dala gönderdi. O sırada koşturucunun ilk testi ve bağımlılık kayıtları hazırdı, koşturucu tamamlanmamıştı. Bu ara commit tam kontrol öncesinde oluştu ve geçmişi korundu. Sonraki commit öncesi tam kontrol geçti.
- T03 pilot denetimi 9 uyarı verdi. Sızıntı ihlali yoktu. Zemberek testleri 57 kullanımdan kaldırma uyarısı üretti. Mevcut bir test beklenen başarısızlık durumunda kaldı.
- 160 eğitim görevinin 68'i tanımlı araç çıktıları ve tam iz koşulunu sağladı. Kısa kullanıcı metni ve görünür araç listesi, kör etiketleyicinin erişebildiği bağlamı sınırlar.

## Doğrulayamadıklarım

Asıl pilotun uçtan uca görev başarısı, adım doğruluğu ve araç geçerlilik oranları ölçülmedi. Sahip onayı ve insan etiketleri bekleniyor.

## Test edilmeyen varsayımlar

Çok turlu token tahmininin gerçek kullanıma yakınlığı ve önerilen eşiklerin RQ4 için yeterliliği henüz sınanmadı.
