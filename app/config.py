from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql://marketpulse:marketpulse_secret@db:5432/marketpulse"
    redis_url: str = "redis://redis:6379/0"
    tickers: str = "AAPL,MSFT,NVDA,TSLA,RELIANCE.NS,TCS.NS"
    zscore_threshold: float = 2.0
    rolling_window: int = 20
    scan_interval_seconds: int = 300

    @property
    def ticker_list(self) -> list[str]:
        return [t.strip().upper() for t in self.tickers.split(",") if t.strip()]

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
