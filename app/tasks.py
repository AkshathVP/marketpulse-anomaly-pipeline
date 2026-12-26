from datetime import datetime, timezone
from celery import Celery
from sqlalchemy.dialects.postgresql import insert as pg_insert
from app.config import settings
from app.db import SessionLocal, init_db, MarketTick, NewsArticle, AnomalyAlert
from app.anomaly import (
    fetch_intraday_ohlcv,
    compute_volume_zscore,
    fetch_news_with_sentiment,
    classify_severity,
)

celery_app = Celery(
    "marketpulse",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.beat_schedule = {
    "scan-watchlist-periodically": {
        "task": "app.tasks.scan_all_tickers",
        "schedule": float(settings.scan_interval_seconds),
    }
}
celery_app.conf.timezone = "UTC"


@celery_app.task(name="app.tasks.scan_ticker")
def scan_ticker(ticker: str) -> dict:
    """Ingest market data & news for one ticker, score sentiment, and emit anomalies."""
    init_db()
    db = SessionLocal()
    try:
        df = fetch_intraday_ohlcv(ticker)
        if df.empty:
            return {"ticker": ticker, "status": "no_data"}

        latest = df.iloc[-1]
        tick = MarketTick(
            ticker=ticker,
            timestamp=datetime.now(timezone.utc),
            open=float(latest.get("Open", 0.0)),
            high=float(latest.get("High", 0.0)),
            low=float(latest.get("Low", 0.0)),
            close=float(latest["Close"]),
            volume=float(latest["Volume"]),
        )
        db.add(tick)

        metrics = compute_volume_zscore(df)

        articles = fetch_news_with_sentiment(ticker)
        for art in articles:
            stmt = (
                pg_insert(NewsArticle)
                .values(**art)
                .on_conflict_do_nothing(index_elements=["url"])
            )
            db.execute(stmt)

        avg_sentiment = (
            round(sum(a["sentiment_score"] for a in articles) / len(articles), 4)
            if articles
            else 0.0
        )

        alert_created = False
        if abs(metrics["volume_zscore"]) >= settings.zscore_threshold:
            severity = classify_severity(
                abs(metrics["volume_zscore"]), abs(metrics["price_change_pct"])
            )
            direction = "surge" if metrics["volume_zscore"] > 0 else "drop"
            mood = (
                "bullish"
                if avg_sentiment >= 0.05
                else "bearish"
                if avg_sentiment <= -0.05
                else "neutral"
            )
            summary = (
                f"{ticker} volume {direction} ({metrics['volume_zscore']}σ) with "
                f"{metrics['price_change_pct']}% move — {len(articles)} recent headlines "
                f"({mood}, avg sentiment {avg_sentiment})."
            )
            alert = AnomalyAlert(
                ticker=ticker,
                detected_at=datetime.now(timezone.utc),
                close_price=metrics["close"],
                volume=metrics["volume"],
                volume_zscore=metrics["volume_zscore"],
                price_change_pct=metrics["price_change_pct"],
                avg_sentiment=avg_sentiment,
                headline_count=len(articles),
                severity=severity,
                summary=summary,
            )
            db.add(alert)
            alert_created = True

        db.commit()
        return {
            "ticker": ticker,
            "status": "ok",
            "metrics": metrics,
            "avg_sentiment": avg_sentiment,
            "headlines_fetched": len(articles),
            "alert_created": alert_created,
        }
    except Exception as exc:
        db.rollback()
        return {"ticker": ticker, "status": "error", "error": str(exc)}
    finally:
        db.close()


@celery_app.task(name="app.tasks.scan_all_tickers")
def scan_all_tickers() -> list[dict]:
    """Queue a scan for every ticker in the configured watchlist."""
    results = []
    for ticker in settings.ticker_list:
        task = scan_ticker.delay(ticker)
        results.append({"ticker": ticker, "task_id": task.id})
    return results
