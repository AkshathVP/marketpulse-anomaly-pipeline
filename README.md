# MarketPulse — Real-Time Market Anomaly & News Sentiment Pipeline

An end-to-end streaming data & quantitative analytics pipeline that monitors live stock price/volume anomalies using rolling Z-scores, fetches breaking financial news, scores headline sentiment, and fires correlated alerts via a REST API.

## Architecture
- **Ingestion (Celery Beat & Worker):** Polls market OHLCV data (`yfinance`) and financial news RSS feeds on a schedule.
- **Message Broker / Cache (Redis):** Coordinates background tasks and deduplicates alert windows.
- **Storage (PostgreSQL):** Stores raw ticks/news (**Bronze**), scored sentiment & rolling stats (**Silver**), and correlated anomaly alerts (**Gold**).
- **API (FastAPI):** Serves live anomalies, ticker metrics, and manual scan triggers.
