"""Coleta determinística de mercado + cálculos proprietários (V4)."""

from __future__ import annotations

import logging
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Literal, Optional

import httpx
import pandas as pd
import yfinance as yf

from .calendar_br import BRT_TZ
from .schemas import (
    FocusExpectations,
    IndicatorData,
    MarketAnalytics,
    MarketRegime,
    MarketSnapshot,
    RelativeSeries,
    StockMover,
)

logger = logging.getLogger("newsletter")

_BCB_HEADERS = {
    "User-Agent": "TinocoNewsletter/4.0",
    "Accept": "application/json",
    "Cache-Control": "no-cache",
}
_YF_DOWNLOAD_LOCK = threading.Lock()

_BINANCE_URL = 'https://api.binance.com/api/v3/ticker/24hr?symbols=["BTCUSDT","ETHUSDT"]'
_COINGECKO_URL = (
    "https://api.coingecko.com/api/v3/simple/price"
    "?ids=bitcoin,ethereum&vs_currencies=usd&include_24hr_change=true"
)

# Lista verificada de blue chips B3 no Yahoo Finance (exclui tickers deslistados/404)
B3_BLUE_CHIPS = [
    "VALE3.SA",
    "PETR4.SA",
    "ITUB4.SA",
    "BBAS3.SA",
    "BBDC4.SA",
    "WEGE3.SA",
    "ABEV3.SA",
    "SUZB3.SA",
    "B3SA3.SA",
    "BPAC11.SA",
    "PRIO3.SA",
    "RENT3.SA",
    "RADL3.SA",
    "SBSP3.SA",
]


def fmt_br(val: float, decimals: int = 2) -> str:
    """Formata número no padrão brasileiro (ponto para milhar, vírgula decimal)."""
    if decimals == 0:
        rounded = round(val)
        return f"{rounded:,}".replace(",", ".")
    formatted = f"{val:,.{decimals}f}"
    return formatted.replace(",", "_").replace(".", ",").replace("_", ".")


def fmt_pct(val: float) -> str:
    """Formata variação percentual no padrão PT-BR com exatamente um símbolo '%'."""
    if abs(val) < 0.005:
        return "0,00%"
    sign = "+" if val > 0 else "-"
    return f"{sign}{fmt_br(abs(val), decimals=2)}%"


def fmt_bps(val: float) -> str:
    """Formata variação em basis points (bps) para yields de renda fixa."""
    rounded = round(val)
    if rounded == 0:
        return "0 bps"
    sign = "+" if rounded > 0 else "-"
    return f"{sign}{abs(rounded)} bps"


def direction_from_delta(val: Optional[float], eps: float = 1e-6) -> Literal["up", "down", "flat"]:
    """Retorna a direção ('up', 'down', 'flat') a partir de uma variação numérica."""
    if val is None or abs(val) <= eps:
        return "flat"
    return "up" if val > 0 else "down"


def parse_bcb_latest_entry(
    entries: list[dict],
    ref_today: Optional[date] = None,
) -> Optional[tuple[float, str]]:
    """Extrai o valor numérico e a data mais recente <= ref_today de uma resposta BCB SGS."""
    if not entries:
        return None
    if ref_today is None:
        ref_today = datetime.now(BRT_TZ).date()

    valid_rows: list[tuple[date, float, str]] = []
    for row in entries:
        raw_date = str(row.get("data", "")).strip()
        raw_val = str(row.get("valor", "")).strip().replace(",", ".")
        if not raw_date or not raw_val:
            continue
        try:
            dt = datetime.strptime(raw_date, "%d/%m/%Y").date()
            val = float(raw_val)
        except ValueError:
            continue
        if dt <= ref_today and not math.isnan(val):
            valid_rows.append((dt, val, raw_date))

    if not valid_rows:
        return None

    valid_rows.sort(key=lambda item: item[0])
    _, latest_val, latest_date_str = valid_rows[-1]
    return latest_val, latest_date_str


