# Kuzgun (Windows)

Freefall 0.3.0 üzerine kurulu, Windows için baştan yazılmış masaüstü yardımcısı. Python paketi (`src/freefall`), ayar klasörü (`%LOCALAPPDATA%\FreefallDesktop`) ve kurulum klasörü eski adını taşır; böylece eski kurulum yerinde yenilenir, ayarlar ve hafıza kalır.

Windows 10 2004 (19041) ve üzeri x64, .NET Framework 4.8. Windows 11 x64 aynı API'leri sağlar. Gerçek makine deneyi Windows 10 22H2'de yapıldı. Bu yerel derleme imzasızdır. Kurucu kullanıcı başına çalışır. Başlat menüsü ve masaüstüne Kuzgun kısayolu ekler, eski Freefall kısayollarını kaldırır. Eski Windows Preview ayrı kalır.

## Kullanım

Kuzgun ekranın üst ortasında küçük bir yazı hapı olarak durur (240×36). Yazdıkça ve iş yaptıkça iki yana açılır, sonra küçülür; boşken yalnız mikrofon görünür. Ctrl+Alt+F hapı açar ve gizler. Hap sürüklenebilir; konumu hatırlanır.

1. Soruyu veya görevi yaz, Enter'a bas. Shift+Enter yeni satır açar. Esc taslağı temizler; taslak boşken hapı gizler.
2. Yanıt ekrana, siyah bir zeminde yazılır: beyaz bir nokta akar, zemin onunla genişler, harfler arkasından belirir. Uzun yanıtın tamamı iki saniyede ekrandadır ve okunacak kadar kalır. Yazı tipi Inter'dir (`fonts/`, SIL OFL 1.1).
3. Görevler sorulmadan, onay beklenmeden ana ekranda gerçek fare ve klavye girdisiyle hemen uygulanır. Hap, görev sürerken çalıştığı adımı gösterir ve odağı alttaki pencereye bırakır. Tıklanan noktada mavi bir halka belirir.
4. Durdurmak için hızlıca iki kez Esc, haptaki kare düğme veya tepsi menüsündeki Durdur.
5. Mikrofon düğmesini ya da Ctrl+Alt+Boşluk'u basılı tut ve konuş; bırakınca istek gönderilir. Bir kez dokunursan mikrofon açık kalır ve her cümle bir istek olur (tekrar dokununca kapanır). Söz, tarayıcının kendi konuşma tanımasıyla çözülür (API anahtarı yok, ses Google'a ya da Microsoft'a gider); menüden yerel Vosk seçilebilir.
6. Sağ tık menüsü: model, hareket hızı (en hızlı, dengeli, dikkatli), bas-konuş, sesi bu bilgisayarda çözme, bağlantı denetimi, konuşmayı unutma, akılda tutulanlar, çıkış.

Planlayıcı modeli sağ tık menüsünden seçilir. Varsayılan en hızlısı olan Claude Haiku 5.5'tir; Claude Sonnet 5.6 da kullanıcının kendi Claude Code CLI'ı (`claude`, Claude aboneliği) üzerinden çalışır. GPT-6.1 Terra ve özel modeller Codex CLI (ChatGPT planı) üzerinden gider. Bir sonraki turun CLI süreci önceden başlatılıp hazırda bekletilir; CLI, Claude Code oturumlarından arındırılmış bir ortamla ve oturum kaydı tutmadan çalışır. Yazı kutusu açıldığında (veya konuşma tuşuna basıldığında) bekleyen süreç bir satırlık sabit bir mesajla ısıtılır; ekran bu sırada gönderilmez. Isınma kutu her açıldığında en çok 4 dakikada bir küçük bir Haiku çağrısı harcar ve ilk eylemi yaklaşık 0,3 sn öne çeker.

Uygulamaları Başlat menüsünde aramadan, adıyla açar veya zaten açık penceresini öne getirir (`open "Not Defteri"`, `winapps.py`); pencere girdi alır hale gelmeden yazmaz, odak başka pencereye kaçarsa tuşları göndermez, kapattığı uygulamayı yeniden açmaz. Gerçek görev ölçümü (`bench_tasks.py`, 7 görev, Haiku): hepsi tamamlandı, çoğu tek turda, 1,1–6 sn.

