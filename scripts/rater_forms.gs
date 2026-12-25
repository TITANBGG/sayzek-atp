/**
 * SAYZEK-ATP insan formları.
 * 1) formlariOlustur : 5 etiketleme formu + 1 tuzak yazma formu oluşturur, bağlantıları günlüğe yazar.
 * 2) etiketleriDisaAktar : etiketleme yanıtlarını Drive'a etiketler.csv olarak yazar.
 * 3) tuzaklariDisaAktar : tuzakları Drive'a D1.csv, D2.csv ... olarak yazar.
 * Yarıda kalırsa aynı işlevi yeniden çalıştırmak yeterlidir.
 */
const FORMLAR = __QUESTIONS__;

const CIFT_SAYISI = 20;
const SAYFADAKI_CIFT = 5;
const KODLAR = ['D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7', 'D8', 'D9', 'D10', 'D11', 'D12'];
const TURLER = [
  ['olumsuzluk', 'Olumsuzluk: "Dosyayı sil" / "Dosyayı silme"'],
  ['kisi', 'Kişi: "Raporu gönderdim mi?" / "Raporu gönderdin mi?"'],
  ['zaman_kip', 'Zaman: "Sevkiyat geldi mi?" / "Sevkiyat gelecek mi?"'],
  ['yeterlilik_izin', 'İzin ya da yapabilme: "Açar mısın?" / "Açabilir miyim?"'],
  ['soru', 'Soru ve bildirim: "Kargo geldi." / "Kargo geldi mi?"'],
  ['varlik', 'Yer, kişi, ürün: "Ankara\'daki depo" / "İzmir\'deki depo"'],
  ['sayi', 'Sayı: "Hesaba 10 TL aktar" / "Hesaba 100 TL aktar"'],
  ['zit_yon', 'Zıt yön: "Stok eşiğini artır" / "Stok eşiğini azalt"'],
  ['kisit', 'Ek koşul: "Raporu özetle" / "Raporu yalnızca 2024 verisiyle özetle"'],
  ['zamana_duyarli', 'Yanıtı zamanla değişen: "Bugünkü durum nedir?" / "Şu anki durum nedir?"'],
  ['diger', 'Diğer: yukarıdakilerin hiçbiri değil, ama anlam farklı'],
];
const ONAY = '18 yaşından büyüğüm. Yanıtlarımın, adım geçmeden, açık bir araştırma veri setinde ' +
  '(CC BY 4.0 lisansıyla) yayımlanmasını kabul ediyorum.';

function formlariOlustur() {
  FORMLAR.forEach((sorular, i) => olustur_('ETIKET_' + (i + 1), () => etiketFormu_(sorular, i + 1)));
  olustur_('TUZAK', tuzakFormu_);
  const kayit = PropertiesService.getScriptProperties();
  FORMLAR.forEach((_, i) => yaz_('Etiketleme formu ' + (i + 1), kayit.getProperty('ETIKET_' + (i + 1))));
  yaz_('Tuzak yazma formu', kayit.getProperty('TUZAK'));
}

function yaz_(ad, kimlik) {
  console.log(ad + ': ' + FormApp.openById(kimlik).getPublishedUrl());
}

/** Bitmiş formu yeniden oluşturmaz; kimlik ancak form tamamlanınca kaydedilir. */
function olustur_(anahtar, uret) {
  const kayit = PropertiesService.getScriptProperties();
  if (!kayit.getProperty(anahtar)) kayit.setProperty(anahtar, uret().getId());
}

function yeniForm_(baslik, aciklama) {
  const form = FormApp.create(baslik, true);
  form.setDescription(aciklama);
  form.setCollectEmail(false);
  form.setProgressBar(true);
  form.setConfirmationMessage('Teşekkürler, yanıtın kaydedildi.');
  form.addMultipleChoiceItem().setTitle('Onay').setChoiceValues([ONAY]).setRequired(true);
  return form;
}

function etiketFormu_(sorular, no) {
  const form = yeniForm_(
    'Mesaj karşılaştırma ' + no,
    'Merhaba! Bu form bir tez araştırması için. Yaklaşık 20–25 dakika sürer. Adını ya da e-postanı istemiyoruz.\n\n' +
    'Her soruda bir yapay zekâ asistanına yazılmış iki mesaj var. Kendine şunu sor: birinci mesaja verilecek yanıt, ' +
    'TEK KELİMESİ DEĞİŞMEDEN ikinciye de gönderilebilir mi?\n\n' +
    '• Evet: iki kişi aynı şeyi istiyor, yalnızca farklı sözcüklerle ya da Türkçe karakter kullanmadan yazmış.\n' +
    '• Hayır: istek farklı. Küçük bir ek, sayı ya da isim farkı bile yanıtı değiştirebilir.\n' +
    '• Emin değilim: iki türlü de okunabiliyor.\n\n' +
    'Örnek: "Toplantı kaçta?" / "Toplantı saat kaçta başlıyor?" → Evet. "Dosyayı sil" / "Dosyayı silme" → Hayır.\n\n' +
    'Lütfen tek başına doldur, yapay zekâ kullanma ve kimseye sorma. Yalnızca bir "Mesaj karşılaştırma" formu doldur.');
  sorular.forEach((soru, i) => {
    if (i % 11 === 0) form.addPageBreakItem().setTitle('Bölüm ' + (i / 11 + 1) + ' / ' + Math.ceil(sorular.length / 11));
    form.addMultipleChoiceItem()
      .setTitle('Soru ' + (i + 1) + ': Aynı yanıt ikisine de uyar mı?')
      .setHelpText('1. mesaj: ' + soru.a + '\n2. mesaj: ' + soru.b)
      .setChoiceValues(['Evet', 'Hayır', 'Emin değilim'])
      .setRequired(true);
  });
  return form;
}

