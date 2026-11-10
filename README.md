# ChainPulse AI

Kripto projeleri için analiz motoru (RAG + on-chain sinyal) ve risk kontrollü otomatik işlem platformu.

```
Veri kaynakları → Kural dedektörleri → RAG + LLM analizi → %2 piyasa teyidi → Risk katmanı → CEX / DEX
```

**Bu sürümde canlı işlem yoktur.** `EXECUTION_MODE` yalnızca `mock` veya `testnet` olabilir. ccxt istemcileri sandbox'a zorlanır, mainnet zincir kimlikleri bağlantıda reddedilir.

## Hızlı başlangıç (mock ortam)

Gereksinimler: Python 3.11+, Node 20+.

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Linux/macOS: .venv/bin/pip
cp .env.example .env
.venv/Scripts/python -m app.seed
.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

```bash
cd frontend
npm install
npm run dev
```

<http://localhost:5173> adresini açıp giriş ekranındaki demo düğmesini kullanın (`demo@chainpulse.ai` / `demo-password-123`). Demo verisi kurgusaldır.

Sinyal akışındaki simülatörle bir olay tetikleyip piyasayı kart üzerinden hareket ettirebilirsiniz. Mock modda anahtarında `withdraw` geçen API anahtarları para çekme yetkili kabul edilir, reddedilme akışını böyle görebilirsiniz.

## Docker (PostgreSQL + pgvector, Redis, Celery)

```bash
docker compose up -d --build
```

API `127.0.0.1:8000`, Postgres `127.0.0.1:5433` üzerinden açılır (`POSTGRES_HOST_PORT` ile değiştirilebilir).

## Testnet doğrulaması

Borsa katmanını gerçek bir demo hesabına karşı tek komutla dener: anahtar yetkisi, bakiye, kasanın %2'siyle bracket'lı pozisyon, stop güncelleme, acil kapatma ve geride emir kalmadığının kontrolü.

```bash
.venv/Scripts/python -m app.check_exchange okx
```

Anahtarlar `backend/.env` içinde `OKX_DEMO_API_KEY`, `OKX_DEMO_SECRET_KEY`, `OKX_DEMO_PASSPHRASE` olarak durur. OKX için anahtar **Demo Trading** modunda oluşturulmalı (yalnızca Read + Trade), hesap modu **Spot and futures** ve pozisyon modu **tek yönlü (net)** olmalıdır; aksi halde anahtar eklenirken açık bir hatayla reddedilir.

## Testler

```bash
cd backend
.venv/Scripts/python -m pytest
```

Gerçek pgvector testi için:

```bash
TEST_POSTGRES_URL=postgresql+asyncpg://chainpulse:chainpulse@127.0.0.1:5433/chainpulse_test .venv/Scripts/python -m pytest -m postgres
```

## Değişmez kurallar

| Kural | Uygulandığı yer |
|---|---|
| İşlem başına en fazla %2 sermaye (marjin), en fazla 3x kaldıraç | `app/trading/risk.py`, API doğrulaması, veritabanı CHECK |
| Yalnızca LLM yorumuyla emir açılmaz; yönde en az %2 fiyat teyidi şart | `app/intelligence/confirmation.py`, `ExecutionOrchestrator.dispatch` |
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

## Üretime çıkmadan önce bilinmesi gerekenler

- Borsa katmanı OKX demo hesabında uçtan uca doğrulandı. Binance, Bybit ve Gate testnet'lerinde ve DEX tarafında gerçek ağda henüz çalıştırılmadı; bunlar mock borsa ve mock RPC ile test edildi.
- Gemini sunucudaki merkezi `GEMINI_API_KEY` ile çalışır, kullanıcıdan anahtar istenmez. Anahtar yoksa mock modda LLM kullanılmaz ve arayüz bunu belirtir. Anahtarı ekledikten sonra `python -m app.check_gemini` komutu gerçek çağrıyla doğrular.
- Varsayılan model `gemini-3.5-flash-lite`; Google, kullanımdan kaldırılan `gemini-2.5-flash` için bunu öneriyor. `GEMINI_MODEL` ile değiştirilebilir. Gemini 3.5 Flash-Lite ve sonrası `temperature`, `top_p`, `top_k` kabul etmediği için istekte gönderilmez; düşünme seviyesi modelin varsayılanı (`minimal`) olarak kalır.
- Gate.io ve Binance testnet para çekme yetkisini doğrulayacak uç nokta sunmaz. Bu anahtarlar varsayılan olarak reddedilir. `ALLOW_UNVERIFIED_PERMISSIONS_ON_SANDBOX=True` bu anahtarlara yalnızca sandbox istemcilerinde izin verir; anahtarın çalıştığı bakiye sorgusuyla doğrulanır ve panelde "Doğrulanmadı" görünür.
- DefiLlama emisyon verisi ücretli API anahtarı ister; yanıt şeması bu nedenle canlı doğrulanmadı.
- DEX katmanı Uniswap V2 arayüzlü router'ları destekler. V3 ve Solana yoktur.
- `scan_large_transfers` ve `MempoolListener` hazırdır ancak zamanlanmış işlere bağlı değildir: etiketli borsa cüzdan listesi ve salt-okunur bir RPC gerekir. Mempool yalnızca izleme içindir.
- Gerçekleşen PnL, CEX işlemlerinde iki taraf için komisyon düşülerek hesaplanır: `(giriş + çıkış) × miktar × EXCHANGE_FEE_RATE` (varsayılan %0,075). Fonlama dahil değildir; DEX havuz ücreti swap fiyatının içindedir.
- Hız sınırı süreç içidir; birden fazla API kopyasında proxy'de de uygulanmalıdır.