Her turda öndeki pencerenin tıklanabilir öğeleri (düğme, menü, bağlantı, metin alanı) UI Automation ile okunup modele numaralı liste olarak verilir (`uia.py`, `uia/Uia.cs` → `kuzgun-uia.exe`); model koordinat tahmin etmek yerine `press #4` veya `type #7 "..."` yazabilir. Okuma 20–90 ms sürer, 400 ms'yi aşarsa o tur yalnızca ekran görüntüsüyle devam eder. Tıklamadan hemen önce öğenin hâlâ aynı yerde olduğu denetlenir. Kalabalık sayfada istekte adı geçen öğeler listenin başına alınır.

Uygulama olmayan bir ad ("Toprak'ı aç", "Toprak'a yaz") kişi, sohbet, şarkı veya sayfa sayılır: ekranda varsa tıklanır, yoksa uygulamanın içinde aranır. Bulunamayan bir ad görevi bitirmez, model başka yol dener. "Toprak'a … yaz" mesajı sorulmadan gönderir.

Claude Code kurulu değilse hapın altında **Kur**, giriş yapılmamışsa **Giriş yap** düğmesi çıkar (`signin.py`). Kurulum resmî `https://claude.ai/install.ps1` betiğiyle, giriş `claude auth login` ile tarayıcıda yapılır; Kuzgun parolayı veya anahtarı görmez.

Bir klasörü ya da dosyayı incelemesi istendiğinde (özel bir kalıp gerekmez) model onu açar ve içindeki metni diskten ister (`reading.py`); dosyaların ne işe yaradığını kısaca yazar. Adlar masaüstünde ve kullanıcının klasörlerinde aranır. Metin, kod ve Word/Excel/PowerPoint dosyaları ile PDF okunur; resimler ve taranmış (metinsiz) PDF’ler okunmaz. Okunan metin (en çok yaklaşık 36.000 karakter) seçili modele gider; `.env` ve anahtar dosyaları okunmaz.

Bilgi isteyen sorularda model ezberden yanıtlamaz, araştırır (özel bir kalıp gerekmez). Soru bilgisayarla ilgiliyse modelini, belleğini, yuvalarını, işlemcisini ve disklerini doğrudan Windows'tan okur (`pcinfo.py`; Sistem özellikleri penceresi açılmaz, bir gün önbellekte kalır). Sonra Google'da arar, sonuçları numaralı bağlantılarıyla görür, sayfayı tarayıcıda açıp tamamını okur ve kısa yanıtı kaynağıyla yazar (`webpage.py`). Uzun PDF kılavuzlarda isteğin sözcüklerinin geçtiği sayfalar bulunur. Sitelerde sayfa sayfa gezip istenen şeyi arar ve onun sayfasını açık bırakır. Okunan sayfa metni ve bilgisayar özellikleri seçili modele gider. PDF okuma `pypdfium2` 5.16.0 ister: `.venv\Scripts\pip install pypdfium2==5.16.0`.

Kısa ve bilinen istekler ekran görüntüsü ve model olmadan hemen yapılır (`quick.py`). Başka türlü söylenenler modele gider; model de aynı işleri tek satırla yapar, özel bir kalıp gerekmez. Yaptıkları:

