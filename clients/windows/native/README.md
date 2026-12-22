# Freefall Windows masaüstü

Windows 10 2004 (19041) ve üzeri x64, .NET Framework 4.8. Windows 11 x64 aynı API'leri sağlar. Gerçek makine deneyi Windows 10 22H2'de yapıldı. Bu yerel derleme imzasızdır. Kurucu kullanıcı başına çalışır. Başlat menüsü ve masaüstüne Freefall kısayolu ekler. Eski Windows Preview ayrı kalır.

## Kullanım

Freefall ekranın üstünde tek bir yazı hapı olarak durur. Ctrl+Alt+F hapı açar ve gizler. Hap sürüklenebilir; konumu hatırlanır.

1. Soruyu veya görevi yaz, Enter'a bas. Shift+Enter yeni satır açar. Esc taslağı temizler; taslak boşken hapı gizler.
2. Yazdığın soru hapın altındaki mini sohbette görünür, yanıt hemen altına yazılır. Yanıtlar seçilip kopyalanabilir.
3. Görevler sorulmadan, onay beklenmeden ana ekranda gerçek fare ve klavye girdisiyle hemen uygulanır. Hap, görev sürerken çalıştığı adımı gösterir ve odağı alttaki pencereye bırakır. Tıklanan noktada mavi bir halka belirir.
4. Durdurmak için hızlıca iki kez Esc, haptaki kare düğme veya tepsi menüsündeki Durdur.
5. Mikrofon düğmesini ya da Ctrl+Alt+Boşluk'u basılı tut ve konuş (yerel Türkçe Vosk). Bırakınca istek hemen gönderilir.
6. Sağ tık menüsü: model (hesap varsayılanı, özel Codex model kimliği, çevrimdışı örnek), bas-konuş, bağlantı denetimi, sohbeti temizle, çıkış.

Planlayıcı modeli sağ tık menüsünden seçilir. Varsayılan en hızlısı olan Claude Haiku 5.5'tir; Claude Sonnet 5.5 de kullanıcının kendi Claude Code CLI'ı (`claude`, Claude aboneliği) üzerinden çalışır. GPT-6.1 Terra ve özel modeller Codex CLI (ChatGPT planı) üzerinden gider. Bir sonraki turun CLI süreci önceden başlatılıp hazırda bekletilir; CLI, Claude Code oturumlarından arındırılmış bir ortamla ve oturum kaydı tutmadan çalışır. Yazı kutusu açıldığında (veya konuşma tuşuna basıldığında) bekleyen süreç bir satırlık sabit bir mesajla ısıtılır; ekran bu sırada gönderilmez. Isınma kutu her açıldığında en çok 4 dakikada bir küçük bir Haiku çağrısı harcar ve ilk eylemi yaklaşık 0,3 sn öne çeker.

Uygulamaları Başlat menüsünde aramadan, adıyla açar veya zaten açık penceresini öne getirir (`open "Not Defteri"`, `winapps.py`); pencere girdi alır hale gelmeden yazmaz, odak başka pencereye kaçarsa tuşları göndermez, kapattığı uygulamayı yeniden açmaz. Gerçek görev ölçümü (`bench_tasks.py`, 7 görev, Haiku): hepsi tamamlandı, çoğu tek turda, 1,1–6 sn.

Her turda öndeki pencerenin tıklanabilir öğeleri (düğme, menü, bağlantı, metin alanı) UI Automation ile okunup modele numaralı liste olarak verilir (`uia.py`, `uia/Uia.cs` → `freefall-uia.exe`); model koordinat tahmin etmek yerine `press #4` veya `type #7 "..."` yazabilir. Okuma 20–90 ms sürer, 400 ms'yi aşarsa o tur yalnızca ekran görüntüsüyle devam eder. Tıklamadan hemen önce öğenin hâlâ aynı yerde olduğu denetlenir. Kalabalık sayfada istekte adı geçen öğeler listenin başına alınır.

