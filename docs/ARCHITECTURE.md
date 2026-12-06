# Mimari

Bu belge bir sinyalin kaynaktan emre nasıl aktığını ve her adımı hangi modülün uyguladığını anlatır. Yollar `backend/` altına göredir.

> Bu sürümde canlı işlem yoktur. Aşağıdaki her adım yalnızca `mock` veya `testnet` modunda çalışır.

## Genel akış

```mermaid
flowchart TD
    A[Kaynaklar<br/>Snapshot, DefiLlama, senaryolar] --> B[Kural dedektörleri<br/>intelligence/detectors.py]
    B -->|SignalCandidate| C[RAG + LLM değerlendirmesi<br/>documents.py, analyst.py]
    C -->|LLM yönü destekliyor| D[%2 piyasa teyidi<br/>intelligence/confirmation.py]
    C -->|desteklemiyor| X[REJECTED]
    D -->|süre doldu| Y[EXPIRED]
    D -->|CONFIRMED| E[Risk kapıları<br/>trading/risk.py]
    E --> F[CEX: trading/cex_executor.py]
    E --> G[DEX: dex/executor.py]
    F --> H[Pozisyon yönetimi<br/>services/orchestrator.py]
    G --> H
    M[Elle işlem<br/>POST /api/v1/trades/manual] --> E
```

Akışı iki sınıf yürütür: `SignalPipeline` (`app/intelligence/pipeline.py`) olaydan teyide kadar olan kısmı, `ExecutionOrchestrator` (`app/services/orchestrator.py`) teyitten sonrasını. İkisini `app/services/runtime.py` bağlar: teyit edilen sinyal `on_confirmed` geri çağrısıyla `ExecutionOrchestrator.dispatch` metoduna verilir.

## Adımlar

### 1. Kaynaklar

| Kaynak | Modül | Durum |
|---|---|---|
| Snapshot DAO oylamaları | `app/intelligence/sources.py` (`SnapshotSource`) | Zamanlanmış |
| DefiLlama kilit açılımları | `app/intelligence/sources.py` (`DefiLlamaUnlockSource`) | Zamanlanmış, ücretli API anahtarı ister |
| Büyük transferler, mempool | `app/dex/watchers.py` | Yazıldı, zamanlanmış işlere bağlı değil |
| Denetim bulguları | `AuditEvent` (`detectors.py`) | Canlı kaynağı yok |
| Senaryolar | `app/api/routes.py` (`scenario_event`) | Mock simülatörü ve testnet tekrar oynatma |

Kaynakları `app/services/jobs.py` içindeki `poll_sources` çağırır; mock modda dış kaynak sorgulanmaz. Zamanlayıcı ya API süreci içindeki `inline_worker` ya da Celery'dir (`app/worker.py`). Mock borsa yalnızca API sürecinde yaşadığı için mock modda döngü her zaman API içinde çalışır.

### 2. Dedektörler

`app/intelligence/detectors.py` ham olayı (`UnlockEvent`, `DaoEvent`, `TransferEvent`, `AuditEvent`) saf fonksiyonlarla `SignalCandidate` nesnesine çevirir: yön, kural skoru ve olay başına sabit bir `dedupe_key`. **Yönü kurallar belirler**, LLM belirlemez. Aynı olay yeniden gelirse `dedupe_key` üzerindeki tekil kısıt ikinci bir sinyal oluşmasını engeller.

### 3. RAG + LLM değerlendirmesi

- Belgeler `app/intelligence/documents.py` ile parçalanır ve gömülür; `search_chunks` token'a ait en ilgili parçaları getirir (PostgreSQL'de pgvector, SQLite'ta süreç içi kosinüs).
- Gömme sağlayıcısı `app/intelligence/embeddings.py`: anahtar varsa `GeminiEmbedder`, yoksa `HashingEmbedder`.
- Değerlendirme `app/intelligence/analyst.py`: anahtar varsa `GeminiAnalyst`; yoksa mock modda `HeuristicAnalyst`, testnet modunda `UnavailableAnalyst` (sinyal bekler ama teyit edilemez).
- `review_assessment` (`confirmation.py`) çıktıyı denetler: modele verilmeyen bir parçaya atıf, ya da kanıt varken hiç atıf yapmamak, duygu skorunu yarıya indirir. Yönü yeterince desteklemeyen (`MIN_LLM_CONVICTION`) veya long için kritik risk bildiren değerlendirme sinyali `REJECTED` yapar.

### 4. %2 piyasa teyidi

`evaluate_confirmation` (`app/intelligence/confirmation.py`), sinyalin taban fiyatına göre sinyal yönünde en az `MIN_CONFIRMATION_MOVE` (%2) hareket ister. Eşik yükseltilebilir, düşürülemez. Bayat piyasa verisi teyit sayılmaz. Varsayılan `price_required` modunda net akış fiyatla çelişirse teyit engellenir. Bekleyen sinyaller her döngüde `recheck_pending` ile yeniden sınanır; `signal_ttl_minutes` (varsayılan 90 dk) içinde teyit gelmezse `EXPIRED` olur.

