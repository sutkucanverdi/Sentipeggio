# Geliştirici rehberi

Kullanıcı rehberi için [README](../README.md). Bu belge kurulumun ayrıntılarını, testleri, güvenlik modelini ve tasarım kararlarını anlatır.

```
Veri kaynakları → Kural dedektörleri → RAG + LLM analizi → %2 piyasa teyidi → Risk katmanı → CEX / DEX
```

## Özelliklerin ayrıntısı

- **Canlı Haberler:** CoinDesk, Cointelegraph, Decrypt, The Block, Bitcoin Magazine, CryptoSlate, BeInCrypto, U.Today, CryptoPotato, Cryptonews, NewsBTC, Bitcoinist, The Defiant, Türkçe kaynaklar (tr.beincrypto.com, coin-turk.com, bitcoinsistemi.com, coinkolik.com, uzmancoin.com), Binance listeleme ve delist duyuruları ve isteğe bağlı CryptoPanic. Haberler her dakika toplanır, aynı haber iki kaynaktan gelirse bir kez kaydedilir ve panele anlık akar. Gemini her haberi Türkçe özetler, 0-100 etki puanı ve yön (yükseliş/düşüş/nötr) verir.
- **Otomatik Pilot (haberle işlem yapan bot):** Etkisi yüksek bir haber gelince Gemini haberi, coinin son 48 saatlik gerçek fiyatını ve kullanıcının limitlerini okuyup işlem açıp açmamaya karar verir ve gerekçesini Türkçe yazar. Onay ayarı kullanıcınındır: "Tam otomatik", "Her işlemi bana sor" ya da "Yalnızca büyük işlemlerde sor" (marjin veya kaldıraç eşiği). Onay bekleyen işlem süresi dolunca düşer. Her karar panelde ve Telegram'da raporlanır; her gün kısa bir Türkçe rapor yazılır. Bot yalnızca son 2 saatte yayımlanmış ve Gemini tarafından okunmuş haberlerle işlem yapar; kelime kurallarıyla değerlendirilmiş haberlerle işlem açmaz.
- **Botun isabet kaydı ("Bot ne kadar isabetli?"):** Bot kurallarına uyan her haber için, botun haberi okuduğu andaki gerçek fiyat ile 1, 4 ve 24 saat sonraki gerçek fiyat (Binance, 15 dakikalık mumlar) kaydedilir. İleriye bakmamak için her zaman haberden sonra başlayan ilk mumun açılış fiyatı kullanılır. İsabet, işlem başına %0,15 ücret düşüldükten sonra kârlı çıkan haberdir. Sonuç şansla ve aynı anlarda "hep alım" yapmakla karşılaştırılır; isabet oranının %95 güven aralığı %50'nin üstünde kalmadıkça ve ortalama sonuç ikisini de geçmedikçe panel "şanstan belirgin şekilde iyi değil" der. En az 20 sonuç birikmeden yorum yapılmaz. Kaldıraç, zarar durdur ve kâr al hesaba katılmaz.
- **Binance Futures bağlantısı:** Adım adım sihirbaz. Önce testnet (gerçek fiyat, sanal para); gerçek hesap sunucuda `LIVE_TRADING_ENABLED=true` olmadıkça kilitlidir. Gerçek hesap anahtarında para çekme ve iç transfer kapalı, vadeli işlem açık olmalıdır; IP kısıtı yoksa uyarı gösterilir. Hedge pozisyon modu reddedilir, tek yönlü (One-way) mod gerekir.
- **Coin İncele (yeni başlayanlar için):** 15 büyük coin (BTC, ETH, SOL, XRP, BNB, DOGE, ADA, TRX, AVAX, LINK, DOT, LTC, BCH, TON, SUI) için gerçek fiyat, sade Türkçe özet ve önümüzdeki 7 gün için yükseliş / yatay / düşüş senaryoları. Senaryolar iki türlü gösterilir: yalnızca fiyat geçmişine göre ve son haberler de hesaba katılınca. Her senaryonun yanında dürüstlük kutusu durur: aynı yöntem geçen yılın her gününde, yalnızca o güne kadarki veriyle yeniden çalıştırılır ve isabet oranı "hiç analiz yapmadan tahmin" ile karşılaştırılır. Panel her gün bir tahmin kaydeder ve 7 gün sonra tutup tutmadığını kendisi işaretler. Aynı sayfadan demo parayla işlem açılır; mock modda bu coinlerin fiyatı gerçek piyasayı izler. Fiyatlar Binance/OKX'in herkese açık uçlarından **API anahtarı olmadan, yalnızca okunarak** alınır; haberler CoinDesk, Cointelegraph ve Decrypt RSS akışlarından gelir ve `GEMINI_API_KEY` varsa Gemini, yoksa kelime sayımıyla değerlendirilir.
- **Fiyat alarmı:** "BTC 55.000 $ altına inerse haber ver". Alarm bir kez çalışır ve kendini kapatır; bağlıysa Telegram ya da webhook ile bildirilir, değilse panelde görünür.
- **Düzenli alım (DCA) hesaplayıcısı:** "Son 24 ayda her ay 1.000 TL ile BTC alsaydım?" sorusunu gerçek geçmiş fiyatlarla yanıtlar. TL tutarlar her alım günündeki USDT/TRY kuruyla çevrilir ve sonuç, aynı TL'yi dolar olarak tutmakla karşılaştırılır.
- **Özet'teki fiyat hikâyesi:** `components/PriceStory.tsx` gerçek mumlardan bir fiyat çizgisi çizer ve Gemini'nin okuduğu haberleri yayımlandıkları ana işaretler. Hesap `lib/priceStory.ts` içindedir ve testlidir.
- **Kurulum adımları:** Özet sayfasında borsa bağlantısı, haber botu ve ilk deneme işlemi tamamlanana kadar duran üç adımlık liste.
- **Bot özeti:** `GET /api/v1/bot/activity` son 24 saatte kaç haberin botun hangi kapısında elendiğini sayar; panel bundan botun neden işlem açmadığını yazar.
- **Uygulamanın açmadığı pozisyonlar:** borsada olup uygulamada kaydı olmayan pozisyonlar ayrı gösterilir ve kapatılabilir. Tek yönlü modda emirler birbirine karıştığı için aynı piyasada yeni giriş reddedilir (`venue_position_exists`).
- **Token Röntgeni:** kilit açılımları, DAO oylamaları, denetim bulguları ve yüklediğiniz belgeler (metin, URL, PDF) üzerinde arama. LLM yorumu yalnızca kendisine verilen belge parçalarına atıf yapabilir.
- **Belgelere sor:** Token Röntgeni'nde bir token hakkında düz Türkçe soru sorulur; yanıt yalnızca o token için eklenen belgelerden hazırlanır ve dayandığı bölümler gösterilir. Belgede cevap yoksa bunu söyler, yatırım tavsiyesi vermez. `GEMINI_API_KEY` yoksa belgelerden ilgili cümleler alıntılanır.
- **Sinyal akışı:** yönü kural dedektörleri belirler, LLM onaylar veya engeller, emir ancak fiyat sinyal yönünde en az %2 hareket ederse açılır.
- **Risk kontrollü otomatik işlem:** işlem başına varsayılan %2 sermaye ve 3x kaldıraç (sert tavan %5 ve 5x); stop ve iki kademeli kâr al girişle birlikte kurulur; iz süren stop, ilk kâr aldan sonra başa baş stop, günlük zarar sınırı, açık pozisyon sınırı ve acil durum anahtarı.
- **Elle işlem:** İşlem sayfasından long veya short açılır. Sinyal kapıları atlanır, risk kuralları atlanmaz: pozisyon boyutu, kaldıraç tavanı, stop ve kâr al seviyeleri, günlük zarar sınırı ve acil durum anahtarı aynen uygulanır.
- **Tek pozisyonu veya bir kısmını kapatma:** kısmi kapatmada kalan miktar için stop ve kâr al emirleri yeniden boyutlandırılır (kısmi kapatma yalnızca borsa pozisyonlarında vardır).
- **Canlı kâr/zarar:** açık pozisyonlar güncel fiyatla değerlenir; gerçekleşen kâr/zarar komisyon düşülerek gösterilir.
- **Fiyat grafiği:** mum grafiği üzerinde giriş, zarar durdur ve kâr al çizgileri ile alım/satım işaretleri.
- **Sade Türkçe panel:** Özet, Sinyaller, İşlem, Token Röntgeni, Bot Ayarları ve İşlemler ve Kâr/Zarar sayfaları teknik bilgisi olmayan kullanıcıya göre yazılmıştır; üst çubukta her zaman botların durumu ve hangi hesabın kullanıldığı ("Test hesabı · sanal para", "Canlı hesap · gerçek para") yazar.
- **Ana anahtar rotasyonu:** saklanan sırlar `python -m app.reseal_secrets` ile yeni ana anahtara taşınır.
- **Testnet'te uçtan uca zincir:** `python -m app.run_testnet` ve `npm run dev:testnet` ile, mock demodan ayrı port ve veritabanında, borsanın demo hesabına karşı çalışır.
- **Bildirimler:** Telegram ve imzalı webhook.

