"""Coleta híbrida de notícias: feeds RSS curados com filtro anti-ruído + Tavily complementar."""

from __future__ import annotations

import html
import logging
import os
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Literal, Optional
from urllib.parse import urlparse

import httpx
from tavily import TavilyClient

from .calendar_br import BRT_TZ
from .schemas import FetchedNewsBundle, NewsItem, normalize_url

logger = logging.getLogger("newsletter")

_RSS_HEADERS = {"User-Agent": "TinocoNewsletter/4.0"}
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_ATOM_NS = "{http://www.w3.org/2005/Atom}"

# Portais RSS curados por eixo (axis, domain_label, url, strict_finance_filter)
_RSS_FEEDS: list[tuple[Literal["brasil", "imobiliario", "global", "cripto"], str, str, bool]] = [
    ("brasil", "valor.globo.com", "https://pox.globo.com/rss/valor/financas/", False),
    ("brasil", "g1.globo.com", "https://g1.globo.com/rss/g1/economia/", True),
    ("brasil", "braziljournal.com", "https://braziljournal.com/feed/", True),
    ("brasil", "infomoney.com.br", "https://www.infomoney.com.br/feed/", True),
    ("brasil", "moneytimes.com.br", "https://www.moneytimes.com.br/feed/", True),
    ("brasil", "bcb.gov.br", "https://www.bcb.gov.br/api/feed/sitebcb/sitefeeds/noticias", False),
    (
        "global",
        "cnbc.com",
        "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664",
        False,
    ),
    ("global", "marketwatch.com", "https://feeds.content.dowjones.io/public/rss/mw_topstories", True),
    ("cripto", "coindesk.com", "https://www.coindesk.com/arc/outboundfeeds/rss/", False),
    ("cripto", "cointelegraph.com", "https://cointelegraph.com/rss", False),
]

_BLOCKED_URL_FRAGMENTS = (
    "/cotacoes",
    "/ao-vivo",
    "/videos",
    "/podcasts",
    "/webstories",
    "/esportes",
    "/loterias",
    "/horoscopo",
    "/entretenimento",
)

_FINANCE_KEYWORDS = (
    "ibovespa", "bolsa", "b3", "dólar", "dolar", "câmbio", "cambio",
    "selic", "copom", "ipca", "inflação", "inflacao", "juros", "pib",
    "fiscal", "tesouro", "fed", "fomc", "payroll", "cpi", "treasury",
    "ação", "acoes", "ações", "banco", "petrobras", "vale", "fii", "fiis",
    "imobiliário", "imobiliario", "crédito", "credito", "mercado", "mercados",
    "economia", "lucro", "balanço", "balanco", "dividendo", "dividendos",
    "bitcoin", "btc", "ethereum", "cripto", "etf", "tarifa", "tarifas",
    "petróleo", "petroleo", "ouro", "focus", "banco central", "fazenda",
    "stock", "stocks", "yield", "yields", "rates", "nasdaq", "inflation", "earnings",
)

_FINANCE_PATTERN = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(kw) for kw in _FINANCE_KEYWORDS) + r")(?!\w)|s&p",
    re.IGNORECASE,
)

_BR_DOMAINS = [
    "valor.globo.com",
    "valorinveste.globo.com",
    "infomoney.com.br",
    "exame.com",
    "estadao.com.br",
    "folha.uol.com.br",
    "bcb.gov.br",
    "b3.com.br",
    "bloomberglinea.com.br",
    "br.investing.com",
]

_GLOBAL_DOMAINS = [
    "reuters.com",
    "bloomberg.com",
    "ft.com",
    "cnbc.com",
    "wsj.com",
    "investing.com",
    "marketwatch.com",
]

_CRYPTO_DOMAINS = [
    "coindesk.com",
    "theblock.co",
    "cointelegraph.com",
    "decrypt.co",
    "bloomberg.com",
]


