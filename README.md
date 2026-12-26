# Sentipeggio

**Türkçe** · [English](README.en.md)

![Sentipeggio](docs/images/logo.svg)

[![CI](https://github.com/sutkucanverdi/Sentipeggio/actions/workflows/ci.yml/badge.svg)](https://github.com/sutkucanverdi/Sentipeggio/actions/workflows/ci.yml)

**Kripto dünyasındaki haberleri anlık okuyan, Türkçe özetleyen ve isterseniz Binance vadeli hesabınızda sizin kurallarınızla işlem açan, kendi bilgisayarınızda çalışan açık kaynak bir yardımcı.**

Adı *sentiment* (piyasa duyarlılığı) ile *arpeggio*'nun birleşimi: haberler bir arpej gibi, nota nota okunur.

![Özet: haberlerin üzerine işaretlendiği fiyat grafiği, hesap, kurulum adımları ve botlar](docs/images/ozet.png)

> [!WARNING]
> **Bu bir yatırım tavsiyesi aracı değildir ve kazanç garantisi vermez.** Kaldıraçlı vadeli işlem, yatırdığınız paranın hızla kaybedilmesine yol açabilir. Sentipeggio varsayılan olarak **sanal parayla** (Binance test hesabı) çalışır. Gerçek para iki ayrı kilidin ikisi de açılmadan kullanılamaz. Uygulamanın kendi ölçümü, haberlere ve fiyata dayalı yön tahmininin şimdiye kadar şanstan belirgin şekilde iyi olmadığını gösteriyor; bunu ekranda da açıkça yazar.

## Ne yapar?

- **Özet:** Haberler, geldikleri anda fiyat grafiğinin üzerine işaretlenir. Bir habere dokununca ne dediğini ve fiyatın o andan beri ne yaptığını görürsünüz. Bakiyeniz, açık işlemleriniz ve botların durumu da aynı sayfadadır.
- **Canlı Haberler:** CoinDesk, Cointelegraph, Decrypt, The Block, Türkçe kripto siteleri ve Binance duyuruları dahil 20'ye yakın kaynaktan haberleri dakikada bir toplar. Yapay zekâ (Google Gemini) her haberi iki cümleyle Türkçe özetler, fiyata etkisini 0–100 arasında puanlar ve yönünü (yükseliş, düşüş, nötr) söyler. Kripto dışı haberler ayıklanır.
- **Coin İncele:** BTC, ETH, SOL ve 12 büyük coin daha için Binance'ten saniye saniye canlı fiyat ve grafik. Önümüzdeki 7 gün için sade dille yazılmış senaryolar ve bu senaryoların geçmişte ne kadar tuttuğu. Fiyat alarmı ve "her ay 1.000 TL ile alsaydım ne olurdu?" hesaplayıcısı.
- **Otomatik Pilot:** Etkisi yüksek bir haber gelince bot haberi, coinin son 48 saatlik fiyat hareketini ve sizin limitlerinizi değerlendirir; işlem açıp açmamaya karar verir ve nedenini Türkçe yazar. Ne kadar özgür olacağına siz karar verirsiniz: **tam otomatik**, **her işlemi bana sor** ya da **yalnızca büyük işlemlerde sor**.
- **Bot ne kadar isabetli?** Botun okuduğu her haberden sonra fiyatın 1, 4 ve 24 saatte gerçekte ne yaptığını kaydeder. Ücretler düşüldükten sonra kaç tanesinin kâra döndüğünü şansla karşılaştırarak gösterir. Yeterli sonuç birikmeden yorum yapmaz.
- **Her işlemde koruma:** Her işlem zarar durdur ve kâr al emirleriyle birlikte açılır. Varsayılan limitler: işlem başına sermayenin %2'si, en fazla 3x kaldıraç, günde en fazla %5 zarar, aynı anda en fazla 3 işlem. Tek tuşla her şeyi kapatan acil durum düğmesi vardır.

## Ne yapmaz?

- **Paranızı tutmaz.** Paranız Binance hesabınızda kalır. Uygulama yalnızca işlem yetkisi olan bir API anahtarı kullanır.
- **Para çekemez.** Para çekme yetkisi olan anahtarlar reddedilir.
- **Siz açmadıkça gerçek parayla işlem yapmaz.** Kurulumla birlikte gelen ayar sanal paradır.
- **Verilerinizi bize göndermez.** Her şey kendi bilgisayarınızda çalışır; izleme ya da analiz kodu yoktur. Dışarıya ne gittiği [aşağıda](#gizlilik) tek tek yazılı.

## Ekranlar

| Canlı Haberler | Coin İncele |
|---|---|
| ![Canlı Haberler: Türkçe özet, etki puanı ve yön](docs/images/canli-haberler.png) | ![Coin İncele: canlı fiyat ve grafik](docs/images/coin-incele.png) |

| Otomatik Pilot | Giriş |
|---|---|
| ![Otomatik Pilot: onay ayarı ve bot özeti](docs/images/otomatik-pilot.png) | ![Giriş ekranı](docs/images/giris.png) |

| Botun isabet kaydı |
|---|
| ![Bot ne kadar isabetli: sonuçlar şansla karşılaştırılır](docs/images/isabet.png) |

## Kurulum (yaklaşık 5 dakika)

**Gerekenler:**
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows, macOS ya da Linux)
- İsteğe bağlı ama önerilir: ücretsiz bir Gemini API anahtarı ([Google AI Studio](https://aistudio.google.com/apikey)). Anahtar olmadan haberler yine gelir ama yapay zekâ yorumu olmaz ve bot işlem açmaz.

**Adımlar:**

1. Bu depoyu indirin: GitHub'da **Code → Download ZIP** ile indirip bir klasöre açın ya da `git clone` kullanın.
2. Docker Desktop'ı açın ve hazır olmasını bekleyin.
3. Klasörün içinde başlatma betiğini çalıştırın:
   - **Windows:** klasörde boş bir yere Shift + sağ tık → "PowerShell penceresini burada aç", sonra:
     ```powershell
     powershell -ExecutionPolicy Bypass -File .\start.ps1
     ```
   - **macOS / Linux:** terminalde klasöre gidip:
     ```bash
     ./start.sh
     ```
4. Betik ilk çalıştırmada Gemini anahtarınızı ve e-posta adresinizi sorar (ikisini de boş geçebilirsiniz). Gizli anahtarları sizin için üretir, uygulamayı kurar ve paneli tarayıcıda açar: <http://localhost:8080>
5. Panelde **Hesap oluşturun** bağlantısıyla bir hesap açın. Hesap yalnızca sizin bilgisayarınızda tutulur. E-posta adresi yalnızca giriş adıdır: doğrulanmaz ve o adrese hiçbir şey gönderilmez.

İlk kurulum birkaç dakika sürebilir; sonraki açılışlar birkaç saniye.

**Durdurmak:** `docker compose down`. Verileriniz silinmez. Tekrar başlatmak için betiği yeniden çalıştırın.
**Güncellemek:** yeni sürümü indirip (ya da `git pull`) betiği yeniden çalıştırın. Veritabanınız kendiliğinden güncellenir, verileriniz korunur.

## İlk kullanım

1. **Canlı Haberler** sayfasına göz atın: haberler birkaç dakika içinde akmaya başlar.
2. **Coin İncele**'de bir coin seçin; senaryolara bakın, bir fiyat alarmı kurun.
3. **Binance test hesabını bağlayın** (sanal para):
   1. <https://demo.binance.com> adresinde Binance hesabınızla giriş yapın (Binance Demo Trading). Hesaba kendiliğinden sanal USDT yüklenir.
   2. **API Management** sayfasında **System generated** (HMAC) türünde bir anahtar oluşturun, **Enable Futures** iznini açın ve vadeli işlem pozisyon modunu **One-way** (tek yönlü) yapın.
   3. Panelde **Bot Ayarları → Borsa bağlantısı** sihirbazını izleyin ve "Bağlantıyı test et" ile bakiyenizi görün.
4. **Otomatik Pilot**'ta önce **"Her işlemi bana sor"** ayarıyla başlayın: bot her işlemi önce size gösterir, siz onaylamadan hiçbir şey açılmaz.
5. Bir süre **Bot ne kadar isabetli?** bölümünü izleyin. Bot sanal parayla bile kazandırmıyorsa gerçek parayla da kazandırmaz.

Telegram'dan bildirim almak için: **Bot Ayarları → Bildirimler**.

## Gerçek paraya geçmek

Önerimiz: Bot test hesabında en az birkaç hafta çalışsın ve isabet kaydı yeterli sonucu biriktirsin; ondan önce geçmeyin. Gerçek para iki kilitle korunur:

1. `backend/.env` dosyasında `LIVE_TRADING_ENABLED=true` yapıp uygulamayı yeniden başlatmak.
2. Bağlantı sihirbazında **"Gerçek hesap"** seçerek ayrı bir anahtar eklemek: para çekme kapalı, vadeli işlem açık, mümkünse IP kısıtlı.

İkisi birden yapılmadan hiçbir emir gerçek hesaba gitmez.

## Sık sorulan sorular

**Ücretli mi?** Hayır. Uygulama ücretsizdir. Gemini'nin ücretsiz kullanımı ve Binance test hesabı da ücretsizdir; kullanım sınırları ilgili şirketlerin koşullarına bağlıdır.

**Gemini anahtarı şart mı?** Hayır, ama önerilir. Anahtar olmadan haberler basit kelime kurallarıyla puanlanır ve bot güvenlik için işlem açmaz.

**Binance dışındaki borsalar?** Bağlantı sihirbazı Binance içindir. Kod OKX, Bybit ve Gate.io'yu da destekler, ancak bunlar daha az denendi.

**Bot açık ama işlem açmıyor, bozuk mu?** Büyük olasılıkla hayır. Özet ve Otomatik Pilot sayfalarındaki "Haber botu, son 24 saat" bölümü kaç haberin hangi aşamada elendiğini gösterir. Güçlü haber her gün gelmez.

**Parolamı unuttum.** Sıfırlama e-postası yoktur. Uygulamanın klasöründe şunu çalıştırın: `docker compose exec api python -m app.reset_password e-posta@adresiniz`

**Bilgisayarım kapanınca ne olur?** Uygulama durur; bot da durur. Açık işlemlerinizin zarar durdur ve kâr al emirleri Binance'te durduğu için çalışmaya devam eder.

**Bir sorun buldum.** Lütfen [GitHub Issues](https://github.com/sutkucanverdi/Sentipeggio/issues) üzerinden bildirin. Güvenlik açıkları için [SECURITY.md](SECURITY.md).

## Gizlilik

Uygulama kendi bilgisayarınızda çalışır ve geliştiricisine hiçbir veri göndermez. Şu servislere bağlanır:

| Nereye | Ne gider | Ne zaman |
|---|---|---|
| Haber siteleri, CryptoPanic | Yalnızca haber isteği | Dakikada bir |
| Google Gemini | Haber metinleri, botun değerlendirdiği coinin fiyat hareketi ve sizin risk sınırlarınız, eklediğiniz belgeler ve onlar hakkında sorduğunuz sorular | Gemini anahtarı girdiyseniz |
| Binance ve OKX | Herkese açık fiyat istekleri; tarayıcınız da canlı fiyat için Binance'e doğrudan bağlanır | Panel açıkken |
| Borsa hesabınız | Emirleriniz ve bakiye sorguları | Anahtar bağladıysanız |
| Snapshot, DefiLlama | Herkese açık olay verisi istekleri | Düzenli olarak |
| Telegram ya da webhook adresiniz | İşlem, karar ve alarm bildirimleri | Siz eklediyseniz |

E-posta adresiniz, parolanız ve borsa anahtarlarınız bu servislere eklenmez (anahtar, yalnızca kendi borsanıza yapılan isteği imzalar). Hesabınızı ve bütün verilerinizi **Bot Ayarları → Hesap** bölümünden silebilirsiniz.

## Benzer projelerden farkı

Kendi stratejinizi yazıp geçmiş veride sınamak istiyorsanız [Freqtrade](https://github.com/freqtrade/freqtrade), [Jesse](https://github.com/jesse-ai/jesse), [Hummingbot](https://github.com/hummingbot/hummingbot) ya da [OctoBot](https://github.com/Drakkar-Software/OctoBot) daha uygun; hepsi daha olgun ve Sentipeggio'da strateji geçmiş testi yok. Sentipeggio haberle çalışan, Türkçe, kod istemeyen ve kendi isabetini şansla karşılaştırıp gösteren bir yardımcı arayanlar için. Ayrıntılı karşılaştırma ve sıradaki işler: [yol haritası](docs/ROADMAP.md).

## Durum

Sentipeggio genç bir proje. Bilinmesi gerekenler:

- Binance test hesabında bağlantı, bakiye ve giriş emirleri çalıştı; zarar durdur ve kâr al emirleriyle birlikte tam bir işlem henüz doğrulanmadı ([#6](https://github.com/sutkucanverdi/Sentipeggio/issues/6)). Borsa katmanı daha önce OKX demo hesabında uçtan uca denendi.
- Botun haberle işlem yapmasının kazandırıp kazandırmadığı henüz bilinmiyor; isabet kaydı bunu ölçmek için var.
- Açık işler ve fikirler: [Issues](https://github.com/sutkucanverdi/Sentipeggio/issues).

## Geliştiriciler için

- [docs/GELISTIRICI.md](docs/GELISTIRICI.md): Docker'sız kurulum, testler, veritabanı göçleri, güvenlik modeli, tasarım kararları
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): bir verinin kaynaktan emre nasıl aktığı
- [CONTRIBUTING.md](CONTRIBUTING.md): katkı kuralları · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md): davranış kuralları
- [CHANGELOG.md](CHANGELOG.md): sürümlerde ne değişti
- [SECURITY.md](SECURITY.md): güvenlik açığı bildirme

Panelin "Gelişmiş" bölümündeki araçlar (grafik ve elle işlem, olay sinyalleri, Token Röntgeni) geliştirici rehberinde anlatılır.

## Lisans

Sentipeggio, [GNU Affero Genel Kamu Lisansı v3.0](LICENSE) (AGPL-3.0) ile lisanslanmıştır. Kısaca:

- Uygulamayı ücretsiz kullanabilir, inceleyebilir ve değiştirebilirsiniz.
- Değiştirdiğiniz bir sürümü başkalarına dağıtırsanız **ya da başkalarına internet üzerinden hizmet olarak sunarsanız**, değiştirdiğiniz kaynak kodu da aynı lisansla paylaşmanız gerekir.
- Yazılım "olduğu gibi" sunulur; hiçbir garanti verilmez.

Bağlayıcı olan, [LICENSE](LICENSE) dosyasındaki lisans metninin kendisidir. Panelde kullanılan yazı tipleri ve kütüphaneler kendi lisanslarıyla gelir: [bildirimler](frontend/public/notices.txt).

Sentipeggio bağımsız bir projedir; Binance, Google, TradingView ya da haber kaynaklarıyla bir bağı yoktur. Adı geçen markalar sahiplerine aittir.

Copyright © 2026 sutkucanverdi
