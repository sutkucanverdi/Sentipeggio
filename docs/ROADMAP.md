# Sentipeggio — Yol Haritası ve Rakip Karşılaştırması

Hedef: açık kaynak, fintech + yapay zekâ uygulaması; kriptoyu yeni öğrenen de, her gün
işlem yapan da kullanabilsin. Bu belge benzer projeleri karşılaştırır, Sentipeggio'da
eksik olanları listeler ve öncelik sırası önerir. Tarih: Kasım 2026.

## 1. Kimin işine yarayacak?

| Kullanıcı | Ne istiyor | Sentipeggio'da bugün |
|---|---|---|
| **Yeni başlayan** | "BTC alsam mı, ne olur?", korkmadan denemek | Coin İncele, demo para, sade Türkçe ✔ |
| **Biriktiren (HODL / düzenli alım)** | Ayda bir alım planı, portföyünü görmek, fiyat alarmı | Yok |
| **Aktif trader** | Sinyal, otomatik işlem, risk kontrolü, strateji testi | Sinyal ve risk motoru ✔, strateji backtest'i yok |
| **DeFi / cüzdan kullanıcısı** | Token dolandırıcılık mı, cüzdanımda tehlikeli izin var mı | Audit ve kilit açılımı ✔, sözleşme taraması yok |

Bugünkü ürün birinci ve üçüncü kullanıcıya hitap ediyor. İkinci ve dördüncü kullanıcı
kripto kullanıcılarının çoğunluğu, ama onlara henüz bir şey sunulmuyor. En büyük fırsat
burada.

## 2. Benzer açık kaynak projeler

| Proje | Güçlü yanı | Zayıf yanı | Sentipeggio için ders |
|---|---|---|---|
| **Freqtrade** (+FreqAI) | En olgun bot; 30+ borsa, güçlü backtest, makine öğrenmesi modülü | Python bilmeyen kullanamaz | Backtest olmadan ciddiye alınmıyor |
| **Hummingbot** | Piyasa yapıcılık ve arbitraj, CEX + DEX | Yeni başlayana uygun değil | Hedef kitlemiz değil |
| **OctoBot** | En kolay kurulum; DCA, grid, sepet stratejileri; ChatGPT/Ollama desteği | Bazı özellikler ücretli eklentide | Hazır strateji şablonları ve yerel LLM desteği |
| **Jesse** | Araştırma ve backtest odaklı | Canlı işlem çoğu borsada ücretli | Açık kaynak + ücretli katman modeli çalışıyor |
| **TradingAgents** (ve kripto çatalları) | Teknik, haber ve temel analist ajanları tartışıp karar veriyor | Erken aşama, performans kanıtı yok | Çok ajanlı yapı, ama mutlaka backtest ile |
| **ElizaOS** | 90+ eklentili AI ajan çatısı; cüzdan, zincir, sosyal medya | Kararsız API, sık değişen sürümler | Eklenti mimarisi ve sohbet arayüzü |
| **Rotki** | Yerel, şifreli portföy takibi ve vergi raporu, salt-okunur bağlantılar | Kurulumu ağır, AI yok | Portföy + vergi dökümü herkesin ihtiyacı |
| **Ghostfolio** | Sade portföy paneli | Kriptoya özel değil, bakımı tartışmalı | Basit portföy ekranı yeter |
| **Revoke.cash** | Cüzdandaki token izinlerini gösterip iptal ettiriyor | Yalnızca izin konusu | Güvenlik özelliği tek başına çok kullanıcı çekiyor |
| **GoPlus / honeypot.is** | Token sözleşmesi taraması (honeypot, mint yetkisi, vergi) | API kapalı kaynak; tek kaynak bazı tuzakları kaçırıyor | İki kaynak birlikte kullanılmalı |

### Sentipeggio'yu farklı kılan

1. **Olay güdümlü:** Rakiplerin çoğu yalnızca fiyat göstergelerine bakıyor. Sentipeggio DAO
   oylamaları, kilit açılımları, audit bulguları ve haberlerle çalışıyor.
