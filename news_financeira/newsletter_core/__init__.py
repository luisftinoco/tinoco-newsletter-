"""Pacote principal da Newsletter Tinoco.io V4."""

from .calendar_br import BRT_TZ, is_b3_business_day
from .charts import generate_performance_chart
from .economic_calendar import fetch_economic_agenda, fetch_ibge_releases, parse_ibge_calendar_items
from .editor import (
    EditorialGenerator,
    QualityGateError,
    audit_numeric_consistency,
    build_llm_candidates,
    build_llm_model,
    build_mock_editorial,
    generate_editorial,
    load_previous_edition_summary,
    run_quality_gate,
    safe_parse_editorial_json,
    verify_and_sanitize_editorial,
)
from .mailer import EmailSender
from .market_data import (
    collect_market_snapshot,
    compute_market_analytics,
    compute_market_regime,
    parse_bcb_focus_payload,
)
from .news_fetcher import fetch_news_bundle, is_valid_market_news, parse_rss_feed
from .schemas import (
    AgendaEvent,
    EconomicAgenda,
    EditionRecord,
    EditorialNewsItem,
    FetchedNewsBundle,
    FocusExpectations,
    IndicatorData,
    MarketAnalytics,
    MarketRegime,
    MarketSnapshot,
    NewsItem,
    NewsletterEditorial,
    RelativeSeries,
    StockMover,
    estimate_reading_time,
)
from .subscribers import SubscriberStore
from .telegram_sender import TelegramSender

__all__ = [
    "AgendaEvent",
    "BRT_TZ",
    "EconomicAgenda",
    "EditionRecord",
    "EditorialGenerator",
    "EditorialNewsItem",
    "EmailSender",
    "FetchedNewsBundle",
    "FocusExpectations",
    "IndicatorData",
    "MarketAnalytics",
    "MarketRegime",
    "MarketSnapshot",
    "NewsItem",
    "NewsletterEditorial",
    "QualityGateError",
    "RelativeSeries",
    "StockMover",
    "SubscriberStore",
    "TelegramSender",
    "audit_numeric_consistency",
    "build_llm_candidates",
    "build_llm_model",
    "build_mock_editorial",
    "collect_market_snapshot",
    "compute_market_analytics",
    "compute_market_regime",
    "estimate_reading_time",
    "fetch_economic_agenda",
    "fetch_ibge_releases",
    "fetch_news_bundle",
    "generate_editorial",
    "generate_performance_chart",
    "is_b3_business_day",
    "is_valid_market_news",
    "load_previous_edition_summary",
    "parse_bcb_focus_payload",
    "parse_ibge_calendar_items",
    "parse_rss_feed",
    "run_quality_gate",
    "safe_parse_editorial_json",
    "verify_and_sanitize_editorial",
]