Uygulama olmayan bir ad ("Poyraz'ı aç", "Poyraz'a yaz") kişi, sohbet, şarkı veya sayfa sayılır: ekranda varsa tıklanır, yoksa uygulamanın içinde aranır. Bulunamayan bir ad görevi bitirmez, model başka yol dener. "Poyraz'a … yaz" mesajı sorulmadan gönderir.

Claude Code kurulu değilse hapın altında **Kur**, giriş yapılmamışsa **Giriş yap** düğmesi çıkar (`signin.py`). Kurulum resmî `https://claude.ai/install.ps1` betiğiyle, giriş `claude auth login` ile tarayıcıda yapılır; Freefall parolayı veya anahtarı görmez.

Bir klasörü ya da dosyayı incelemesi istendiğinde (özel bir kalıp gerekmez) model onu açar ve içindeki metni diskten ister (`reading.py`); dosyaların ne işe yaradığını kısaca yazar. Adlar masaüstünde ve kullanıcının klasörlerinde aranır. Metin, kod ve Word/Excel/PowerPoint dosyaları ile PDF okunur; resimler ve taranmış (metinsiz) PDF’ler okunmaz. Okunan metin (en çok yaklaşık 36.000 karakter) seçili modele gider; `.env` ve anahtar dosyaları okunmaz.

Bilgi isteyen sorularda model ezberden yanıtlamaz, araştırır (özel bir kalıp gerekmez). Soru bilgisayarla ilgiliyse modelini, belleğini, yuvalarını, işlemcisini ve disklerini doğrudan Windows'tan okur (`pcinfo.py`; Sistem özellikleri penceresi açılmaz, bir gün önbellekte kalır). Sonra Google'da arar, sonuçları numaralı bağlantılarıyla görür, sayfayı tarayıcıda açıp tamamını okur ve kısa yanıtı kaynağıyla yazar (`webpage.py`). Uzun PDF kılavuzlarda isteğin sözcüklerinin geçtiği sayfalar bulunur. Sitelerde sayfa sayfa gezip istenen şeyi arar ve onun sayfasını açık bırakır. Okunan sayfa metni ve bilgisayar özellikleri seçili modele gider. PDF okuma `pypdfium2` 5.16.0 ister: `.venv\Scripts\pip install pypdfium2==5.16.0`.

Kısa ve bilinen istekler ekran görüntüsü ve model olmadan hemen yapılır (`quick.py`): sesi aç/kıs/kapat ya da "sesi yüzde 40 yap", müziği durdur/devam ettir, sonraki şarkı, bir uygulamayı aç/kapat, yeni sekme, sekmeyi kapat, geri dön, sayfayı yenile, masaüstünü göster, ekran görüntüsü al, saat kaç. Yalnızca bütün cümle eşleşirse; gerisi modele gider.

Bas-konuş: kısayolu basılı tut, konuş, bırak; istek kendiliğinden gönderilir. Konuşma, hazır bekleyen motorda çevrimdışı ve söylenirken çözülür. Küçük Türkçe model uzun cümlelerde yanılabilir; planlayıcıya isteğin sesle geldiği söylenir.

Ölçümler: `bench_browser.py` (ayrı bir Chrome profilinde 12 tarayıcı ve çok uygulamalı görev, sonuç Chrome'dan ve diskten denetlenir), `bench_voice.py <engine>` (Windows'un Türkçe sesiyle, mikrofonsuz).

Enter'dan ilk fare/klavye eylemine ölçülen süre (boş test penceresine yazma, `bench_speed.py`): Claude Haiku 0,7–0,8 sn, Claude Sonnet 2,0–2,3 sn, GPT-6.1 Terra 2,7–4,2 sn. Antigravity (`agy`) denendi: akış girdisi görüntü kabul etmiyor ve ısınmış süreçte bile ilk kelime ~6,4 sn sürüyor, bu yüzden eklenmedi. Gemini CLI bireysel hesapları artık kabul etmiyor. Bağlantı kurulamazsa hapın altında **Tekrar dene** düğmeli bir bildirim çıkar.

