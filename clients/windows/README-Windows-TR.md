# Freefall Windows Preview — Yerel port

Kaynak: Freefall 0.3.0, upstream commit 67d375713405aab12cea4bc5eadab121d822af71.
Yerel dal: local/windows-port. SpeS Workspace ile bağlantısı yoktur.

## Windows'ta çalıştırma

Masaüstündeki **Freefall Windows Preview** kısayoluyla aç. Yazılı görevler için model olarak ChatGPT / Codex'i seç. Varsayılan mod önizlemedir; gerçek tıklama veya yazma yoktur. Gerçek kontrol deneysel seçeneğini yalnızca güvenli bir test uygulaması için aç. Hem uygulama onayı hem upstream terminalde `live` yazılması gerekir. Esc iki kez durdurur. Yönetici yetkisi istemez.

ChatGPT / Codex kullanıldığında ekran görüntüleri ve görev metni OpenAI'ye gider, aboneliğin Codex kullanım sınırları uygulanır. Hassas pencereleri kapat. Offline demo sahte model kullanır; ekran yakalama yereldir. Offline demo gerçek kontrol modunda reddedilir.

Komut satırından:

```powershell
.\.venv\Scripts\python.exe clients\windows\desktop_preview.py
.\.venv\Scripts\python.exe -m freefall.cli doctor --config clients/windows/preview-config.toml
.\.venv\Scripts\python.exe clients/windows/local_fixture_smoke.py --opt-in-fixture
```

Son komut yalnızca kullanıcının açtığı boş local fixture'da çalışır ve oradaki Start local test düğmesine basılmasını bekler. Başka uygulamaya odak kayarsa durur. Ağ/model isteği veya kayıtlı ekran görüntüsü oluşturmaz.

## Doğrulananlar

- Windows 10 64 bit, Python 3.13.17.
- Windows-native ACL doğrulaması ve Codex CLI tanıma; güvenilmeyen executable/dizinler reddediliyor.
- Python 3.13 private mkdir OWNER RIGHTS ACL'si: yalnızca zaten doğrulanmış sahip için kabul ediliyor.
- 322 hedefli upstream/yeni test: 296 başarılı, 26 platform/fixture nedeniyle atlanan; hata yok (pytest exit=0).
- ChatGPT login ve kısıtlı app-server oturumu başarılı.
- Tek sentetik görüntü/model isteği: model `done "WINDOWS_SMOKE_OK"` döndürdü.
- Yerel test ekranı yakalama, native SendInput tıklama, `FREEFALL_OK` yazma ve tagged hook ayrımı başarılı.
- Tk pencere/argv smoke testleri ve pip check başarılı.
- Gerçek masaüstü model tarafından tam bir görevin yapılması henüz denenmedi. Arayüz gerçek kontrol için upstream onay/güvenlik akışını korur.
- Mikrofon 16 kHz mono PCM16 tanındı; Türkçe STT model kurulumu ve sesli komut henüz tamamlanmadı.
- Rust istemcisi MSI/EXE olarak derlenmedi; Python tabanlı kaynak kurulum, yerel .venv ve masaüstü kısayolu kullanılıyor.

## Sonraki aşama

Kullanıcı onayıyla kontrol modunda Not Defteri gibi test uygulamasında gerçek bir görevi doğrula; sonra STT'yi yerel Türkçe ses çözümleme ile test et. Gerçek dünya güvenlik ve kararlılık testleri tamamlanmadan otomatik/arka plan girişini açma.