def parse_bcb_focus_payload(
    rows: list[dict],
    year_current: str,
    year_next: str,
) -> FocusExpectations:
    """Extrai as medianas mais recentes do Boletim Focus para ano corrente e seguinte."""
    if not rows:
        return FocusExpectations(year_current=year_current, year_next=year_next)

    # Ordena da data mais recente para a mais antiga para garantir a mediana vigente
    sorted_rows = sorted(rows, key=lambda r: str(r.get("Data", "")), reverse=True)
    picked: dict[tuple[str, str], float] = {}
    latest_ref_date = ""

    for row in sorted_rows:
        ind = str(row.get("Indicador", "")).strip()
        ref_year = str(row.get("DataReferencia", "")).strip()
        if ind not in ("IPCA", "Selic", "PIB Total", "Câmbio"):
            continue
        if ref_year not in (year_current, year_next):
            continue
        key = (ind, ref_year)
        if key in picked:
            continue
        try:
            mediana = float(row["Mediana"])
        except (KeyError, TypeError, ValueError):
            continue
        if not math.isnan(mediana):
            picked[key] = mediana
            if not latest_ref_date and row.get("Data"):
                latest_ref_date = str(row["Data"])

    ref_br = latest_ref_date
    if latest_ref_date and "-" in latest_ref_date:
        try:
            ref_br = datetime.strptime(latest_ref_date[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
        except ValueError:
            pass

    return FocusExpectations(
        reference_date=ref_br,
        year_current=year_current,
        year_next=year_next,
        ipca_current=picked.get(("IPCA", year_current)),
        ipca_next=picked.get(("IPCA", year_next)),
        selic_current=picked.get(("Selic", year_current)),
        selic_next=picked.get(("Selic", year_next)),
        pib_current=picked.get(("PIB Total", year_current)),
        pib_next=picked.get(("PIB Total", year_next)),
        cambio_current=picked.get(("Câmbio", year_current)),
        cambio_next=picked.get(("Câmbio", year_next)),
        available=bool(picked),
    )


def fetch_bcb_focus(
    ref_today: Optional[date] = None,
    client: Optional[httpx.Client] = None,
) -> FocusExpectations:
    """Consulta expectativas anuais do Boletim Focus via API Olinda do BCB."""
    if ref_today is None:
        ref_today = datetime.now(BRT_TZ).date()

    yr = str(ref_today.year)
    nxt = str(ref_today.year + 1)
    url = (
        "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/"
        f"ExpectativasMercadoAnuais?$filter=baseCalculo%20eq%200%20and%20"
        f"(DataReferencia%20eq%20%27{yr}%27%20or%20DataReferencia%20eq%20%27{nxt}%27)"
        "&$orderby=Data%20desc&$top=80&$format=json"
    )

    own_client = client is None
    if own_client:
        client = httpx.Client(timeout=12.0, headers=_BCB_HEADERS)

    assert client is not None
    try:
        resp = client.get(url)
        resp.raise_for_status()
        rows = resp.json().get("value") or []
        return parse_bcb_focus_payload(rows, year_current=yr, year_next=nxt)
    except Exception as exc:
        logger.warning(f"Falha ao buscar Boletim Focus BCB: {exc}")
        return FocusExpectations(year_current=yr, year_next=nxt)
    finally:
        if own_client:
            client.close()


def _fetch_bcb_series(
    client: httpx.Client,
    series_code: int,
    symbol: str,
    label: str,
    lookback_days: int,
    value_formatter,
    ref_today: date,
) -> IndicatorData:
    """Consulta uma série do BCB SGS usando janela explícita dataInicial..dataFinal."""
    ini = (ref_today - timedelta(days=lookback_days)).strftime("%d/%m/%Y")
    fim = ref_today.strftime("%d/%m/%Y")
    url = (
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{series_code}/dados"
        f"?formato=json&dataInicial={ini}&dataFinal={fim}"
    )
    try:
        resp = client.get(url, headers=_BCB_HEADERS)
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, list):
            raise ValueError(f"Resposta inesperada do BCB SGS {series_code}")
        parsed = parse_bcb_latest_entry(payload, ref_today=ref_today)
        if not parsed:
            raise ValueError(f"Sem dados válidos até {fim} na série {series_code}")
        val, ref_date = parsed
        return IndicatorData(
            symbol=symbol,
            label=label,
            value=val,
            formatted_value=value_formatter(val),
            formatted_change="",
            direction="flat",
            reference_date=ref_date,
            source="Banco Central (SGS)",
            available=True,
        )
    except Exception as exc:
        logger.warning(f"Falha ao buscar BCB SGS {series_code} ({label}): {exc}")
        return IndicatorData(symbol=symbol, label=label, source="Banco Central (SGS)")


def _fetch_yfinance_indicator(
    symbol: str,
    label: str,
    decimals: int,
    prefix: str = "",
    suffix: str = "",
    is_yield_bps: bool = False,
) -> IndicatorData:
    """Busca fechamento recente e variação diária via Yahoo Finance."""
    try:
        hist = yf.Ticker(symbol).history(period="7d")
        if hist is None or hist.empty or "Close" not in hist:
            raise ValueError(f"Sem histórico para {symbol}")
        closes = hist["Close"].dropna()
        if closes.empty:
            raise ValueError(f"Série Close vazia para {symbol}")

        last_val = float(closes.iloc[-1])
        if math.isnan(last_val):
            raise ValueError(f"Último valor NaN para {symbol}")

        prev_val = float(closes.iloc[-2]) if len(closes) >= 2 else None
        ref_idx = closes.index[-1]
        ref_date = ref_idx.strftime("%d/%m/%Y") if hasattr(ref_idx, "strftime") else str(ref_idx)[:10]

        change_pct: Optional[float] = None
        change_bps: Optional[float] = None
        formatted_change = ""
        direction: Literal["up", "down", "flat"] = "flat"

        if prev_val is not None and not math.isnan(prev_val) and prev_val != 0:
            if is_yield_bps:
                change_bps = (last_val - prev_val) * 100.0
                change_pct = ((last_val - prev_val) / prev_val) * 100.0
                formatted_change = fmt_bps(change_bps)
                direction = direction_from_delta(change_bps, eps=0.49)
            else:
                change_pct = ((last_val - prev_val) / prev_val) * 100.0
                formatted_change = fmt_pct(change_pct)
                direction = direction_from_delta(change_pct, eps=0.0049)

        formatted_value = f"{prefix}{fmt_br(last_val, decimals=decimals)}{suffix}"
        return IndicatorData(
            symbol=symbol,
            label=label,
            value=last_val,
            change_pct=change_pct,
            change_bps=change_bps,
            formatted_value=formatted_value,
            formatted_change=formatted_change,
            direction=direction,
            reference_date=ref_date,
            source="Yahoo Finance",
            available=True,
        )
    except Exception as exc:
        logger.warning(f"Falha ao buscar Yahoo Finance {symbol} ({label}): {exc}")
        return IndicatorData(symbol=symbol, label=label, source="Yahoo Finance")


def _extract_movers_from_closes(closes: pd.DataFrame) -> tuple[list[StockMover], list[StockMover]]:
    """Extrai Top 3 altas e Top 3 baixas B3 a partir de uma matriz Close do Yahoo."""
    movers: list[StockMover] = []
    for sym in B3_BLUE_CHIPS:
        if sym not in closes:
            continue
        series = closes[sym].dropna()
        if len(series) < 2:
            continue
        last_p = float(series.iloc[-1])
        prev_p = float(series.iloc[-2])
        if prev_p == 0 or math.isnan(last_p) or math.isnan(prev_p):
            continue
        chg = ((last_p - prev_p) / prev_p) * 100.0
        movers.append(
            StockMover(
                ticker=sym.replace(".SA", ""),
                price=last_p,
                formatted_price=f"R$ {fmt_br(last_p, 2)}",
                change_pct=chg,
                formatted_change=fmt_pct(chg),
                direction=direction_from_delta(chg, eps=0.0049),
            )
        )

    if len(movers) < 4:
        return [], []

    movers.sort(key=lambda m: m.change_pct, reverse=True)
    top_gainers = movers[:3]
    gainer_tickers = {m.ticker for m in top_gainers}
    losers_pool = [m for m in reversed(movers) if m.ticker not in gainer_tickers]
    top_losers = losers_pool[:3]
    return top_gainers, top_losers


def _extract_series_from_closes(closes: pd.DataFrame) -> Optional[RelativeSeries]:
    """Extrai série normalizada (% acumulada) dos últimos 6 pregões."""
    for col in ("^BVSP", "^GSPC", "BRL=X"):
        if col not in closes:
            return None

    aligned = closes[["^BVSP", "^GSPC", "BRL=X"]].ffill().dropna()
    if len(aligned) < 4:
        return None

    window = aligned.tail(6)
    base_ibov = float(window["^BVSP"].iloc[0])
    base_sp = float(window["^GSPC"].iloc[0])
    base_usd = float(window["BRL=X"].iloc[0])
    if min(base_ibov, base_sp, base_usd) <= 0:
        return None

    dates = [idx.strftime("%d/%m") if hasattr(idx, "strftime") else str(idx)[5:10] for idx in window.index]
    ibov_pct = [round(((float(v) / base_ibov) - 1.0) * 100.0, 2) for v in window["^BVSP"]]
    sp500_pct = [round(((float(v) / base_sp) - 1.0) * 100.0, 2) for v in window["^GSPC"]]
    dolar_pct = [round(((float(v) / base_usd) - 1.0) * 100.0, 2) for v in window["BRL=X"]]

    return RelativeSeries(
        dates=dates,
        ibov_pct=ibov_pct,
        sp500_pct=sp500_pct,
        dolar_pct=dolar_pct,
    )


def fetch_batch_movers_and_series() -> tuple[list[StockMover], list[StockMover], Optional[RelativeSeries]]:
    """Busca movers B3 e série relativa em uma única chamada protegida de `yf.download`."""
    try:
        symbols = [*B3_BLUE_CHIPS, "^BVSP", "^GSPC", "BRL=X"]
        with _YF_DOWNLOAD_LOCK:
            df = yf.download(symbols, period="14d", progress=False, auto_adjust=True, threads=False)
        if df is None or df.empty:
            return [], [], None
        closes = df["Close"] if isinstance(df.columns, pd.MultiIndex) else df
        top_gainers, top_losers = _extract_movers_from_closes(closes)
        rel_series = _extract_series_from_closes(closes)
        return top_gainers, top_losers, rel_series
    except Exception as exc:
        logger.warning(f"Falha no lote Yahoo (movers + série relativa): {exc}")
        return [], [], None


def fetch_b3_movers() -> tuple[list[StockMover], list[StockMover]]:
    """Busca em lote blue chips da B3 e retorna Top 3 altas e Top 3 baixas do último pregão."""
    try:
        with _YF_DOWNLOAD_LOCK:
            df = yf.download(B3_BLUE_CHIPS, period="7d", progress=False, auto_adjust=True, threads=False)
        if df is None or df.empty:
            return [], []
        closes = df["Close"] if isinstance(df.columns, pd.MultiIndex) else df
        return _extract_movers_from_closes(closes)
    except Exception as exc:
        logger.warning(f"Falha ao buscar movers B3: {exc}")
        return [], []


def fetch_relative_series() -> Optional[RelativeSeries]:
    """Busca série normalizada dos últimos 6 pregões (Ibov x S&P 500 x Dólar)."""
    try:
        with _YF_DOWNLOAD_LOCK:
            df = yf.download(["^BVSP", "^GSPC", "BRL=X"], period="14d", progress=False, auto_adjust=True, threads=False)
        if df is None or df.empty:
            return None
        closes = df["Close"] if isinstance(df.columns, pd.MultiIndex) else df
        return _extract_series_from_closes(closes)
    except Exception as exc:
        logger.warning(f"Falha ao construir série relativa 5d: {exc}")
        return None


def fetch_crypto_indicators(client: Optional[httpx.Client] = None) -> tuple[IndicatorData, IndicatorData]:
    """
    Coleta BTC e ETH em USD com variação 24h.

    Tenta Binance primeiro; se houver erro/bloqueio regional (ex: HTTP 451), usa CoinGecko.
    """
    own_client = client is None
    if own_client:
        client = httpx.Client(timeout=10.0, headers={"User-Agent": "TinocoNewsletter/4.0"})

    assert client is not None
    ref_brt = datetime.now(BRT_TZ).strftime("%d/%m/%Y %H:%M")

    try:
        try:
            resp = client.get(_BINANCE_URL)
            resp.raise_for_status()
            rows = resp.json()
            if not isinstance(rows, list) or len(rows) < 2:
                raise ValueError("Payload Binance incompleto")
            by_sym = {row["symbol"]: row for row in rows if "symbol" in row}
            if "BTCUSDT" not in by_sym or "ETHUSDT" not in by_sym:
                raise ValueError("BTCUSDT/ETHUSDT ausentes na resposta Binance")

            def _from_binance(sym: str, label: str) -> IndicatorData:
                row = by_sym[sym]
                price = float(row["lastPrice"])
                chg = float(row["priceChangePercent"])
                return IndicatorData(
                    symbol=sym,
                    label=label,
                    value=price,
                    change_pct=chg,
                    formatted_value=f"US$ {fmt_br(price, decimals=0)}",
                    formatted_change=fmt_pct(chg),
                    direction=direction_from_delta(chg, eps=0.0049),
                    reference_date=ref_brt,
                    source="Binance",
                    available=True,
                )

            return _from_binance("BTCUSDT", "Bitcoin"), _from_binance("ETHUSDT", "Ethereum")
        except Exception as binance_exc:
            logger.warning(f"Binance indisponível ({binance_exc}); tentando CoinGecko...")

        try:
            resp = client.get(_COINGECKO_URL)
            resp.raise_for_status()
            data = resp.json()

            def _from_coingecko(coin_id: str, sym: str, label: str) -> IndicatorData:
                coin = data.get(coin_id, {})
                price = float(coin["usd"])
                chg = float(coin["usd_24h_change"])
                return IndicatorData(
                    symbol=sym,
                    label=label,
                    value=price,
                    change_pct=chg,
                    formatted_value=f"US$ {fmt_br(price, decimals=0)}",
                    formatted_change=fmt_pct(chg),
                    direction=direction_from_delta(chg, eps=0.0049),
                    reference_date=ref_brt,
                    source="CoinGecko",
                    available=True,
                )

            return (
                _from_coingecko("bitcoin", "BTCUSDT", "Bitcoin"),
                _from_coingecko("ethereum", "ETHUSDT", "Ethereum"),
            )
        except Exception as cg_exc:
            logger.warning(f"CoinGecko também falhou: {cg_exc}")
            return (
                IndicatorData(symbol="BTCUSDT", label="Bitcoin", source="Cripto API"),
                IndicatorData(symbol="ETHUSDT", label="Ethereum", source="Cripto API"),
            )
    finally:
        if own_client:
            client.close()


def _fetch_bcb_bundle(ref_today: date) -> tuple[dict[str, IndicatorData], FocusExpectations]:
    """Busca as 4 séries SGS + Boletim Focus Olinda em uma única sessão HTTP."""
    with httpx.Client(timeout=12.0, headers=_BCB_HEADERS) as client:
        sgs = {
            "selic": _fetch_bcb_series(
                client, 432, "SGS:432", "Selic", 45,
                lambda v: f"{fmt_br(v, 2)}% a.a.", ref_today,
            ),
            "cdi": _fetch_bcb_series(
                client, 4389, "SGS:4389", "CDI", 30,
                lambda v: f"{fmt_br(v, 2)}% a.a.", ref_today,
            ),
            "ipca_12m": _fetch_bcb_series(
                client, 13522, "SGS:13522", "IPCA 12m", 120,
                lambda v: f"{fmt_br(v, 2)}%", ref_today,
            ),
            "ptax": _fetch_bcb_series(
                client, 1, "SGS:1", "PTAX", 15,
                lambda v: f"R$ {fmt_br(v, 4)}", ref_today,
            ),
        }
        focus = fetch_bcb_focus(ref_today=ref_today, client=client)
        return sgs, focus


def compute_market_analytics(snapshot: MarketSnapshot) -> MarketAnalytics:
    """Calcula métricas proprietárias cruzando taxas BR, EUA, Focus e série de 5 pregões."""
    insights: list[str] = []

    base_rate = snapshot.selic.value if snapshot.selic.available else snapshot.cdi.value
    real_ex_post: Optional[float] = None
    if base_rate is not None and snapshot.ipca_12m.available and snapshot.ipca_12m.value is not None:
        real_ex_post = round((((1.0 + base_rate / 100.0) / (1.0 + snapshot.ipca_12m.value / 100.0)) - 1.0) * 100.0, 2)
        insights.append(
            f"Juro real ex-post (Selic {fmt_br(base_rate, 2)}% descontada pelo IPCA 12m de {fmt_br(snapshot.ipca_12m.value, 2)}%): "
            f"{fmt_br(real_ex_post, 2)}% a.a."
        )

    real_ex_ante: Optional[float] = None
    if base_rate is not None and snapshot.focus.available and snapshot.focus.ipca_current is not None:
        f_ipca = snapshot.focus.ipca_current
        real_ex_ante = round((((1.0 + base_rate / 100.0) / (1.0 + f_ipca / 100.0)) - 1.0) * 100.0, 2)
        insights.append(
            f"Juro real ex-ante (vs. IPCA Focus {snapshot.focus.year_current} de {fmt_br(f_ipca, 2)}%): "
            f"{fmt_br(real_ex_ante, 2)}% a.a."
        )

    br_us_spread_pp: Optional[float] = None
    if base_rate is not None and snapshot.ust10y.available and snapshot.ust10y.value is not None:
        br_us_spread_pp = round(base_rate - snapshot.ust10y.value, 2)
        insights.append(
            f"Diferencial nominal Brasil-EUA (Selic {fmt_br(base_rate, 2)}% vs. US 10Y {fmt_br(snapshot.ust10y.value, 2)}%): "
            f"{fmt_br(br_us_spread_pp, 2)} p.p."
        )

    usd_vs_focus_pct: Optional[float] = None
    if (
        snapshot.dolar.available
        and snapshot.dolar.value is not None
        and snapshot.focus.available
        and snapshot.focus.cambio_current
    ):
        cambio_proj = snapshot.focus.cambio_current
        usd_vs_focus_pct = round(((snapshot.dolar.value - cambio_proj) / cambio_proj) * 100.0, 2)
        rel_label = "acima" if usd_vs_focus_pct >= 0 else "abaixo"
        insights.append(
            f"Dólar spot (R$ {fmt_br(snapshot.dolar.value, 2)}) negocia {fmt_br(abs(usd_vs_focus_pct), 2)}% "
            f"{rel_label} da mediana Focus {snapshot.focus.year_current} (R$ {fmt_br(cambio_proj, 2)})."
        )

    ibov_5d: Optional[float] = None
    sp500_5d: Optional[float] = None
    dolar_5d: Optional[float] = None
    if snapshot.chart_series and snapshot.chart_series.dates:
        ibov_5d = snapshot.chart_series.ibov_pct[-1]
        sp500_5d = snapshot.chart_series.sp500_pct[-1]
        dolar_5d = snapshot.chart_series.dolar_pct[-1]
        insights.append(
            f"Janela recente ({snapshot.chart_series.dates[0]} a {snapshot.chart_series.dates[-1]}): "
            f"Ibovespa {fmt_pct(ibov_5d)} | S&P 500 {fmt_pct(sp500_5d)} | Dólar {fmt_pct(dolar_5d)}."
        )

    return MarketAnalytics(
        real_rate_ex_post=real_ex_post,
        real_rate_ex_ante=real_ex_ante,
        br_us_spread_pp=br_us_spread_pp,
        usd_vs_focus_pct=usd_vs_focus_pct,
        ibov_5d_pct=ibov_5d,
        sp500_5d_pct=sp500_5d,
        dolar_5d_pct=dolar_5d,
        insights=insights,
    )


def compute_market_regime(snapshot: MarketSnapshot) -> MarketRegime:
    """Calcula o termômetro objetivo Risk-On / Neutro / Risk-Off com justificativa factual."""
    score = 0
    positives: list[str] = []
    negatives: list[str] = []

    def _add_signal(ind: IndicatorData, positive_on_up: bool, tag: str) -> None:
        nonlocal score
        if not ind.available or ind.direction == "flat":
            return
        is_good = (ind.direction == "up") if positive_on_up else (ind.direction == "down")
        text = f"{tag} ({ind.formatted_change})" if ind.formatted_change else tag
        if is_good:
            score += 1
            positives.append(text)
        else:
            score -= 1
            negatives.append(text)

    _add_signal(snapshot.sp500, True, "S&P 500")
    _add_signal(snapshot.ibov, True, "Ibovespa")
    _add_signal(snapshot.dolar, False, "Dólar")
    _add_signal(snapshot.dxy, False, "DXY")
    _add_signal(snapshot.ust10y, False, "US 10Y")
    _add_signal(snapshot.btc, True, "Bitcoin")

    if score >= 2:
        label: Literal["RISK-ON", "NEUTRO", "RISK-OFF"] = "RISK-ON"
        rationale = (
            f"Apetite a risco favorável apoiado por {', '.join(positives[:3])}."
            if positives
            else "Maioria dos ativos de risco fechou no positivo."
        )
    elif score <= -2:
        label = "RISK-OFF"
        rationale = (
            f"Aversão a risco predominante com pressão em {', '.join(negatives[:3])}."
            if negatives
            else "Ativos de risco operaram sob postura defensiva."
        )
    else:
        label = "NEUTRO"
        pos_str = ", ".join(positives[:2]) if positives else "sem vetores positivos claros"
        neg_str = ", ".join(negatives[:2]) if negatives else "sem pressão relevante"
        rationale = f"Sessão mista: suporte em {pos_str} contrabalançado por {neg_str}."

    return MarketRegime(label=label, score=score, rationale=rationale)


def collect_market_snapshot() -> MarketSnapshot:
    """Coleta em paralelo todos os indicadores reais, Focus, movers B3 e análises."""
    now_brt = datetime.now(BRT_TZ)
    ref_today = now_brt.date()

    with ThreadPoolExecutor(max_workers=12) as pool:
        f_bcb = pool.submit(_fetch_bcb_bundle, ref_today)
        f_crypto = pool.submit(fetch_crypto_indicators)
        f_ibov = pool.submit(_fetch_yfinance_indicator, "^BVSP", "Ibovespa", 0)
        f_dolar = pool.submit(_fetch_yfinance_indicator, "BRL=X", "Dólar", 2, prefix="R$ ")
        f_sp500 = pool.submit(_fetch_yfinance_indicator, "^GSPC", "S&P 500", 0)
        f_nasdaq = pool.submit(_fetch_yfinance_indicator, "^IXIC", "Nasdaq", 0)
        f_dxy = pool.submit(_fetch_yfinance_indicator, "DX-Y.NYB", "DXY", 2)
        f_ust10y = pool.submit(
            _fetch_yfinance_indicator, "^TNX", "US 10Y", 2, suffix="%", is_yield_bps=True
        )
        f_sp_fut = pool.submit(_fetch_yfinance_indicator, "ES=F", "S&P 500 Fut", 0)
        f_nq_fut = pool.submit(_fetch_yfinance_indicator, "NQ=F", "Nasdaq Fut", 0)
        f_brent = pool.submit(_fetch_yfinance_indicator, "BZ=F", "Brent", 2, prefix="US$ ")
        f_gold = pool.submit(_fetch_yfinance_indicator, "GC=F", "Ouro", 0, prefix="US$ ")
        f_ifix = pool.submit(_fetch_yfinance_indicator, "XFIX11.SA", "IFIX (XFIX11)", 2, prefix="R$ ")
        f_batch = pool.submit(fetch_batch_movers_and_series)

        bcb_data, focus = f_bcb.result()
        btc, eth = f_crypto.result()
        ibov = f_ibov.result()
        dolar = f_dolar.result()
        sp500 = f_sp500.result()
        nasdaq = f_nasdaq.result()
        dxy = f_dxy.result()
        ust10y = f_ust10y.result()
        sp500_fut = f_sp_fut.result()
        nasdaq_fut = f_nq_fut.result()
        brent = f_brent.result()
        gold = f_gold.result()
        ifix = f_ifix.result()
        top_gainers, top_losers, chart_series = f_batch.result()

    if not dolar.available and bcb_data["ptax"].available and bcb_data["ptax"].value is not None:
        ptax = bcb_data["ptax"]
        dolar = IndicatorData(
            symbol="SGS:1",
            label="Dólar (PTAX)",
            value=ptax.value,
            formatted_value=f"R$ {fmt_br(ptax.value, 2)}",
            formatted_change="",
            direction="flat",
            reference_date=ptax.reference_date,
            source="Banco Central (PTAX)",
            available=True,
        )

    snapshot = MarketSnapshot(
        collected_at_brt=now_brt.strftime("%d/%m/%Y %H:%M"),
        ibov=ibov,
        dolar=dolar,
        cdi=bcb_data["cdi"],
        ipca_12m=bcb_data["ipca_12m"],
        selic=bcb_data["selic"],
        ptax=bcb_data["ptax"],
        sp500=sp500,
        nasdaq=nasdaq,
        dxy=dxy,
        ust10y=ust10y,
        btc=btc,
        eth=eth,
        sp500_fut=sp500_fut,
        nasdaq_fut=nasdaq_fut,
        brent=brent,
        gold=gold,
        ifix=ifix,
        top_gainers=top_gainers,
        top_losers=top_losers,
        focus=focus,
        chart_series=chart_series,
    )
    snapshot.regime = compute_market_regime(snapshot)
    snapshot.analytics = compute_market_analytics(snapshot)

    logger.info(
        f"Snapshot V4 coletado ({snapshot.available_panel_count()}/6 painel | "
        f"Regime={snapshot.regime.label} | Focus={'sim' if focus.available else 'não'} | "
        f"Movers={len(top_gainers)}+{len(top_losers)})."
    )
    return snapshot
