# Değişiklik günlüğü

Bu dosya kullanıcının göreceği değişiklikleri anlatır. Sürüm numaraları [anlamsal sürümlemeye](https://semver.org/lang/tr/) uyar.

## 0.1.0 (yayına hazırlanıyor)

İlk açık kaynak sürüm.

### Neler var

- Yaklaşık 20 kaynaktan dakikada bir toplanan haberler; Türkçe özet, etki puanı ve yön (Google Gemini)
- Haberle işlem yapan bot (Otomatik Pilot): tam otomatik, her işlemi sor ya da yalnızca büyük işlemlerde sor
- Botun isabet kaydı: haberden 1, 4 ve 24 saat sonraki gerçek fiyat, ücretler düşülmüş ve şansla karşılaştırılmış
- Özet: haberlerin fiyat grafiğine işaretlendiği ana sayfa, bakiye, kurulum adımları ve botların durumu
- Coin İncele: 15 coin için canlı fiyat, 7 günlük senaryolar, fiyat alarmı ve düzenli alım hesaplayıcısı
- Elle işlem: piyasa ve limit emir, teminat, zarar durdur ve kâr al seviyeleri
- Binance Demo Trading bağlantısı; gerçek hesap iki ayrı kilidin arkasında
- Parola değiştirme, hesap silme ve parola sıfırlama komutu
- Telegram ve imzalı webhook bildirimleri

### Bilinen sınırlar

- Zarar durdur ve kâr al emirleriyle tam bir işlem Binance Demo Trading'de henüz doğrulanmadı ([#6](https://github.com/sutkucanverdi/Sentipeggio/issues/6))
- Strateji geçmiş testi (backtest) yok
- Arayüz yalnızca Türkçe
