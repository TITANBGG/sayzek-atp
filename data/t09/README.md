# T09 pilot görevleri v1

`pilot_tasks_v1.jsonl` yalnızca v1_draft4 eğitim bölümünden alınmış 20 sentetik ajan görevi içerir. SHA-256 değeri `ed60d1fa0ff2219342c22a61d6b40022b4d6aa7246fc21c54a15f5749fc158fb`. Dosya donduruldu. Satır sırası, LF sonları ve içerik korunur.

Kaynak `runs/release/tr-routebench-v1-draft4-trainval/items/train.jsonl`. Kaynağın SHA-256 değeri `e32a0843255edd56b85727d6cd9bd45ce0a26c15cc20f148107cd6f41f72a710`. Seçici 1.456 eğitim öğesinin tümünde bağlı bileşenleri hesaplar. 160 ajan görevi arasından araç sonuçları türetilebilen ve beklenen izle tam puan alan adayları kullanır. 2, 3, 4 ve 5 adım için sırasıyla 5, 5, 7 ve 3 ayrı bileşen seçilir. Tohum 42'dir. Her satırda kaynak bölüm, kimlik, şablon, kaynak grubu ve bileşen yer alır.

Yerel kaynak varsa yeni bir dosyaya yeniden üretmek için aşağıdaki komutlar kullanılabilir.

```powershell
uv run python scripts/build_t09_pilot.py --output runs/t09-replay-20261217/tasks.jsonl
Get-FileHash runs/t09-replay-20261217/tasks.jsonl -Algorithm SHA256
```

Beklenen iz ve son durum yalnızca simülatöre ve puanlayıcıya verilir. Kör etiketler `labels/` altında tutulur. Ölçüm izleri ve etiketleme çalışma kopyaları `runs/` altında kalır. Pilotun üretilmesi T09 kapısını açmaz.