Satranç oynaması istendiğinde model chess.com’un bilgisayara karşı sayfasını açıp oyunu başlatır ve `open "chess engine"` ile tahtayı `chess_play.py` dosyasına bırakır. Bu dosya tahtayı ekrandan okur, hamleyi yerel Stockfish’e seçtirir ve oynar (hamle başına yaklaşık 0,6 sn, model çağrısı yok). Yalnızca başlığı bilgisayara karşı oyunu gösteren sayfada ve başlangıç konumundan çalışır; insanlara karşı çalışmaz. Deneme: `bench_browser.py oyun`. Geliştirme klasöründe `stockfish/stockfish.exe` gerekir (depoya eklenmez).

Düz sol tıklamalar Windows dokunma girdisiyle yapılır (`finger.py`); kullanıcının faresi yerinde kalır. Eski programlarda Windows imleci dokunulan yere taşır, Freefall birkaç milisaniye içinde geri koyar. Sağ tık, çift tık, sürükleme, üzerine gelme, kaydırma ve 10 saniye içinde aynı yere yapılan ikinci tıklama gerçek fareyle yapılır; kaydırma ve çift tıktan sonra imleç eski yerine döner.

Tüm animasyonlar 60 FPS hedefli WPF zaman çizelgeleriyle çalışır ve yalnızca dönüşüm ile saydamlığı değiştirir. Smoke testi çalışma sırasında saniyedeki kare sayısını ölçer.

## Kaynak ve Windows karşılıkları

MIT lisanslı 0.3.0 kaynak ağacı, Windows başlangıç noktası `12d26f1`. Etkileşim modeli: ekranın üstünde tek yazı hapı, altında bildirim ve mini sohbet. Swift ve AppKit ikilileri paketlenmez.

