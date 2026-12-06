"""Testes automatizados determinísticos da Newsletter Tinoco.io V4."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from newsletter_core.calendar_br import is_b3_business_day
from newsletter_core.charts import generate_performance_chart
from newsletter_core.economic_calendar import fetch_ibge_releases
from newsletter_core.editor import (
    QualityGateError,
    audit_numeric_consistency,
    build_llm_candidates,
    generate_editorial,
    load_previous_edition_summary,
    run_quality_gate,
    safe_parse_editorial_json,
    verify_and_sanitize_editorial,
)
from newsletter_core.mailer import EmailSender
from newsletter_core.market_data import (
    compute_market_analytics,
    compute_market_regime,
    direction_from_delta,
    fetch_crypto_indicators,
    fmt_bps,
    fmt_br,
    fmt_pct,
    parse_bcb_focus_payload,
    parse_bcb_latest_entry,
)
from newsletter_core.news_fetcher import is_valid_market_news, parse_rss_feed
from newsletter_core.schemas import (
    AgendaEvent,
    EconomicAgenda,
    EditionRecord,
    EditorialNewsItem,
    FetchedNewsBundle,
    FocusExpectations,
    IndicatorData,
    MarketSnapshot,
    NewsItem,
    NewsletterEditorial,
    RelativeSeries,
    StockMover,
    estimate_reading_time,
)
from newsletter_core.subscribers import SubscriberStore
from newsletter_core.telegram_sender import TelegramSender
from server.app import create_app
from templates import render_newsletter_html, render_newsletter_text


# ---------------------------------------------------------------------------
# Helpers de fixtures
# ---------------------------------------------------------------------------

def _make_market(available_all: bool = True) -> MarketSnapshot:
    snap = MarketSnapshot(
        collected_at_brt="04/12/2026 07:30",
        dolar=IndicatorData(
            symbol="BRL=X", label="Dólar", value=5.66, change_pct=-0.56,
            formatted_value="R$ 5,66", formatted_change="-0,56%", direction="down",
            reference_date="04/12/2026", source="Yahoo Finance", available=available_all,
        ),
        ibov=IndicatorData(
            symbol="^BVSP", label="Ibovespa", value=170285.0, change_pct=1.80,
            formatted_value="170.285", formatted_change="+1,80%", direction="up",
            reference_date="04/12/2026", source="Yahoo Finance", available=available_all,
        ),
        cdi=IndicatorData(
            symbol="SGS:4389", label="CDI", value=13.65,
            formatted_value="13,65% a.a.", formatted_change="", direction="flat",
            reference_date="03/12/2026", source="Banco Central (SGS)", available=available_all,
        ),
        ipca_12m=IndicatorData(
            symbol="SGS:13522", label="IPCA 12m", value=4.63,
            formatted_value="4,63%", formatted_change="", direction="flat",
            reference_date="01/10/2026", source="Banco Central (SGS)", available=available_all,
        ),
        selic=IndicatorData(
            symbol="SGS:432", label="Selic", value=13.75,
            formatted_value="13,75% a.a.", formatted_change="", direction="flat",
            reference_date="04/12/2026", source="Banco Central (SGS)", available=available_all,
        ),
        sp500=IndicatorData(
            symbol="^GSPC", label="S&P 500", value=7297.0, change_pct=-1.47,
            formatted_value="7.297", formatted_change="-1,47%", direction="down",
            reference_date="04/12/2026", source="Yahoo Finance", available=available_all,
        ),
        nasdaq=IndicatorData(
            symbol="^IXIC", label="Nasdaq", value=24187.0, change_pct=-2.37,
            formatted_value="24.187", formatted_change="-2,37%", direction="down",
            reference_date="04/12/2026", source="Yahoo Finance", available=available_all,
        ),
        dxy=IndicatorData(
            symbol="DX-Y.NYB", label="DXY", value=104.90, change_pct=0.13,
            formatted_value="104,90", formatted_change="+0,13%", direction="up",
            reference_date="04/12/2026", source="Yahoo Finance", available=available_all,
        ),
        ust10y=IndicatorData(
            symbol="^TNX", label="US 10Y", value=5.02, change_bps=-5.4,
            formatted_value="5,02%", formatted_change="-5 bps", direction="down",
            reference_date="04/12/2026", source="Yahoo Finance", available=available_all,
        ),
        btc=IndicatorData(
            symbol="BTCUSDT", label="Bitcoin", value=43346.0, change_pct=3.15,
            formatted_value="US$ 43.346", formatted_change="+3,15%", direction="up",
            reference_date="04/12/2026 07:30", source="Binance", available=available_all,
        ),
        eth=IndicatorData(
            symbol="ETHUSDT", label="Ethereum", value=1317.0, change_pct=-1.20,
            formatted_value="US$ 1.317", formatted_change="-1,20%", direction="down",
            reference_date="04/12/2026 07:30", source="Binance", available=available_all,
        ),
        sp500_fut=IndicatorData(
            symbol="ES=F", label="S&P 500 Fut", value=7305.0, change_pct=0.25,
            formatted_value="7.305", formatted_change="+0,25%", direction="up",
            reference_date="04/12/2026", source="Yahoo Finance", available=available_all,
        ),
        brent=IndicatorData(
            symbol="BZ=F", label="Brent", value=91.63, change_pct=-1.41,
            formatted_value="US$ 91,63", formatted_change="-1,41%", direction="down",
            reference_date="04/12/2026", source="Yahoo Finance", available=available_all,
        ),
        gold=IndicatorData(
            symbol="GC=F", label="Ouro", value=3783.0, change_pct=0.33,
            formatted_value="US$ 3.783", formatted_change="+0,33%", direction="up",
            reference_date="04/12/2026", source="Yahoo Finance", available=available_all,
        ),
        ifix=IndicatorData(
            symbol="XFIX11.SA", label="IFIX (XFIX11)", value=12.67, change_pct=-0.08,
            formatted_value="R$ 12,67", formatted_change="-0,08%", direction="down",
            reference_date="04/12/2026", source="Yahoo Finance", available=available_all,
        ),
        top_gainers=[
            StockMover(ticker="ABEV3", price=16.24, formatted_price="R$ 16,24", change_pct=1.69, formatted_change="+1,69%", direction="up"),
            StockMover(ticker="WEGE3", price=49.59, formatted_price="R$ 49,59", change_pct=1.31, formatted_change="+1,31%", direction="up"),
            StockMover(ticker="VALE3", price=58.40, formatted_price="R$ 58,40", change_pct=1.13, formatted_change="+1,13%", direction="up"),
        ],
        top_losers=[
            StockMover(ticker="PRIO3", price=60.00, formatted_price="R$ 60,00", change_pct=-2.49, formatted_change="-2,49%", direction="down"),
            StockMover(ticker="B3SA3", price=15.56, formatted_price="R$ 15,56", change_pct=-2.26, formatted_change="-2,26%", direction="down"),
            StockMover(ticker="BBAS3", price=15.33, formatted_price="R$ 15,33", change_pct=-1.92, formatted_change="-1,92%", direction="down"),
        ],
        focus=FocusExpectations(
            reference_date="27/11/2026", year_current="2026", year_next="2027",
            ipca_current=5.17, ipca_next=5.19, selic_current=13.75, selic_next=13.00,
            pib_current=1.70, pib_next=0.90, cambio_current=5.60, cambio_next=5.50,
            available=available_all,
        ),
        chart_series=RelativeSeries(
            dates=["28/11", "01/12", "02/12", "03/12", "04/12"],
            ibov_pct=[0.0, 0.5, 1.1, 1.4, 1.8],
            sp500_pct=[0.0, -0.3, -0.8, -1.1, -1.5],
            dolar_pct=[0.0, 0.1, -0.2, -0.4, -0.6],
        ),
    )
    if available_all:
        snap.regime = compute_market_regime(snap)
        snap.analytics = compute_market_analytics(snap)
    return snap


def _make_news_bundle() -> FetchedNewsBundle:
    return FetchedNewsBundle(
        collected_at_brt="04/12/2026 07:30",
        items=[
            NewsItem(
                id="BR1",
                axis="brasil",
                title="Mercado aposta em corte de 0,5 p.p. na Selic pelo Copom em março",
                url="https://valor.globo.com/financas/noticia/corte-selic-copom.ghtml",
                domain="valor.globo.com",
                snippet="Termômetro do Copom aponta expectativa majoritária de redução de 0,5 ponto na taxa básica.",
            ),
            NewsItem(
                id="BR2",
                axis="brasil",
                title="Ibovespa avança 1,80% com fluxo estrangeiro em bancos e commodities",
                url="https://www.infomoney.com.br/mercados/ibovespa-avanca-fluxo-estrangeiro/",
                domain="infomoney.com.br",
                snippet="Entrada de capital externo sustenta ganhos no índice aos 170 mil pontos.",
            ),
            NewsItem(
                id="IM1",
                axis="imobiliario",
                title="Veja os 10 fundos imobiliários mais recomendados para investir",
                url="https://valorinveste.globo.com/produtos/fundos-imobiliarios/top-10-fiis.ghtml",
                domain="valorinveste.globo.com",
                snippet="Carteiras recomendadas reforçam exposição a fundos de recebíveis atrelados ao CDI.",
            ),
        ],
    )


def _make_editorial() -> NewsletterEditorial:
    return NewsletterEditorial(
        assunto="Ibov a 170 mil com fluxo externo e dólar em R$ 5,66",
        saudacao="Ibovespa fechou em 170.285 pontos com fluxo estrangeiro sustentando a alta.",
        resumo_rapido=[
            "Ibovespa subiu 1,80% com forte entrada de capital externo em bancos e exportadoras.",
            "Dólar recuou 0,56% para R$ 5,66 com diferencial de juros favorável ao real.",
            "Treasury de 10 anos caiu 5 bps para 5,02% enquanto S&P 500 cedeu 1,47%.",
        ],
        resumo_ibov=(
            "A Bolsa brasileira avançou 1,80% impulsionada por alocação estrangeira em blue chips como ABEV3 e WEGE3. "
            "Para o investidor local, a leitura mostra apetite externo seletivo mesmo com juros altos."
        ),
        noticias_brasil=[
            EditorialNewsItem(
                categoria="MACRO",
                titulo="Mercado aposta em corte de 0,5 p.p. na Selic pelo Copom",
                resumo="Curva futura precifica início do ciclo de afrouxamento diante de desaceleração marginal.",
                por_que_importa="Reduz gradualmente o prêmio na ponta curta da curva DI.",
                fonte="valor.globo.com",
                url="https://valor.globo.com/financas/noticia/corte-selic-copom.ghtml",
            ),
            EditorialNewsItem(
                categoria="B3",
                titulo="Ibovespa avança com fluxo estrangeiro em bancos e commodities",
                resumo="Capital externo manteve suporte aos papéis de maior liquidez do índice.",
                por_que_importa="Fluxo externo segue definindo o ritmo do índice aos 170 mil pontos.",
                fonte="infomoney.com.br",
                url="https://www.infomoney.com.br/mercados/ibovespa-avanca-fluxo-estrangeiro/",
            ),
        ],
        conteudo_economia=(
            "O dólar fechou em R$ 5,66 com queda de 0,56%, apoiado pelo CDI em 13,65% a.a. e Selic em 13,75% a.a. "
            "Enquanto o IPCA em 12 meses segue em 4,63%, o juro real preserva a atratividade do carrego."
        ),
        mundo_resumo=(
            "Nos EUA, S&P 500 caiu 1,47% e Nasdaq recuou 2,37%, mesmo com recuo de 5 bps na Treasury de 10 anos. "
            "Brent recuou 1,41% e Ouro subiu 0,33%."
        ),
        cripto_resumo=(
            "Bitcoin subiu 3,15% a US$ 43.346, descolando parcialmente da fraqueza do Nasdaq. "
            "Fluxo institucional pontual sustentou a recuperação no curto prazo."
        ),
        conteudo_imobiliario=(
            "Com CDI a 13,65% a.a. e XFIX11 em R$ 12,67, FIIs de papel mantêm distribuição sólida no curto prazo. "
            "Fundos de tijolo continuam dependentes de fechamento mais firme na curva longa."
        ),
        agenda_do_dia=[
            "[BR] 08/12 09:00 BRT — Pesquisa Mensal de Comércio (IBGE)",
            "[BR] 10/12 09:00 BRT — Pesquisa Mensal de Serviços (IBGE)",
        ],
        radar_rapido=[
            "Selic em 13,75% a.a. mantém retorno real elevado no pós-fixado.",
            "DXY avançou 0,13% para 104,90 pontos no exterior.",
        ],
        pontos_de_atencao=[
            "Evite concentração excessiva em títulos prefixados longos sem prêmio fiscal claro.",
            "Monitore resultados trimestrais das empresas ligadas ao consumo doméstico.",
        ],
        o_que_isso_muda=(
            "Mantenha liquidez remunerada no CDI e seja seletivo em bolsa, priorizando empresas com caixa forte."
        ),
    )


# ---------------------------------------------------------------------------
# 1. Calendário B3
# ---------------------------------------------------------------------------

def test_calendar_br_business_days_and_holidays():
    assert is_b3_business_day(date(2026, 2, 11))[0] is True
    assert is_b3_business_day(date(2026, 12, 4))[0] is True

    ok_sat, reason_sat = is_b3_business_day(date(2026, 12, 5))
    assert ok_sat is False and "Sábado" in reason_sat
    ok_sun, reason_sun = is_b3_business_day(date(2026, 12, 6))
    assert ok_sun is False and "Domingo" in reason_sun

    assert is_b3_business_day(date(2026, 2, 16))[0] is False
    assert is_b3_business_day(date(2026, 2, 17))[0] is False
    assert is_b3_business_day(date(2026, 4, 3))[0] is False
    assert is_b3_business_day(date(2026, 6, 4))[0] is False

    assert is_b3_business_day(date(2026, 11, 20))[0] is False
    assert is_b3_business_day(date(2026, 12, 25))[0] is False
    assert is_b3_business_day(date(2026, 12, 31))[0] is False


# ---------------------------------------------------------------------------
# 2. Formatação, BCB Focus, Analytics, Regime e APIs de Mercado
# ---------------------------------------------------------------------------

def test_market_formatting_no_double_percent():
    assert fmt_br(170285, decimals=0) == "170.285"
    assert fmt_br(5.6585, decimals=2) == "5,66"
    assert fmt_pct(1.26) == "+1,26%"
    assert fmt_pct(-0.24) == "-0,24%"
    assert fmt_pct(0.001) == "0,00%"
    assert "%%" not in fmt_pct(-0.31)
    assert fmt_bps(-5.4) == "-5 bps"
    assert fmt_bps(4.2) == "+4 bps"
    assert direction_from_delta(1.0) == "up"
    assert direction_from_delta(-0.5) == "down"
    assert direction_from_delta(0.0) == "flat"


def test_parse_bcb_filters_future_scheduled_dates():
    entries = [
        {"data": "03/12/2026", "valor": "13.75"},
        {"data": "05/12/2026", "valor": "13.75"},
        {"data": "09/12/2026", "valor": "13.25"},
    ]
    parsed = parse_bcb_latest_entry(entries, ref_today=date(2026, 12, 5))
    assert parsed == (13.75, "05/12/2026")


def test_parse_bcb_focus_and_analytics_and_regime():
    rows = [
        {"Indicador": "IPCA", "Data": "2026-11-20", "DataReferencia": "2026", "Mediana": 5.05},
        {"Indicador": "IPCA", "Data": "2026-11-27", "DataReferencia": "2026", "Mediana": 5.1715},
        {"Indicador": "Selic", "Data": "2026-11-27", "DataReferencia": "2026", "Mediana": 13.75},
        {"Indicador": "PIB Total", "Data": "2026-11-27", "DataReferencia": "2026", "Mediana": 1.6952},
        {"Indicador": "Câmbio", "Data": "2026-11-27", "DataReferencia": "2026", "Mediana": 5.60},
        {"Indicador": "IPCA", "Data": "2026-11-27", "DataReferencia": "2027", "Mediana": 5.1885},
        {"Indicador": "Selic", "Data": "2026-11-27", "DataReferencia": "2027", "Mediana": 13.00},
    ]
    focus = parse_bcb_focus_payload(rows, year_current="2026", year_next="2027")
    assert focus.available is True
    assert focus.reference_date == "27/11/2026"
    assert focus.ipca_current == pytest.approx(5.1715)
    assert focus.selic_next == pytest.approx(13.0)

    snap = _make_market()
    analytics = compute_market_analytics(snap)
    # (1.1375 / 1.0463 - 1) * 100 = 8.72%
    assert analytics.real_rate_ex_post == pytest.approx(8.72, abs=0.05)
    # (1.1375 / 1.0517 - 1) * 100 = 8.16%
    assert analytics.real_rate_ex_ante == pytest.approx(8.16, abs=0.05)
    assert analytics.br_us_spread_pp == pytest.approx(8.73, abs=0.02)
    assert analytics.usd_vs_focus_pct == pytest.approx(1.07, abs=0.05)
    assert len(analytics.insights) >= 4

    # _make_market tem Ibov up (+1), Dolar down (+1), US10Y down (+1), BTC up (+1), S&P down (-1), DXY up (-1) => +2 => RISK-ON
    assert snap.regime.label == "RISK-ON"

    # Forçar cenário RISK-OFF
    risk_off_snap = snap.model_copy(
        update={
            "ibov": snap.ibov.model_copy(update={"direction": "down", "formatted_change": "-2,10%"}),
            "dolar": snap.dolar.model_copy(update={"direction": "up", "formatted_change": "+2,00%"}),
            "btc": snap.btc.model_copy(update={"direction": "down", "formatted_change": "-5,00%"}),
        }
    )
    assert compute_market_regime(risk_off_snap).label == "RISK-OFF"


def test_crypto_fallback_binance_451_to_coingecko():
    def handler(request: httpx.Request) -> httpx.Response:
        if "binance.com" in str(request.url):
            return httpx.Response(451, json={"msg": "Restricted location"})
        if "coingecko.com" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "bitcoin": {"usd": 95123.4, "usd_24h_change": 2.345},
                    "ethereum": {"usd": 3420.8, "usd_24h_change": -1.125},
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        btc, eth = fetch_crypto_indicators(client=client)

    assert btc.available is True
    assert btc.source == "CoinGecko"
    assert btc.formatted_value == "US$ 95.123"
    assert btc.formatted_change == "+2,35%"
    assert btc.direction == "up"
    assert eth.available is True
    assert eth.formatted_value == "US$ 3.421"
    assert eth.direction == "down"


# ---------------------------------------------------------------------------
# 3. RSS Híbrido, Filtro Anti-Ruído e Calendário IBGE
# ---------------------------------------------------------------------------

def test_rss_parser_and_noise_filter():
    assert is_valid_market_news("Ibovespa Hoje", "Resumo", "https://valorinveste.globo.com/cotacoes/ibovespa") is False
    assert is_valid_market_news("Ao vivo B3", "Resumo", "https://www.infomoney.com.br/mercados/ao-vivo/") is False
    assert is_valid_market_news(
        "Execução de condenado por ataque reacende debate",
        "Caso ocorreu nos EUA após processo judicial.",
        "https://www.infomoney.com.br/mundo/caso-judicial",
        strict_finance_filter=True,
    ) is False

    now_utc = datetime(2026, 12, 5, 18, 0, tzinfo=timezone.utc)
    rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <item>
          <title>Copom sinaliza cautela com inflacao de servicos</title>
          <link>https://www.infomoney.com.br/mercados/copom-sinaliza-cautela/</link>
          <description>&lt;p&gt;Diretoria avalia juros e Selic para a proxima reuniao.&lt;/p&gt;</description>
          <pubDate>Sat, 05 Dec 2026 14:00:00 +0000</pubDate>
        </item>
        <item>
          <title>Ibovespa Hoje - Cotacoes</title>
          <link>https://valorinveste.globo.com/cotacoes/ibovespa</link>
          <description>Pagina de cotacoes</description>
          <pubDate>Sat, 05 Dec 2026 14:00:00 +0000</pubDate>
        </item>
        <item>
          <title>Execucao de condenado em caso criminal antigo</title>
          <link>https://www.infomoney.com.br/mundo/caso-criminal</link>
          <description>Ocorrencia policial e tramites judiciais no estado do Texas.</description>
          <pubDate>Sat, 05 Dec 2026 14:00:00 +0000</pubDate>
        </item>
        <item>
          <title>Noticia muito antiga de Selic</title>
          <link>https://www.infomoney.com.br/mercados/selic-antiga/</link>
          <description>Taxa Selic antiga.</description>
          <pubDate>Tue, 01 Dec 2026 10:00:00 +0000</pubDate>
        </item>
      </channel>
    </rss>"""

    items = parse_rss_feed(
        rss_xml,
        axis="brasil",
        source_domain="infomoney.com.br",
        max_age_hours=36,
        now_utc=now_utc,
        strict_finance_filter=True,
    )
    assert len(items) == 1
    assert "Copom" in items[0].title
    assert "<p>" not in items[0].snippet

    atom_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>Fed monitors Treasury yields before December meeting</title>
        <link rel="alternate" href="https://www.cnbc.com/fed-treasury-yields" />
        <summary>US rates and inflation expectations remain key.</summary>
        <updated>2026-12-05T15:30:00Z</updated>
      </entry>
    </feed>"""
    atom_items = parse_rss_feed(
        atom_xml,
        axis="global",
        source_domain="cnbc.com",
        max_age_hours=36,
        now_utc=now_utc,
    )
    assert len(atom_items) == 1
    assert atom_items[0].url == "https://www.cnbc.com/fed-treasury-yields"


def test_ibge_calendar_converts_utc_to_brt_and_filters_census():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "titulo": "Censo Demográfico 2022: Localidades",
                        "produtos": "Censo Demográfico",
                        "data_divulgacao": "07/12/2026 13:00:00",
                    },
                    {
                        "titulo": "Pesquisa Mensal de Serviços",
                        "produtos": "Pesquisa Mensal de Serviços",
                        "data_divulgacao": "10/12/2026 12:00:00",
                    },
                    {
                        "titulo": "Índice Nacional de Preços ao Consumidor Amplo - IPCA",
                        "produtos": "IPCA",
                        "data_divulgacao": "11/12/2026 12:00:00",
                    },
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        events = fetch_ibge_releases(ref_date=date(2026, 12, 5), client=client)

    assert len(events) == 2
    assert all("Censo" not in e.event for e in events)
    assert events[0].when_brt == "10/12 09:00 BRT"
    assert events[1].impact == "ALTO"


# ---------------------------------------------------------------------------
# 4. Schemas, JSON seguro, Anti-Alucinação Semântica, Fallback LLM e Quality Gate
# ---------------------------------------------------------------------------

def test_schema_strips_html_and_rejects_placeholders():
    editorial = _make_editorial()
    payload = editorial.model_dump()
    payload["saudacao"] = "<b>Ibovespa fechou</b> em <i>170.285</i> pontos hoje."
    cleaned = NewsletterEditorial.model_validate(payload)
    assert "<b>" not in cleaned.saudacao
    assert cleaned.saudacao == "Ibovespa fechou em 170.285 pontos hoje."

    bad_payload = editorial.model_dump()
    bad_payload["mundo_resumo"] = "Em atualização. Aguarde os dados do mercado global hoje."
    with pytest.raises(ValidationError):
        NewsletterEditorial.model_validate(bad_payload)


def test_safe_parse_editorial_json_preserves_curly_quotes():
    editorial = _make_editorial()
    data = editorial.model_dump()
    data["resumo_rapido"][0] = "Ibovespa bate recorde com o “efeito Suzano” sustentando as exportadoras."
    raw_fenced = f"Aqui está o JSON:\n```json\n{json.dumps(data, ensure_ascii=False)}\n```"

    parsed = safe_parse_editorial_json(raw_fenced)
    assert "“efeito Suzano”" in parsed.resumo_rapido[0]


def test_verify_urls_catches_in_bundle_semantic_swap_and_numeric_audit():
    bundle = _make_news_bundle()
    editorial = _make_editorial()
    market = _make_market()

    # Caso 1: notícia de Selic recebeu a URL VÁLIDA de FIIs (que também estava no bundle!)
    # Caso 2: notícia inventada com URL fora do bundle sem match
    swapped_news = [
        EditorialNewsItem(
            categoria="MACRO",
            titulo="Mercado aposta em corte de 0,5 p.p. na Selic pelo Copom em março",
            resumo="Termômetro do Copom reforça expectativa de redução na taxa básica.",
            fonte="valorinveste.globo.com",
            url="https://valorinveste.globo.com/produtos/fundos-imobiliarios/top-10-fiis.ghtml",
        ),
        EditorialNewsItem(
            categoria="B3",
            titulo="Ibovespa avança 1,80% com fluxo estrangeiro em bancos",
            resumo="Entrada de capital externo sustenta ganhos no índice.",
            fonte="infomoney.com.br",
            url="https://www.infomoney.com.br/mercados/ibovespa-avanca-fluxo-estrangeiro/",
        ),
        EditorialNewsItem(
            categoria="CORP",
            titulo="Empresa fictícia anuncia fusão bilionária inexistente",
            resumo="Notícia completamente inventada pelo modelo sem lastro na pesquisa.",
            fonte="sitefalso.com",
            url="https://sitefalso.com/noticia-inventada-123",
        ),
    ]
    bad_editorial = editorial.model_copy(
        update={
            "noticias_brasil": swapped_news,
            "conteudo_economia": "Com dólar a R$ 4,90 e Selic em 10,50%, o câmbio recuou forte.",
        }
    )

    sanitized, warnings = verify_and_sanitize_editorial(bad_editorial, bundle, market=market)

    assert len(sanitized.noticias_brasil) == 2
    assert sanitized.noticias_brasil[0].url == "https://valor.globo.com/financas/noticia/corte-selic-copom.ghtml"
    assert sanitized.noticias_brasil[1].url == "https://www.infomoney.com.br/mercados/ibovespa-avanca-fluxo-estrangeiro/"
    assert any("Troca semântica detectada" in w for w in warnings)
    assert any("descartada" in w for w in warnings)
    assert any("Divergência numérica de Dólar" in w for w in warnings)
    assert any("Divergência numérica de Selic" in w for w in warnings)

    # Confirmar auditoria limpa sem falsos positivos nos valores corretos (incluindo Focus)
    assert audit_numeric_consistency(editorial, market) == []


def test_llm_fallback_chain_recovers_on_second_provider(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPEN_ROUTER_API", "or-test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "oa-test-key")

    candidates = build_llm_candidates("openrouter:modelo-1,openai:gpt-4o-mini")
    assert [c[0] for c in candidates] == ["openrouter:modelo-1", "openai:gpt-4o-mini"]

    market = _make_market()
    bundle = _make_news_bundle()
    expected_editorial = _make_editorial()

    calls: list[str] = []

    def fake_generate(self, market, news_bundle, agenda=None, previous_summary="", max_attempts=3):
        calls.append(self.model.id)
        if len(calls) == 1:
            raise RuntimeError("401 Provider error no modelo 1")
        return expected_editorial

    monkeypatch.setenv("MODEL_FALLBACKS", "openrouter:modelo-1,openai:gpt-4o-mini")
    with patch("newsletter_core.editor.EditorialGenerator.generate", new=fake_generate):
        ed, _ = generate_editorial(
            market=market,
            news_bundle=bundle,
            editions_dir=tmp_path,
            today_iso="2026-12-05",
            mock_llm=False,
        )

    assert calls == ["modelo-1", "gpt-4o-mini"]
    assert ed.assunto == expected_editorial.assunto


def test_quality_gate_blocks_insufficient_panel_or_unverified_news():
    bundle = _make_news_bundle()
    editorial = _make_editorial()

    empty_market = _make_market(available_all=False)
    with pytest.raises(QualityGateError) as exc_info:
        run_quality_gate(empty_market, editorial, bundle)
    assert any("Painel" in r for r in exc_info.value.reasons)

    good_market = _make_market(available_all=True)
    one_news = editorial.model_copy(update={"noticias_brasil": editorial.noticias_brasil[:1]})
    with pytest.raises(QualityGateError) as exc_news:
        run_quality_gate(good_market, one_news, bundle)
    assert any("Menos de 2 notícias" in r for r in exc_news.value.reasons)


def test_load_previous_edition_summary(tmp_path: Path):
    market = _make_market()
    editorial = _make_editorial()
    record = EditionRecord(
        date_iso="2026-12-03",
        date_br="03/12/2026",
        generated_at_brt="03/12/2026 07:30",
        reading_time="3 min",
        subject="Tinoco.io | Mercado Hoje: 03/12/2026",
        market=market,
        editorial=editorial,
        sent=True,
    )
    (tmp_path / "2026-12-03.json").write_text(record.model_dump_json(), encoding="utf-8")

    summary = load_previous_edition_summary(tmp_path, "2026-12-04")
    assert "03/12/2026" in summary
    assert "170.285" in summary
    assert "corte de 0,5 p.p. na Selic" in summary
    assert load_previous_edition_summary(tmp_path, "2026-12-03") == ""


# ---------------------------------------------------------------------------
# 5. Gráfico Matplotlib + Templates V4
# ---------------------------------------------------------------------------

def test_generate_performance_chart_creates_valid_png(tmp_path: Path):
    snap = _make_market()
    out_path = tmp_path / "chart.png"
    res = generate_performance_chart(snap.chart_series, out_path)
    assert res == out_path
    assert out_path.exists()
    data = out_path.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(data) > 5000


def test_template_v4_html_and_text_rendering():
    market = _make_market()
    editorial = _make_editorial()
    xss_editorial = editorial.model_copy(
        update={"mundo_resumo": "S&P 500 caiu 1,47% e testou <script>alert(1)</script> suporte técnico."}
    )
    edition = EditionRecord(
        date_iso="2026-12-04",
        date_br="04/12/2026",
        generated_at_brt="04/12/2026 07:30",
        reading_time=estimate_reading_time(xss_editorial),
        subject="Tinoco.io | Ibov a 170 mil com fluxo externo",
        market=market,
        editorial=xss_editorial,
        web_url="https://tinoco.io/edicoes/2026-12-04",
    )

    html_out = render_newsletter_html(
        edition,
        logo_src="https://tinoco.io/logo.png",
        chart_src="cid:tinoco-chart",
        unsubscribe_url="https://tinoco.io/unsubscribe/tok123",
    )
    assert "Preheader oculto" in html_out
    assert "PAINEL &amp; TERM&Ocirc;METRO" in html_out
    assert "RISK-ON" in html_out
    assert "ABEV3" in html_out and "PRIO3" in html_out
    assert "S&amp;P 500 Fut" in html_out and "Brent" in html_out and "IFIX (XFIX11)" in html_out
    assert "Juro Real:" in html_out and "Focus 2026:" in html_out
    assert 'src="cid:tinoco-chart"' in html_out
    assert "AGENDA ECON&Ocirc;MICA" in html_out
    assert "Por que importa:" in html_out
    assert "Ler no navegador" in html_out
    assert "https://tinoco.io/unsubscribe/tok123" in html_out
    assert "#059669" in html_out
    assert "#dc2626" in html_out
    assert "%%" not in html_out
    assert "{{" not in html_out
    assert 'href="#"' not in html_out
    assert "<script>alert(1)</script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out

    # Fallback tipográfico
    html_typo = render_newsletter_html(edition, logo_src="")
    assert 'alt="Tinoco.io' not in html_typo
    assert "Tinoco.io" in html_typo

    # Texto puro completo
    text = render_newsletter_text(edition, unsubscribe_url="https://tinoco.io/unsubscribe/tok123")
    for section in (
        "EM 30 SEGUNDOS", "PAINEL & TERMÔMETRO", "Maiores Altas (B3)",
        "DESTAQUES BRASIL", "Por que importa:", "MACRO", "MUNDO",
        "CRIPTO", "IMOBILIÁRIO", "AGENDA ECONÔMICA", "RADAR RÁPIDO",
        "PONTOS DE ATENÇÃO", "O QUE ISSO MUDA?", "https://tinoco.io/unsubscribe/tok123",
    ):
        assert section in text


# ---------------------------------------------------------------------------
# 6. SQLite Assinantes, FastAPI Web Archive, Telegram & Mailer RFC 8058
# ---------------------------------------------------------------------------

def test_subscriber_store_lifecycle_and_delivery_log(tmp_path: Path):
    store = SubscriberStore(tmp_path / "tinoco.db")
    assert store.seed_from_env(["seed1@exemplo.com", "invalid-email", "seed2@exemplo.com"]) == 2
    # Seed não repete quando já existem assinantes
    assert store.seed_from_env(["seed3@exemplo.com"]) == 0

    created, tok_new, _ = store.add_subscriber("novo@exemplo.com", name="Luis")
    assert created is True
    dup, tok_dup, _ = store.add_subscriber("novo@exemplo.com")
    assert dup is False and tok_dup == tok_new

    active_emails = [s["email"] for s in store.list_active()]
    assert active_emails == ["seed1@exemplo.com", "seed2@exemplo.com", "novo@exemplo.com"]

    removed = store.unsubscribe_by_token(tok_new)
    assert removed == "novo@exemplo.com"
    assert len(store.list_active()) == 2

    # Reativação
    reactivated, _, _ = store.add_subscriber("novo@exemplo.com")
    assert reactivated is True
    assert len(store.list_active()) == 3

    store.log_delivery("2026-12-05", "email", 3, "sent", "ok")
    stats = store.stats()
    assert stats["active_subscribers"] == 3
    assert stats["last_delivery"]["channel"] == "email"


def test_fastapi_server_routes(tmp_path: Path, monkeypatch):
    editions_dir = tmp_path / "edicoes"
    editions_dir.mkdir()
    db_path = tmp_path / "data" / "tinoco.db"
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir()
    (assets_dir / "logo-header.png").write_bytes(b"\x89PNG\r\n\x1a\nlogo")

    edition = EditionRecord(
        date_iso="2026-12-04",
        date_br="04/12/2026",
        generated_at_brt="04/12/2026 07:30",
        reading_time="3 min",
        subject="Tinoco.io | Mercado Hoje",
        market=_make_market(),
        editorial=_make_editorial(),
        sent=True,
    )
    (editions_dir / "2026-12-04.json").write_text(edition.model_dump_json(), encoding="utf-8")
    (editions_dir / "2026-12-04.html").write_text(
        "<html><body><img src='cid:tinoco-chart'><h1>Edicao Web</h1></body></html>",
        encoding="utf-8",
    )
    (editions_dir / "2026-12-04_chart.png").write_bytes(b"\x89PNG\r\n\x1a\nchart")

    monkeypatch.setenv("ADMIN_API_KEY", "segredo-admin-123")
    app = create_app(editions_dir=editions_dir, db_path=db_path, assets_dir=assets_dir)
    client = TestClient(app)

    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["latest_edition"] == "2026-12-04"

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "Tinoco.io" in r_home.text and "/edicoes/2026-12-04" in r_home.text

    r_sub_json = client.post("/subscribe", json={"email": "leitor@exemplo.com", "name": "Leitor"})
    assert r_sub_json.status_code == 201
    token = r_sub_json.json()["unsubscribe_token"]

    r_sub_form = client.post(
        "/subscribe",
        content="email=form@exemplo.com&name=Form",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert r_sub_form.status_code == 200

    assert client.get("/health").json()["active_subscribers"] == 2

    # Edição web e gráfico
    r_ed = client.get("/edicoes/2026-12-04")
    assert r_ed.status_code == 200
    assert "/edicoes/2026-12-04/chart.png" in r_ed.text
    assert client.get("/edicoes/2026-12-04/chart.png").headers["content-type"] == "image/png"
    assert client.get("/edicoes").status_code == 200
    assert client.get("/edicoes/invalid-path").status_code == 404

    # RFC 8058 POST one-click unsubscribe + GET unsubscribe
    assert client.post(f"/unsubscribe/{token}").status_code == 200
    assert client.get("/health").json()["active_subscribers"] == 1
    assert client.get(f"/unsubscribe/{token}").status_code == 200

    # Admin stats protegido
    assert client.get("/admin/stats").status_code == 401
    r_admin = client.get("/admin/stats", headers={"X-Admin-Key": "segredo-admin-123"})
    assert r_admin.status_code == 200
    assert r_admin.json()["editions_count"] == 1


def test_telegram_sender_and_mailer_rfc8058(tmp_path: Path):
    chart_file = tmp_path / "chart.png"
    chart_file.write_bytes(b"\x89PNG\r\n\x1a\nchart")
    logo_file = tmp_path / "logo.png"
    logo_file.write_bytes(b"\x89PNG\r\n\x1a\nlogo")

    edition = EditionRecord(
        date_iso="2026-12-04",
        date_br="04/12/2026",
        generated_at_brt="04/12/2026 07:30",
        reading_time="3 min",
        subject="Tinoco.io | Teste Telegram",
        market=_make_market(),
        editorial=_make_editorial(),
        web_url="https://tinoco.io/edicoes/2026-12-04",
    )

    msg_tg = TelegramSender.format_edition_message(edition)
    assert "Tinoco.io | Mercado sem ruído" in msg_tg
    assert "RISK-ON" in msg_tg
    assert "https://tinoco.io/edicoes/2026-12-04" in msg_tg

    called_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called_paths.append(request.url.path)
        return httpx.Response(200, json={"ok": True})

    tg = TelegramSender(bot_token="123:ABC", chat_id="-100999", enabled=True)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        ok = tg.send_edition(edition, chart_path=chart_file, client=client)
    assert ok is True
    assert any("sendPhoto" in p for p in called_paths)
    assert any("sendMessage" in p for p in called_paths)

    # Mailer com múltiplos CIDs + List-Unsubscribe por destinatário
    sender_ind = EmailSender(
        provider="smtp",
        send_mode="individual",
        email_address="bot@tinoco.io",
        email_password="secret",
        admin_email="admin@tinoco.io",
    )

    per_rec = {
        "a@exemplo.com": ("<p>HTML A</p>", "TXT A", "https://tinoco.io/unsubscribe/tokA"),
        "b@exemplo.com": ("<p>HTML B</p>", "TXT B", "https://tinoco.io/unsubscribe/tokB"),
    }

    with patch("newsletter_core.mailer.smtplib.SMTP") as mock_smtp_cls:
        smtp_ctx = mock_smtp_cls.return_value.__enter__.return_value
        sender_ind.send_newsletter(
            recipients=["a@exemplo.com", "b@exemplo.com"],
            subject="Tinoco.io V4",
            html_content="<p>Default</p>",
            text_content="Default",
            cid_attachments={"tinoco-logo": logo_file, "tinoco-chart": chart_file},
            per_recipient_content=per_rec,
        )
        assert smtp_ctx.send_message.call_count == 2
        msg1 = smtp_ctx.send_message.call_args_list[0].args[0]
        msg2 = smtp_ctx.send_message.call_args_list[1].args[0]
        assert msg1["List-Unsubscribe"] == "<https://tinoco.io/unsubscribe/tokA>"
        assert msg1["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
        assert msg2["List-Unsubscribe"] == "<https://tinoco.io/unsubscribe/tokB>"
        cids = [part.get("Content-ID") for part in msg1.walk() if part.get("Content-ID")]
        assert "<tinoco-logo>" in cids and "<tinoco-chart>" in cids

    # Payload Resend com List-Unsubscribe
    payload = EmailSender.build_resend_payload(
        from_addr="Tinoco.io <news@tinoco.io>",
        to_addr="user@exemplo.com",
        subject="Edição",
        html_content="<b>Oi</b>",
        text_content="Oi",
        unsubscribe_url="https://tinoco.io/unsubscribe/tokX",
    )
    assert payload["headers"]["List-Unsubscribe"] == "<https://tinoco.io/unsubscribe/tokX>"
    assert payload["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
