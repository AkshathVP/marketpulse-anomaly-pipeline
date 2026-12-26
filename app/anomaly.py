from datetime import datetime, timezone
from urllib.parse import quote_plus
import feedparser
import numpy as np
import pandas as pd
import yfinance as yf
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
from app.config import settings

analyzer = SentimentIntensityAnalyzer()


def fetch_intraday_ohlcv(ticker: str, period: str = "5d", interval: str = "15m") -> pd.DataFrame:
    """Fetch recent OHLCV bars from yfinance."""
    df = yf.download(ticker, period=period, interval=interval, progress=False, auto_adjust=False)
    if df is None or df.empty:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.dropna(subset=["Close", "Volume"])
    return df


def compute_volume_zscore(df: pd.DataFrame, window: int | None = None) -> dict:
    """Compute rolling Z-score on volume and latest price change percentage."""
    window = window or settings.rolling_window
    if df.empty or len(df) < 3:
        return {
            "close": 0.0,
            "volume": 0.0,
            "volume_zscore": 0.0,
            "price_change_pct": 0.0,
        }

    volumes = df["Volume"].astype(float)
    closes = df["Close"].astype(float)

    eff_window = min(window, len(volumes) - 1)
    hist_vol = volumes.iloc[-(eff_window + 1):-1]
    mean_vol = float(hist_vol.mean())
    std_vol = float(hist_vol.std(ddof=0))

    latest_vol = float(volumes.iloc[-1])
    latest_close = float(closes.iloc[-1])
    prev_close = float(closes.iloc[-2])

    zscore = (latest_vol - mean_vol) / std_vol if std_vol > 0 else 0.0
    price_change_pct = ((latest_close - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0

    return {
        "close": round(latest_close, 4),
        "volume": round(latest_vol, 2),
        "volume_zscore": round(float(np.nan_to_num(zscore)), 3),
        "price_change_pct": round(price_change_pct, 3),
    }


def score_sentiment(text: str) -> tuple[float, str]:
    """Return VADER compound sentiment score and human-readable label."""
    score = analyzer.polarity_scores(text)["compound"]
    if score >= 0.05:
        label = "bullish"
    elif score <= -0.05:
        label = "bearish"
    else:
        label = "neutral"
    return round(score, 4), label


def fetch_news_with_sentiment(ticker: str, limit: int = 8) -> list[dict]:
    """Fetch recent headlines from Google News RSS for a ticker and score sentiment."""
    clean_symbol = ticker.replace(".NS", "").replace(".BO", "")
    query = quote_plus(f"{clean_symbol} stock")
    url = f"https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"

    feed = feedparser.parse(url)
    articles = []
    for entry in feed.entries[:limit]:
        title = entry.get("title", "").strip()
        link = entry.get("link", "").strip()
        if not title or not link:
            continue
        score, label = score_sentiment(title)
        articles.append(
            {
                "ticker": ticker,
                "title": title,
                "url": link,
                "published_at": datetime.now(timezone.utc),
                "sentiment_score": score,
                "sentiment_label": label,
            }
        )
    return articles


def classify_severity(volume_zscore: float, abs_price_change: float) -> str:
    """Assign alert severity based on Z-score and price move magnitude."""
    if volume_zscore >= 3.5 or abs_price_change >= 5.0:
        return "CRITICAL"
    if volume_zscore >= 2.75 or abs_price_change >= 3.0:
        return "HIGH"
    return "MEDIUM"