def _truncate_snippet(text: str, max_len: int = 350) -> str:
    """Remove HTML, marcações markdown simples e trunca em fronteira de palavra."""
    unescaped = html.unescape(text or "")
    no_html = _HTML_TAG_RE.sub(" ", unescaped)
    cleaned = re.sub(r"(?:^|\s)#+\s*", " ", no_html)
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[:max_len].rsplit(" ", 1)[0].strip()
    return f"{cut}..."


def _extract_domain(url: str) -> str:
    """Extrai o domínio limpo da URL (sem 'www.')."""
    netloc = urlparse(url).netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return netloc or "fonte"


def is_valid_market_news(
    title: str,
    snippet: str,
    url: str,
    strict_finance_filter: bool = False,
) -> bool:
    """Filtra páginas genéricas (/cotacoes, /ao-vivo) e notícias fora do escopo financeiro."""
    lower_url = url.lower()
    if any(frag in lower_url for frag in _BLOCKED_URL_FRAGMENTS):
        return False
    if not title or len(title.strip()) < 10:
        return False

    if strict_finance_filter:
        haystack = f"{title} {snippet}".lower()
        if not _FINANCE_PATTERN.search(haystack):
            return False

    return True


def _parse_pub_datetime(raw: str) -> Optional[datetime]:
    """Converte datas RSS (RFC 2822) ou Atom (ISO 8601) para datetime UTC."""
    text = (raw or "").strip()
    if not text:
        return None
    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    try:
        iso = text.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def parse_rss_feed(
    xml_bytes: bytes,
    axis: Literal["brasil", "imobiliario", "global", "cripto"],
    source_domain: str,
    max_age_hours: int = 48,
    now_utc: Optional[datetime] = None,
    strict_finance_filter: bool = False,
    limit: int = 8,
) -> list[NewsItem]:
    """Faz parse de um feed RSS 2.0 ou Atom aplicando recência e filtro anti-ruído."""
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)

    root = ET.fromstring(xml_bytes)
    cutoff = now_utc - timedelta(hours=max_age_hours)
    results: list[NewsItem] = []

    rss_items = root.findall(".//item")
    if rss_items:
        for idx, elem in enumerate(rss_items, start=1):
            title = _WS_RE.sub(" ", html.unescape(elem.findtext("title") or "")).strip()
            url = (elem.findtext("link") or "").strip()
            desc = elem.findtext("description") or elem.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or ""
            pub_raw = elem.findtext("pubDate") or elem.findtext("{http://purl.org/dc/elements/1.1/}date") or ""

            if not url.startswith(("http://", "https://")):
                continue
            pub_dt = _parse_pub_datetime(pub_raw)
            if pub_dt is not None and pub_dt < cutoff:
                continue

            snippet = _truncate_snippet(desc) or title
            if not is_valid_market_news(title, snippet, url, strict_finance_filter=strict_finance_filter):
                continue

            results.append(
                NewsItem(
                    id=f"{axis[:2].upper()}{idx}",
                    axis=axis,
                    title=title,
                    url=url,
                    domain=_extract_domain(url) or source_domain,
                    snippet=snippet,
                    published_date=pub_dt.astimezone(BRT_TZ).strftime("%d/%m %H:%M") if pub_dt else pub_raw,
                    origin="rss",
                )
            )
            if len(results) >= limit:
                break
        return results

    # Fallback Atom (<entry>)
    atom_entries = root.findall(f".//{_ATOM_NS}entry")
    for idx, entry in enumerate(atom_entries, start=1):
        title = _WS_RE.sub(" ", html.unescape(entry.findtext(f"{_ATOM_NS}title") or "")).strip()
        url = ""
        for link_el in entry.findall(f"{_ATOM_NS}link"):
            rel = link_el.attrib.get("rel", "alternate")
            href = (link_el.attrib.get("href") or "").strip()
            if href and rel in ("alternate", ""):
                url = href
                break
        if not url:
            first_link = entry.find(f"{_ATOM_NS}link")
            if first_link is not None:
                url = (first_link.attrib.get("href") or "").strip()

        desc = entry.findtext(f"{_ATOM_NS}summary") or entry.findtext(f"{_ATOM_NS}content") or ""
        pub_raw = entry.findtext(f"{_ATOM_NS}published") or entry.findtext(f"{_ATOM_NS}updated") or ""

        if not url.startswith(("http://", "https://")):
            continue
        pub_dt = _parse_pub_datetime(pub_raw)
        if pub_dt is not None and pub_dt < cutoff:
            continue

        snippet = _truncate_snippet(desc) or title
        if not is_valid_market_news(title, snippet, url, strict_finance_filter=strict_finance_filter):
            continue

        results.append(
            NewsItem(
                id=f"{axis[:2].upper()}{idx}",
                axis=axis,
                title=title,
                url=url,
                domain=_extract_domain(url) or source_domain,
                snippet=snippet,
                published_date=pub_dt.astimezone(BRT_TZ).strftime("%d/%m %H:%M") if pub_dt else pub_raw,
                origin="rss",
            )
        )
        if len(results) >= limit:
            break

    return results


