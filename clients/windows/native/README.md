# Freefall Windows masaüstü

Windows 10 2004 (19041) ve üzeri x64, .NET Framework 4.8. Windows 11 x64 aynı API'leri sağlar. Gerçek makine deneyi Windows 10 22H2'de yapıldı. Bu yerel derleme imzasızdır. Kurucu kullanıcı başına çalışır. Başlat menüsü ve masaüstüne Freefall kısayolu ekler. Eski Windows Preview ayrı kalır.

## Kullanım

1. Freefall-Windows-x64-Setup.exe ile kur. İlk açılışta üç tanıtım adımını geç.
2. Ayarlarda **Bağlantıyı denetle** mevcut Codex CLI'nin güvenilirliğini ve ChatGPT oturumunun türünü denetler. Uygulama oturum dosyalarını okumaz. Codex'in ayrı kurulmuş ve ChatGPT hesabıyla oturum açmış olması gerekir. Varsayılan model hesap seçimini kullanır. Özel model alanına hesapta mevcut bir Codex model kimliği yazılabilir. Kullanılabilirlik servis yanıtıyla anlaşılır.
3. Bir görev yaz veya Ayarlar'dan bas-konuşu aç. Mikrofon düğmesini ya da panelde yazan bas-konuş kısayolunu basılı tut, **Dinleniyor** yazısını bekle ve konuş. Uygulama sırayla Ctrl+Alt+Boşluk, Ctrl+Shift+Boşluk ve Ctrl+Alt+V kombinasyonlarını dener. Bırakınca düzenlenebilir metin gelir. Ses hiçbir zaman komut olarak otomatik gönderilmez. Yanıtlar ekrana yazılır.
4. Modu ve paylaşılacak pencereyi seç. Enter veya seçili modun düğmesi paylaşım özetini açar. Dry-run ve Guide ekranlarında **Drive ile çalıştır…** mevcut metni koruyarak Drive'a geçirir. Hedef yoksa liste açılır. Örneğin Chrome açıkken listeden chrome satırını seç ve Drive ile çalıştır’a bas. Hedef seçimi tek başına görev başlatmaz. Drive listesindeki [Küçültülmüş] pencereler ancak onaydan sonra geri açılır. Görev sırasında yeniden küçültülürse giriş durur. Ana ekran seçimi, ekrandaki diğer pencereleri de paylaşır. Hesap, parola, bildirim ve özel bilgileri kapat. Tek pencere için listeyi yenile. Bir pencereyi seçmek piksel içeriğindeki hassas verileri sansürlemez.
5. Dry-run yalnız planlanan adımları gösterir. Önizlemede modelin işi tamamladığını söyleyen metinler sonuç olarak gösterilmez. Drive ve Background yalnızca yürütücünün başarılı gönderimden sonra bildirdiği girdi adımlarını sayar. Sayı, hedef uygulamadaki sonucun kanıtı değildir. Guide anlatır ve ekranda işaretler. **Çevrimdışı örnek** sabit bir akıştır. Model çağrısı ve gerçek girdi yapmaz.
6. Background ve Drive deneyseldir. Önce boş bir test penceresinde dene. Hedef seçimi, görev başına paylaşım izni, küçük harflerle `live` ve her girdi için ayrı izin gerekir. İşlemi 60 saniye içinde kabul etmezsen görev durur. Başka uygulamaya geçme, pencereyi taşıma veya küçültme. Modelin bitiş bildirimini hedef pencerede kontrol et.
7. İki kez Esc (1 saniye içinde) veya tepsi menüsünden Durdur. Ctrl+Alt+F paneli açar ve gizler. Küçült düğmesi veya Alt+F4 tepsiye küçültür. Tam çıkış için tepsi menüsünü kullan.

## Kaynak ve Windows karşılıkları

