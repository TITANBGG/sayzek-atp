# ADR-002: Vektör İndeksi Seçimi (Gömülü Başla, Ölçek Gerekirse Sunucu)

## Bağlam
Faz 2'de devreye girecek Türkçe anlamsal önbellek için yaklaşık 1.000 çiftlik TR-CacheBench ve parametrik iş yükü akışları üzerinde düşük gecikmeli vektör araması yapılması gerekmektedir. Proje bir araştırma prototipidir ve Faz 0–2'de ayrı sunucu/altyapı şişkinliğinden (Redis, harici vektör DB sunucusu) kaçınılmalıdır.

## Karar
Faz 0 ölçümünü ve Faz 2 ön hazırlığını bekliyor. *(İlke: Gömülü bir vektör indeksi çözümü ile başlanır; yalnızca ölçek veya eşzamanlılık yetersizliği kanıtlanırsa ayrı sunucuya geçilir.)*

## Alternatifler
- **FAISS (gömülü):** Çok hızlı yerel arama ve bellek içi kontrol; meta veri filtreleme ve silme işlemleri uygulama katmanında yönetilmelidir.
- **sqlite-vec (gömülü):** Tek dosya SQLite ile kiracı/kullanıcı/revizyon filtrelemesini ve LRU/TTL yaşam döngüsünü tek işlemde kolayca birleştirir; büyük boyutlarda performans ölçülmesi gerekir.
- **Gömülü Qdrant (local mode):** Zengin payload filtreleme ve daha sonra sunucu moduna geçiş kolaylığı sunar; disk/RAM ayak izi daha yüksektir.
- **Harici Qdrant / Redis sunucusu:** Faz 0–2 için gereksiz operasyonel karmaşıklık (kapsam dışı).

## Sonuçlar
- Kesin backend seçimi embedding gecikme/bellek ölçümleri ve T01 yaşam döngüsü gereksinimleriyle birlikte netleşecektir.

## Durum
Önerilen

## Tarih
2026-12-02

## Bağlantılar
- [docs/phases/faz-2.md](../phases/faz-2.md) (Görev 2.2)
- [ADR-003](0003-embedding-model.md)
- [ADR-006](0006-cache-key-eligibility-lifecycle.md)