Fiyat `app/intelligence/market_data.py` üzerinden gelir: mock modda `MockMarketData`, testnet modunda emirlerin gittiği borsanın sandbox'ı (`ExchangeMarketData`).

`dispatch` aynı koşulu kendisi de yeniden denetler: durum `CONFIRMED` değilse veya `price_move` %2'nin altındaysa `RiskViolation` fırlatır. Böylece başka bir çağıran bu kuralı atlayamaz.

### 5. Risk kapıları

`app/trading/risk.py` G/Ç yapmayan saf fonksiyonlardan oluşur.

- `RiskLimits`: kullanıcı ayarlarını taşır, tavanları (`app/core/constants.py`: %2 sermaye, 3x kaldıraç, %3 havuz payı) aşan değerle oluşturulamaz.
- `assert_can_open`: acil durum anahtarı, otomatik işlem açık mı, aynı piyasada açık pozisyon, açık pozisyon sınırı, günlük zarar sınırı.
- `size_position`, `build_bracket`: marjin, miktar, stop ve iki kâr al seviyesi.
- `assess_order_book`: derinliğe göre piyasa emri, IOC limit emir veya ret.
- `check_dex_swap`: havuz payı ve kayma denetimi.

Kullanıcı ayrıca kendi `min_signal_score` eşiğinin altındaki sinyalleri almaz. Aynı tavanlar API şemalarında (`app/api/schemas.py`) ve veritabanı CHECK kısıtlarında (`app/models/user.py`) tekrar edilir.

### 6. Emir iletimi

**CEX** (`app/trading/cex_executor.py`, ccxt): `CexExecutor.open_position` derinliği ölçer, kaldıracı ayarlar, girişi gönderir ve dolan miktar için stop ile iki kâr al emrini birlikte kurar. Bir bacak kurulamazsa pozisyon kapatılır; kapatma da başarısız olursa kullanıcının acil durum anahtarı devreye girer ve bildirim gönderilir. Dolmayan IOC kalanı defterde bırakılmaz.

**DEX** (`app/dex/executor.py`, web3): yalnızca long, Uniswap V2 arayüzlü router'lar. `DexExecutor.swap` havuz rezervini okur, havuz payını ve gaz tavanını denetler, işlemi `WalletSigner` (`app/dex/wallet.py`) ile imzalar. CEX anahtarı olan kullanıcıda CEX önceliklidir.

**Elle işlem** (`open_manual`): sinyal kapılarını (adım 2-4) atlar, adım 5 ve 6 aynen çalışır. Yalnızca "otomatik işlem açık" koşulu aranmaz.

### 7. Pozisyon yönetimi

`ExecutionOrchestrator.manage_open_positions` her döngüde (varsayılan 15 sn) açık pozisyonları dolaşır.

- **CEX** (`_manage_cex`): borsadaki stop ve kâr al emirlerinin durumunu yerel kayıtlarla eşitler, dolan miktarın kâr/zararını komisyon düşerek işler. İlk kâr al dolduğunda stop başa başa çekilir (`breakeven_stop`) ve kalan miktara göre yeniden boyutlandırılır. İz süren stop (`update_trailing_stop`) en iyi fiyatı (`watermark_price`) izler; borsadaki stop yalnızca hareket %0,25'i aşınca değiştirilir.
- **DEX** (`_manage_dex`): zincirde bekleyen emir olmadığı için stop ve hedefler yazılımla izlenir ve swap ile kapatılır.
- **Kısmi kapatma** (`reduce_position`): bir kısmı piyasadan kapatır, koruma emirlerini kalana göre yeniden kurar. Yalnızca CEX.
- **Acil durum anahtarı** (`activate_kill_switch`): emirleri iptal eder, pozisyonları kapatır, yeni girişleri durdurur.
- **Canlı kâr/zarar** (`live_marks`): açık pozisyonları güncel fiyatla değerler; arayüz `GET /api/v1/trades/positions/live` ile okur.

## Veri modeli (özet)

| Model | Dosya | İçerik |
|---|---|---|
| `SignalEvent` | `app/models/signal.py` | Olay, yön, durum (`detected` → `awaiting_confirmation` → `confirmed` → `executed`, ya da `rejected` / `expired`), kural ve LLM skorları, atıflar, taban fiyat, fiyat hareketi, tekil `dedupe_key` |
| `RiskProfile` | `app/models/user.py` | Kullanıcı başına sınırlar: sermaye payı, kaldıraç, stop ve kâr al yüzdeleri, iz süren stop, günlük zarar sınırı, açık pozisyon sınırı, asgari sinyal skoru, otomatik işlem ve acil durum anahtarı |
| `Position` | `app/models/trading.py` | Açık veya kapalı pozisyon: giriş, miktar ve kalan miktar, kaldıraç, marjin, stop, `watermark_price`, TP1/TP2, gerçekleşen kâr/zarar ve komisyon. Elle işlemde `signal_id` boştur |
| `TradeOrder` | `app/models/trading.py` | Tek bir emir: rol (giriş, stop, kâr al, kapatma), durum, borsa kimliği veya işlem özeti, `execution_mode`, tekil `client_order_id` |