def _fetch_single_rss(
    axis: Literal["brasil", "imobiliario", "global", "cripto"],
    domain: str,
    url: str,
    strict_filter: bool,
    max_age_hours: int,
) -> list[NewsItem]:
    """Busca e faz parse de um único feed RSS com tratamento tolerante a falhas."""
    try:
        with httpx.Client(timeout=8.0, follow_redirects=True, headers=_RSS_HEADERS) as client:
            resp = client.get(url)
            resp.raise_for_status()
            return parse_rss_feed(
                resp.content,
                axis=axis,
                source_domain=domain,
                max_age_hours=max_age_hours,
                strict_finance_filter=strict_filter,
                limit=5,
            )
    except Exception as exc:
        logger.warning(f"RSS {domain} indisponível: {exc}")
        return []


def _search_tavily_axis(
    client: TavilyClient,
    axis: Literal["brasil", "imobiliario", "global", "cripto"],
    query: str,
    days: int,
    max_results: int,
    include_domains: list[str],
) -> list[NewsItem]:
    """Executa busca Tavily complementar com filtro de domínios e filtro anti-ruído."""
    raw_rows: list[dict] = []
    try:
        resp = client.search(
            query=query,
            topic="news",
            days=days,
            max_results=max_results,
            include_domains=include_domains,
        )
        raw_rows = resp.get("results") or []
    except Exception as exc:
        logger.warning(f"Busca Tavily falhou para eixo '{axis}': {exc}")

    if len(raw_rows) < 2:
        try:
            fallback_resp = client.search(
                query=query,
                topic="news",
                days=days,
                max_results=max_results,
            )
            seen = {normalize_url(str(r.get("url", ""))) for r in raw_rows if r.get("url")}
            for item in (fallback_resp.get("results") or []):
                u = str(item.get("url", ""))
                if u and normalize_url(u) not in seen:
                    raw_rows.append(item)
                    seen.add(normalize_url(u))
        except Exception as exc:
            logger.warning(f"Fallback amplo Tavily falhou para eixo '{axis}': {exc}")

    items: list[NewsItem] = []
    for idx, row in enumerate(raw_rows[:max_results], start=1):
        url = str(row.get("url", "")).strip()
        title = _WS_RE.sub(" ", str(row.get("title", "") or "")).strip()
        if not url.startswith(("http://", "https://")) or not title:
            continue
        snippet = _truncate_snippet(str(row.get("content", "") or "")) or title
        if not is_valid_market_news(title, snippet, url, strict_finance_filter=False):
            continue
        items.append(
            NewsItem(
                id=f"{axis[:2].upper()}T{idx}",
                axis=axis,
                title=title,
                url=url,
                domain=_extract_domain(url),
                snippet=snippet,
                published_date=str(row.get("published_date", "") or "").strip(),
                origin="tavily",
            )
        )
    return items