## Docker'sız yerel kurulum (Python + Node)

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Linux/macOS: .venv/bin/pip
cp .env.example .env                            # EXECUTION_MODE=testnet, LIVE_TRADING_ENABLED=false
.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

Başlatmadan önce `.env` içindeki `MASTER_ENCRYPTION_KEY` değerini `python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"`, `JWT_SECRET` değerini `python -c "import secrets;print(secrets.token_urlsafe(48))"` çıktısıyla değiştirin. Bu adım Docker kurulumu için de zorunludur; örnek sırlarla mock/test dışındaki açılış reddedilir. Senaryo/replay ve ortak belge ekleme için kendi hesap adresinizi `OPERATOR_EMAILS` içine yazın; boş liste kimseye yetki vermez.

`.env` içinde `GEMINI_API_KEY` doldurulmalıdır; yoksa haberler yalnızca kelime kurallarıyla değerlendirilir ve bot işlem açmaz. CryptoPanic için ücretsiz anahtar isteğe bağlıdır.

```bash
cd frontend
npm install
npm run dev
```

1. <http://localhost:5173> adresinde hesap oluşturun.
2. <https://demo.binance.com> (Binance Demo Trading) adresinde giriş yapın, **API Management** sayfasından HMAC türünde bir anahtar oluşturun (**Enable Futures** açık) ve pozisyon modunu **One-way** yapın. Uygulama bu anahtarlarla `demo-fapi.binance.com` adresine bağlanır.
3. Panelde **Bot Ayarları → Borsa bağlantısı** sihirbazıyla anahtarı ekleyin ve "Bağlantıyı test et" ile bakiyeyi görün.
4. **Otomatik Pilot** sayfasında onay ayarını seçip botu açın. **Canlı Haberler** sayfasında akışı izleyin.

