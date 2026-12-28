# Çekirdek Proje Kuralları

Bu çalışma alanında çalışırken tüm kurallar ve mimari sınırlar için önce `AGENTS.md` dosyasını oku ve uygula.

## Başlangıç ve Yetki
- Her göreve `AGENTS.md` içindeki "Oturum Başlangıcı" adımlarıyla başla. Neyi sormadan yapabileceğin ve neyin proje sahibinin onayını istediği "Çalışma Düzeni ve Yetki" bölümündedir.

## Kapsam ve Sadelik
- Bu proje bir araştırma prototipidir; yalnızca aktif fazın gerektirdiği kodu yaz.
- Modül açılış kapıları: `router/` ve `cascade/` Faz 1'de açıktır (`ADR-004` kabul edildi); `cache/` `ADR-006` kabul edildiği için açıktır; `guard/` Sert Kapı 6, `agent/` ise T09 kapısı (`ADR-008`) geçilmeden açılmaz — kapısı açılmamış bileşenler için erken kod, boş modül veya soyut sınıf oluşturma.
- Docker, Hydra, MLflow, Langfuse, OTel, MkDocs, Kubernetes, Redis veya veritabanı sunucusu ekleme.
- Yeni fikirler koda değil `IDEAS.md` dosyasına yazılır.

## Sert Kapılar (Kritik Bağımlılıklar)
1. ADR-004 (model sunucusu) kabul edilmeden cascade kodu yazılmaz.
2. ADR-006 (önbellek anahtarı, uygunluk, yazma politikası, yaşam döngüsü) kabul edilmeden önbellek kodu yazılmaz.
3. Faz 0 güç analizi olmadan test kümesi boyutu kesinleşmez.
4. Veri şemasında şablon ve kaynak grubu alanı olmadan veri üretimi başlamaz.
5. Değişmez çıktı deposu olmadan B2–B6 koşulmaz.
6. Bağımsız test negatiflerinin hash'i sabitlenmeden guard kuralları yazılmaz.
7. Test kümesi her yapılandırma için bir kez koşulur; eşikler dev'de seçilir.
8. Model revizyonu değişirse yeni deney açılır, eskisinin üzerine yazılmaz.
