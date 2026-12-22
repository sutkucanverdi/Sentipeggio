# Sentipeggio — İnceleme Raporu

> **Geçmiş belge.** Projenin Kasım 2026'daki halini anlatır; buradaki bulguların çoğu o zamandan beri düzeltildi. Güncel durum için [README](README.md) ve [yol haritası](docs/ROADMAP.md).

Tarih: 12 Kasım 2026 · Kapsam: `ui-friendly-dashboard` dalı (PR #1), commit `2fda744`

## Kısa sonuç

Proje, tek kişilik bir iş için beklenenden belirgin şekilde sağlam. Risk motoru, emir
güvenliği ve sırların saklanması gerçek bir fintech ürünündeki gibi düşünülmüş; yapay
zekâ ise "karar veren" değil "onaylayan ya da engelleyen" konumda, ki bu doğru tasarım.
Backend testlerinin tamamı geçiyor, panel çalışıyor.

Birleştirmeye engel tek bir **kritik** hata buldum (aynı anda iki istek gelirse aynı
token'da iki işlem açılıyor). Bunun dışında beş **önemli** ve bir dizi **küçük** bulgu
var. Ürün tarafındaki en büyük eksik teknik değil: sinyallerin para kazandırdığını
gösteren bir geçmiş testi (backtest) yok ve dört sinyal türünden ikisi henüz canlı
veriye bağlı değil.

## Nasıl inceledim

- Backend'in çekirdeğini satır satır okudum: `orchestrator.py`, `risk.py`,
  `cex_executor.py`, `routes.py`, güvenlik ve şifreleme modülleri, sinyal hattı, RAG,
  arka plan işçisi.
- Backend testlerini çalıştırdım: tamamı geçti (1 test Postgres gerektirdiği için atlandı).
- Frontend'i tip kontrolünden geçirdim (`tsc`): hata yok.
- Mock ortamı ayağa kaldırıp panelde gezdim: giriş, Özet, İşlem sayfası, grafik, elle
  işlem formu. Konsolda hata yok.
- Şüphelendiğim üç şeyi geçici testlerle denedim; aşağıda "doğrulandı" yazanlar bunlar.
- Testnet'i bu turda yeniden çalıştırmadım; önceki OKX demo doğrulamasına dayanıyorum.

"Doğrulandı" = çalıştırıp gördüm. "Kod okuması" = kodda gördüm, çalıştırarak tetiklemedim.

## Bulgular

### Kritik

**K1. Eşzamanlı iki istek aynı token'da iki işlem açıyor (doğrulandı).**
`open_manual` ve `dispatch`, "bu token'da açık işlem var mı" kontrolünü yapıp emri
gönderiyor, kaydı ise en sonda yazıyor. Arada kilit yok. İki elle işlem isteğini aynı
anda gönderdim: ikisi de `filled` döndü, veritabanında aynı token için iki açık işlem
oluştu. Sonuç: tek piyasada risk %2 yerine %4'e çıkıyor, "token başına tek işlem" ve
"en fazla N açık işlem" kuralları delinebiliyor. Aynı pencere, arka plan işçisi bir
sinyali işlerken kullanıcının elle işlem açması durumunda da var.
Yer: `backend/app/services/orchestrator.py` (`open_manual`, `_execute_cex`).

### Önemli

**Ö1. Giriş emri zamanında sonuçlanmazsa korumasız pozisyon kalabilir (kod okuması).**
`_await_terminal` emri yaklaşık 1,5 saniye sorguluyor. Emir hâlâ "açık" görünüyorsa
dolan kısım kadar koruma kuruluyor ya da "dolmadı" deniyor; ama emrin kalanı iptal
edilmiyor. Borsa yavaşsa emir sonradan dolabilir ve o kısım stop'suz, kayıtsız kalır.
Yer: `backend/app/trading/cex_executor.py` (`_await_terminal`, `open_position`).

**Ö2. Telegram bot token'ı ve DefiLlama anahtarı loglara düşüyor (doğrulandı).**
İkisi de URL'nin içinde taşınıyor ve `httpx` her isteğin URL'sini INFO seviyesinde
logluyor. Uygulama INFO ile açıldığı için bu sırlar düz metin olarak loga yazılıyor.

**Ö3. Her kayıtlı kullanıcı, herkes adına işlem tetikleyebiliyor (kod okuması).**
Kayıt herkese açık ve rol ayrımı yok. `/testnet/replay` ile oluşturulan sinyal, otomatik
işlemi açık olan *bütün* kullanıcılara dağıtılıyor. Aynı şekilde her kullanıcı ortak
belge havuzuna belge ekleyebiliyor; bu belgeler herkesin sinyalinde LLM'e gidiyor
(RAG zehirleme yolu). Tek kullanıcılı kurulumda sorun değil; çok kullanıcılı yayında
ciddi.

**Ö4. Testnet'te dış kaynaklar 15 saniyede bir sorgulanıyor ve bağlantılar sızıyor
(kod okuması).** Satır içi işçi her turda `poll_sources` çağırıyor (Celery'de bu 300
saniye). Her çağrı yeni `httpx` istemcileri açıp kapatmıyor. Snapshot gibi servisler
bunu hız sınırıyla cezalandırır.

**Ö5. DEX kâr/zararı gerçek takas sonucundan değil, piyasa fiyatından hesaplanıyor
(kod okuması).** `_swap_out` takastan dönen miktarı (`amount_out`) biliyor ama kâr/zararı
fiyat akışındaki değerle yazıyor. Kayma ve havuz ücreti kadar yanlış sonuç gösterir.

**Ö6. URL'den belge alma boyut sınırı olmadan indiriyor (kod okuması).**
`ingest_url` yanıtın tamamını belleğe alıyor; çok büyük bir sayfa sunucuyu yorar. Ayrıca
adres doğrulaması ile indirme arasında DNS yeniden çözülüyor (DNS rebinding penceresi).

### Küçük

- **Mobilde İşlem sayfası yana taşıyor (doğrulandı):** 375 px genişlikte sayfa 752 px'e
  yayılıyor.
- **`set_leverage` hatası yakalanmıyor:** borsa kaldıraç ayarını reddederse elle işlem
  500 hatası dönüyor; düzgün bir "reddedildi" sonucu olmalı.
- **Günlük zarar limiti** yalnızca bugün *tamamen kapanan* işlemleri sayıyor; kısmi
  kapatmayla gerçekleşen ve henüz açık duran zararı görmüyor.
- **Veritabanı göçü yok:** tek Alembic dosyası `create_all` çağırıyor. Mevcut bir
  Postgres'e yeni sütun eklemek elle iş gerektirir.
- **Hız sınırlayıcı** IP başına kayıtları hiç silmiyor (yavaş bellek büyümesi).
- **Kill switch ve "kapat"** borsadaki o piyasanın tamamını kapatıyor; hesapta botun
  açmadığı bir pozisyon varsa o da kapanır. Tasarım gereği, ama belgelenmeli.
- **Fonlama ücreti** kâr/zarara dahil değil (README'de yazıyor).
- **Depo düzeni:** lisans dosyası yok, CI yok, frontend'de test ve lint yok,
  katkı ve güvenlik bildirimi belgeleri yok.

### Hiç test edilmemiş akışlar

- Eşzamanlılık (K1) için test yoktu.
- Frontend'in hiçbir testi yok; para ve tarih biçimlendirme (`format.ts`) en riskli yer.
- Binance, Bybit, Gate testnet'leri ve DEX'in gerçek ağdaki hali denenmedi.
- Celery işçisi yalnızca kod olarak var; uçtan uca çalıştırıldığına dair test yok.

## Fintech ve AI'ı iyi temsil ediyor mu?

### Fintech tarafı: güçlü

- **Risk motoru saf fonksiyonlardan oluşuyor** ve tek tek test edilmiş: %2 sermaye,
  3x kaldıraç tavanı, tasfiye fiyatından önce stop zorunluluğu, emir defteri derinliğine
  göre piyasa / IOC limit / ret kararı.
- **Para hesapları `Decimal` ile**, borsa adım ve tik yuvarlamaları riski *daraltacak*
  yönde yapılıyor.
- **Emir güvenliği:** deterministik istemci emir kimliği, ağ hatasında emri yeniden
  göndermek yerine kimlikle arama, koruma kurulamazsa pozisyonu kapatma, o da olmazsa
  kill switch.
- **Saklama yok (non-custodial):** para çekme yetkisi olan anahtar reddediliyor; bu kural
  veritabanında CHECK kısıtıyla da tutuluyor.
- **Sırlar AES-256-GCM** ile, sahibine bağlı (AAD) ve anahtar rotasyonu destekli.
- **Denetim kaydı** her kritik eylemde yazılıyor.

Eksikler: eşzamanlılık kilidi (K1), borsa ile veritabanı arasında düzenli mutabakat işi,
fonlama ücretleri, gerçek veritabanı göçleri, metrik ve izleme, iki adımlı doğrulama.

### AI tarafı: doğru tasarlanmış ama ince

- **LLM karar vermiyor, kapı görevi görüyor.** Yönü kurallar belirliyor; LLM onaylıyor ya
  da engelliyor; ardından %2 fiyat teyidi şart. Finansta LLM kullanmanın savunulabilir
  yolu bu.
- **Yapılandırılmış çıktı** (JSON şeması + Pydantic doğrulaması), **atıf denetimi**
  (verilmeyen belgeye atıf yapılırsa skor yarıya iner), **prompt enjeksiyonuna karşı**
  belge etiketleme ve kaçış, LLM erişilemezse sinyalin beklemesi.
- **RAG:** parçalama, gömme (embedding), pgvector + HNSW, SQLite için yedek yol.

Eksikler:
- Getirme (retrieval) sorgusu yalnızca olay başlığı; olayın gerçekleri sorguya girmiyor.
- Kullanıcının belgelere **soru sorabildiği** bir yer yok; yalnızca arama var. Bir "AI
  ürünü" için en görünür eksik bu.
- LLM kalitesini ölçen bir değerlendirme seti (eval) yok.
- Tek sağlayıcı (Gemini); maliyet ve gecikme izlenmiyor.

**Hüküm:** İki alanı da dürüstçe temsil ediyor. Fintech tarafı portföy projesi
seviyesinin üstünde. AI tarafı mimari olarak doğru, ama kullanıcının gözüyle bakınca
"yapay zekâ nerede?" sorusunun cevabı tek cümlelik bir özet. Belgelere soru-cevap ve
bir değerlendirme seti bunu kapatır.

## Benzer projelerle karşılaştırma

| Proje | Odak | Lisans | Sentipeggio'ya göre |
|---|---|---|---|
| Freqtrade | Teknik gösterge stratejileri, backtest, hiperopt | GPL-3.0 | Backtest ve topluluk olarak çok önde; olay/temel analiz yok |
| Hummingbot | Piyasa yapıcılık, arbitraj, çok sayıda bağlayıcı | Apache-2.0 | Bağlayıcı sayısı ve strateji çeşidinde önde; hedef kitle profesyonel |
| Jesse | Araştırma ve backtest çatısı | MIT (canlı işlem ücretli eklenti) | Araştırma araçlarında önde; canlı işlem açık değil |
| OctoBot | Hazır stratejiler, bulut + kendi sunucun | GPL-3.0 | Kod yazmadan kullanımda en yakın rakip; AI kısmı yüzeysel |
| TradingAgents, ai-hedge-fund | Çok ajanlı LLM analiz çatıları | Açık kaynak | LLM kullanımı daha gösterişli; gerçek emir güvenliği ve risk katmanı zayıf ya da yok |
| ElizaOS | Kripto için genel AI ajan çatısı | Açık kaynak | Çok geniş eklenti ekosistemi; işlem riski kullanıcıya bırakılmış |

Yıldız sayıları kaynaklara göre değişiyor; Ekim 2026 tarihli bir derlemeye göre
Freqtrade yaklaşık 55 bin, Hummingbot 20 bin, Jesse 8,6 bin, OctoBot 6,7 bin.

**Sentipeggio'nun farkı:**
1. **Olay güdümlü.** Rakiplerin neredeyse tamamı fiyat göstergeleriyle çalışıyor.
   Sentipeggio kilit açılımı, DAO oylaması, balina transferi ve audit bulgusundan yola
   çıkıyor. Bu boşluk gerçek.
2. **LLM + kural + piyasa teyidi üçlüsü.** AI ajan projeleri LLM'e fazla güveniyor;
   klasik botlar hiç kullanmıyor. Ortadaki bu denge ayırt edici.
3. **Due-diligence ile işlem aynı üründe.** "Bu token riskli mi?" sorusu ile "öyleyse ne
   yapayım?" sorusu tek panelde.
4. **Türkçe ve yeni başlayana göre yazılmış arayüz.** Rakiplerin hiçbiri bunu sunmuyor.

**Geride kaldığı yerler:** backtest yok, canlı veri kaynağı az, tek borsada doğrulanmış,
topluluk ve belge yok, strateji yazma imkânı yok.

## Arayüz yeni başlayan için anlaşılır mı?

Büyük ölçüde evet. Özet sayfası botun ne yaptığını düz Türkçe cümlelerle anlatıyor,
her sayfada "sahte para" uyarısı var, riskli eylemler onay istiyor, ayarlar hazır
profillerle (Temkinli / Dengeli / Agresif) başlıyor.

İyileştirilebilecekler:
- Mobilde İşlem sayfası taşıyor (yukarıda).
- "Token Röntgeni"nde belgelere soru sorulamıyor; arama kutusu yeni başlayana bir şey
  ifade etmiyor.
- İlk girişte adım adım bir tur yok; kurulum rehberi var ama pasif.
- Demo verisi 2 gün öncesinde kalmış görünüyor; ilk izlenimde "bot çalışmıyor mu?"
  sorusunu doğurabilir.

## Ürünün geleceği

**Kime satılır?** Gerçekçi üç kitle:
1. **Bireysel kripto yatırımcısı (Türkiye öncelikli):** "token'ı araştır, riskini göster,
   istersem kurallı işlem aç". Türkçe arayüz burada gerçek avantaj.
2. **Küçük fonlar ve DAO hazineleri:** kilit açılımı ve yönetişim takibini uyarı olarak
   almak isteyenler. Burada işlem botu değil, due-diligence ve uyarı kısmı satılır.
3. **Geliştiriciler:** kendi stratejisine olay sinyali eklemek isteyenler (API / webhook).

**Açık kaynak mı?** Önerim **open-core**:
- Açık (Apache-2.0 ya da AGPL-3.0): risk motoru, borsa katmanı, sinyal hattı, panel.
  Güven bu üründe her şey; insanlar anahtarını verdiği kodun okunabilir olmasını ister.
- Ücretli: barındırılan sürüm, hazır veri akışları (kilit açılımı, etiketli cüzdanlar,
  audit veritabanı), uyarı kanalları, çoklu hesap.
- Tam kapalı kaynak önermem: tanınmayan bir ekibin kapalı kodlu botuna kimse API
  anahtarı vermez. Tam açık ve gelirsiz de sürdürülemez; veri kaynakları paralı.
- Lisans seçimi senin kararın; ben dosyayı eklemedim. AGPL, başkasının kodu alıp kapalı
  bir SaaS yapmasını engeller; Apache daha çok katkı çeker.

**Dikkat:** Başkasının parasıyla otomatik işlem yapan bir hizmet çoğu ülkede lisansa
tabi. Barındırılan sürümde "yatırım tavsiyesi değildir" yetmez; Türkiye'de SPK'nın
kripto varlık hizmet sağlayıcı düzenlemesine bakmak gerekir. Kullanıcının kendi
sunucusunda, kendi anahtarıyla çalıştırdığı açık kaynak yazılım bu açıdan çok daha rahat.

**Yol haritası önerisi:**
1. **Şimdi (bu PR):** K1 ve önemli bulgular, belgelere soru-cevap, CI.
2. **Sonraki 1-2 ay:** Backtest — geçmiş olayları geçmiş fiyatla oynatıp "bu sinyaller
   kazandırır mıydı?" sorusuna sayı ile cevap. Bu olmadan ürün satılmaz.
3. **Sonra:** Balina ve audit sinyallerini canlı veriye bağlamak; ikinci bir borsada
   uçtan uca doğrulama; borsa-veritabanı mutabakat işi.
4. **Yayın öncesi:** gerçek veritabanı göçleri, rol ve yetki, izleme, lisans.
5. **Canlı işlem** en son ve ayrı bir karar; bu sürümde bilerek yok.

## Bu turda düzeltilenler

Düzeltmeler beş ayrı iş paketine bölündü ve her birinin sonucu ayrıca denetlendi.
Sonuç: backend'de 532 test geçiyor (1 Postgres testi atlanıyor), `ruff` temiz;
frontend'de 65 test geçiyor, `tsc` ve derleme temiz.

| Bulgu | Durum | Nasıl doğrulandı |
|---|---|---|
| K1 çift işlem | Düzeltildi: kullanıcı başına kilit; açma, kapatma, kısmi kapatma, kill switch ve arka plan işçisi aynı kilidi kullanıyor | 5 eşzamanlılık testi |
| Ö1 geç dolan giriş emri | Düzeltildi: süre dolunca emrin kalanı iptal edilip son durum yeniden okunuyor | 4 test (mock borsa) |
| Ö2 loglarda sır | Düzeltildi: `httpx` logları kısıldı, hata mesajlarından URL çıkarıldı | 8 test |
| Ö3 herkes adına işlem | Hafifletildi: `REGISTRATION_ENABLED` ve `OPERATOR_EMAILS` ayarları | Testler; varsayılan davranış değişmedi |
| Ö4 kaynak sorgulama | Düzeltildi: 300 saniyelik aralık, istemciler kapatılıyor | Testler |
| Ö5 DEX kâr/zararı | Düzeltildi: takasın gerçekten ödediği miktar esas alınıyor | 1 test (mock RPC) |
| Ö6 URL'den belge | Düzeltildi: 5 MB sınırı, içerik türü denetimi, doğrulanan IP'ye sabitleme | Testler; gerçek TLS ile bir kez elle denendi |
| `set_leverage` hatası | Düzeltildi: 500 yerine "reddedildi" | 3 test |
| Hız sınırlayıcı | Düzeltildi | Testler |
| Mobil taşma | Düzeltildi | Tarayıcıda 375 px'te altı sayfa ölçüldü |
| Frontend testleri | Eklendi (65 test); `format.ts`'te 6 hata bulunup düzeltildi | `npm test` |
| Belgelere soru-cevap | Eklendi: atıflı yanıt, belgede yoksa "yok" diyor | 29 test; panelde gerçek Gemini ile denendi |
| Getirme sorgusu | İyileştirildi: başlığa ek olarak olayın gerçekleri de sorguda | Testler |
| CI ve belgeler | Eklendi: `.github/workflows/ci.yml`, README, `docs/ARCHITECTURE.md`, `CONTRIBUTING.md`, `SECURITY.md` | CI GitHub'da çalıştı ve geçti (PR #1) |

### Kalanlar ve bilinen sınırlar

- **Kilit tek süreç içindir.** Birden fazla API kopyası çalışırsa veritabanı düzeyinde
  bir koruma da gerekir.
- **Ö1'de iptal doğrulanamazsa** durum sonuç metnine ve loga yazılıyor, ama kill switch
  tetiklenmiyor.
- **Ö3 tam çözüm değil:** rol sistemi yok; operatör e-postayla tanınıyor ve e-posta
  sahipliği doğrulanmıyor. Panel, operatör olmayan kullanıcıya düğmeleri hâlâ gösteriyor
  (tıklayınca 403 alır).
- **Belgeler gömme modeline bağlı:** `GEMINI_API_KEY` sonradan eklenirse eski belgeler
  aranamaz ve yeniden eklenmeleri gerekir. Panel artık bunu söylüyor; otomatik yeniden
  gömme yok.
- **ESLint kurulamadı:** typescript-eslint henüz TypeScript 7'yi desteklemiyor.
- **Yeni düzeltmeler testnet'te denenmedi;** hepsi mock borsa ve mock RPC ile sınandı.
- **İpucu balonu (`Hint`)** telefonda sağ kenarda açılırsa kısa süreli taşma yapabilir.
- Günlük zarar limitinin kısmi kapatmaları saymaması, veritabanı göçleri, fonlama
  ücreti, backtest, canlı balina ve audit kaynakları ve lisans seçimi bu turda
  yapılmadı.

## Kaynaklar

- [Açık kaynak algoritmik işlem botları karşılaştırması, 2026 (AlgoLab)](https://algolab.co.kr/blog/opensource-algotrading-bots-comparison-2026)
- [Hummingbot ve OctoBot karşılaştırması (OpenAlternative)](https://openalternative.co/compare/hummingbot/vs/octobot)
- [GitHub'daki açık kaynak işlem botları (CoinCodeCap)](https://coincodecap.com/open-source-trading-bots-on-github)
- [Kripto işlemi için AI ajanları, 2026 (RPC Fast)](https://rpcfast.com/blog/ai-agents-for-crypto-trading)