2. **LLM karar vermiyor, denetleniyor:** Yönü kurallar belirliyor, LLM yalnızca onaylıyor;
   belgede olmayan atıf cezalandırılıyor. TradingAgents gibi projelerde LLM doğrudan karar
   veriyor.
3. **Dürüstlük:** Coin İncele, tahmin yönteminin geçmişte ne kadar tuttuğunu "hiç analiz
   yapmadan tahmin" ile kıyaslayarak gösteriyor. Rakiplerin hiçbiri bunu yapmıyor.
4. **Türkçe ve sade:** Yeni başlayana göre yazılmış tek açık kaynak araç.
5. **Risk tavanları kodda sabit:** %2 sermaye, 3x kaldıraç; kullanıcı yalnızca daha sıkı
   yapabiliyor.

## 3. Eklenecekler

Öncelik: **P0** = herkese yarar, kısa sürede yapılır · **P1** = önemli, orta vadeli ·
**P2** = sonra. Efor: S (birkaç gün), M (1–2 hafta), L (2+ hafta).

### P0 — Önce bunlar

| # | Özellik | Kime | Neden | Efor | Kural notu |
|---|---|---|---|---|---|
| 1 | ✔ fiyat alarmı yapıldı, haber alarmı kaldı · **Fiyat ve haber alarmları:** "BTC 55.000 $ altına inerse Telegram'dan haber ver", "SOL için olumsuz haber yoğunlaşırsa uyar" | Herkes | En çok istenen basit özellik; Telegram altyapısı zaten var | S | Uygun |
| 2 | ✔ hesaplayıcı yapıldı, otomatik plan kaldı · **Düzenli alım (DCA) hesaplayıcısı:** "Son 2 yılda her ay 1.000 TL BTC alsaydım bugün ne olurdu?" ve demo parayla otomatik düzenli alım planı | Biriktiren, yeni başlayan | Yeni başlayana en güvenli stratejiyi sayıyla gösterir | S | Uygun (gerçek fiyat, demo para) |
| 3 | **Token güvenlik taraması:** sözleşme adresi girince "honeypot mu, mint yetkisi var mı, alım-satım vergisi, likidite kilitli mi" sorularına tek ekranda cevap; GoPlus ve honeypot.is birlikte | DeFi kullanıcısı | Dolandırıcılık en büyük kayıp nedeni | M | Uygun (dış API, salt-okunur) |
| 4 | **Sinyal stratejisinin backtest'i:** geçmiş DAO oylaması ve kilit açılımlarını gerçek geçmiş fiyatla oynatıp "bu sinyaller kazandırır mıydı?" | Aktif trader | Bu olmadan ürün inandırıcı değil (REVIEW.md'nin bir numaralı bulgusu) | L | Uygun |
| 5 | **Daha fazla coin:** büyük coinler için gerçek fiyat ve görünüm | Herkes | ✔ 15 coine çıkarıldı (ilk sprint) | S | Uygun |
| 6 | ✔ yapıldı · **İlk kullanım turu:** "3 adımda ilk demo işleminiz" ve kavramları ekranda açıklayan sözlük | Yeni başlayan | Ürünü ilk 5 dakikada anlamayan geri gelmiyor | S | Uygun |

### P1 — Sonra