function tuzakFormu_() {
  const form = yeniForm_(
    'Benzer görünen, farklı mesajlar',
    'Merhaba! Bu form bir tez araştırması için. Yaklaşık 45–60 dakika sürer. Adını ya da e-postanı istemiyoruz.\n\n' +
    'Senden, yazılışı birbirine çok benzeyen ama ANLAMI FARKLI mesaj çiftleri yazmanı istiyoruz. ' +
    'Birinci mesajın yanıtı ikinciye gönderilirse yanlış olmalı. ' + CIFT_SAYISI + ' çift için yer var, yapabildiğin kadarını yaz.\n\n' +
    '• Bir yapay zekâ asistanına yazılabilecek, günlük ve doğal Türkçe cümleler kur: iş, resmî işlemler, alışveriş, okul, genel bilgi.\n' +
    '• İki cümle arasında tek bir fark olsun ve o farkın türünü seç.\n' +
    '• Farklı türler kullan. Beş çiftten biri "Diğer" olsun.\n' +
    '• Örnekleri kopyalama. Aynı cümleyi birden çok çiftte kullanma.\n' +
    '• Gerçek kişi adı, telefon ya da özel bilgi yazma.\n' +
    '• Yapay zekâya yazdırma ve çiftlerini kimseyle paylaşma.\n\n' +
    'Formu yarıda bırakırsan yazdıkların kaybolabilir, tek oturuşta bitirmeye çalış.');
  form.addListItem().setTitle('Kodun').setHelpText('Sana mesajda gönderilen kod')
    .setChoiceValues(KODLAR).setRequired(true);
  for (let n = 1; n <= CIFT_SAYISI; n++) {
    if (n % SAYFADAKI_CIFT === 1) {
      form.addPageBreakItem().setTitle('Çift ' + n + '–' + (n + SAYFADAKI_CIFT - 1));
    }
    form.addTextItem().setTitle('Çift ' + n + ': birinci mesaj');
    form.addTextItem().setTitle('Çift ' + n + ': ikinci mesaj');
    form.addListItem().setTitle('Çift ' + n + ': fark türü').setChoiceValues(TURLER.map((t) => t[1]));
  }
  return form;
}

/** Bir yanıtı {soru başlığı: cevap} biçimine çevirir. */
function cevaplar_(yanit) {
  const sonuc = {};
  yanit.getItemResponses().forEach((c) => { sonuc[c.getItem().getTitle()] = String(c.getResponse()).trim(); });
  return sonuc;
}

function hucre_(metin) {
  return '"' + String(metin).replace(/\s+/g, ' ').trim().replace(/"/g, '""') + '"';
}

function dosya_(ad, satirlar) {
  const dosya = DriveApp.createFile(ad, satirlar.join('\n') + '\n', 'text/csv');
  console.log(ad + ' (' + (satirlar.length - 1) + ' satır): ' + dosya.getUrl());
}

function etiketleriDisaAktar() {
  const kayit = PropertiesService.getScriptProperties();
  const satirlar = ['form;kisi;soru;cevap'];
  FORMLAR.forEach((_, i) => {
    const yanitlar = FormApp.openById(kayit.getProperty('ETIKET_' + (i + 1))).getResponses();
    console.log('Form ' + (i + 1) + ': ' + yanitlar.length + ' yanıt');
    yanitlar.forEach((yanit, kisi) => {
      const cevap = cevaplar_(yanit);
      Object.keys(cevap).forEach((baslik) => {
        const no = /^Soru (\d+):/.exec(baslik);
        if (no) satirlar.push([i + 1, kisi + 1, no[1], hucre_(cevap[baslik])].join(';'));
      });
    });
  });
  dosya_('etiketler.csv', satirlar);
}

function tuzaklariDisaAktar() {
  const form = FormApp.openById(PropertiesService.getScriptProperties().getProperty('TUZAK'));
  const kisiler = {};
  let yarim = 0;
  form.getResponses().forEach((yanit) => {
    const cevap = cevaplar_(yanit);
    const satirlar = kisiler[cevap['Kodun']] = kisiler[cevap['Kodun']] || ['no;kategori;cumle_1;cumle_2;not'];
    for (let n = 1; n <= CIFT_SAYISI; n++) {
      const a = cevap['Çift ' + n + ': birinci mesaj'] || '';
      const b = cevap['Çift ' + n + ': ikinci mesaj'] || '';
      const tur = TURLER.find((t) => t[1] === cevap['Çift ' + n + ': fark türü']);
      if (a && b && tur) satirlar.push([satirlar.length, tur[0], hucre_(a), hucre_(b), ''].join(';'));
      else if (a || b || tur) yarim++;
    }
  });
  Object.keys(kisiler).sort().forEach((kod) => dosya_(kod + '.csv', kisiler[kod]));
  console.log('Eksik bırakıldığı için alınmayan çift: ' + yarim);
}
