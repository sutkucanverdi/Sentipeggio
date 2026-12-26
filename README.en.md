# Sentipeggio

[Türkçe](README.md) · **English**

**A self-hosted, open-source helper that reads crypto news as it breaks, summarises it, scores its likely effect on the price and, if you let it, trades it on your Binance futures account under your own rules.**

The name joins *sentiment* and *arpeggio*: the news is read note by note.

> [!WARNING]
> **This is not financial advice and promises no profit.** Leveraged futures can lose your money quickly. Sentipeggio starts with **virtual money** (Binance Demo Trading); real money stays behind two separate locks. Its own measurements so far show no clear edge over chance in calling the direction, and the app says so on screen.

![Overview: price chart with the headlines pinned to it, setup steps and bots](docs/images/ozet.png)

The interface and the user guide are in **Turkish**. An English interface is on the [roadmap](docs/ROADMAP.md), and help with it is welcome. Code, comments and the API are in English.

## What it does

- **Live news.** Collects about 20 feeds every minute. Google Gemini writes a two-sentence Turkish summary, an impact score from 0 to 100 and a direction for each story.
- **Autopilot.** For a strong headline it weighs the story, the coin's last 48 hours and your limits, then decides whether to trade and explains why. Fully automatic, ask every time, or ask only above a size you set.
- **Track record.** Records what the price really did 1, 4 and 24 hours after each headline and compares the result, after fees, with chance. It gives no verdict before 20 results.
- **Coin outlook.** Live prices for 15 large coins, 7-day scenarios with their past hit rate, price alerts and a recurring-buy calculator.
- **Protection on every trade.** Entries come with a stop-loss and two take-profits. Hard ceilings in the code: 5% of capital per trade and 5x leverage (defaults: 2% and 3x), plus a daily loss limit and an emergency stop.

It never holds your funds, and it refuses exchange keys that can withdraw. There is no telemetry.

## Quick start

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/). A free [Gemini API key](https://aistudio.google.com/apikey) is optional, but without one the bot does not trade.

```bash
git clone https://github.com/sutkucanverdi/Sentipeggio.git
cd Sentipeggio
./start.sh          # Windows: powershell -ExecutionPolicy Bypass -File .\start.ps1
```

The script generates the secrets, builds the containers and opens <http://localhost:8080>. Create an account there; it lives only on your computer. Then connect a Binance Demo Trading key under **Bot Ayarları → Borsa bağlantısı**.

## Status

A young project. On Binance Demo Trading the connection, balances and entry orders have worked; a complete trade with its stop-loss and take-profits is not verified there yet ([#6](https://github.com/sutkucanverdi/Sentipeggio/issues/6)). There is no strategy backtester. If you want to write and backtest your own strategies, look at Freqtrade, Jesse or Hummingbot first.

## More

[Contributing](CONTRIBUTING.md) · [Security policy](SECURITY.md) · [Architecture](docs/ARCHITECTURE.md) · [Developer guide](docs/GELISTIRICI.md) (all in Turkish; issues in English are welcome)

Licensed under the [GNU AGPL v3.0](LICENSE). Copyright © 2026 sutkucanverdi. Fonts and libraries in the panel keep their own licences: [notices](frontend/public/notices.txt).

Sentipeggio is an independent project, not affiliated with or endorsed by Binance, Google, TradingView or any news source. Trademarks belong to their owners.
