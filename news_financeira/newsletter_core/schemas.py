"""Modelos Pydantic v2 para dados de mercado, agenda, notícias, análises e conteúdo editorial (V4)."""

from __future__ import annotations

import math
import re
from typing import Literal, Optional
from urllib.parse import urlparse, urlunparse

from pydantic import BaseModel, Field, field_validator

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_FORBIDDEN_PLACEHOLDERS = (
    "em atualização",
    "dado não disponível",
    "n/d",
    "{{",
    "}}",
)


def clean_plain_text(value: str) -> str:
    """Remove eventuais tags HTML e normaliza espaços em branco."""
    cleaned = _HTML_TAG_RE.sub("", value)
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    return cleaned


def validate_no_placeholders(value: str) -> str:
    """Rejeita textos vazios ou preenchidos com placeholders genéricos."""
    lower = value.lower()
    for token in _FORBIDDEN_PLACEHOLDERS:
        if token in lower:
            raise ValueError(f"Texto contém placeholder inválido: '{token}'")
    return value


def normalize_url(url: str) -> str:
    """Normaliza URL para comparação consistente (esquema/host em minúsculas, sem trailing slash)."""
    raw = url.strip()
    parsed = urlparse(raw)
    if not parsed.scheme or not parsed.netloc:
        return raw
    path = parsed.path.rstrip("/") or ""
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            parsed.params,
            parsed.query,
            "",
        )
    )


class IndicatorData(BaseModel):
    """Indicador financeiro ou macroeconômico coletado de API determinística."""

    symbol: str
    label: str
    value: Optional[float] = None
    change_pct: Optional[float] = None
    change_bps: Optional[float] = None
    formatted_value: str = "N/D"
    formatted_change: str = ""
    direction: Literal["up", "down", "flat"] = "flat"
    reference_date: str = ""
    source: str = ""
    available: bool = False


class StockMover(BaseModel):
    """Destaque individual de alta ou baixa entre blue chips da B3."""

    ticker: str
    price: float
    formatted_price: str
    change_pct: float
    formatted_change: str
    direction: Literal["up", "down", "flat"]


class FocusExpectations(BaseModel):
    """Medianas mais recentes do Boletim Focus (BCB Olinda)."""

    reference_date: str = ""
    year_current: str = ""
    year_next: str = ""
    ipca_current: Optional[float] = None
    ipca_next: Optional[float] = None
    selic_current: Optional[float] = None
    selic_next: Optional[float] = None
    pib_current: Optional[float] = None
    pib_next: Optional[float] = None
    cambio_current: Optional[float] = None
    cambio_next: Optional[float] = None
    available: bool = False


class MarketRegime(BaseModel):
    """Termômetro objetivo de apetite a risco calculado sobre múltiplos ativos."""

    label: Literal["RISK-ON", "NEUTRO", "RISK-OFF"] = "NEUTRO"
    score: int = 0
    rationale: str = ""


class MarketAnalytics(BaseModel):
    """Métricas derivadas e análises proprietárias calculadas em Python."""

    real_rate_ex_post: Optional[float] = None
    real_rate_ex_ante: Optional[float] = None
    br_us_spread_pp: Optional[float] = None
    usd_vs_focus_pct: Optional[float] = None
    ibov_5d_pct: Optional[float] = None
    sp500_5d_pct: Optional[float] = None
    dolar_5d_pct: Optional[float] = None
    insights: list[str] = Field(default_factory=list)


class RelativeSeries(BaseModel):
    """Série normalizada (% acumulada desde a base) para gráfico de 5–6 pregões."""

    dates: list[str] = Field(default_factory=list)
    ibov_pct: list[float] = Field(default_factory=list)
    sp500_pct: list[float] = Field(default_factory=list)
    dolar_pct: list[float] = Field(default_factory=list)


class AgendaEvent(BaseModel):
    """Evento econômico da Agenda do Dia/Semana."""

    when_brt: str
    region: Literal["BR", "EUA", "GLOBAL"] = "BR"
    event: str
    impact: Literal["ALTO", "MÉDIO"] = "MÉDIO"
    source: str = ""


class EconomicAgenda(BaseModel):
    """Agenda macroeconômica consolidada (IBGE + fontes econômicas)."""

    collected_at_brt: str
    events: list[AgendaEvent] = Field(default_factory=list)

    def to_prompt_context(self) -> str:
        """Formata a agenda econômica para o prompt do Editor."""
        lines = [f"Agenda coletada em: {self.collected_at_brt} (BRT)"]
        if not self.events:
            lines.append("- Sem eventos macro de alto impacto retornados automaticamente hoje.")
            return "\n".join(lines)
        for ev in self.events[:6]:
            src = f" ({ev.source})" if ev.source else ""
            lines.append(f"- [{ev.region} | {ev.impact}] {ev.when_brt}: {ev.event}{src}")
        return "\n".join(lines)


