# Temel karşılaştırmalar ve tek komutla yeniden üretim

23 Aralık 2026'da, aşağıdaki yeni satırların hiçbiri hesaplanmadan önce yazıldı. Çalışma yalnızca train ve val ile yapılır. `PREREG.md`, etiketler ve resmî puanlayıcı değişmez.

## Neden gerekiyor?

1. **Rastgele çizgi (B2) tek bir yönlendiriciye göre kurulmuş.** Kod yalnızca ilk yönlendiricinin katman paylarını kopyalıyor. Bu yüzden 17 Aralık'ın iki raporu aynı ad altında iki farklı sayı veriyor (83,68 ve 77,35).
2. **B3a adı yanlış yerde.** Planda B3a, hazır eğitilmiş RouteLLM. Kodda ise kendi kelime kuralımız ve doğrusal modelimiz bu adı taşıyor. RouteLLM hiç koşulmadı.
3. **Görev türü kuralı uygulanabilir değil.** Kural sorunun paketini etiketten biliyor, ağ geçidi bilemez.
4. **"Hep orta" satırı yok.**
5. **`make reproduce` RQ1 tablolarını üretmiyor.** Boş bir kopyada "yapılacak bir şey yok" deyip başarı koduyla çıkıyor.

## Karşılaştırma tablosu

Bütün politikalar aynı val soruları, aynı ilk yanıt ve aynı ağırlıklarla puanlanır.

| Ad | Politika |
| :--- | :--- |
| B0, orta, B1 | Her soru küçük, orta ya da büyük modele |
| B3a | RouteLLM'in hazır BERT yönlendiricisi (`routellm/bert_gpt4_augmented`) |
| B3b | kNN |
| B3c | Kendi yönlendiricilerimiz: kelime kuralı, doğrusal model, iki aşamalı model (aday 26) |
| Tür kuralı | Sayısal sorular büyük, kalanı küçük modele. Tür etiketten okunur |
| Tür kuralı, tahminli | Aynı kural, tür embedding'den tahmin edilir |
| B4, B6 | Kalibre cascade ve oracle |

**B2, her politika için ayrı hesaplanır** ve tek bir çekiliş değil, beklenen değerdir:

- **Aynı oranda rastgele:** politikanın katman payları bütün sorulara rastgele dağıtılır.
- **Paket içinde rastgele:** paylar her paketin kendi içinde korunur, yalnızca hangi soruların seçildiği rastgeledir.

**Türü tahmin eden model:** mevcut `EmbeddingLogisticRouter`, varsayılan ayarlarla. Hedef olarak sorunun paketinin kurala göre gideceği katman verilir. Ayar aranmaz.

**RouteLLM:** OpenAI anahtarı istemeyen tek hazır yönlendirici BERT olanı, diğer ikisi ücretli embedding çağrısı yapıyor, dördüncüsü Llama tabanlı. Yerel donanımda model koşulmadığı için Kaggle'da çalıştırılır. Yalnızca soru metni verilir. Eşik train'de seçilir: B1'e göre kaybı en fazla 3 puan olan en ucuz eşik. Val'e bir kez bakılır.

## Sabit okuma kuralları

1. Bir politika **rastgeleden iyi** sayılır, eğer aynı oranda rastgeleye göre farkının %95 aralığı tamamen 0'ın üstündeyse.
2. Bir politika **görev türünden fazlasını katıyor** sayılır, eğer paket içinde rastgeleye göre farkının %95 aralığı tamamen 0'ın üstündeyse.
3. Tahminli tür kuralı val'de etiketli kuralla en az %98 aynı kararı verirse, tablolarda taban çizgisi olarak tahminli sürüm kullanılır.
4. Aralık ön kayıttaki yöntemdir (10.000 yeniden örnekleme, tohum 42). B1'e göre farkta t aralığı da yanında verilir.

Bu tablodan yönlendirici seçilmez. Sonuç ne çıkarsa çıksın bütün satırlar yayımlanır.

## Ek: kesilen yanıtlar (23 Aralık, tablo yayımlandıktan sonra)

B1 ile fark bir de kesilen yanıtlar çıkarılarak verilir. B1'in ya da politikanın son yanıtı token sınırında kesilmişse soru bu hesaptan düşer. Oracle etiketleri için aynı ayrım 8 Aralık'ta [sabitlenmişti](../../reports/olcumler/2026-12-08-1.3-oracle-etiketleri/README.md), RQ1 tablosunda eksikti. Her politikanın kesilen yanıt oranı da tabloya girer.

Satır eklenmeden önce val'de hesaplandı: 239 sorunun en çok 3'ü düşüyor ve hiçbir sonuç değişmiyor. Testte de aynı satır çıkar. Ana sonuç, bütün yanıtlarla yapılan ön kayıtlı analizdir.

## Yeniden üretim

`uv run python scripts/reproduce.py`:

- Girdilerin listesi ve SHA-256 değerleri bir YAML dosyasında durur. Eksik ya da farklı bir girdi varsa komut adını yazar ve **hata koduyla** çıkar.
- Adımları birbirine bağımlılıklarına göre paralel çalıştırır, tabloları CSV olarak yazar.
- Tabloları depodaki yayımlanmış CSV'lerle bayt bayt karşılaştırır. Fark varsa hücreyi gösterir ve hata koduyla çıkar.
- Süre sınırı 15 dakika. Test bölümünü okumaz, model çağırmaz.

**Bitti ölçütü:** Ayrı, temiz bir kopyada yalnızca listelenen girdilerle çalışıp aynı tabloları üretmesi.