MIT lisanslı 0.3.0 kaynak ağacı, Windows başlangıç noktası `12d26f1`. Tasarım referansı `assets/freefall-app-*.png`, tema ve damla geometrisi `app/Sources/FreefallClient/UI`. Swift ve AppKit ikilileri paketlenmez.

| macOS kaynağı ve etkileşim | Windows uygulaması ve sınırları |
| --- | --- |
| FreefallApp/main, AppState, ViewState, PopoverView, Components, AppKit NSStatusItem, NSHostingController | Desktop.cs ve Panel.xaml, WPF açılır panel, NotifyIcon, görev durum satırı, ayarlar, boş durum, görev metni, mod seçimi, paylaşım, durdurma |
| CommandBox, HistoryView, AppState+Report, AppNotesModel, Memory, DiagnosticReport | Son görevin seçilip kopyalanabilen oturum akışı ve temizleme. Kalıcı geçmiş, uygulama notu düzenleyicisi, tanı raporu dışa aktarımı ve çoklu görev kuyruğu yok |
| OnboardingView, OnboardingArt, OnboardingStyle, OnboardingAgentStep, OnboardingVoiceStep, PermissionAdvance | Üç Türkçe sayfa, gökyüzü geçişi, model ve güvenlik açıklaması, tekrar açma. macOS izin sihirbazı yok |
| SettingsView General, Safety, Privacy, Voice, Models, Shortcuts, About | Ayarlar ve görev başındaki kontroller. Model, mikrofon, damla, izleme, azaltılmış hareket, bağlantı ve izinler. Sabit kısayollar. Başlangıçta otomatik çalışma, kısayol kaydedici, sağlayıcı anahtarı yönetimi, ayrı Hakkında ve otomatik güncelleme yok |
| ChatGPTPlanOption, ModelChoice, FirstModel, AgentAccounts, KeychainDraft/Write | Mevcut ChatGPT/Codex ve çevrimdışı gösterim. Windows ACL kontrolü upstream sağlayıcıda. Keychain, başka bulut sağlayıcıları, yerel LLM kurulumu ve tarayıcıyla hesap açma akışı yok |
| Theme, BuddyModel, BuddyViews, Flight, Companion, Overlay | Turuncu damla, açık panel, durum kartı, imleci takip, dinleme halkası, yay uçuşu ve az hareket. WPF saydam, tıklama geçiren pencere. macOS karanlık tema, ayrıntılı yay, iz ve ses genliğine bağlı animasyonlar kısmi |
| DrawLayer, DrawOverlay, DrawGeometry, Draw, Guide | Çizim bütçesi ve komut doğrulama motorda. WPF Canvas üzerinde nokta, kutu, daire, elips, vurgu, çizgi, ok, basamak, kart, etiket, metin, kalem ve silme. Erişilebilirlik öğesine sabitleme, manuel çizim düzenleyicisi ve pencere taşıma takibi yok. Görev bitince katman geçicidir |
| ShareView, Displays, Capture, FrameGate, OwnWindows, SecureFieldMask, ScreenCaptureKit | Ana monitörde mevcut MSS, seçili pencere için Win32 PrintWindow ve GetDIBits. Ana ekran ile tek pencere arasından seçilir. Standart parola Edit alanı bulunan hedef reddedilir. Web alanları, özel çizilen ve GPU pencereleri, tüm parola maskeleme ve karma DPI garantili değil |
| BrainProcess, BrainConnection, ClientSession, protocol/freefall-protocol.v1.json, clients/core | Yerel görev başına tek Python süreci. Özel stdin/stdout JSON köprüsü aynı Brain, SafetyGate, Executor ve Capturer sınıflarına gider. WebSocket sunucusu açılmaz. Rust headless istemcisi ve protokol yetenekleri değişmez |
| AX, Elements, KeyboardLayout, EventPoster, Executor, InputTap, InjectedInput | Drive, mevcut WindowsBackend ve işaretli SendInput kullanır. Tek HWND, PID, geometri, ön plan ve odak kontrolleri. Basılı tutma ve sürükleme kapalı. Background yalnız görünür, üstü kapatılmamış standart Button ve Edit denetimlerinde pencere mesajları kullanır. Önce Edit alanına tıklanır. UIA ağaçları, özel tarayıcı denetimleri ve uygulama açma desteklenmez |
| Safety, ControlPermission, InputReadiness, ConfirmPill, SeenCommands | Açık tek işlem onayı, her isteğe özgü kimlik, varsayılan ret, otomatik kabul yok. Süre bitince ret. Gerçek girdide ek onay her zaman açık. Kullanıcı devraldığında durur. Ekran kaybı ve kanca hatası da durdurur |
| Shortcuts, ShortcutRecorder, Speech, Audio, OnDeviceSpeech, SpeechModel | RegisterHotKey, bas-konuş, mevcut 16 kHz mono yakalama, yerel Vosk tr 0.3. Yanıt yalnız yazı. Arka planda sürekli dinleme ve sesli okuma yok |
| UpdateController, UpdateCheck, UpdateInstall, packaging, clients/windows/packaging | Yerel Inno Setup EXE, kısayollar ve kaldırıcı. Mevcut Rust MSI yolu korunur. Bu kurucuda otomatik güncelleme veya mağaza imzası yok |