Şifreli sır taşıyan modeller: `UserExchangeKey`, `DexWalletConfig` (`trading.py`) ve `NotificationChannel` (`user.py`). Para alanları `Decimal` olarak saklanır (`app/db/types.py`, `Money`). Şema açılışta Alembic göçleriyle güncellenir (`app/db/migrations.py`, `alembic/versions/`); testler hız için `create_schema` ile kurar.

## Çalışma modları

| | `mock` | `testnet` |
|---|---|---|
| Borsa | Süreç içi `MockExchange` (`trading/mock_exchange.py`) | ccxt, sandbox modu zorunlu |
| Piyasa verisi | `MockMarketData` | Borsanın sandbox'ı |
| Zincir | Mock RPC (`dex/mock_rpc.py`, testlerde) | Yalnızca `TESTNET_CHAIN_IDS` içindeki ağlar |
| LLM (anahtar yoksa) | `HeuristicAnalyst` | `UnavailableAnalyst` |
| Dış kaynak sorgusu | Yok | Var |

Canlı mod yoktur ve üç yerde engellenir: `Settings` (`app/core/config.py`) `live`, `mainnet`, `production` değerlerini reddeder; `create_exchange_client` sandbox modu açılamazsa `ExchangeSafetyError` fırlatır; `connect_testnet` RPC ucunun bildirdiği zincir kimliği izinli testnet listesinde değilse `ChainSafetyError` fırlatır.

`python -m app.run_testnet` testnet API'sini ayrı port (8001) ve ayrı veritabanıyla başlatır; `npm run dev:testnet` arayüzü ona bağlar (5174).

## Idempotency

`client_order_id(idempotency_key, role)` (`cex_executor.py`) anahtarın SHA-256 özetinden belirlenimci bir kimlik üretir ve borsaya `clientOrderId` olarak gönderilir. `TradeOrder.client_order_id` tekildir; iletimden önce `_already_processed` aynı kimliği arar.

| İşlem | Anahtar |
|---|---|
| Sinyal girişi | `{signal.id}:{user_id}` |
| Elle işlem | `manual:{user_id}:{request_id}` |
| Kısmi kapatma | `{position.id}:reduce:{request_id}` |

`request_id` istemciden gelir; aynı istek iki kez gönderilirse ikinci emir açılmaz. Emir gönderimi otomatik yeniden denenmez (`with_retry` yalnızca okumalar içindir); yanıtı kaybolan bir giriş `clientOrderId` ile borsadan aranır.

## Sırların şifrelenmesi

`app/core/crypto.py` içindeki `SecretCipher`, AES-256-GCM kullanır. Biçim: `v1.<anahtar kimliği>.<nonce>.<şifreli metin>`. Her değer ilişkili veriyle (AAD) sahibine bağlanır, bu yüzden başka bir satıra kopyalanan şifreli metin çözülmez:

| Sır | Bağlam | Mühürleyen |
|---|---|---|
| Borsa anahtarı, gizli anahtar, parola | `exchange-key:{user_id}:{borsa}:{alan}` | `seal_credentials` (`services/orchestrator.py`) |
| DEX cüzdan özel anahtarı | `dex-wallet:{user_id}:{adres}` | `seal_private_key` (`dex/wallet.py`) |
| Bildirim hedefi, webhook imza sırrı | `notify:{user_id}:{tür}` (`channel_context`) | `services/notifications.py` |

Ana anahtar `MASTER_ENCRYPTION_KEY` ortam değişkenidir ve varsayılanı yoktur. Emekli anahtarlar `MASTER_ENCRYPTION_KEYS_OLD` içinde yalnızca eski kayıtları okumak için tutulur; `python -m app.reseal_secrets` (`app/reseal_secrets.py`) tüm kayıtları etkin anahtarla yeniden şifreler. Parolalar scrypt ile özetlenir, oturumlar JWT'dir (`app/core/security.py`).

## API ve arayüz

`app/main.py` FastAPI uygulamasını kurar (CORS, hız sınırı, güvenlik başlıkları, `/health`, `/ready`); uç noktalar `app/api/routes.py` içinde `/api/v1` altındadır. Arayüz (`frontend/src`) React + Vite'tır; sayfalar `pages/` altında, API istemcisi `lib/api.ts` içindedir.
