# Katkıda bulunma

Katkılar memnuniyetle karşılanır. Başlamadan önce [README](README.md), [docs/GELISTIRICI.md](docs/GELISTIRICI.md) ve [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) dosyalarını okuyun.

## Değişmez kural

Hiçbir değişiklik **canlı işlem ekleyemez** ve **sabit risk sınırlarını gevşetemez**. Şunları yapan bir katkı kabul edilmez:

- `EXECUTION_MODE` için `mock` ve `testnet` dışında bir değer eklemek, sandbox zorlamasını veya testnet zincir kimliği denetimini atlamak ya da koşula bağlamak
- `app/core/constants.py` içindeki tavanları (%2 sermaye, 3x kaldıraç, %2 teyit, %3 havuz payı) yükseltmek veya bunları tekrar eden API doğrulamasını ve veritabanı CHECK kısıtlarını kaldırmak
- stop ve kâr al emirleri olmadan pozisyon açılabilen bir yol eklemek
- para çekme yetkili ya da yetkisi doğrulanamayan anahtarların kabul edilmesini sağlamak
- sırları şifresiz saklamak veya günlüklere yazmak

Sınırlar daha sıkı hale getirilebilir; gevşetilemez.

## Kurulum

Gereksinimler: Python 3.11+ (CI 3.12 kullanır), Node 20+ (CI 22 kullanır).

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt        # Linux/macOS: .venv/bin/pip
.venv/Scripts/pip install ruff pytest pytest-asyncio  # geliştirme araçları
cp .env.example .env
.venv/Scripts/python -m app.seed
```

```bash
cd frontend
npm install
```

`backend/.env` dosyasını asla commit etmeyin. Gerçek borsa anahtarı veya mainnet cüzdanı hiçbir dosyaya, teste ya da issue'ya yazılmamalıdır.

## Testler ve denetimler

Pull request açmadan önce CI'ın çalıştırdığı adımları yerelde çalıştırın:

```bash
cd backend
.venv/Scripts/python -m ruff check app tests
.venv/Scripts/python -m pytest
```

```bash
cd frontend
npx tsc --noEmit
npm test
npm run build
```

Testler bellek içi SQLite, mock borsa ve mock RPC ile çalışır; ortamı `backend/tests/conftest.py` kurar. Anahtar ya da çalışan bir servis gerektiren test eklemeyin. Gerçek PostgreSQL isteyen testler `@pytest.mark.postgres` ile işaretlenir ve `TEST_POSTGRES_URL` yoksa atlanır.

## Kod kuralları

- **Risk kuralları saf fonksiyondur.** `app/trading/risk.py`, `app/intelligence/confirmation.py` ve `app/intelligence/detectors.py` G/Ç yapmaz; veritabanı, ağ ve saat bu modüllere parametre olarak girer.
- **Para için `Decimal`.** Fiyat, miktar, bakiye ve kâr/zarar hesaplarında `float` kullanılmaz; borsadan gelen sayılar `Decimal(str(deger))` ile çevrilir.
- **Her kuralın testi vardır.** Yeni bir kural ya da sınır, hem izin verilen hem reddedilen durumu gösteren testlerle gelir. Bir hata düzeltmesi, hatayı yeniden üreten bir testle gelir.
- **Yalnızca mock ve testnet.** Yeni borsa veya zincir kodu `create_exchange_client` ve `connect_testnet` üzerinden geçer; bu denetimleri atlayan ikinci bir istemci yolu açılmaz.
- **Emirler idempotent olmalıdır.** Emir gönderen her yol `client_order_id` ile belirlenimci bir kimlik üretir; emir gönderimi otomatik yeniden denenmez.
- **Sırlar** `SecretCipher` ile ve sahibine bağlı bir bağlamla şifrelenir; `repr`, günlük ve API yanıtlarında görünmez.
- **Stil:** ruff ayarları `backend/pyproject.toml` içindedir (satır uzunluğu 100; `E`, `F`, `I`, `B`, `UP`, `ASYNC`, `S`). Tip ipuçları kullanılır. Kod ve yorumlar İngilizce; arayüz metinleri ve kullanıcıya dönük belgeler Türkçedir. Yorumlar ne yapıldığını değil, neden yapıldığını söyler.
- **Arayüz:** TypeScript `strict` modundadır; arayüz metinleri teknik bilgisi olmayan kullanıcıya göre sade Türkçe yazılır.

## Pull request

- Küçük ve tek konulu tutun; neyi neden değiştirdiğinizi açıklayın.
- Davranış değişiyorsa README'yi (kullanıcının gördüğü), `docs/GELISTIRICI.md` ve `docs/ARCHITECTURE.md` dosyalarını güncelleyin. Şema değişiyorsa bir Alembic göçü ekleyin.
- CI yeşil olmalıdır.
- Güvenlik açıklarını issue olarak açmayın; [SECURITY.md](SECURITY.md) dosyasındaki yolu izleyin.

Proje [AGPL-3.0](LICENSE) ile lisanslıdır. Gönderdiğiniz katkılar da aynı lisansla yayımlanır.