| macOS kaynağı ve etkileşim | Windows uygulaması ve sınırları |
| --- | --- |
| FreefallApp/main, AppState, ViewState, PopoverView, Components, AppKit NSStatusItem, NSHostingController | Desktop.cs ve Composer.xaml: ekranın üstünde tek yazı hapı, çalışırken adım başlığı ve durdurma düğmesi, bildirim hapı, NotifyIcon |
| CommandBox, HistoryView, AppState+Report, AppNotesModel, Memory, DiagnosticReport | Hapın altında mini sohbet: soru ve yanıt, seçilip kopyalanabilir, son dört satır sonraki isteğe bağlam olarak gider. Kalıcı geçmiş, uygulama notları ve tanı raporu yok |
| OnboardingView, OnboardingArt, OnboardingStyle, OnboardingAgentStep, OnboardingVoiceStep, PermissionAdvance | Tanıtım ekranı yok; uygulama doğrudan hapla açılır |
| SettingsView General, Safety, Privacy, Voice, Models, Shortcuts, About | Hapın sağ tık menüsü: model, bas-konuş, bağlantı denetimi. Sabit kısayollar. Başlangıçta otomatik çalışma, kısayol kaydedici ve otomatik güncelleme yok |
| ChatGPTPlanOption, ModelChoice, FirstModel, AgentAccounts, KeychainDraft/Write | Mevcut ChatGPT/Codex ve çevrimdışı gösterim. Windows ACL kontrolü upstream sağlayıcıda. Keychain, başka bulut sağlayıcıları, yerel LLM kurulumu ve tarayıcıyla hesap açma akışı yok |
| Theme, BuddyModel, BuddyViews, Flight, Companion, Overlay | Koyu hap teması, odak halesi, gönderimde parlama, dönen gösterge, adım başlığında ışık bandı, ses dalgası, tıklama halkası. Hepsi 60 FPS hedefli WPF zaman çizelgeleri |
| DrawLayer, DrawOverlay, DrawGeometry, Draw, Guide | Çizim bütçesi ve komut doğrulama motorda. WPF Canvas üzerinde nokta, kutu, daire, elips, vurgu, çizgi, ok, basamak, kart, etiket, metin, kalem ve silme. Erişilebilirlik öğesine sabitleme, manuel çizim düzenleyicisi ve pencere taşıma takibi yok. Görev bitince katman geçicidir |
| ShareView, Displays, Capture, FrameGate, OwnWindows, SecureFieldMask, ScreenCaptureKit | Ana monitörün tamamı MSS ile, saniyede 2 kare, uzun kenar 1280. Freefall'ın kendi pencereleri yakalamaya girmez. Karma DPI garantili değil |
| BrainProcess, BrainConnection, ClientSession, protocol/freefall-protocol.v1.json, clients/core | Yerel görev başına tek Python süreci. Özel stdin/stdout JSON köprüsü aynı Brain, SafetyGate, Executor ve Capturer sınıflarına gider. WebSocket sunucusu açılmaz. Rust headless istemcisi ve protokol yetenekleri değişmez |
| AX, Elements, KeyboardLayout, EventPoster, Executor, InputTap, InjectedInput | Ana ekranın tamamında mevcut WindowsBackend ve işaretli SendInput. Tıklama, yazma, tuş, kaydırma, basılı tutma ve sürükleme açık. Hap, çizim katmanı ve tıklama halkası ekran yakalamasından hariç tutulur. UIA ağaçları ve uygulama açma desteklenmez |
| Safety, ControlPermission, InputReadiness, ConfirmPill, SeenCommands | Onay sorulmaz; motorun her onay isteği anında kabul edilir. Paylaşılan güvenlik kapısındaki sabit ret listesi (ör. tehlikeli kabuk metni) bazı satırları yine reddeder; her satırı reddedilen görev "İlerleyemedi" bildirimiyle biter. Esc × 2, ekran kaybı ve kanca hatası durdurur |
| Shortcuts, ShortcutRecorder, Speech, Audio, OnDeviceSpeech, SpeechModel | RegisterHotKey, bas-konuş, mevcut 16 kHz mono yakalama, yerel Vosk tr 0.3. Yanıt yalnız yazı. Arka planda sürekli dinleme ve sesli okuma yok |
| UpdateController, UpdateCheck, UpdateInstall, packaging, clients/windows/packaging | Yerel Inno Setup EXE, kısayollar ve kaldırıcı. Mevcut Rust MSI yolu korunur. Bu kurucuda otomatik güncelleme veya mağaza imzası yok |

## Mimari ve kaynak bütçesi

WPF + Win32 sistemdeki .NET Framework ile çalışır. Ayrı web tarayıcı motoru taşınmaz. SwiftUI, AppKit, CoreGraphics, CoreAudio, AVFoundation ve macOS Accessibility taşınabilir olmadığından sunum ve işletim sistemi bağları ayrılmıştır. Rust başsız çalıştırıcısı Drive'ı reddeder ve terminal odaklıdır. Bu kontrol korunur. Mevcut Windows Python motoru seçildiği için oturum yönetimi yeni istemcinin özel kanalındadır. Codex ACL denetimi, profil klasörüne erişim verilmiş AppContainer kimliklerini (S-1-15-2-…) başka hesap saymaz.

- Görev yokken model ve STT süreci yoktur. Animasyonlar yalnız hareket sırasında çalışır ve 60 FPS hedefler. Görevde 2 kare/sn, uzun kenar 1280, değişim filtresi, beş karelik halka, en çok 40 planlayıcı turu ve 600 saniyelik motor sınırı. Otomatik ikinci bulut karar modeli yok.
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

Smoke yalnız test derlemesindedir. Varsayılanı oturumu sorgular, çevrimdışı örnek modelle soruyu sohbete yazar ve yanıtını bekler, çalışma sırasında FPS ölçer. `Smoke.exe <pid> drive` boş Edit test penceresine gerçek modelle `FREEFALL_OK` yazdırır. Kurucunun `/VerifyOnly=1` seçeneği ayrı bir `/DIR` ve `/VERYSILENT` ile kullanıldığında kısayolları ve kaldırma kaydını atlar.