Gerçek paraya geçmek için önce botu testnette izleyin; sonra `.env` içinde `LIVE_TRADING_ENABLED=true` yapıp sunucuyu yeniden başlatın ve sihirbazda "Gerçek hesap" seçerek ayrı bir anahtar ekleyin. Kaldıraçlı vadeli işlem hızlı kayba yol açabilir; Coin İncele'deki geriye dönük test, fiyat ve habere dayalı yön tahmininin geçen yıl şansa yakın olduğunu gösterdi.

## Mock ortam (yalnızca geliştirme ve testler)

Gereksinimler: Python 3.11+, Node 20+.

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Linux/macOS: .venv/bin/pip
cp .env.example .env                            # içinde EXECUTION_MODE=mock yapın
.venv/Scripts/python -m app.seed
.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

```bash
cd frontend
npm install
npm run dev
```

<http://localhost:5173> adresini açıp demo hesabıyla giriş yapın (`demo@example.com` / `demo-password-123`; yalnızca `app.seed` çalıştırılan mock veritabanında vardır). Demo verisi kurgusaldır.

Sinyal akışındaki simülatörle bir olay tetikleyip piyasayı kart üzerinden hareket ettirebilirsiniz. Mock modda anahtarında `withdraw` geçen API anahtarları para çekme yetkili kabul edilir, reddedilme akışını böyle görebilirsiniz.

## Giriş ekranının manzarası