| # | Özellik | Kime | Neden | Efor | Kural notu |
|---|---|---|---|---|---|
| 7 | **Portföy takibi (salt-okunur):** cüzdan adresi ve borsa hesabı bağlayıp toplam değer, dağılım ve kâr/zararı görmek | Biriktiren | Rotki ve Ghostfolio'nun bütün varlık sebebi | L | **Karar gerekli:** gerçek bakiye okumak "canlı bakiye aranmaz" kuralıyla çelişiyor |
| 8 | **Cüzdan izin kontrolü:** adres yapıştırınca sınırsız ve riskli token izinlerini listelemek; iptal için Revoke.cash'e yönlendirmek | DeFi kullanıcısı | Revoke.cash'in tek başına binlerce kullanıcısı var | M | **Karar gerekli:** ana ağdaki gerçek adresi okumak gerekiyor |
| 9 | **Hazır strateji şablonları:** DCA, grid, trend takibi; kod yazmadan seçilip demo parayla çalıştırılır | Aktif trader, yeni başlayan | OctoBot'u kolay yapan şey bu | L | Uygun |
| 10 | **Çok ajanlı analiz:** teknik, haber ve zincir üstü analist ajanlarının görüşleri ve bunları tartan bir "risk yöneticisi"; her ajanın geçmiş isabeti ekranda | Aktif trader | TradingAgents'ın fikri, Sentipeggio'nun dürüstlük yaklaşımıyla | M–L | Uygun |
| 11 | **Türkçe haber kaynakları** ve kaynak ekleme ekranı | Herkes | Bugün haberler yalnızca İngilizce kaynaklardan | S–M | Uygun |
| 12 | **İşlem dökümü (CSV) ve vergi hazırlığı** | Herkes | Türkiye'de kripto vergisi tartışılıyor; döküm hazır olmalı | S | Uygun |
| 13 | **Telefona kurulabilir uygulama (PWA)** ve anlık bildirim | Herkes | Kripto kullanıcısının çoğu telefondan bakıyor | M | Uygun |
| 14 | **İngilizce arayüz** | Katkıcılar, yurt dışı | Açık kaynak katkısı İngilizcesiz gelmez | M | Uygun |
| 15 | **TradingView sinyal girişi** (imzalı webhook) | Aktif trader | Trader'ların büyük kısmı stratejisini TradingView'da kuruyor | M | Uygun |

### P2 — Daha sonra

| # | Özellik | Neden | Efor |
|---|---|---|---|
| 16 | **Yerel LLM desteği (Ollama)** | Gizlilik; API anahtarı olmadan tam yapay zekâ. OctoBot da sunuyor | S–M |
| 17 | **MCP sunucusu / açık API** | Sentipeggio'nun sinyal ve risk verisini Claude gibi asistanlara açmak; açık kaynakta güçlü fark | M |
| 18 | **Eklenti sistemi** (yeni veri kaynağı ve dedektör) | Topluluk katkısını kolaylaştırır; ElizaOS'un büyüme yolu | L |
| 19 | **Veritabanı göçleri, rol ve yetki, izleme** | Çok kullanıcılı yayın için şart (REVIEW.md) | M |
| 20 | **Canlı işlem** | En son ve ayrı karar; barındırılan sürüm için SPK izni gerekebilir | L |

## 4. Mevcut özelliklerde iyileştirmeler

**Coin İncele**
- ✔ (ilk sprintte düzeltildi) **Tahmin kaydı yalnızca sayfa açılınca tutuluyor.** Kimse bakmadığı gün kayıt düşmüyor,
  bu da panelin kendi isabet kaydını delikli yapıyor. Günlük kayıt arka plan işçisine
  taşınmalı.
- **Yön tahmini şansa yakın.** Ya daha zengin girdilerle geliştirilmeli (oynaklık rejimi,
  fonlama oranı, ETF akışları, birden çok zaman dilimi) ya da ekranda aralık tahmininin
  arkasına alınmalı. Kalibrasyon grafiği ("%30 dediğimizde gerçekten %30 mu oldu?")
  eklenmeli.
- **Kaybı para olarak göstermek:** "%2 risk" yerine "en kötü durumda 2,40 $ kaybedersiniz".

**İşlem ve demo**
- ✔ (düzeltildi: arka plan kontrolü bu işlemleri demo fiyattan "Demo borsa sıfırlandı" diye kapatıyor) **Mock borsa yeniden başlayınca açık pozisyonlar sahipsiz kalıyor.** Sunucu loglarında
  `OrderNotFound` hatası olarak görünüyor. Açılışta mutabakat yapılmalı.