| İş | Nasıl | Dosya |
| --- | --- | --- |
| Ses, parlaklık, karanlık/açık tema, gece ışığı, Bluetooth, Wi-Fi, ekran kilidi, zamanlı kapanma | Pencere açılmadan, Windows'un kendi çağrılarıyla (gece ışığı kendi ayar sayfasından) | `quick.py` |
| Oyun, araç, simülasyon, davetiye, grafik yapma ("bana bir uzay oyunu yap"), sonra cümleyle değiştirme ("gemiyi kırmızı yap") | Tek HTML dosyası; ikinci bir konuşma yazar, yazılırken tarayıcıda canlı görünür, ilk açılışta hata verirse kendisi düzeltir. Senin şarkın ya da resmin de konabilir ("IRIS şarkısı çalsın"). Her hali saklanır, "önceki haline döndür" birebir geri getirir. `Belgeler\Kuzgun` içinde kalır, sonradan "dünkü siteyi aç" denebilir | `maker.py` |
| Fotoğraf düzenleme: sinema, neon, eski, siyah beyaz, arka plan silme/değiştirme/bulanıklaştırma, kırpma, yazı, kolaj | Pencere açılmadan, yeni dosya olarak; arka planı bilgisayarda kurulu PowerPoint ayırır, bir siteye yüklenmez | `photo.py` |
| Video düzenleme: kesme, birleştirme, parçalara bölme, sessiz yerleri atma, dikey/kare, müzik, başlık, ses, sesi ayırma, kare alma, fotoğraflardan video | Windows'un kendi düzenleyicisi; ekran kartı kullanılmaz (eski sürücülerde hata veriyor). Hızlandırma ve renk efekti yoktur | `video.py`, `video/Video.cs` |
| İnternetten tabloya gerçek linkler | Modele kısaltılmış verilen adresler yazılırken tamamlanır; Excel'de tıklanabilir "Aç" olur | `webpage.py` |
| Sunum, ödev, rapor, dilekçe, özgeçmiş, bütçe ve takip tablosu; sonra cümleyle değiştirme ("bir slayt daha ekle") | Ayrı bir konuşma içeriği satır satır yazar, motor onu .pptx, .docx ya da .xlsx dosyasına çevirir: tema, kapak resmi, grafik, tablo, konuşma notu, formül. Yazıların sığdığı gerçek yazı tipiyle ölçülür. Office'te elle değiştirilen dosyanın üstüne yazılmaz. `Belgeler\Kuzgun\Belgeler` içinde durur | `papers.py`, `ooxml.py` |
| Zamanı gelince iş yapma ("her sabah 9'da haberleri özetle", "yarın 7'de müzik aç") | Saat gelince istek kendiliğinden başlar. Kuzgun kapalıysa tek bir Windows zamanlanmış görevi onu açar. Bilgisayar kapalıydıysa üç saate kadar sonradan yapılır; "kapat" gibi işler bir sonraki sefere kalır | `routines.py` |
| Açık programları yerleriyle kaydetme ve geri açma ("bu düzeni iş diye kaydet", "iş düzenimi aç") | Program, klasör, tarayıcı sayfası ve pencere yeri saklanır. Açık olan başka pencereler kapatılmaz, küçültülür | `desks.py` |
| Bilgisayara bakım: neden yavaş, eski geçici dosyalar, açılışta başlayanlar, donan programı kapatma, program kaldırma, kayıtlı Wi-Fi şifresi | Pencere açılmadan. Bir günden eski ve kullanılmayan geçici dosyalar silinir. Wi-Fi şifresi yalnız ekrana yazılır, modele ve log dosyasına gitmez | `doctor.py` |
| Kullanıcının ağzıyla konuşma: kibar, samimi, sokak ağzı, argo | İsteğin sözlerinden anlaşılır, bir sonraki gün de hatırlanır; başkasına yazılan metinleri değiştirmez | `tone.py` |
| Alarm, zamanlayıcı, hatırlatma (her gün de olur) | Windows'un zamanlanmış bildirimi; Kuzgun kapalıyken de gelir, uyuyan bilgisayarda uyanınca gösterilir. Her gün olanlar 30 gün için kurulur | `alarms.py` |
| Pencereleri yan yana dizme, birini bir kenara koyma | Doğrudan yerleştirilir | `winapps.py` |
| İnternet hızı, en çok yer tutan klasörler, bilgisayarın parçaları ve yükü | Doğrudan ölçülür ve okunur | `pcinfo.py` |
| Bir metni panoya koyma | Fareyle seçmeden | `keys.py` |
| Dosya taşıma, kopyalama, adlandırma, klasöre ayırma, çöpe atma, geri alma | Pencere açılmadan; hiçbir dosyanın üstüne yazılmaz | `files.py` |
| Sıkıştırma ve açma (zip, rar, 7z), PDF/Word/resim dönüştürme, duvar kâğıdı, ekran görüntüsü kaydetme | Pencere açılmadan; Office dosyaları kurulu Office ile | `files.py` |
| "Bu videoda ne anlatılıyor", videoda bir konunun geçtiği ana gitme | YouTube'un kendi transkriptinden; transkripti olmayan video okunamaz | `webpage.py` |
| Trendyol, Hepsiburada, n11 ve Amazon'da ürün arama | Web araması yerine mağazanın kendi arama sayfası | `webpage.py` |
| Şarkı, video, bir kanalın en yeni videosu | YouTube'da bulunup doğrudan açılır | `webpage.py` |
| Yol tarifi, haber, fiyat, karşılaştırma, bir sitede arama | Google Haritalar, web araması, aynı anda 60 sayfaya kadar | `webpage.py` |
| Excel, PowerPoint, Word | Yazı bir kerede girer; kısayollar Office'in Türkçe sürümünden okunmuştur | `keys.py` |
| Resim çizme ve cümleyle değiştirme ("ayı büyüt, baykuş ekle"), piksel resim, çizim sitesinde kalemle çizme | Sonnet resmi vektör olarak yazar, gizli bir tarayıcı onu görüntüye çevirir; Paint'te yazıldıkça büyür, başka programa bitince yapıştırılır. Kullanıcının kendi çizimi yerinde kalır. Hepsi `Belgeler\Kuzgun\Resimler` içinde durur | `art.py` |
| Düz çizgi ve şekiller | Paint'te renkleri ve boyamayı motor yapar; başka programda model önce rengi tıklar | `pen.py` |
| Müzik: beat, melodi, akor, bas, davul | Sonnet notaları yazar, motor MIDI dosyasına çevirir (hepsi bir arada ve her parça ayrı); FL Studio gibi bir program öndeyse içeri aktarılır | `music.py` |
| FL Studio, Ableton, Blender, Photoshop, Aseprite, Unity gibi düğmelerini kendisi çizen programlar | İşi Sonnet yönetir, kısayollarla çalışır ve bitti demeden sonuca bakar | `apps.py` |
| Ekrandaki soruyu çizerek ve yazarak anlatma: koordinat sistemi, eğri, üçgen, açı, adım adım cümleler | Model yalnızca neyin çizileceğini söyler; yeri, ölçüyü ve etiketleri motor hesaplar, istemci elle çizer gibi sırayla oynatır. Boş yer varsa doğrudan ekrana, yoksa kendi zeminine; X ile kapanır | `board.py`, `Pen.cs` |
| Resimde ya da ekranda isteneni bulup yuvarlak içine alma | Çizim, kullanıcı tekerleği çevirince ya da tıklayınca silinir | `Overlay.cs`, `Pen.cs` |
| Zor işte Claude Sonnet 5.6: soru çözme ve konu anlatma, resim, müzik, belge, sıfırdan site ve oyun, FL Studio gibi programlar | Kendiliğinden geçer, istek yazılırken hazırlanır, iş bitince Haiku'ya döner; yanıt vermezse işi Haiku tamamlar | `strong.py` |
| Satranç, 2048, Sudoku, Tetris | Tahta ekrandan okunur, hamleyi yerel çözücü seçer. Telefondan ya da bir arkadaşla satranç için linkli, özel bir oda kurulur | `chess_play.py`, `puzzles.py`, `tetris.py` |
| Ekranda öğretme, bir şeyi bekleme, hatırlatma | Kutu ve etiketle gösterir, kullanıcı yapınca sürer | `bridge.py` |
| Canlı altyazı ve çeviri, duyulanlardan not | Bilgisayarın sesi dinlenir | `captions.py` |
| Hapın rengi, yazı rengi ve kısayolu | "çubuğu koyu yeşil yap" gibi bir cümleyle | `Desktop.cs` |

