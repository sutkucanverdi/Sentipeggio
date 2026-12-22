# Yol haritası ve benzer projeler

Güncelleme: 23 Aralık 2026. Hedef: kriptoyu yeni öğrenen birinin de kurup anlayabileceği, haberle çalışan ve dürüst bir açık kaynak yardımcı.

## Benzer açık kaynak projeler

Bilgiler projelerin kendi GitHub sayfalarından 23 Aralık 2026'da alındı.

| Proje | Kime göre | Güçlü yanı | Lisans |
|---|---|---|---|
| [Freqtrade](https://github.com/freqtrade/freqtrade) | Python ile strateji yazanlar | Geçmiş testi, parametre arama, Telegram ve web arayüzü, çok sayıda borsa | GPL-3.0 |
| [Hummingbot](https://github.com/hummingbot/hummingbot) | Piyasa yapıcılar, geliştiriciler | Merkezi ve merkeziyetsiz borsalar, yeniden kullanılabilir strateji parçaları | Apache-2.0 |
| [OctoBot](https://github.com/Drakkar-Software/OctoBot) | Kod yazmadan hazır strateji isteyenler | Görsel arayüz, demo modu, geçmiş testi | GPL-3.0 |
| [Jesse](https://github.com/jesse-ai/jesse) | Strateji araştıranlar | Ayrıntılı geçmiş testi, Monte Carlo ve anlamlılık testleri | MIT |
| [LLM_trader](https://github.com/qrak/LLM_trader) | Yapay zekâ ajanı deneyenler | Göstergeleri, haberleri ve geçmiş işlemlerini bir dil modeline okutur; sanal parayla çalışır | MIT |

### Sentipeggio nerede duruyor?

**Farkı:**

- **Haberle başlar.** Freqtrade, Hummingbot, OctoBot ve Jesse esas olarak sizin seçtiğiniz ya da yazdığınız stratejileri çalıştırır; LLM_trader haberi fiyat göstergelerine ek olarak okur. Sentipeggio'da işlemi haber başlatır; grafikte hangi haberin ne zaman geldiğini ve fiyatın sonra ne yaptığını gösterir.
- **Türkçe ve sade.** Strateji yazmak ya da ayar dosyası düzenlemek gerekmez.
- **Sonucunu saklamaz.** Botun haber yorumları şansla karşılaştırılır; şanstan iyi değilse ekranda öyle yazar.
- **Sınırları kodda.** Kullanıcı işlem başına %5 sermayenin ve 5x kaldıracın üstüne çıkamaz (varsayılan %2 ve 3x). Bu sınırları risk motoru, API ve veritabanı ayrı ayrı uygular.

**Eksiği:**

- **Strateji geçmiş testi yok.** Freqtrade, Hummingbot, OctoBot ve Jesse'de var. Kendi stratejinizi yazıp sınamak istiyorsanız onlar daha uygun.
- **Tek borsa rahat kullanılıyor.** Sihirbaz Binance içindir; OKX, Bybit ve Gate.io kodda var ama daha az denendi.
- **Genç.** Saydığımız projelerin çoğu yıllardır, çok sayıda katkıcıyla geliştiriliyor.
- **Arayüz yalnızca Türkçe.**

## Yapılanlar

Fiyat alarmları · düzenli alım hesaplayıcısı · 15 coin için gerçek fiyat · kurulum adımları · Türkçe haber kaynakları · botun isabet kaydı · veritabanı göçleri · limit emir · hesap silme ve parola değiştirme · AGPL-3.0 lisansı · iki kilitli gerçek hesap desteği

## Sıradakiler

### Önce

| Özellik | Neden | İş |
|---|---|---|
| **Binance Demo'da uçtan uca işlem doğrulaması** ([#6](https://github.com/sutkucanverdi/Sentipeggio/issues/6)) | Zarar durdur ve kâr al emirleriyle tam bir işlem görülmeden gerçek para önerilemez | Küçük |
| **Haber botunun geçmiş testi** ([#7](https://github.com/sutkucanverdi/Sentipeggio/issues/7)) | İsabet kaydı ileriye doğru birikiyor; geçmişe bakmak yıllarca beklemeden ölçer | Büyük |
| **Canlı işlem kapatılınca açık gerçek pozisyonları yönetmek** ([#9](https://github.com/sutkucanverdi/Sentipeggio/issues/9)) | Gerçek para kullanan biri için önemli bir boşluk | Orta |
| **İngilizce arayüz** | Yurt dışından kullanıcı ve katkı gelmesi buna bağlı | Orta |

### Sonra

| Özellik | Neden | İş |
|---|---|---|
| **Telegram'dan işlem onayı** ([#10](https://github.com/sutkucanverdi/Sentipeggio/issues/10)) | Onay isteyen kullanıcı bilgisayar başında olmayabilir | Orta |
| **Haber alarmı** ([#11](https://github.com/sutkucanverdi/Sentipeggio/issues/11)) | Bot kullanmayan da haberden yararlanır | Küçük |
| **Token güvenlik taraması** ([#12](https://github.com/sutkucanverdi/Sentipeggio/issues/12)) | Sahte tokenlar yeni başlayanların en büyük kayıp nedenlerinden | Orta |
| **Sanal parayla otomatik düzenli alım** ([#13](https://github.com/sutkucanverdi/Sentipeggio/issues/13)) | Hesaplayıcının devamı | Orta |
| **Yerel yapay zekâ modeli (Ollama)** | Haberler dışarı gitmeden yorumlanır, anahtar gerekmez | Orta |
| **İşlem dökümü (CSV)** | Muhasebe ve vergi hazırlığı | Küçük |
| **Hazır Docker imajları** | İlk kurulum birkaç dakikadan saniyelere iner | Küçük |

### Karar bekleyenler

- **Portföy takibi ve cüzdan izin kontrolü** ([#14](https://github.com/sutkucanverdi/Sentipeggio/issues/14)): gerçek hesap ya da cüzdan okumak gerekir.
- **Birden çok API kopyası** ([#16](https://github.com/sutkucanverdi/Sentipeggio/issues/16)): işlem kilidi bugün tek süreç içindir.

Bir maddeyi üstlenmek isterseniz ilgili issue'ya yazın; [CONTRIBUTING.md](../CONTRIBUTING.md) nasıl başlayacağınızı anlatır.