Giriş ekranındaki ada ve deniz bir fotoğraf ya da hazır görsel değildir; projenin kendi koduyla çizilir ve aynı lisansla (AGPL-3.0) gelir. Gökyüzü ve ada günün dört vakti için önceden çizilip WebP olarak saklanır (`frontend/src/assets/scene/`), deniz tarayıcıda WebGL ile canlı çizilir (`components/sea.ts`). Deniz saniyede en fazla 30 kare çizer, yavaş ekran kartında çözünürlüğü kendiliğinden düşürür, sekme arkadayken durur; WebGL yoksa ya da kullanıcı hareketi azalttıysa durağan görüntü kalır.

Görselleri yeniden çizmek için `python tools/scene/serve.py KLASÖR` çalıştırıp yazdığı adresi açın; gölgelendirici `tools/scene/backdrop.frag` içindedir.

Yazı tipleri IBM Plex ve Instrument Serif'tir (SIL Open Font License 1.1); npm paketlerinden derlemeye girer, dışarıdan yüklenmez.

## Lisans bildirimleri

Derleme, pakete giren JavaScript kütüphanelerinin lisanslarını `licenses.txt` dosyasına yazar. Ayrıca bildirim isteyenler (yazı tipleri, TradingView Lightweight Charts) `frontend/public/notices.txt` içindedir; böyle bir bağımlılık eklerseniz orayı da güncelleyin. Grafiklerdeki TradingView logosu kütüphanenin lisans koşuludur, kaldırmayın.

Uygulamayı değiştirip başkalarına internet üzerinden sunuyorsanız AGPL, onlara kendi sürümünüzün kaynak kodunu göstermenizi ister: `frontend/src/lib/source.ts` içindeki adresi kendi deponuzla değiştirin.

## Docker

Kullanıcılar için en kolay yol kök dizindeki başlatma betiğidir (`start.ps1` / `start.sh`): ilk çalıştırmada `backend/.env` dosyasını rastgele üretilmiş gizli anahtarlarla oluşturur, Gemini anahtarını sorar, `docker compose up -d --build` çalıştırır ve paneli açar. Elle:

```bash
cp backend/.env.example backend/.env   # MASTER_ENCRYPTION_KEY ve JWT_SECRET değerlerini değiştirin
docker compose up -d --build
```

| Servis | Adres | Not |
|---|---|---|
| `web` | <http://localhost:8080> | nginx; derlenmiş paneli sunar, `/api` isteklerini API'ye iletir. Canlı akışlar (`/api/v1/*/stream`) tamponsuz geçer. |
| `api` | `127.0.0.1:8000` | FastAPI. Varsayılan olarak arka plan işlerini de çalıştırır: fiyatlar, haberler, haber botu, isabet kaydı, raporlar. |
| `postgres` | `127.0.0.1:5433` | PostgreSQL 16 + pgvector. Veriler `postgres-data` biriminde kalır; `docker compose down` silmez, `down -v` siler. |

Portlar `WEB_HOST_PORT`, `API_HOST_PORT` ve `POSTGRES_HOST_PORT` ile değişir. nginx ziyaretçinin adresini `X-Forwarded-For` ile iletir ve API buna güvenir (`FORWARDED_ALLOW_IPS`); bu yüzden 8000 portunu ağa açmayın. `POSTGRES_PASSWORD` ile veritabanı parolasını ilk başlatmadan önce değiştirebilirsiniz.

**İsteğe bağlı Celery profili.** `docker compose --profile celery up -d` Redis ve ayrı bir Celery işçisini de başlatır; işçi API'nin çalıştırdığı işlerin hepsini zamanlar. Bu profili `RUN_INLINE_WORKER=false docker compose --profile celery up -d` ile başlatın; API işleri kendisi çalıştırırken işçi boşta bekler, böylece hiçbir iş iki kez çalışmaz. Kullanıcı başına işlem kilidi süreç içidir (#16), bu yüzden işleri tek bir süreçte tutmak daha güvenlidir.

## Veritabanı göçleri

Şema Alembic ile yönetilir ve uygulama her açılışta kendini en son sürüme getirir (`app/db/migrations.py`). Göçlerden önce `create_all` ile oluşturulmuş bir veritabanı ilk açılışta temel sürüme (`0001`) işaretlenir, veriler korunur.