Kalıcı istekler ("bundan sonra…", "unutma…") `memory.py` ile saklanır; menüdeki "Aklında tuttukları…" dosyayı açar.

Ölçümler: `bench_browser.py` (ayrı bir Chrome profilinde tarayıcı, dosya, ayar ve oyun görevleri; sonuç Chrome'dan ve diskten denetlenir), `bench_apps.py` (Office ve Paint; sonuç Office'in nesnelerinden okunur), `bench_tasks.py`, `bench_live.py`, `bench_voice.py <engine>`.

Enter'dan ilk fare/klavye eylemine ölçülen süre (boş test penceresine yazma, `bench_speed.py`): Claude Haiku 0,7–0,8 sn, Claude Sonnet 2,0–2,3 sn, GPT-6.1 Terra 2,7–4,2 sn. Antigravity (`agy`) denendi: akış girdisi görüntü kabul etmiyor ve ısınmış süreçte bile ilk kelime ~6,4 sn sürüyor, bu yüzden eklenmedi. Gemini CLI bireysel hesapları artık kabul etmiyor. Bağlantı kurulamazsa hapın altında **Tekrar dene** düğmeli bir bildirim çıkar.

Satranç oynaması istendiğinde model chess.com’un bilgisayara karşı sayfasını açıp oyunu başlatır ve `open "chess engine"` ile tahtayı `chess_play.py` dosyasına bırakır. Bu dosya tahtayı ekrandan okur, hamleyi yerel Stockfish’e seçtirir ve oynar (hamle başına yaklaşık 0,6 sn, model çağrısı yok). Yalnızca başlığı bilgisayara karşı oyunu gösteren sayfada ve başlangıç konumundan çalışır. Bir insana karşı oynaması istendiğinde `chess.aiursoft.com` üzerinde "Kuzgun" adıyla özel bir oda açar ve linkini verir; o oda arka planda, tarayıcı olmadan oynanır. Tanımadığı rakiplere karşı oynamaz. Deneme: `bench_browser.py oyun`. Geliştirme klasöründe `stockfish/stockfish.exe` gerekir (depoya eklenmez).

