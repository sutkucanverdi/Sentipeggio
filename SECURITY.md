# Güvenlik politikası

## Açık bildirme

Güvenlik açıklarını **herkese açık issue olarak açmayın**. Bunun yerine GitHub'ın özel bildirim kanalını kullanın:

1. Depodaki **Security** sekmesini açın: <https://github.com/sutkucanverdi/Sentipeggio/security/advisories/new>
2. **Report a vulnerability** ile özel bir güvenlik bildirimi (security advisory) oluşturun.

Bu seçenek görünmüyorsa, ayrıntı vermeden bir issue açıp özel bir iletişim kanalı isteyin.

Bildirimde mümkünse şunlar bulunsun: etkilenen dosya veya uç nokta, yeniden üretme adımları, olası etki ve varsa önerilen düzeltme. Gerçek borsa anahtarı, özel anahtar veya kişisel veri eklemeyin.

Bildirimler olabildiğince hızlı yanıtlanır, ancak garanti edilen bir yanıt süresi yoktur. Düzeltme yayımlanana kadar ayrıntıları paylaşmamanızı rica ederiz.

## Kapsam

Kapsamda:

- iki kilitli gerçek hesap yetkilendirmesini (`LIVE_TRADING_ENABLED=true` ve `environment="live"`) atlayan her emir yolu; DEX mainnet erişimi
- sert risk tavanlarının (%5 sermaye, 5x kaldıraç; varsayılan %2 ve 3x), olay sinyallerinde %2 piyasa teyidinin, %3 havuz payının veya zorunlu stopun atlanması
- para çekme yetkili bir API anahtarının kabul edilmesi
- saklanan sırların (borsa anahtarı, cüzdan özel anahtarı, bildirim hedefi) açığa çıkması ya da başka bir kullanıcı adına çözülebilmesi
- kimlik doğrulama ve yetkilendirme hataları: başka bir kullanıcının anahtarına, pozisyonuna veya ayarına erişim
- SSRF, enjeksiyon ve sırların günlüklere veya API yanıtlarına sızması

Kapsam dışında:

- `backend/.env.example` içindeki açıkça sahte geliştirme değerleri ve mock moddaki demo hesabı
- yalnızca mock modda çalışan simülatör uç noktalarının (`/demo/...`) sahte piyasayı hareket ettirebilmesi
- üçüncü taraf servislerdeki (borsalar, RPC sağlayıcıları, LLM sağlayıcısı) açıklar
- stratejinin kâr etmemesi; bu bir güvenlik açığı değildir ve proje kârlılık iddia etmez

Yalnızca `main` dalındaki güncel kod desteklenir.

## Korunan güvenlik özellikleri

Aşağıdakilerden birini bozan her davranış güvenlik açığı sayılır.

- **Saklama yok, yalnızca işlem yetkisi.** Platform kullanıcı fonlarını tutmaz. Yalnızca işlem yetkili API anahtarı kabul edilir; para çekme yetkisi olan veya yetkisi doğrulanamayan anahtar reddedilir (`validate_api_key`), veritabanındaki `no_withdraw_keys` CHECK kısıtı böyle bir kaydı ayrıca engeller.
- **Sahibine bağlı AES-256-GCM.** Borsa anahtarları, DEX cüzdan anahtarları ve bildirim hedefleri AES-256-GCM ile şifrelenir (`app/core/crypto.py`). Her şifreli metin ilişkili veriyle sahibine bağlıdır; başka bir kullanıcının satırına kopyalanırsa çözülmez. Ana anahtarın kaynak kodda varsayılanı yoktur ve `python -m app.reseal_secrets` ile döndürülebilir.
- **İki kilitli gerçek hesap erişimi.** `EXECUTION_MODE=testnet` gerçek borsa bağlantı modudur, sanal para garantisi değildir. Testnet anahtarı yalnızca doğrulanmış sandbox istemcisinde çalışır. Gerçek para için hem sunucuda `LIVE_TRADING_ENABLED=true` hem kullanıcı anahtarında `environment="live"` gerekir; gerçek hesap istemcisi sandbox kullanmaz (`create_exchange_client`). DEX yalnızca izinli testnet zincirlerinde çalışır (`connect_testnet`).
- **Kullanıcı URL'lerinde SSRF denetimi.** Belge adresleri ve webhook hedefleri yalnızca https ise ve genel IP adreslerine çözülüyorsa kabul edilir (`validate_public_url`).
- **Sabit risk tavanları üç katmanda.** Risk motoru, API doğrulaması ve veritabanı CHECK kısıtları aynı tavanları ayrı ayrı uygular.
- **Parolalar ve oturumlar.** Parolalar scrypt ile özetlenir, kolay tahmin edilenler kabul edilmez. Oturumlar süreli JWT'dir; parola değişince önceki bütün oturumlar geçersiz olur. Giriş denemeleri hem IP adresi hem hesap başına sınırlıdır.
- **Hesap silme.** Hesap silindiğinde şifreli anahtarlar, işlemler, bildirim kanalları ve günlük kayıtları da silinir. Açık işlem varken silinemez.
- **Tarayıcı koruması.** Panel, yalnızca kendi dosyalarını çalıştıran bir Content-Security-Policy ile sunulur (`frontend/security-headers.conf`) ve başka bir sayfanın içine gömülemez. Reddedilen isteklerin yanıtları gönderilen değeri (parola, anahtar) tekrar etmez.
- **Konteynerler** yetkisiz kullanıcıyla ve ek Linux yetkileri olmadan çalışır; portlar yalnızca `127.0.0.1` üzerinde açılır.

## Bilinen sınırlar

- E-posta adresi doğrulanmaz; yalnızca giriş adıdır.
- Uygulama tek bilgisayarda, yerel kullanım için hazırlanmıştır. İnternete açacaksanız önüne HTTPS sunan bir vekil sunucu koyun, `REGISTRATION_ENABLED=false` yapın ve API portunu (8000) dışarıya açmayın.
- Oturum anahtarı tarayıcının oturum deposunda (`sessionStorage`) durur ve sekme kapanınca silinir. Ortak bilgisayarda işiniz bitince çıkış yapın.

## Kullanıcılar için

- Borsada anahtar oluştururken yalnızca **okuma ve işlem** yetkisi verin; para çekme yetkisi vermeyin.
- Önce demo veya testnet hesabını kullanın. Bu sürüm, sunucuda `LIVE_TRADING_ENABLED=true` ve anahtarda "Gerçek hesap" birlikte seçildiğinde gerçek parayla işlem yapar; `EXECUTION_MODE=testnet` bunu engellemez.
- `MASTER_ENCRYPTION_KEY` ve `JWT_SECRET` için `.env.example` içindeki sahte değerleri kullanmayın; kendi değerlerinizi üretin. Mock/test dışında bu açık örnek değerlerle açılış reddedilir.