## Mimari ve kaynak bütçesi

WPF + Win32 sistemdeki .NET Framework ile çalışır. Ayrı web tarayıcı motoru taşınmaz. SwiftUI, AppKit, CoreGraphics, CoreAudio, AVFoundation ve macOS Accessibility taşınabilir olmadığından sunum ve işletim sistemi bağları ayrılmıştır. Rust başsız çalıştırıcısı Drive'ı reddeder ve terminal odaklıdır. Bu kontrol korunur. Mevcut Windows Python motoru seçildiği için canlı izin ve oturum yönetimi yalnız yeni istemcinin özel kanalındadır. Mevcut CLI, Rust, Tk önizleme ve ACL yaması değişmez.

- Görev yokken model ve STT süreci yoktur. İsteğe bağlı imleç takibi yaklaşık 11 Hz'dir. Ekran üstü uçuş yalnız hareket sırasında yaklaşık 30 Hz. Görevde 2 kare/sn, uzun kenar 1280, değişim filtresi, beş karelik halka, dört planlayıcı turu, 120 saniyelik motor sınırı. Otomatik ikinci bulut karar modeli yok.
- Ana pencere başlangıç ölçümü bu makinede yaklaşık 76–77 MiB çalışma kümesi. Python, Codex ve ses modeli bu ölçüme dahil değildir. Vosk Türkçe dosyaları yaklaşık 56 MiB, çalışma zamanı DLL'leri yaklaşık 52 MiB. Kısa Türkçe CPU çözümlemesi için tercih edildi. Daha büyük Whisper veya Parakeet ailesi indirilmedi.
- Ayarlar %LOCALAPPDATA%\FreefallDesktop altında saklanır. Görev metinleri ve ses kayıtları bu panel tarafından diske yazılmaz. OpenAI tarafındaki veri işleme ve ayrı Codex uygulamasının kendi kayıtları bu kapsamda değildir.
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

Smoke yalnız test derlemesindedir. Arayüz testinin varsayılanı oturum durumunu sorgular ve yerel gösterimde gerçek ekran yakalar. Teste ayrılmış boş Edit sürecinin kimliği verilmedikçe gerçek modele görev göndermez. Canlı test ayrı bir masaüstü oturumunda, boş test penceresiyle yapılmalıdır. Testin onay kodu dağıtılan Freefall.exe içinde derlenmez. Kurucunun `/VerifyOnly=1` seçeneği ayrı bir `/DIR` ve `/VERYSILENT` ile kullanıldığında kısayolları ve kaldırma kaydını atlar.