Düz sol tıklamalar Windows dokunma girdisiyle yapılır (`finger.py`); kullanıcının faresi yerinde kalır. Eski programlarda Windows imleci dokunulan yere taşır, Kuzgun birkaç milisaniye içinde geri koyar. Sağ tık, çift tık, sürükleme, üzerine gelme, kaydırma ve 10 saniye içinde aynı yere yapılan ikinci tıklama gerçek fareyle yapılır; kaydırma ve çift tıktan sonra imleç eski yerine döner.

Hap, Kuzgun'un imleci ve ekrana yazdıkları modelin gördüğü ekran görüntüsüne girmez. Windows 10 bunu `AllowsTransparency` kullanan pencerelerde reddettiği için (hata 8) saydamlık masaüstü birleştiricisinden alınır (`Overlay.cs`, `Data.Unseen`). Hapın durduğu yere yapılan bir tıklama 0,4 saniyeliğine hapın içinden geçip alttaki pencereye ulaşır (`winapps.py`, `let_through`).

Tüm animasyonlar 60 FPS hedefli WPF zaman çizelgeleriyle çalışır ve yalnızca dönüşüm ile saydamlığı değiştirir. Smoke testi çalışma sırasında saniyedeki kare sayısını ölçer.

## Kaynak ve Windows karşılıkları

MIT lisanslı 0.3.0 kaynak ağacı, Windows başlangıç noktası `12d26f1`. Etkileşim modeli: ekranın üstünde tek yazı hapı, altında bildirim ve mini sohbet. Swift ve AppKit ikilileri paketlenmez.