class MarketSnapshot(BaseModel):
    """Retrato consolidado do mercado (Brasil + Global + Cripto + Pré-mercado + Análises)."""

    collected_at_brt: str
    ibov: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="^BVSP", label="Ibovespa"))
    dolar: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="BRL=X", label="Dólar"))
    cdi: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="SGS:4389", label="CDI"))
    ipca_12m: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="SGS:13522", label="IPCA 12m"))
    selic: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="SGS:432", label="Selic"))
    ptax: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="SGS:1", label="PTAX"))
    sp500: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="^GSPC", label="S&P 500"))
    nasdaq: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="^IXIC", label="Nasdaq"))
    dxy: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="DX-Y.NYB", label="DXY"))
    ust10y: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="^TNX", label="US 10Y"))
    btc: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="BTCUSDT", label="Bitcoin"))
    eth: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="ETHUSDT", label="Ethereum"))

    # Novos campos V4 (com defaults seguros para retrocompatibilidade com JSONs V3)
    sp500_fut: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="ES=F", label="S&P 500 Fut"))
    nasdaq_fut: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="NQ=F", label="Nasdaq Fut"))
    brent: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="BZ=F", label="Brent"))
    gold: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="GC=F", label="Ouro"))
    ifix: IndicatorData = Field(default_factory=lambda: IndicatorData(symbol="XFIX11.SA", label="IFIX (XFIX11)"))
    top_gainers: list[StockMover] = Field(default_factory=list)
    top_losers: list[StockMover] = Field(default_factory=list)
    focus: FocusExpectations = Field(default_factory=FocusExpectations)
    regime: MarketRegime = Field(default_factory=MarketRegime)
    analytics: MarketAnalytics = Field(default_factory=MarketAnalytics)
    chart_series: Optional[RelativeSeries] = None

    def panel_indicators(self) -> list[IndicatorData]:
        """Retorna os 6 indicadores principais exibidos no Painel do e-mail."""
        return [self.dolar, self.ibov, self.cdi, self.ipca_12m, self.sp500, self.btc]

    def available_panel_count(self) -> int:
        """Conta quantos dos 6 indicadores principais do Painel estão disponíveis."""
        return sum(1 for ind in self.panel_indicators() if ind.available)

    def all_indicators(self) -> list[IndicatorData]:
        """Retorna todos os indicadores monitorados."""
        return [
            self.ibov,
            self.dolar,
            self.cdi,
            self.ipca_12m,
            self.selic,
            self.ptax,
            self.sp500,
            self.nasdaq,
            self.dxy,
            self.ust10y,
            self.btc,
            self.eth,
            self.sp500_fut,
            self.nasdaq_fut,
            self.brent,
            self.gold,
            self.ifix,
        ]

    def to_prompt_context(self) -> str:
        """Formata o snapshot factual + análises proprietárias para injeção no prompt do Editor."""
        lines = [f"Coletado em: {self.collected_at_brt} (BRT)", ""]
        for label, group in [
            ("BRASIL", [self.ibov, self.dolar, self.ptax, self.selic, self.cdi, self.ipca_12m, self.ifix]),
            ("GLOBAL & PRÉ-MERCADO / COMMODITIES", [self.sp500, self.nasdaq, self.dxy, self.ust10y, self.sp500_fut, self.nasdaq_fut, self.brent, self.gold]),
            ("CRIPTO", [self.btc, self.eth]),
        ]:
            lines.append(f"[{label}]")
            for ind in group:
                if ind.available:
                    chg = f" ({ind.formatted_change})" if ind.formatted_change else ""
                    ref = f" | ref: {ind.reference_date}" if ind.reference_date else ""
                    src = f" | fonte: {ind.source}" if ind.source else ""
                    lines.append(f"- {ind.label}: {ind.formatted_value}{chg}{ref}{src}")
                else:
                    lines.append(f"- {ind.label}: indisponível")
            lines.append("")

        if self.top_gainers or self.top_losers:
            lines.append("[B3 — PRINCIPAIS MOVERS ENTRE BLUE CHIPS]")
            if self.top_gainers:
                gainers_txt = ", ".join(f"{m.ticker} ({m.formatted_change}, {m.formatted_price})" for m in self.top_gainers)
                lines.append(f"- Maiores altas: {gainers_txt}")
            if self.top_losers:
                losers_txt = ", ".join(f"{m.ticker} ({m.formatted_change}, {m.formatted_price})" for m in self.top_losers)
                lines.append(f"- Maiores baixas: {losers_txt}")
            lines.append("")

        if self.focus.available:
            f = self.focus
            lines.append(f"[BOLETIM FOCUS (BCB — ref. {f.reference_date})]")
            lines.append(
                f"- {f.year_current}: IPCA={f.ipca_current}% | Selic={f.selic_current}% | "
                f"PIB={f.pib_current}% | Câmbio=R$ {f.cambio_current}"
            )
            lines.append(
                f"- {f.year_next}: IPCA={f.ipca_next}% | Selic={f.selic_next}% | "
                f"PIB={f.pib_next}% | Câmbio=R$ {f.cambio_next}"
            )
            lines.append("")

        lines.append(f"[TERMÔMETRO DE REGIME: {self.regime.label} (score {self.regime.score})]")
        if self.regime.rationale:
            lines.append(f"- Leitura: {self.regime.rationale}")
        lines.append("")

        if self.analytics.insights:
            lines.append("[NOSSAS ANÁLISES CALCULADAS (USE PARA DAR CONTEXTO)]")
            for ins in self.analytics.insights:
                lines.append(f"- {ins}")
            lines.append("")

        return "\n".join(lines).strip()