Bir modelde kolon ya da tablo değiştirdiğinizde:

```bash
cd backend
.venv/Scripts/alembic revision --autogenerate -m "kısa açıklama"   # alembic/versions/ altına yeni dosya
```

Üretilen dosyayı gözden geçirin; `0001_baseline.py` dondurulmuştur, değiştirilmez. `tests/test_phase19_migrations.py` göçlerin modellerle birebir aynı şemayı kurduğunu sınar; yeni göç unutulursa bu test başarısız olur.

## Testnet

### Borsa katmanını tek komutla doğrulama

Borsa katmanını gerçek bir demo hesabına karşı dener: anahtar yetkisi, bakiye, kasanın %2'siyle bracket'lı pozisyon, stop güncelleme, acil kapatma ve geride emir kalmadığının kontrolü.

```bash
cd backend
.venv/Scripts/python -m app.check_exchange okx
```

Anahtarlar `backend/.env` içinde `OKX_DEMO_API_KEY`, `OKX_DEMO_SECRET_KEY`, `OKX_DEMO_PASSPHRASE` olarak durur. OKX için anahtar **Demo Trading** modunda oluşturulmalı (yalnızca Read + Trade), hesap modu **Spot and futures** ve pozisyon modu **tek yönlü (net)** olmalıdır; aksi halde anahtar eklenirken açık bir hatayla reddedilir.

### Tüm zinciri testnet'te çalıştırma

```bash
cd backend
.venv/Scripts/python -m app.run_testnet     # API: 127.0.0.1:8001, veritabanı: sentipeggio_testnet.db
```

```bash
cd frontend
npm run dev:testnet                         # arayüz: http://localhost:5174
```

Mock demo (8000 / 5173) etkilenmez; ikisi yan yana çalışabilir. Komut, borsanın sandbox'ında sürekli vadeli piyasası bulunan tokenları ekler; demo kullanıcı yoktur. Arayüzden kayıt olup Bot Ayarları'nda demo hesabınızın anahtarını ekleyin. Sinyaller sayfasındaki testnet paneli bir senaryoyu geçmiş bir andan başlatır ve %2 kuralını piyasanın o andan beri gerçekten yaptığı harekete göre sınar. Testnet modunda `GEMINI_API_KEY` yoksa sinyaller bekler ama teyit edilmez; elle işlem bundan etkilenmez. API portu `TESTNET_PORT` ile değişir.

## Testler

```bash
cd backend
.venv/Scripts/pip install ruff pytest pytest-asyncio   # geliştirme araçları requirements.txt içinde değildir
.venv/Scripts/python -m pytest
.venv/Scripts/python -m ruff check app tests
```

Testler bellek içi SQLite ve mock borsa ile çalışır; anahtar veya servis gerekmez. Gerçek pgvector testi için:

```bash
TEST_POSTGRES_URL=postgresql+asyncpg://sentipeggio:sentipeggio@127.0.0.1:5433/sentipeggio_test .venv/Scripts/python -m pytest -m postgres
```

Arayüz için: `cd frontend && npm test && npm run build`. Aynı adımlar her pull request'te [CI](../.github/workflows/ci.yml) tarafından çalıştırılır.

## Güvenlik modeli