| macOS kaynağı ve etkileşim | Windows uygulaması ve sınırları |
| --- | --- |
| FreefallApp/main, AppState, ViewState, PopoverView, Components, AppKit NSStatusItem, NSHostingController | Desktop.cs ve Composer.xaml: ekranın üstünde tek yazı hapı, çalışırken adım başlığı ve durdurma düğmesi, bildirim hapı, NotifyIcon |
| CommandBox, HistoryView, AppState+Report, AppNotesModel, Memory, DiagnosticReport | Hapın altında mini sohbet: soru ve yanıt, seçilip kopyalanabilir, son dört satır sonraki isteğe bağlam olarak gider. Kalıcı geçmiş, uygulama notları ve tanı raporu yok |
| OnboardingView, OnboardingArt, OnboardingStyle, OnboardingAgentStep, OnboardingVoiceStep, PermissionAdvance | Tanıtım ekranı yok; uygulama doğrudan hapla açılır |
| SettingsView General, Safety, Privacy, Voice, Models, Shortcuts, About | Hapın sağ tık menüsü: model, bas-konuş, bağlantı denetimi. Açma kısayolu istekle değişir. Başlangıçta otomatik çalışma, kısayol kaydedici ve otomatik güncelleme yok |
| ChatGPTPlanOption, ModelChoice, FirstModel, AgentAccounts, KeychainDraft/Write | Mevcut ChatGPT/Codex ve çevrimdışı gösterim. Windows ACL kontrolü upstream sağlayıcıda. Keychain, başka bulut sağlayıcıları, yerel LLM kurulumu ve tarayıcıyla hesap açma akışı yok |
| Theme, BuddyModel, BuddyViews, Flight, Companion, Overlay | Koyu hap teması, odak halesi, gönderimde parlama, dönen gösterge, adım başlığında ışık bandı, ses dalgası, tıklama halkası. Hepsi 60 FPS hedefli WPF zaman çizelgeleri |
| DrawLayer, DrawOverlay, DrawGeometry, Draw, Guide | Çizim bütçesi ve komut doğrulama motorda. WPF Canvas üzerinde nokta, kutu, daire, elips, vurgu, çizgi, ok, basamak, kart, etiket, metin, kalem ve silme. Erişilebilirlik öğesine sabitleme, manuel çizim düzenleyicisi ve pencere taşıma takibi yok. Görev bitince katman geçicidir |
| ShareView, Displays, Capture, FrameGate, OwnWindows, SecureFieldMask, ScreenCaptureKit | Ana monitörün tamamı MSS ile, saniyede 5 kare, uzun kenar 1280. Kuzgun'un kendi pencereleri yakalamaya girmez. Karma DPI garantili değil |
| BrainProcess, BrainConnection, ClientSession, protocol/freefall-protocol.v1.json, clients/core | Bütün görevler için tek, hazırda bekleyen Python süreci. Özel stdin/stdout JSON köprüsü aynı Brain, SafetyGate, Executor ve Capturer sınıflarına gider. WebSocket sunucusu açılmaz. Rust headless istemcisi ve protokol yetenekleri değişmez |
| AX, Elements, KeyboardLayout, EventPoster, Executor, InputTap, InjectedInput | Ana ekranın tamamında mevcut WindowsBackend ve işaretli SendInput. Tıklama, yazma, tuş, kaydırma, basılı tutma ve sürükleme açık. Hap, çizim katmanı ve tıklama halkası ekran yakalamasından hariç tutulur. Öğeler UI Automation ile okunur, uygulamalar adıyla açılır |
| Safety, ControlPermission, InputReadiness, ConfirmPill, SeenCommands | Onay sorulmaz; motorun her onay isteği anında kabul edilir. Paylaşılan güvenlik kapısındaki sabit ret listesi (ör. tehlikeli kabuk metni) bazı satırları yine reddeder; her satırı reddedilen görev "İlerleyemedi" bildirimiyle biter. Esc × 2, ekran kaybı ve kanca hatası durdurur |
| Shortcuts, ShortcutRecorder, Speech, Audio, OnDeviceSpeech, SpeechModel | RegisterHotKey, bas-konuş, eller serbest konuşma; tarayıcının konuşma tanıması, istenirse yerel Vosk tr 0.3. Yanıt yalnız yazı. Sesli okuma yok |
| UpdateController, UpdateCheck, UpdateInstall, packaging, clients/windows/packaging | Yerel Inno Setup EXE, kısayollar ve kaldırıcı. Mevcut Rust MSI yolu korunur. Bu kurucuda otomatik güncelleme veya mağaza imzası yok |

