"""Coleta da Agenda Econômica (API oficial IBGE + Tavily complementar)."""

from __future__ import annotations

import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import httpx
from tavily import TavilyClient

from .calendar_br import BRT_TZ
from .schemas import AgendaEvent, EconomicAgenda

logger = logging.getLogger("newsletter")

_IBGE_MACRO_KEYWORDS = (
    "IPCA",
    "IPCA-15",
    "INPC",
    "CONTAS NACIONAIS",
    "PIB",
    "PESQUISA MENSAL DE COMÉRCIO",
    "PESQUISA MENSAL DE SERVIÇOS",
    "PESQUISA INDUSTRIAL MENSAL",
    "PNAD CONTÍNUA",
)

_HIGH_IMPACT_KEYWORDS = ("IPCA", "PIB", "CONTAS NACIONAIS", "PNAD", "COPOM", "FED", "PAYROLL", "CPI")
_WS_RE = re.compile(r"\s+")


def parse_ibge_calendar_items(items: list[dict]) -> list[AgendaEvent]:
    """
    Filtra divulgações macroeconômicas do IBGE e converte horário UTC -> BRT.

    Descarta divulgações censitárias/geociências sem impacto direto no mercado.
    """
    events: list[AgendaEvent] = []
    seen_titles: set[str] = set()

    for row in items:
        titulo = _WS_RE.sub(" ", str(row.get("titulo", "") or "")).strip()
        produtos = _WS_RE.sub(" ", str(row.get("produtos", "") or "")).strip()
        combined_upper = f"{titulo} {produtos}".upper()

        if "CENSO" in combined_upper or "GEOCIÊNCIAS" in combined_upper:
            continue
        if not any(kw in combined_upper for kw in _IBGE_MACRO_KEYWORDS):
            continue

        raw_dt = str(row.get("data_divulgacao", "") or "").strip()
        when_brt = raw_dt
        try:
            # A API v3 do IBGE retorna 'dd/mm/yyyy HH:MM:SS' em UTC
            dt_utc = datetime.strptime(raw_dt, "%d/%m/%Y %H:%M:%S").replace(tzinfo=timezone.utc)
            dt_brt = dt_utc.astimezone(BRT_TZ)
            when_brt = dt_brt.strftime("%d/%m %H:%M BRT")
        except ValueError:
            pass

        dedup_key = f"{when_brt}:{titulo}"
        if dedup_key in seen_titles or not titulo:
            continue
        seen_titles.add(dedup_key)

        impact = "ALTO" if any(k in combined_upper for k in _HIGH_IMPACT_KEYWORDS) else "MÉDIO"
        events.append(
            AgendaEvent(
                when_brt=when_brt,
                region="BR",
                event=titulo,
                impact=impact,
                source="IBGE",
            )
        )

    return events


def fetch_ibge_releases(
    ref_date: Optional[date] = None,
    days_ahead: int = 7,
    client: Optional[httpx.Client] = None,
) -> list[AgendaEvent]:
    """Consulta divulgações macroeconômicas próximas na API de Calendário do IBGE."""
    if ref_date is None:
        ref_date = datetime.now(BRT_TZ).date()

    de = ref_date.strftime("%Y-%m-%d")
    ate = (ref_date + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
    url = f"https://servicodados.ibge.gov.br/api/v3/calendario/?qtd=30&de={de}&ate={ate}"

    own_client = client is None
    if own_client:
        client = httpx.Client(timeout=10.0, headers={"User-Agent": "TinocoNewsletter/4.0"})

    assert client is not None
    try:
        resp = client.get(url)
        resp.raise_for_status()
        payload = resp.json()
        items = payload.get("items") or []
        return parse_ibge_calendar_items(items)
    except Exception as exc:
        logger.warning(f"Falha ao consultar calendário IBGE: {exc}")
        return []
    finally:
        if own_client:
            client.close()


def fetch_tavily_agenda(api_key: Optional[str] = None) -> list[AgendaEvent]:
    """Busca eventos econômicos de destaque (Copom, Fed, Payroll, CPI) via Tavily."""
    resolved_key = api_key or os.getenv("TAVILY_API_KEY", "").strip()
    if not resolved_key:
        return []

    events: list[AgendaEvent] = []
    try:
        client = TavilyClient(api_key=resolved_key)
        res = client.search(
            query="agenda econômica hoje Brasil EUA indicadores Copom Fed Payroll CPI",
            topic="news",
            days=2,
            max_results=3,
        )
        for row in (res.get("results") or [])[:2]:
            title = _WS_RE.sub(" ", str(row.get("title", "") or "")).strip()
            if not title:
                continue
            region = "EUA" if any(k in title.upper() for k in ("FED", "PAYROLL", "EUA", "US", "CPI")) else "BR"
            impact = "ALTO" if any(k in title.upper() for k in _HIGH_IMPACT_KEYWORDS) else "MÉDIO"
            events.append(
                AgendaEvent(
                    when_brt="Semana",
                    region=region,
                    event=title[:140],
                    impact=impact,
                    source="Cobertura Mercado",
                )
            )
    except Exception as exc:
        logger.warning(f"Falha ao buscar agenda complementar no Tavily: {exc}")

    return events


def fetch_economic_agenda(api_key: Optional[str] = None) -> EconomicAgenda:
    """Consolida agenda do IBGE + eventos macro relevantes."""
    now_brt = datetime.now(BRT_TZ)
    ibge_events = fetch_ibge_releases(ref_date=now_brt.date(), days_ahead=7)
    tavily_events = fetch_tavily_agenda(api_key=api_key)

    combined: list[AgendaEvent] = []
    seen: set[str] = set()
    for ev in [*ibge_events, *tavily_events]:
        key = ev.event.lower()
        if key not in seen:
            seen.add(key)
            combined.append(ev)

    agenda = EconomicAgenda(
        collected_at_brt=now_brt.strftime("%d/%m/%Y %H:%M"),
        events=combined[:6],
    )
    logger.info(f"Agenda econômica coletada: {len(agenda.events)} evento(s).")
    return agenda
