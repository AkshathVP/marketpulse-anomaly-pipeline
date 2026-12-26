from datetime import datetime, timezone
from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Float,
    DateTime,
    Text,
    Index,
)
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def utcnow():
    return datetime.now(timezone.utc)


class MarketTick(Base):
    """Bronze layer: raw market OHLCV snapshots."""
    __tablename__ = "bronze_market_ticks"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(20), nullable=False, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    open = Column(Float, nullable=True)
    high = Column(Float, nullable=True)
    low = Column(Float, nullable=True)
    close = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)


class NewsArticle(Base):
    """Silver layer: financial news headlines with VADER sentiment scores."""
    __tablename__ = "silver_news_sentiment"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(20), nullable=False, index=True)
    title = Column(Text, nullable=False)
    url = Column(Text, nullable=False, unique=True)
    published_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    sentiment_score = Column(Float, nullable=False)
    sentiment_label = Column(String(16), nullable=False)  # bullish / bearish / neutral


class AnomalyAlert(Base):
    """Gold layer: correlated price/volume anomalies + news sentiment alerts."""
    __tablename__ = "gold_anomaly_alerts"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(20), nullable=False, index=True)
    detected_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    close_price = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)
    volume_zscore = Column(Float, nullable=False)
    price_change_pct = Column(Float, nullable=False)
    avg_sentiment = Column(Float, nullable=False)
    headline_count = Column(Integer, nullable=False, default=0)
    severity = Column(String(16), nullable=False)  # MEDIUM / HIGH / CRITICAL
    summary = Column(Text, nullable=False)

    __table_args__ = (
        Index("ix_gold_ticker_detected", "ticker", "detected_at"),
    )


def init_db():
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