## Mimari ve kaynak bütçesi

WPF + Win32 sistemdeki .NET Framework ile çalışır. Ayrı web tarayıcı motoru taşınmaz. SwiftUI, AppKit, CoreGraphics, CoreAudio, AVFoundation ve macOS Accessibility taşınabilir olmadığından sunum ve işletim sistemi bağları ayrılmıştır. Rust başsız çalıştırıcısı Drive'ı reddeder ve terminal odaklıdır. Bu kontrol korunur. Mevcut Windows Python motoru seçildiği için oturum yönetimi yeni istemcinin özel kanalındadır. Codex ACL denetimi, profil klasörüne erişim verilmiş AppContainer kimliklerini (S-1-15-2-…) başka hesap saymaz.

- Görev yokken bir motor ve bir model süreci hazır bekler; ilk adım bu yüzden bir saniyenin altındadır. Animasyonlar yalnız hareket sırasında çalışır ve 60 FPS hedefler. Görevde 5 kare/sn, uzun kenar 1280, değişim filtresi, beş karelik halka, uzun beklemeler için bir güne kadar görev süresi. Otomatik ikinci bulut karar modeli yok.
- Ana pencere başlangıç ölçümü bu makinede yaklaşık 76–77 MiB çalışma kümesi. Python, Codex ve ses modeli bu ölçüme dahil değildir. Vosk Türkçe dosyaları yaklaşık 56 MiB, çalışma zamanı DLL'leri yaklaşık 52 MiB. Kısa Türkçe CPU çözümlemesi için tercih edildi. Daha büyük Whisper veya Parakeet ailesi indirilmedi.
- Ayarlar %LOCALAPPDATA%\FreefallDesktop altında saklanır. Aynı klasördeki kuzgun.log (en çok iki dosya, ikişer MB; Log.cs) istekleri, motorun adımlarını, süreleri ve hataları tutar; yazdırılan veya okunan metnin kendisi değil uzunluğu yazılır, ses kaydedilmez, hiçbir yere kendiliğinden gönderilmez. Menüdeki “Log dosyasını masaüstüne çıkar” bir kopyasını masaüstüne ve panoya koyar. OpenAI tarafındaki veri işleme ve ayrı Codex uygulamasının kendi kayıtları bu kapsamda değildir.
- Bilgisayar kontrolü deneysel kalır. Pencere yakalama içeriğin doğruluğunu kanıtlamaz. Gelen görüntülerdeki talimatlar güvenilmez olabilir. Doğrulayamadığın bir işlemi reddet.

## Yeniden derleme ve doğrulama

Gerekenler Windows x64, deponun .venv ortamı (Python 3.13.17, sabitlenmiş bağımlılıklar, voice ve pytest), .NET SDK Roslyn ve kullanıcı başına Inno Setup 6. Yeni, boş bir çalışma klasörü kullan. Dağıtım öncesi klasörü başka uygulama dosyalarıyla karıştırma. Paketleme Vosk arşivlerini SHA-256 ile denetler.

```powershell
$work = Join-Path $env:TEMP ("freefall-" + [guid]::NewGuid())
& .\clients\windows\native\build.ps1 -Work $work -Runtime -Installer -Smoke
.\.venv\Scripts\python.exe -m pytest -q clients/windows/native/test_fixture.py
.\.venv\Scripts\python.exe clients/windows/native/test_fixture.py --local-input
Push-Location $work
.\Smoke.exe
Pop-Location
```

Smoke yalnız test derlemesindedir. Varsayılanı oturumu sorgular, çevrimdışı örnek modelle soruyu sohbete yazar ve yanıtını bekler, çalışma sırasında FPS ölçer. `Smoke.exe <pid> drive` boş Edit test penceresine gerçek modelle `FREEFALL_OK` yazdırır. Kurucunun `/VerifyOnly=1` seçeneği ayrı bir `/DIR` ve `/VERYSILENT` ile kullanıldığında kısayolları ve kaldırma kaydını atlar.
