"""Calendário de dias úteis da B3 e feriados nacionais brasileiros."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

BRT_TZ = ZoneInfo("America/Sao_Paulo")

# Feriados fixos sem pregão na B3 (mês, dia): descrição
_FIXED_B3_HOLIDAYS: dict[tuple[int, int], str] = {
    (1, 1): "Confraternização Universal",
    (4, 21): "Tiradentes",
    (5, 1): "Dia do Trabalho",
    (9, 7): "Independência do Brasil",
    (10, 12): "Nossa Senhora Aparecida",
    (11, 2): "Finados",
    (11, 15): "Proclamação da República",
    (11, 20): "Dia da Consciência Negra",
    (12, 25): "Natal",
    (12, 31): "Véspera de Ano Novo (sem pregão na B3)",
}


def compute_easter(year: int) -> date:
    """Calcula a data da Páscoa pelo algoritmo gregoriano anônimo (Computus)."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def get_b3_holidays(year: int) -> dict[date, str]:
    """Retorna o mapa completo de feriados da B3 para um determinado ano."""
    holidays_map: dict[date, str] = {
        date(year, month, day): name
        for (month, day), name in _FIXED_B3_HOLIDAYS.items()
    }
    easter = compute_easter(year)
    holidays_map[easter - timedelta(days=48)] = "Carnaval (Segunda-feira)"
    holidays_map[easter - timedelta(days=47)] = "Carnaval (Terça-feira)"
    holidays_map[easter - timedelta(days=2)] = "Sexta-feira Santa"
    holidays_map[easter + timedelta(days=60)] = "Corpus Christi"
    return holidays_map


def is_b3_business_day(target_date: Optional[date] = None) -> tuple[bool, str]:
    """
    Verifica se `target_date` (padrão: hoje em America/Sao_Paulo) é dia útil na B3.

    Returns:
        Tupla `(is_business_day, reason)`.
    """
    if target_date is None:
        target_date = datetime.now(BRT_TZ).date()

    weekday = target_date.weekday()
    if weekday == 5:
        return False, "Fim de semana (Sábado)"
    if weekday == 6:
        return False, "Fim de semana (Domingo)"

    holidays_map = get_b3_holidays(target_date.year)
    if target_date in holidays_map:
        return False, f"Feriado B3: {holidays_map[target_date]}"

    return True, "Dia útil B3"
