<p align="center"><img src="assets/kuzgun/logo.png" alt="Kuzgun" width="128"></p>
<h1 align="center">Kuzgun</h1>
<p align="center"><b>Windows için yapay zekâ ekran asistanı.</b><br>Yaz ya da söyle; ekrana bakar, işi senin yerine yapar.</p>
<p align="center">
  <a href="https://github.com/sdfallen/kuzgun/releases/latest/download/Kuzgun-Windows-x64-Setup.exe"><b>⬇ Windows için indir</b></a>
  &nbsp;·&nbsp; <a href="https://github.com/sdfallen/kuzgun/releases">Sürümler</a>
  &nbsp;·&nbsp; <a href="clients/windows/native/README.md">Ayrıntılı kılavuz</a>
</p>

Kuzgun ekranın üstünde küçük bir yazı hapı olarak durur. Ne istediğini kendi cümlenle yazarsın; özel komut yoktur. Uygulamaları açar, tıklar, yazar, araştırır ve sonucu ekrana yazar.

## Soruyu çizerek anlatır

“Bu soruyu çözemedim, yardım eder misin?” dediğinde soruyu yuvarlak içine alır, bir yandan adım adım yazar, bir yandan şeklini çizer.

![Kuzgun bir trigonometri sorusunu yazarak ve çizerek anlatıyor](assets/kuzgun/soru.png)

## Resimde arananı bulur

“Bu resimde baykuş varmış, nerede?”

![Kuzgun kalabalık bir resimde baykuşu yuvarlak içine almış](assets/kuzgun/bulma.png)

## Paint'te çizer

“Karlı dağların önünde bir kurt çiz”, sonra “ayı daha büyük yap ve bir baykuş ekle”. Resim yarım dakikada gözünün önünde oluşur, istediğin kadar değiştirirsin; senin çizdiğin ne varsa yerinde kalır.

<img src="assets/kuzgun/paint.png" alt="Kuzgun'un Paint'te çizdiği kurt ve baykuş" width="760">

## Sunum, ödev, dilekçe, tablo hazırlar

“Güneş sistemi hakkında 8 slaytlık sunum hazırla”, “bana aylık bütçe tablosu yap”. Ortaya gerçek bir PowerPoint, Word ya da Excel dosyası çıkar: kapak resmi, grafikler, konuşma notları, çalışan formüller. Sonra “bir slayt daha ekle” demen yeter.

## Zamanı gelince işi kendi yapar

“Her sabah 9'da haberleri özetle”, “gece 12'de bilgisayarı kapat”. Kuzgun kapalı olsa bile Windows açıksa o saatte açılır ve işi yapar.

## Senin ağzınla konuşur

Sen nasıl konuşuyorsan o da öyle konuşur: “sesi kısar mısınız” diyene kibar, “aga sesi kıs” diyene aga gibi. Başkasına yazdırdığın mesajın ağzı değişmez.

## Başka neler yapar

- “Bilgisayar çok yavaş, bi bak” deyince sebebini bulur, eski geçici dosyaları temizler, açılışta başlayan programları kapatır; donan programı kapatır, istemediğini kaldırır
- “Bu düzeni iş diye kaydet”, sonra “iş düzenimi aç”: programlar, klasörler ve sayfalar yerleriyle geri gelir
- Uygulama, site, klasör açar; mesaj yazar, form doldurur, sayfalarda gezip istediğini bulur
- Bilmediğini internetten araştırır; açık sayfayı, belgeyi, YouTube videosunu özetler
- Tek cümleden site, oyun, araç yapar: “bana bir uzay oyunu yap”
- Fotoğraf ve video düzenler, dosyaları taşır, sıkıştırır, dönüştürür
- Alarm ve hatırlatma kurar; ses, parlaklık, tema, Wi-Fi, Bluetooth ayarlarını değiştirir
- FL Studio, Blender, Photoshop, Aseprite gibi düğmelerini kendi çizen programları tanır, orada işi daha güçlü modele verir; “140 bpm karanlık bir trap beat yap” deyince notaları yazıp MIDI dosyası olarak hazırlar
- Satranç, 2048, Tetris ve Sudoku oynar; “telefondan sana karşı satranç oynayacağım” deyince sana özel bir maç linki verir

## Kurulum

1. [Kurulum dosyasını indir](https://github.com/sdfallen/kuzgun/releases/latest/download/Kuzgun-Windows-x64-Setup.exe) ve çalıştır. Dosya imzasız olduğu için Windows “bilinmeyen yayıncı” diyebilir: **Ek bilgi → Yine de çalıştır**.
2. İlk açılışta Kuzgun gerekiyorsa **Kur** ve **Giriş yap** düğmelerini gösterir. Bir Claude aboneliğiyle çalışır; API anahtarı gerekmez.
3. **Ctrl+Alt+F** hapı açar. Konuşmak için **Ctrl+Alt+Boşluk**'u basılı tut. Durdurmak için hızlıca iki kez **Esc**.

Windows 10 (2004 ve üzeri) veya Windows 11, 64 bit.

**Sorun olursa:** Kuzgun'a sağ tıkla, **Log dosyasını masaüstüne çıkar**'ı seç ve çıkan dosyayı gönder. Dosya kopyalanmış da olur, sohbete yapıştırman yeter. İçinde isteklerin, Kuzgun'un adımları ve hatalar vardır; yazdırdığın metinlerin yalnızca uzunluğu yazılır. Kendiliğinden hiçbir yere gönderilmez.

Kuzgun görevleri onay sormadan, gerçek fare ve klavye girdisiyle yapar. Çalışırken ekran görüntüsünü ve yazdığını seçili yapay zekâ modeline gönderir.

## Hangi modeli kullanır

Günlük işleri hızlı olan Claude Haiku 5.5 yapar. Soru çözme, konu anlatma, çizim, müzik, belge hazırlama, sıfırdan site ve FL Studio gibi programlardaki zor işlerde kendiliğinden Claude Sonnet 5.6'ya geçer, iş bitince geri döner.

## Kaynaktan derleme

Kaynak kod [`clients/windows/native`](clients/windows/native) klasöründedir; derleme adımları [kılavuzdadır](clients/windows/native/README.md).

## Teşekkür ve lisans

Kuzgun, [Freefall](https://github.com/walidboulanouar/freefall) 0.3.0 üzerine kuruludur (Freefall contributors, MIT). Bu depo Freefall'un geçmişini de taşır; özgün tanıtımı [README.freefall.md](README.freefall.md) dosyasındadır. İçindeki diğer yazılımların lisansları [NOTICE.txt](clients/windows/native/NOTICE.txt) dosyasında yazar. Kod [MIT lisanslıdır](LICENSE).

OpenAI veya Anthropic ile bir bağı yoktur.