- **Demo bakiyeyi sıfırlama düğmesi** eklenmeli.
- **Diğer beş token (ARB, UNI, AAVE, LDO, OP) hâlâ demo fiyatta.** Bunlar da gerçek coinler;
  gerçek fiyata taşınıp demo senaryolar ayrı bir "simülatör" alanında tutulabilir.

**Platform** (REVIEW.md'den kalanlar)
- Operatör olmayan kullanıcıya operatör düğmeleri gizlenmeli.
- Yapay zekâ modeli değişince eski belgeler otomatik yeniden işlenmeli.
- `Hint` balonu telefonda sağ kenardan taşabiliyor.
- **Lisans seçilmeli.** Rotki ve Ghostfolio AGPL-3.0 kullanıyor; open-core için uygun.
  Bu karar proje sahibinin.

## 5. Önerilen sıra

1. **İlk sprint (P0, küçükler):** alarmlar (1), DCA hesaplayıcısı (2), daha fazla coin (5),
   ilk kullanım turu (6), tahmin kaydını işçiye taşımak. Hepsi mevcut altyapıyla yapılır
   ve her kullanıcı tipine dokunur.
2. **İkinci sprint:** token güvenlik taraması (3) ve mock borsa mutabakatı.
3. **Üçüncü sprint:** sinyal stratejisi backtest'i (4). Ürünün ciddiye alınması buna bağlı.
4. **Sonra:** portföy ve izin kontrolü (7, 8), "gerçek adres okuma" kararından sonra;
   strateji şablonları (9), PWA (13), İngilizce (14).

## 6. Kaynaklar

Karşılaştırmadaki bilgiler aşağıdaki sayfalardan derlendi. Bazıları satıcı ya da toplayıcı
siteler; yıldız sayısı gibi rakamlar kaynaklar arasında tutarsız olduğu için kullanılmadı.

- Freqtrade, Hummingbot, OctoBot, Jesse: [pistack.xyz karşılaştırması](https://www.pistack.xyz/posts/2026-04-27-freqtrade-vs-jesse-vs-hummingbot-self-hosted-algorithmic-trading-guide-2026/), [Gainium](https://gainium.io/best/open-source), [DEV Community](https://dev.to/trendrider/freqtrade-vs-hummingbot-vs-ccxt-which-should-you-use-1ma7)
- OctoBot: [GitHub](https://github.com/drakkar-software/octobot), [AlternativeTo](https://alternativeto.net/software/octobot/about)
- TradingAgents ve kripto çatalları: [TradingAgents](https://github.com/sidhunt/TradingAgents), [tradingagents-crypto](https://github.com/0x0funky/tradingagents-crypto), [arXiv 2501.00826](https://arxiv.org/abs/2501.00826)
- ElizaOS: [README](https://raw.githubusercontent.com/elizaOS/eliza/HEAD/README.md), [arXiv 2501.06781](https://arxiv.org/html/2501.06781v1)
- Rotki ve Ghostfolio: [Rotki GitHub](https://GitHub.com/rotki/rotki), [Ghostfolio ve Maybe](https://dev.to/selfhostingsh/ghostfolio-vs-maybe-2ma1)
- Revoke.cash: [GitHub](https://github.com/RevokeCash/revoke.cash), [SSS](https://revoke.cash/faq)
- Token güvenliği: [GoPlus](https://www.quicknode.com/builders-guide/tools/goplus-security-by-goplus-labs), [Uniswap tuzak token çalışması](https://arxiv.org/pdf/2309.04700)
- Türkiye düzenlemesi: [Chambers](https://chambers.com/articles/turkeys-crypto-asset-framework-in-2026-licensing-compliance-and-the-tax-question), [CNN Türk](https://www.cnnturk.com/ekonomi/kripto-varliklara-yeni-duzenleme-spkdan-kripto-platformlarina-sermaye-ve-guvenlik-sarti-2254716)