class NewsItem(BaseModel):
    """Notícia bruta retornada por RSS ou pesquisa Tavily."""

    id: str
    axis: Literal["brasil", "imobiliario", "global", "cripto"]
    title: str
    url: str
    domain: str
    snippet: str
    published_date: str = ""
    origin: str = "rss"


class FetchedNewsBundle(BaseModel):
    """Conjunto de notícias coletadas e deduplicadas nos eixos editoriais."""

    collected_at_brt: str
    items: list[NewsItem] = Field(default_factory=list)

    def allowed_urls(self) -> dict[str, NewsItem]:
        """Mapeia URL normalizada -> NewsItem permitido para citação."""
        mapping: dict[str, NewsItem] = {}
        for item in self.items:
            norm = normalize_url(item.url)
            if norm not in mapping:
                mapping[norm] = item
        return mapping

    def by_axis(self, axis: Literal["brasil", "imobiliario", "global", "cripto"]) -> list[NewsItem]:
        """Filtra itens pelo eixo editorial."""
        return [item for item in self.items if item.axis == axis]

    def to_prompt_context(self) -> str:
        """Formata notícias por eixo com IDs e URLs exatas para o Editor."""
        labels = {
            "brasil": "BRASIL (B3 / Macro / Corporativo)",
            "imobiliario": "IMOBILIÁRIO & FIIs",
            "global": "GLOBAL (EUA / Europa / China / Juros)",
            "cripto": "CRIPTO (BTC / ETH / Regulação / Fluxo)",
        }
        lines = [f"Notícias coletadas em: {self.collected_at_brt} (BRT)", ""]
        for axis, heading in labels.items():
            axis_items = self.by_axis(axis)
            lines.append(f"[{heading}]")
            if not axis_items:
                lines.append("- Nenhuma notícia retornada para este eixo.")
            else:
                for item in axis_items:
                    pub = f" ({item.published_date})" if item.published_date else ""
                    lines.append(
                        f"- [{item.id}] {item.title} | Fonte: {item.domain} [{item.origin}]{pub}\n"
                        f"  URL EXATA: {item.url}\n"
                        f"  Resumo: {item.snippet}"
                    )
            lines.append("")
        return "\n".join(lines).strip()


class EditorialNewsItem(BaseModel):
    """Notícia estruturada para o bloco Destaques Brasil."""

    categoria: Literal["B3", "MACRO", "CORP", "FII", "GLOBAL", "CRIPTO"] = Field(
        default="B3", description="Tag curta do tema da notícia"
    )
    titulo: str = Field(min_length=5, max_length=150, description="Título direto sem clickbait")
    resumo: str = Field(min_length=15, max_length=320, description="Fato + causa ou implicação em até 2 frases")
    por_que_importa: str = Field(
        default="", max_length=220, description="Implicação prática em 1 frase conectando com nossos dados"
    )
    fonte: str = Field(min_length=2, max_length=60, description="Nome curto do veículo (ex: Valor, InfoMoney)")
    url: str = Field(min_length=8, max_length=500, description="URL literal copiada da lista fornecida")

    @field_validator("titulo", "resumo", "fonte")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        cleaned = clean_plain_text(value)
        return validate_no_placeholders(cleaned)

    @field_validator("por_que_importa")
    @classmethod
    def _clean_optional_text(cls, value: str) -> str:
        if not value or not value.strip():
            return ""
        cleaned = clean_plain_text(value)
        return validate_no_placeholders(cleaned)

    @field_validator("url")
    @classmethod
    def _clean_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("URL deve começar com http:// ou https://")
        return cleaned