- **Saklama yok (non-custodial):** yalnızca işlem yetkili API anahtarı kabul edilir. Para çekme yetkisi olan veya yetkisi doğrulanamayan anahtar reddedilir; veritabanındaki CHECK kısıtı böyle bir anahtarın kaydedilmesini ayrıca engeller.
- **Şifreli sırlar:** borsa anahtarları, DEX cüzdan anahtarları ve bildirim hedefleri AES-256-GCM ile şifrelenir ve sahibine bağlanır; başka bir kullanıcının satırına kopyalanan şifreli metin çözülemez.
- **Ana anahtar rotasyonu:** eski `MASTER_ENCRYPTION_KEY` değerini `MASTER_ENCRYPTION_KEYS_OLD` içine taşıyın, yeni anahtarı yazın, her veritabanı için bir kez `python -m app.reseal_secrets` çalıştırın. Komut ekrana sır yazmaz, yalnızca sayıları bildirir.
- **İki kilitli gerçek hesap erişimi:** testnet anahtarı yalnızca doğrulanmış sandbox istemcisinde çalışır. Gerçek hesap istemcisi ancak `LIVE_TRADING_ENABLED=true` ve anahtar `environment="live"` ise oluşturulur; bu istemci sandbox kullanmaz. DEX RPC ucu izinli testnet zincir kimliği bildirmelidir.
- **Risk tavanları:** varsayılan %2 sermaye ve 3x kaldıraç; kullanıcı en fazla %5 ve 5x'e kadar değiştirebilir. Bu sert tavanlar ve %3 DEX havuz payı risk motorunda, API doğrulamasında ve veritabanı CHECK kısıtlarında uygulanır.
- **Kayıt ve operatör ayarları:** `REGISTRATION_ENABLED=false` yeni kaydı kapatır. `OPERATOR_EMAILS` içindeki hesaplar senaryo/replay uçlarını ve belge eklemeyi kullanabilir; boş liste kimseye izin vermez; bu sinyaller bütün kullanıcılara dağıtıldığı için çok kullanıcılı kurulumda ikisini de ayarlayın. Operatör hesaplarını sunucuyu açmadan önce oluşturun.
- **SSRF denetimi:** kullanıcının verdiği URL'ler (belge adresi, webhook) yalnızca https ise ve genel IP adreslerine çözülüyorsa kabul edilir.

Güvenlik açığı bildirmek için [SECURITY.md](../SECURITY.md) dosyasına bakın.

## Değişmez kurallar

| Kural | Uygulandığı yer |
|---|---|
| Varsayılan işlem başına %2 sermaye, 3x kaldıraç, günlük zarar %5, en fazla 3 açık pozisyon; kullanıcı en fazla %5 ve 5x'e kadar gevşetebilir | `app/core/constants.py`, `app/trading/risk.py`, API doğrulaması, veritabanı CHECK |
| Olay sinyalleri yalnızca LLM yorumuyla emir açmaz; yönde en az %2 fiyat teyidi şart | `app/intelligence/confirmation.py`, `ExecutionOrchestrator.dispatch` |
| Haber botu fiyat teyidi beklemez (haber dakikalar içinde fiyatlanır); onun yerine kullanıcının onay ayarı, risk motoru, zarar durdur ve kâr al emirleri uygulanır | `app/autotrader/`, `ExecutionOrchestrator.open_manual` |
| Gerçek para iki kilitle açılır: sunucuda `LIVE_TRADING_ENABLED=true` ve "Gerçek hesap" olarak eklenmiş anahtar | `create_exchange_client`, `POST /exchange-keys` |
| Stop ve iki kademeli kâr al girişle birlikte; biri başarısızsa pozisyon kapatılır | `app/trading/cex_executor.py` |
| Derinlik yetersizse IOC limit emir veya iptal | `assess_order_book` |
| DEX'te havuz rezervinin %3'ünden büyük swap engellenir | `check_dex_swap`, `DexExecutor.swap` |
| Para çekme yetkili veya yetkisi doğrulanamayan anahtar reddedilir | `validate_api_key`, veritabanı CHECK |
| Sırlar AES-256-GCM ile şifreli ve sahibine bağlı saklanır | `app/core/crypto.py` |

## Tasarım kararları

- **%2 sermaye** pozisyona ayrılan marjindir. 3x kaldıraçla notional kasanın %6'sına kadar çıkar.
- **%2 teyit** varsayılan olarak fiyat hareketi ister (`CONFIRMATION_MODE=price_required`). Net akış tek başına yetmez, fiyatla çelişirse teyidi engeller. `price_or_flow` modu ikisinden birini yeterli sayar.
- **Yön kararını kurallar verir.** LLM yalnızca onaylar veya engeller, kendisine verilmeyen bir dokümana atıf yaparsa skoru yarıya iner.
- **DEX yalnızca long**: spot alım yapılır; stop ve hedefler yazılımla izlenip swap ile kapatılır.
- **Elle işlem sinyal kapılarını atlar, risk kurallarını atlamaz.** Yalnızca "otomatik işlem açık" koşulu aranmaz, çünkü işlemi bir insan seçmiştir.

