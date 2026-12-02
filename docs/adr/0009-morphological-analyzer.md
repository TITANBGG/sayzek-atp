# ADR-009: Türkçe Morfolojik Analizör Seçimi

## Bağlam
Türkçe eklemeli bir dil olduğu için embedding benzerliği yüksek olan sorgular olumsuzluk (`sil` / `silme`), kişi eki (`gönderdim` / `gönderdin`), zaman/kip (`geldi` / `gelecek`), soru veya yeterlilik/izin (`açar mısın` / `açabilir miyim`) ekleriyle tamamen zıt niyet taşıyabilir. Morfoloji guard'ın bu farkları yakalaması için ham metin (kök bulma kapalı) üzerinde çalışan hızlı ve doğru bir Türkçe morfolojik analizöre ihtiyaç vardır.

## Karar
Faz 0 pilotunu bekliyor. *(Faz 0.12 RQ2 öncül pilotunda **hafif kural**, **Zeyrek** ve **Zemberek** doğruluk, kategori bazında ayrım ve gecikme açısından karşılaştırılıp seçilecektir.)*

## Alternatifler
- **Hafif kural / ek sözlüğü:** Sıfır dış bağımlılık ve çok düşük gecikme (< 1 ms); çekim/ünlü uyumu istisnalarında kapsam sınırı olabilir.
- **Zeyrek (saf Python):** Kurulumu kolay, ek bağımlılık gerektirmez; belirsizlik çözümü (disambiguation) olmadığında aday sayısı ve gecikme ölçülmelidir.
- **Zemberek (JVM / gRPC veya köprü):** Türkçe morfolojide yüksek doğruluk; JVM/süreç yönetimi ve seri hale getirme gecikmesi araştırma prototipine ek karmaşıklık getirebilir.

## Sonuçlar
- Seçim ölçütleri ve kategori bazında pilot sonuçları Faz 0 sonunda bu ADR'ye işlenip durum `Kabul Edildi` yapılacaktır.

## Durum
Önerilen

## Tarih
2026-12-02

## Bağlantılar
- [docs/phases/faz-0.md](../phases/faz-0.md) (Görev 0.12)
- [docs/phases/faz-2.md](../phases/faz-2.md) (Görev 2.4)