class NewsletterEditorial(BaseModel):
    """Saída estruturada do Editor Tinoco.io V4 (sem HTML embutido)."""

    assunto: str = Field(
        default="Resumo do mercado hoje",
        min_length=10,
        max_length=72,
        description="Assunto curto e específico do e-mail (sem o prefixo Tinoco.io)",
    )
    saudacao: str = Field(min_length=15, max_length=240, description="Abertura curta e direta (1 frase, sem clichês)")
    resumo_rapido: list[str] = Field(min_length=3, max_length=3, description="Exatamente 3 bullets essenciais do dia")
    resumo_ibov: str = Field(min_length=40, max_length=750, description="Análise do pregão B3: causa -> efeito -> implicação")
    noticias_brasil: list[EditorialNewsItem] = Field(min_length=2, max_length=4, description="2 a 4 notícias principais do Brasil com URL literal")
    conteudo_economia: str = Field(min_length=40, max_length=750, description="Câmbio, juros, Focus, juro real e cenário macro Brasil")
    mundo_resumo: str = Field(min_length=40, max_length=750, description="Mercado global (S&P, Nasdaq, Futuros, DXY, Treasuries, commodities)")
    cripto_resumo: str = Field(min_length=30, max_length=650, description="BTC, ETH e narrativa cripto sem hype")
    conteudo_imobiliario: str = Field(min_length=30, max_length=650, description="IFIX/XFIX11, FIIs e contexto de juros")
    agenda_do_dia: list[str] = Field(default_factory=list, max_length=4, description="Até 4 eventos objetivos da Agenda do Dia/Semana")
    radar_rapido: list[str] = Field(min_length=2, max_length=4, description="2 a 4 fatos rápidos objetivos do mercado")
    pontos_de_atencao: list[str] = Field(min_length=2, max_length=3, description="2 a 3 pontos de atenção/posicionamento incluindo riscos")
    o_que_isso_muda: str = Field(min_length=40, max_length=700, description="Fechamento obrigatório: implicação prática na vida do investidor")

    @field_validator(
        "assunto",
        "saudacao",
        "resumo_ibov",
        "conteudo_economia",
        "mundo_resumo",
        "cripto_resumo",
        "conteudo_imobiliario",
        "o_que_isso_muda",
    )
    @classmethod
    def _clean_paragraph(cls, value: str) -> str:
        cleaned = clean_plain_text(value)
        return validate_no_placeholders(cleaned)

    @field_validator("resumo_rapido", "radar_rapido", "pontos_de_atencao", "agenda_do_dia")
    @classmethod
    def _clean_bullet_list(cls, items: list[str]) -> list[str]:
        cleaned_items: list[str] = []
        for item in items:
            cleaned = clean_plain_text(item).lstrip("•-* ").strip()
            if not cleaned:
                continue
            validate_no_placeholders(cleaned)
            if len(cleaned) < 8:
                raise ValueError("Item de lista muito curto (mínimo 8 caracteres)")
            cleaned_items.append(cleaned)
        return cleaned_items


class EditionRecord(BaseModel):
    """Registro completo persistido de uma edição gerada/enviada."""

    date_iso: str
    date_br: str
    generated_at_brt: str
    reading_time: str
    subject: str
    market: MarketSnapshot
    editorial: NewsletterEditorial
    agenda: Optional[EconomicAgenda] = None
    sources_used: list[str] = Field(default_factory=list)
    quality_warnings: list[str] = Field(default_factory=list)
    web_url: str = ""
    chart_path: str = ""
    sent: bool = False


def estimate_reading_time(editorial: NewsletterEditorial) -> str:
    """Estima o tempo de leitura (~190 palavras/minuto, mínimo 2 min)."""
    parts = [
        editorial.saudacao,
        *editorial.resumo_rapido,
        editorial.resumo_ibov,
        *[f"{n.titulo} {n.resumo} {n.por_que_importa}" for n in editorial.noticias_brasil],
        editorial.conteudo_economia,
        editorial.mundo_resumo,
        editorial.cripto_resumo,
        editorial.conteudo_imobiliario,
        *editorial.agenda_do_dia,
        *editorial.radar_rapido,
        *editorial.pontos_de_atencao,
        editorial.o_que_isso_muda,
    ]
    total_words = sum(len(part.split()) for part in parts)
    minutes = max(2, math.ceil(total_words / 190))
    return f"{minutes} min"