## Durum

- Borsa katmanı **OKX demo hesabında uçtan uca doğrulandı**. Binance Demo Trading'de bağlantı, bakiye ve piyasa girişi çalıştı; stop ve kâr al emirleriyle tam bir işlem henüz doğrulanmadı. Bybit ve Gate testnet'lerinde ve DEX tarafında gerçek ağda henüz çalıştırılmadı; bunlar mock borsa ve mock RPC ile test edildi.
- Zamanlanmış kaynaklar yalnızca Snapshot (DAO oylamaları) ve DefiLlama'dır (kilit açılımları). **Balina transferi ve denetim bulgusu sinyalleri henüz canlı veri kaynağına bağlı değil**; dedektörleri hazırdır ve şimdilik yalnızca simülatör senaryolarıyla tetiklenir.
- **Sinyal stratejisinin geriye dönük testi henüz yok.** Coin İncele'deki 7 günlük senaryolar geçmiş veride sınanır ve sonucu sayfada gösterilir: fiyat aralığı haftaların yaklaşık %80'inde tutuyor, yön tahmini ise basit tahminden belirgin biçimde iyi değil. Sayfa bunu kullanıcıya açıkça söyler. Kârlılık hakkında hiçbir iddia yoktur.
- Gerçek hesap işlemleri, `LIVE_TRADING_ENABLED=true` ve `environment="live"` anahtarı birlikte seçilirse gerçek para kullanır; testnet anahtarları sanal para kullanır.

## Üretime çıkmadan önce bilinmesi gerekenler

- Gemini sunucudaki merkezi `GEMINI_API_KEY` ile çalışır, kullanıcıdan anahtar istenmez. Anahtar yoksa mock modda LLM yerine çevrimdışı kural analizi kullanılır ve arayüz bunu belirtir; testnet modunda sinyaller LLM değerlendirmesi olmadan teyit edilemez. Anahtarı ekledikten sonra `python -m app.check_gemini` komutu gerçek çağrıyla doğrular.
- Varsayılan model `gemini-3.5-flash-lite`; Google, kullanımdan kaldırılan `gemini-2.5-flash` için bunu öneriyor. `GEMINI_MODEL` ile değiştirilebilir. Gemini 3.5 Flash-Lite ve sonrası `temperature`, `top_p`, `top_k` kabul etmediği için istekte gönderilmez; düşünme seviyesi modelin varsayılanı (`minimal`) olarak kalır.
- Gate.io ve Binance testnet para çekme yetkisini doğrulayacak uç nokta sunmaz. Bu anahtarlar varsayılan olarak reddedilir. `ALLOW_UNVERIFIED_PERMISSIONS_ON_SANDBOX=True` bu anahtarlara yalnızca sandbox istemcilerinde izin verir; anahtarın çalıştığı bakiye sorgusuyla doğrulanır ve panelde "Doğrulanmadı" görünür.
- DefiLlama emisyon verisi ücretli API anahtarı ister; yanıt şeması bu nedenle canlı doğrulanmadı.
- DEX katmanı Uniswap V2 arayüzlü router'ları destekler. V3 ve Solana yoktur.
- `scan_large_transfers` ve `MempoolListener` hazırdır ancak zamanlanmış işlere bağlı değildir: etiketli borsa cüzdan listesi ve salt-okunur bir RPC gerekir. Mempool yalnızca izleme içindir.
- Gerçekleşen PnL, CEX işlemlerinde iki taraf için komisyon düşülerek hesaplanır: `(giriş + çıkış) × miktar × EXCHANGE_FEE_RATE` (varsayılan %0,075). Fonlama dahil değildir; DEX havuz ücreti swap fiyatının içindedir.
- `orjson` bilerek kullanılmaz: bugüne kadarki bütün sürümlerinde düzeltilmemiş bellek hataları var (PYSEC-2026-4403 ile 4406 arası). ccxt onsuz standart JSON ayrıştırıcısıyla çalışır (`app/__init__.py`, `Dockerfile`).
- Hız sınırı süreç içidir; birden fazla API kopyasında proxy'de de uygulanmalıdır.
