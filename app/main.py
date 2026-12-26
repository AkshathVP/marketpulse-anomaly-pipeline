from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy import desc
from sqlalchemy.orm import Session
from app.config import settings
from app.db import init_db, get_db, MarketTick, NewsArticle, AnomalyAlert
from app.tasks import scan_all_tickers, scan_ticker


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="MarketPulse API",
    description="Real-time market anomaly detection & news sentiment correlation pipeline.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "watchlist": settings.ticker_list,
        "zscore_threshold": settings.zscore_threshold,
    }


@app.get("/anomalies")
def get_anomalies(
    ticker: str | None = Query(default=None, description="Filter by ticker symbol"),
    severity: str | None = Query(default=None, description="MEDIUM, HIGH, or CRITICAL"),
    limit: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
):
    q = db.query(AnomalyAlert)
    if ticker:
        q = q.filter(AnomalyAlert.ticker == ticker.upper())
    if severity:
        q = q.filter(AnomalyAlert.severity == severity.upper())

    alerts = q.order_by(desc(AnomalyAlert.detected_at)).limit(limit).all()
    return [
        {
            "id": a.id,
            "ticker": a.ticker,
            "detected_at": a.detected_at,
            "close_price": a.close_price,
            "volume": a.volume,
            "volume_zscore": a.volume_zscore,
            "price_change_pct": a.price_change_pct,
            "avg_sentiment": a.avg_sentiment,
            "headline_count": a.headline_count,
            "severity": a.severity,
            "summary": a.summary,
        }
        for a in alerts
    ]


@app.get("/metrics/{ticker}")
def get_ticker_metrics(ticker: str, db: Session = Depends(get_db)):
    symbol = ticker.upper()
    latest_tick = (
        db.query(MarketTick)
        .filter(MarketTick.ticker == symbol)
        .order_by(desc(MarketTick.timestamp))
        .first()
    )
    if not latest_tick:
        raise HTTPException(
            status_code=404,
            detail=f"No data yet for {symbol}. Trigger POST /scan first.",
        )

    latest_news = (
        db.query(NewsArticle)
        .filter(NewsArticle.ticker == symbol)
        .order_by(desc(NewsArticle.published_at))
        .limit(5)
        .all()
    )
    latest_alert = (
        db.query(AnomalyAlert)
        .filter(AnomalyAlert.ticker == symbol)
        .order_by(desc(AnomalyAlert.detected_at))
        .first()
    )

    return {
        "ticker": symbol,
        "latest_tick": {
            "timestamp": latest_tick.timestamp,
            "close": latest_tick.close,
            "volume": latest_tick.volume,
        },
        "latest_alert": {
            "detected_at": latest_alert.detected_at,
            "volume_zscore": latest_alert.volume_zscore,
            "severity": latest_alert.severity,
            "summary": latest_alert.summary,
        }
        if latest_alert
        else None,
        "recent_headlines": [
            {
                "title": n.title,
                "url": n.url,
                "sentiment_score": n.sentiment_score,
                "sentiment_label": n.sentiment_label,
            }
            for n in latest_news
        ],
    }


@app.post("/scan")
def trigger_scan(ticker: str | None = Query(default=None)):
    """Queue an immediate scan for one ticker or the entire watchlist."""
    if ticker:
        task = scan_ticker.delay(ticker.upper())
        return {"queued": [ticker.upper()], "task_id": task.id}

    queued = scan_all_tickers.delay()
    return {"queued": settings.ticker_list, "task_id": queued.id}
