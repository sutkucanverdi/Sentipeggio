# Güvenlik politikası

## Açık bildirme

Güvenlik açıklarını **herkese açık issue olarak açmayın**. Bunun yerine GitHub'ın özel bildirim kanalını kullanın:

1. Depodaki **Security** sekmesini açın: <https://github.com/sutkucanverdi/ChainPulse-ai/security/advisories/new>
2. **Report a vulnerability** ile özel bir güvenlik bildirimi (security advisory) oluşturun.

Bu seçenek görünmüyorsa, ayrıntı vermeden bir issue açıp özel bir iletişim kanalı isteyin.

Bildirimde mümkünse şunlar bulunsun: etkilenen dosya veya uç nokta, yeniden üretme adımları, olası etki ve varsa önerilen düzeltme. Gerçek borsa anahtarı, özel anahtar veya kişisel veri eklemeyin.

Bildirimler olabildiğince hızlı yanıtlanır, ancak garanti edilen bir yanıt süresi yoktur. Düzeltme yayımlanana kadar ayrıntıları paylaşmamanızı rica ederiz.

## Kapsam

Kapsamda:

- canlı (mainnet veya gerçek hesap) emir gönderilmesini mümkün kılan her yol
- sabit risk sınırlarının (%2 sermaye, 3x kaldıraç, %2 piyasa teyidi, %3 havuz payı, zorunlu stop) atlanması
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
- **Yalnızca sandbox borsa istemcileri.** `EXECUTION_MODE` yalnızca `mock` veya `testnet` olabilir. ccxt istemcisi sandbox modunda olduğu doğrulanamazsa oluşturulmaz (`create_exchange_client`); RPC ucu izinli bir testnet zincir kimliği bildirmezse bağlantı reddedilir (`connect_testnet`).
- **Kullanıcı URL'lerinde SSRF denetimi.** Belge adresleri ve webhook hedefleri yalnızca https ise ve genel IP adreslerine çözülüyorsa kabul edilir (`validate_public_url`).
- **Sabit risk tavanları üç katmanda.** Risk motoru, API doğrulaması ve veritabanı CHECK kısıtları aynı tavanları ayrı ayrı uygular.
- **Parolalar ve oturumlar.** Parolalar scrypt ile özetlenir; oturumlar süreli JWT'dir; giriş ve kayıt uç noktaları hız sınırlıdır.

## Kullanıcılar için

- Borsada anahtar oluştururken yalnızca **okuma ve işlem** yetkisi verin; para çekme yetkisi vermeyin.
- Yalnızca demo veya testnet hesabı anahtarlarını kullanın. Bu sürüm gerçek hesaplarla çalışmaz.
- `MASTER_ENCRYPTION_KEY` ve `JWT_SECRET` için `.env.example` içindeki sahte değerleri kullanmayın; kendi değerlerinizi üretin.