def fetch_news_bundle(api_key: Optional[str] = None) -> FetchedNewsBundle:
    """
    Coleta notícias via RSS curado em paralelo e complementa com Tavily onde necessário.

    - Sempre consulta RSS primeiro (custo zero, alta velocidade e sem páginas /cotacoes).
    - Usa Tavily para `imobiliario` e para qualquer eixo em que o RSS trouxer < 3 notícias.
    """
    now_brt = datetime.now(BRT_TZ)
    # Segundas-feiras e fins de semana ampliam a janela RSS para capturar sexta-feira
    max_age_hours = 72 if now_brt.weekday() in (0, 5, 6) else 36

    rss_items_by_axis: dict[str, list[NewsItem]] = {
        "brasil": [],
        "imobiliario": [],
        "global": [],
        "cripto": [],
    }

    with ThreadPoolExecutor(max_workers=len(_RSS_FEEDS)) as pool:
        futures = [
            (axis, pool.submit(_fetch_single_rss, axis, domain, url, strict, max_age_hours))
            for axis, domain, url, strict in _RSS_FEEDS
        ]
        for axis, future in futures:
            rss_items_by_axis[axis].extend(future.result())

    resolved_key = (api_key or os.getenv("TAVILY_API_KEY", "")).strip()
    tavily_specs = {
        "brasil": ("Ibovespa B3 dólar Copom Selic economia Brasil empresas hoje", 2, 5, _BR_DOMAINS),
        "imobiliario": ("fundos imobiliários FIIs IFIX mercado imobiliário crédito Brasil", 5, 4, _BR_DOMAINS),
        "global": ("S&P 500 Nasdaq Federal Reserve US Treasury yields macro markets", 2, 4, _GLOBAL_DOMAINS),
        "cripto": ("Bitcoin Ethereum crypto market ETF flows regulation", 2, 4, _CRYPTO_DOMAINS),
    }

    tavily_needed = [
        axis for axis in ("brasil", "imobiliario", "global", "cripto")
        if axis == "imobiliario" or len(rss_items_by_axis[axis]) < 3
    ]

    tavily_items_by_axis: dict[str, list[NewsItem]] = {ax: [] for ax in tavily_specs}
    if resolved_key and tavily_needed:
        client = TavilyClient(api_key=resolved_key)
        with ThreadPoolExecutor(max_workers=len(tavily_needed)) as pool:
            t_futures = {
                axis: pool.submit(_search_tavily_axis, client, axis, *tavily_specs[axis])
                for axis in tavily_needed
            }
            for axis, future in t_futures.items():
                tavily_items_by_axis[axis] = future.result()
    elif not resolved_key and not any(rss_items_by_axis.values()):
        raise EnvironmentError("Nenhuma notícia obtida via RSS e TAVILY_API_KEY não está configurada.")

    final_items: list[NewsItem] = []
    seen_urls: set[str] = set()
    axis_prefixes = {"brasil": "BR", "imobiliario": "IM", "global": "GL", "cripto": "CR"}

    for axis in ("brasil", "imobiliario", "global", "cripto"):
        prefix = axis_prefixes[axis]
        combined = [*rss_items_by_axis[axis], *tavily_items_by_axis[axis]]
        idx = 1
        max_per_axis = 7 if axis == "brasil" else 5
        for item in combined:
            norm = normalize_url(item.url)
            if norm in seen_urls:
                continue
            seen_urls.add(norm)
            final_items.append(item.model_copy(update={"id": f"{prefix}{idx}"}))
            idx += 1
            if idx > max_per_axis:
                break

    bundle = FetchedNewsBundle(
        collected_at_brt=now_brt.strftime("%d/%m/%Y %H:%M"),
        items=final_items,
    )
    logger.info(
        f"Notícias V4 coletadas: {len(final_items)} itens "
        f"(RSS={sum(1 for i in final_items if i.origin == 'rss')}, "
        f"Tavily={sum(1 for i in final_items if i.origin == 'tavily')})."
    )
    return bundle
