"""Templates Jinja2 V4 (HTML compacto com gráfico/termômetro e Texto Puro) da Tinoco.io."""

from __future__ import annotations

import os
from typing import Optional

from jinja2 import Environment, select_autoescape

try:
    from newsletter_core.market_data import fmt_br
    from newsletter_core.schemas import EditionRecord, IndicatorData, StockMover
except ImportError:  # pragma: no cover
    from .newsletter_core.market_data import fmt_br
    from .newsletter_core.schemas import EditionRecord, IndicatorData, StockMover

_JINJA_ENV = Environment(autoescape=select_autoescape(["html", "xml"]))

_DIRECTION_STYLES: dict[str, str] = {
    "up": "color: #059669; background-color: #ecfdf5; border: 1px solid #a7f3d0;",
    "down": "color: #dc2626; background-color: #fef2f2; border: 1px solid #fecaca;",
    "flat": "color: #64748b; background-color: #f1f5f9; border: 1px solid #e2e8f0;",
}

_REGIME_STYLES: dict[str, str] = {
    "RISK-ON": "color: #065f46; background-color: #d1fae5; border: 1px solid #6ee7b7;",
    "NEUTRO": "color: #92400e; background-color: #fef3c7; border: 1px solid #fcd34d;",
    "RISK-OFF": "color: #991b1b; background-color: #fee2e2; border: 1px solid #fca5a5;",
}

_CATEGORY_STYLES: dict[str, str] = {
    "B3": "color: #1e3a8a; background-color: #dbeafe;",
    "MACRO": "color: #92400e; background-color: #fef3c7;",
    "CORP": "color: #334155; background-color: #e2e8f0;",
    "FII": "color: #065f46; background-color: #d1fae5;",
    "GLOBAL": "color: #4c1d95; background-color: #ede9fe;",
    "CRIPTO": "color: #9a3412; background-color: #ffedd5;",
}

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta http-equiv="X-UA-Compatible" content="IE=edge">
    <title>{{ subject }}</title>
    <!--[if mso]>
    <style type="text/css">
        body, table, td { font-family: Arial, Helvetica, sans-serif !important; }
    </style>
    <![endif]-->
    <style>
        @media only screen and (max-width: 600px) {
            .container { width: 100% !important; margin: 0 !important; border-radius: 0 !important; }
            .content-pad { padding: 20px 16px !important; }
            .header-pad { padding: 18px 16px 14px 16px !important; }
            .panel-cell { display: block !important; width: 100% !important; padding: 0 0 10px 0 !important; box-sizing: border-box !important; }
            .header-col { display: block !important; width: 100% !important; text-align: left !important; padding-top: 6px !important; }
        }
    </style>
</head>
<body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #1e293b; margin: 0; padding: 0; background-color: #f8fafc;">
    <!-- Preheader oculto para preview em clientes de email -->
    <div style="display: none; font-size: 1px; color: #f8fafc; line-height: 1px; max-height: 0px; max-width: 0px; opacity: 0; overflow: hidden;">
        {{ preheader }}&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;
    </div>

    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color: #f8fafc;">
        <tr>
            <td align="center" style="padding: 16px 10px;">
                <table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" class="container" style="max-width: 600px; width: 100%; background-color: #ffffff; border-radius: 12px; overflow: hidden; box-shadow: 0 10px 25px rgba(15,23,42,0.06);">

                    <!-- HEADER COMPACTO (acima da dobra) -->
                    <tr>
                        <td class="header-pad" style="background-color: #ffffff; padding: 20px 30px 16px 30px; border-bottom: 1px solid #e2e8f0;">
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                                <tr>
                                    <td class="header-col" valign="middle" style="text-align: left;">
                                        {% if logo_src %}
                                        <img src="{{ logo_src }}" alt="Tinoco.io &mdash; Mercado sem ru&iacute;do"
                                             style="display: block; max-height: 54px; max-width: 180px; width: auto; height: auto; border: 0; outline: none; text-decoration: none; font-family: Georgia, 'Times New Roman', serif; font-size: 20px; color: #0f172a;" />
                                        {% else %}
                                        <div style="font-family: Georgia, 'Times New Roman', serif; font-size: 24px; font-weight: 700; color: #0f172a; letter-spacing: -0.5px; line-height: 1.1;">Tinoco.io</div>
                                        <div style="font-family: Arial, Helvetica, sans-serif; font-size: 10px; font-weight: 700; color: #b45309; text-transform: uppercase; letter-spacing: 1.4px; margin-top: 2px;">Mercado sem ru&iacute;do</div>
                                        {% endif %}
                                    </td>
                                    <td class="header-col" valign="middle" align="right" style="text-align: right;">
                                        <div style="font-size: 12px; color: #64748b; font-family: Arial, Helvetica, sans-serif; margin-bottom: 5px;">
                                            Mercado Hoje | {{ date_br }}
                                        </div>
                                        <span style="background-color: #0f172a; padding: 3px 9px; border-radius: 20px; font-weight: 700; font-size: 10px; text-transform: uppercase; color: #fdbb2d; font-family: Arial, Helvetica, sans-serif; display: inline-block;">{{ reading_time }} LEITURA</span>
                                        {% if web_url %}
                                        <div style="margin-top: 5px;">
                                            <a href="{{ web_url }}" target="_blank" rel="noopener noreferrer" style="font-size: 11px; color: #1a2a6c; font-weight: 600; text-decoration: underline;">Ler no navegador &rarr;</a>
                                        </div>
                                        {% endif %}
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>

                    <!-- CONTENT -->
                    <tr>
                        <td class="content-pad" style="padding: 22px 30px 28px 30px;">

                            <!-- Saudacao -->
                            <div style="font-size: 16px; font-weight: 600; color: #0f172a; margin-bottom: 22px; border-bottom: 2px solid #f1f5f9; padding-bottom: 16px; font-family: Arial, Helvetica, sans-serif;">
                                {{ editorial.saudacao }}
                            </div>

                            <!-- Em 30 segundos -->
                            <div style="margin-bottom: 28px;">
                                <div style="font-size: 13px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 12px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, Helvetica, sans-serif;">EM 30 SEGUNDOS</div>
                                <div style="background-color: #f1f5f9; border-radius: 8px; padding: 15px 18px; font-size: 14px; font-family: Arial, Helvetica, sans-serif; color: #1e293b;">
                                    <ul style="margin: 0; padding-left: 18px;">
                                        {% for bullet in editorial.resumo_rapido %}
                                        <li style="margin-bottom: {% if not loop.last %}8px{% else %}0{% endif %}; line-height: 1.55;">{{ bullet }}</li>
                                        {% endfor %}
                                    </ul>
                                </div>
                            </div>

                            <!-- Painel de Indicadores + Termometro + Movers + Grafico -->
                            <div style="margin-bottom: 28px;">
                                <div style="font-size: 13px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 12px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, Helvetica, sans-serif;">PAINEL &amp; TERM&Ocirc;METRO</div>

                                <!-- Termometro Risk-On / Neutro / Risk-Off -->
                                <div style="background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px 14px; margin-bottom: 12px; font-family: Arial, Helvetica, sans-serif; font-size: 13px; color: #334155;">
                                    <span style="{{ regime_style }} font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 12px; display: inline-block; margin-right: 8px; letter-spacing: 0.4px;">{{ regime_label }}</span>
                                    <span>{{ regime_rationale }}</span>
                                </div>

                                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin: 8px 0 8px 0;">
                                    {% for row in panel_rows %}
                                    <tr>
                                        {% for card in row %}
                                        <td width="49%" class="panel-cell" style="padding: 0 {% if loop.first %}6px{% else %}0{% endif %} 10px {% if loop.last %}6px{% else %}0{% endif %}; vertical-align: top;">
                                            <div style="background-color: #f8fafc; padding: 13px 14px; border-radius: 10px; border: 1px solid #e2e8f0;">
                                                <span style="font-size: 11px; color: #64748b; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; display: block; margin-bottom: 4px; font-family: Arial, Helvetica, sans-serif;">{{ card.label }}</span>
                                                <span style="font-size: 18px; font-weight: 700; color: #0f172a; font-family: Arial, Helvetica, sans-serif;">{{ card.value }}</span>
                                                {% if card.change %}
                                                <span style="{{ card.badge_style }} font-size: 12px; font-weight: 700; padding: 2px 7px; border-radius: 12px; display: inline-block; margin-left: 6px; font-family: Arial, Helvetica, sans-serif;">{{ card.change }}</span>
                                                {% endif %}
                                            </div>
                                        </td>
                                        {% endfor %}
                                    </tr>
                                    {% endfor %}
                                </table>

                                {% if premarket_strip %}
                                <div style="font-size: 12px; color: #334155; background-color: #f8fafc; border-radius: 6px; padding: 8px 12px; margin-bottom: 8px; font-family: Arial, Helvetica, sans-serif; border: 1px solid #e2e8f0;">
                                    <strong style="color: #0f172a;">Pr&eacute;-mercado &amp; Commodities:</strong> {{ premarket_strip }}
                                </div>
                                {% endif %}

                                {% if macro_strip %}
                                <div style="font-size: 12px; color: #475569; background-color: #f8fafc; border-radius: 6px; padding: 8px 12px; margin-bottom: 12px; font-family: Arial, Helvetica, sans-serif; border: 1px solid #f1f5f9;">
                                    <strong style="color: #0f172a;">Macro &amp; Focus:</strong> {{ macro_strip }}
                                </div>
                                {% endif %}

                                {% if top_gainers or top_losers %}
                                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom: 14px;">
                                    <tr>
                                        <td width="49%" class="panel-cell" style="padding: 0 6px 0 0; vertical-align: top;">
                                            <div style="background-color: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 10px 12px; font-size: 12px; font-family: Arial, Helvetica, sans-serif;">
                                                <div style="font-weight: 700; color: #065f46; text-transform: uppercase; font-size: 10px; letter-spacing: 0.6px; margin-bottom: 4px;">Maiores Altas (B3)</div>
                                                {% for m in top_gainers %}
                                                <div style="color: #1e293b; line-height: 1.5;"><strong>{{ m.ticker }}</strong> {{ m.price }} <span style="color: #059669; font-weight: 700;">{{ m.change }}</span></div>
                                                {% endfor %}
                                            </div>
                                        </td>
                                        <td width="49%" class="panel-cell" style="padding: 0 0 0 6px; vertical-align: top;">
                                            <div style="background-color: #fef2f2; border: 1px solid #fecaca; border-radius: 8px; padding: 10px 12px; font-size: 12px; font-family: Arial, Helvetica, sans-serif;">
                                                <div style="font-weight: 700; color: #991b1b; text-transform: uppercase; font-size: 10px; letter-spacing: 0.6px; margin-bottom: 4px;">Maiores Baixas (B3)</div>
                                                {% for m in top_losers %}
                                                <div style="color: #1e293b; line-height: 1.5;"><strong>{{ m.ticker }}</strong> {{ m.price }} <span style="color: #dc2626; font-weight: 700;">{{ m.change }}</span></div>
                                                {% endfor %}
                                            </div>
                                        </td>
                                    </tr>
                                </table>
                                {% endif %}

                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, Helvetica, sans-serif;">
                                    {{ editorial.resumo_ibov }}
                                </div>

                                {% if chart_src %}
                                <div style="margin-top: 16px; text-align: center;">
                                    <img src="{{ chart_src }}" alt="Desempenho relativo &mdash; Ibovespa, S&amp;P 500 e D&oacute;lar"
                                         style="display: block; width: 100%; max-width: 540px; height: auto; border-radius: 8px; border: 1px solid #e2e8f0; margin: 0 auto;" />
                                </div>
                                {% endif %}
                            </div>

                            <div style="height: 1px; background-color: #e2e8f0; margin: 26px 0;"></div>

                            <!-- Destaques Brasil -->
                            <div style="margin-bottom: 28px;">
                                <div style="font-size: 13px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 14px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, Helvetica, sans-serif;">DESTAQUES BRASIL</div>
                                {% for noticia in news_cards %}
                                <div style="margin-bottom: {% if not loop.last %}16px{% else %}0{% endif %}; padding-bottom: {% if not loop.last %}14px{% else %}0{% endif %}; {% if not loop.last %}border-bottom: 1px dashed #e2e8f0;{% endif %} font-size: 15px; color: #334155; line-height: 1.65; font-family: Arial, Helvetica, sans-serif;">
                                    <div style="margin-bottom: 4px;">
                                        <span style="{{ noticia.tag_style }} font-size: 10px; font-weight: 700; padding: 2px 6px; border-radius: 4px; text-transform: uppercase; letter-spacing: 0.5px; display: inline-block; margin-right: 6px; vertical-align: middle;">{{ noticia.categoria }}</span>
                                        <strong style="color: #0f172a;">{{ noticia.titulo }}</strong>
                                    </div>
                                    <div>
                                        {{ noticia.resumo }}
                                        <a href="{{ noticia.url }}" target="_blank" rel="noopener noreferrer" style="color: #1a2a6c; font-weight: 700; text-decoration: underline; white-space: nowrap;">{{ noticia.fonte }}</a>
                                    </div>
                                    {% if noticia.por_que_importa %}
                                    <div style="margin-top: 5px; font-size: 13px; color: #475569; background-color: #f8fafc; border-left: 3px solid #fdbb2d; padding: 4px 10px;">
                                        <strong style="color: #0f172a;">Por que importa:</strong> {{ noticia.por_que_importa }}
                                    </div>
                                    {% endif %}
                                </div>
                                {% endfor %}
                            </div>

                            <!-- Macro Brasil -->
                            <div style="margin-bottom: 28px;">
                                <div style="font-size: 13px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 10px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, Helvetica, sans-serif;">MACRO</div>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, Helvetica, sans-serif;">
                                    {{ editorial.conteudo_economia }}
                                </div>
                            </div>

                            <!-- Mercado Global -->
                            <div style="margin-bottom: 28px;">
                                <div style="font-size: 13px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 10px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, Helvetica, sans-serif;">MUNDO</div>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, Helvetica, sans-serif;">
                                    {{ editorial.mundo_resumo }}
                                </div>
                            </div>

                            <!-- Cripto -->
                            <div style="margin-bottom: 28px;">
                                <div style="font-size: 13px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 10px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, Helvetica, sans-serif;">CRIPTO</div>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, Helvetica, sans-serif;">
                                    {{ editorial.cripto_resumo }}
                                </div>
                            </div>

                            <!-- Mercado Imobiliario -->
                            <div style="margin-bottom: 28px;">
                                <div style="font-size: 13px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 10px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, Helvetica, sans-serif;">IMOBILI&Aacute;RIO</div>
                                <div style="font-size: 15px; color: #334155; line-height: 1.7; font-family: Arial, Helvetica, sans-serif;">
                                    {{ editorial.conteudo_imobiliario }}
                                </div>
                            </div>

                            {% if editorial.agenda_do_dia %}
                            <!-- Agenda do Dia -->
                            <div style="margin-bottom: 28px;">
                                <div style="font-size: 13px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 12px; border-left: 4px solid #fdbb2d; padding-left: 12px; font-family: Arial, Helvetica, sans-serif;">AGENDA ECON&Ocirc;MICA</div>
                                <div style="background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px 16px; font-size: 13px; color: #334155; font-family: Arial, Helvetica, sans-serif;">
                                    {% for ev in editorial.agenda_do_dia %}
                                    <div style="margin-bottom: {% if not loop.last %}6px{% else %}0{% endif %}; line-height: 1.5;">&bull; {{ ev }}</div>
                                    {% endfor %}
                                </div>
                            </div>
                            {% endif %}

                            <div style="height: 1px; background-color: #e2e8f0; margin: 26px 0;"></div>

                            <!-- Radar Rapido -->
                            <div style="margin-bottom: 26px;">
                                <div style="font-size: 13px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 12px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, Helvetica, sans-serif;">RADAR R&Aacute;PIDO</div>
                                <div style="border-left: 2px solid #cbd5e1; padding-left: 15px; font-family: Arial, Helvetica, sans-serif; font-size: 14px; color: #1e293b;">
                                    {% for item in editorial.radar_rapido %}
                                    <div style="margin-bottom: {% if not loop.last %}8px{% else %}0{% endif %}; line-height: 1.55;">&bull; {{ item }}</div>
                                    {% endfor %}
                                </div>
                            </div>

                            <!-- Pontos de Atencao -->
                            <div style="margin-bottom: 28px;">
                                <div style="font-size: 13px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 12px; border-left: 4px solid #1a2a6c; padding-left: 12px; font-family: Arial, Helvetica, sans-serif;">PONTOS DE ATEN&Ccedil;&Atilde;O</div>
                                <ul style="margin: 0; padding-left: 18px; font-size: 15px; color: #334155; line-height: 1.65; font-family: Arial, Helvetica, sans-serif;">
                                    {% for point in editorial.pontos_de_atencao %}
                                    <li style="margin-bottom: {% if not loop.last %}8px{% else %}0{% endif %};">{{ point }}</li>
                                    {% endfor %}
                                </ul>
                            </div>

                            <div style="height: 1px; background-color: #e2e8f0; margin: 26px 0;"></div>

                            <!-- O QUE ISSO MUDA? -->
                            <div style="margin-bottom: 6px;">
                                <div style="font-size: 13px; font-weight: 700; color: #1a2a6c; text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 12px; border-left: 4px solid #fdbb2d; padding-left: 12px; font-family: Arial, Helvetica, sans-serif;">O QUE ISSO MUDA?</div>
                                <div style="font-size: 15px; color: #1e293b; line-height: 1.7; background-color: #fffbeb; border-radius: 8px; padding: 16px 18px; border: 1px solid #fde68a; font-family: Arial, Helvetica, sans-serif;">
                                    {{ editorial.o_que_isso_muda }}
                                </div>
                            </div>

                        </td>
                    </tr>

                    <!-- FOOTER -->
                    <tr>
                        <td style="background-color: #0f172a; color: #94a3b8; padding: 30px 30px; text-align: center; font-size: 12px; font-family: Arial, Helvetica, sans-serif;">
                            <div style="width: 40px; height: 2px; background-color: #fdbb2d; margin: 0 auto 14px auto;"></div>
                            <p style="margin: 4px 0;"><strong style="color: #ffffff; font-size: 16px; letter-spacing: 1px;">Tinoco.io</strong></p>
                            <p style="margin: 4px 0; color: #fdbb2d; font-weight: 600;">Mercado sem ru&iacute;do.</p>
                            <p style="margin: 10px 0 0 0;">Conte&uacute;do informativo. N&atilde;o &eacute; recomenda&ccedil;&atilde;o de investimento.</p>
                            <p style="margin: 6px 0 0 0; color: #64748b;">D&uacute;vidas ou sugest&otilde;es? Responda diretamente este e-mail.</p>
                            {% if footer_links %}
                            <p style="margin-top: 14px;">
                                {% for link in footer_links %}
                                <a href="{{ link.url }}" target="_blank" rel="noopener noreferrer" style="color: #fdbb2d; text-decoration: none; font-weight: 600;">{{ link.label }}</a>{% if not loop.last %} &nbsp;|&nbsp; {% endif %}
                                {% endfor %}
                            </p>
                            {% endif %}
                        </td>
                    </tr>

                </table>
            </td>
        </tr>
    </table>

</body>
</html>
"""


def _build_panel_card(ind: IndicatorData) -> dict[str, str]:
    return {
        "label": ind.label,
        "value": ind.formatted_value if ind.available else "N/D",
        "change": ind.formatted_change if ind.available else "",
        "badge_style": _DIRECTION_STYLES.get(ind.direction, _DIRECTION_STYLES["flat"]),
    }


def _format_mover_card(m: StockMover) -> dict[str, str]:
    return {
        "ticker": m.ticker,
        "price": m.formatted_price,
        "change": m.formatted_change,
    }


def _build_premarket_strip(edition: EditionRecord) -> str:
    m = edition.market
    parts: list[str] = []
    for ind in (m.sp500_fut, m.nasdaq_fut, m.brent, m.gold, m.ifix):
        if ind.available:
            chg = f" ({ind.formatted_change})" if ind.formatted_change else ""
            parts.append(f"{ind.label}: {ind.formatted_value}{chg}")
    return " · ".join(parts)


def _build_macro_strip(edition: EditionRecord) -> str:
    m = edition.market
    parts: list[str] = []
    if m.selic.available:
        parts.append(f"Selic: {m.selic.formatted_value}")
    if m.analytics.real_rate_ex_post is not None:
        parts.append(f"Juro Real: {fmt_br(m.analytics.real_rate_ex_post, 2)}% a.a.")
    if m.analytics.br_us_spread_pp is not None:
        parts.append(f"Spread BR-EUA: {fmt_br(m.analytics.br_us_spread_pp, 2)} p.p.")
    if m.ust10y.available:
        chg = f" ({m.ust10y.formatted_change})" if m.ust10y.formatted_change else ""
        parts.append(f"US 10Y: {m.ust10y.formatted_value}{chg}")
    if m.dxy.available:
        chg = f" ({m.dxy.formatted_change})" if m.dxy.formatted_change else ""
        parts.append(f"DXY: {m.dxy.formatted_value}{chg}")
    if m.focus.available and m.focus.ipca_current is not None and m.focus.selic_current is not None:
        parts.append(
            f"Focus {m.focus.year_current}: IPCA {fmt_br(m.focus.ipca_current, 2)}% / Selic {fmt_br(m.focus.selic_current, 2)}%"
        )
    parts.append(f"Ref. {m.collected_at_brt} BRT")
    return " · ".join(parts)


def _build_preheader(edition: EditionRecord) -> str:
    m = edition.market
    metrics: list[str] = [f"Regime {m.regime.label}"]
    if m.ibov.available:
        metrics.append(f"Ibov {m.ibov.formatted_value} ({m.ibov.formatted_change})")
    if m.dolar.available:
        metrics.append(f"Dólar {m.dolar.formatted_value}")
    if m.sp500.available:
        metrics.append(f"S&P {m.sp500.formatted_value}")
    if m.btc.available:
        metrics.append(f"BTC {m.btc.formatted_value}")
    return f"{edition.editorial.saudacao} | {' · '.join(metrics)}"


def _collect_footer_links(
    footer_links: Optional[list[dict[str, str]]] = None,
    unsubscribe_url: str = "",
) -> list[dict[str, str]]:
    if footer_links is not None:
        links = [lk for lk in footer_links if lk.get("url", "").startswith(("http://", "https://"))]
    else:
        env_specs = [
            ("Site", os.getenv("SITE_URL", "").strip()),
            ("Privacidade", os.getenv("PRIVACY_URL", "").strip()),
            ("Descadastrar", os.getenv("UNSUBSCRIBE_URL", "").strip()),
        ]
        links = [
            {"label": label, "url": url}
            for label, url in env_specs
            if url.startswith(("http://", "https://"))
        ]

    if unsubscribe_url.startswith(("http://", "https://")):
        links = [lk for lk in links if lk["label"].lower() != "descadastrar"]
        links.append({"label": "Descadastrar", "url": unsubscribe_url})

    return links


def render_newsletter_html(
    edition: EditionRecord,
    logo_src: str = "",
    logo_is_cid: bool = False,
    chart_src: str = "",
    unsubscribe_url: str = "",
    footer_links: Optional[list[dict[str, str]]] = None,
) -> str:
    """Renderiza o HTML V4 da newsletter usando Jinja2 com autoescape."""
    m = edition.market
    panel_rows = [
        [_build_panel_card(m.dolar), _build_panel_card(m.ibov)],
        [_build_panel_card(m.cdi), _build_panel_card(m.ipca_12m)],
        [_build_panel_card(m.sp500), _build_panel_card(m.btc)],
    ]
    news_cards = [
        {
            "categoria": n.categoria,
            "tag_style": _CATEGORY_STYLES.get(n.categoria, _CATEGORY_STYLES["B3"]),
            "titulo": n.titulo,
            "resumo": n.resumo,
            "por_que_importa": n.por_que_importa,
            "fonte": n.fonte,
            "url": n.url,
        }
        for n in edition.editorial.noticias_brasil
    ]
    template = _JINJA_ENV.from_string(HTML_TEMPLATE)
    return template.render(
        subject=edition.subject,
        preheader=_build_preheader(edition),
        logo_src=logo_src.strip(),
        logo_is_cid=logo_is_cid,
        chart_src=chart_src.strip(),
        web_url=edition.web_url.strip(),
        date_br=edition.date_br,
        reading_time=edition.reading_time,
        editorial=edition.editorial,
        regime_label=m.regime.label,
        regime_rationale=m.regime.rationale,
        regime_style=_REGIME_STYLES.get(m.regime.label, _REGIME_STYLES["NEUTRO"]),
        panel_rows=panel_rows,
        premarket_strip=_build_premarket_strip(edition),
        macro_strip=_build_macro_strip(edition),
        top_gainers=[_format_mover_card(g) for g in m.top_gainers[:3]],
        top_losers=[_format_mover_card(l) for l in m.top_losers[:3]],
        news_cards=news_cards,
        footer_links=_collect_footer_links(footer_links, unsubscribe_url=unsubscribe_url),
    )


def render_newsletter_text(edition: EditionRecord, unsubscribe_url: str = "") -> str:
    """Gera a versão em texto puro completa de todas as seções da newsletter V4."""
    m = edition.market
    e = edition.editorial

    lines: list[str] = [
        f"Tinoco.io | Mercado sem ruído — {edition.date_br} ({edition.reading_time} leitura)",
    ]
    if edition.web_url:
        lines.append(f"Ler no navegador: {edition.web_url}")
    lines.extend([
        "=" * 60,
        "",
        e.saudacao,
        "",
        "--- EM 30 SEGUNDOS ---",
        *[f"* {b}" for b in e.resumo_rapido],
        "",
        f"--- PAINEL & TERMÔMETRO ({m.regime.label}) ---",
        m.regime.rationale,
        f"Dólar: {m.dolar.formatted_value} ({m.dolar.formatted_change})" if m.dolar.available else "Dólar: N/D",
        f"Ibovespa: {m.ibov.formatted_value} ({m.ibov.formatted_change})" if m.ibov.available else "Ibovespa: N/D",
        f"CDI: {m.cdi.formatted_value}" if m.cdi.available else "CDI: N/D",
        f"IPCA 12m: {m.ipca_12m.formatted_value}" if m.ipca_12m.available else "IPCA 12m: N/D",
        f"S&P 500: {m.sp500.formatted_value} ({m.sp500.formatted_change})" if m.sp500.available else "S&P 500: N/D",
        f"Bitcoin: {m.btc.formatted_value} ({m.btc.formatted_change})" if m.btc.available else "Bitcoin: N/D",
    ])
    premarket = _build_premarket_strip(edition)
    if premarket:
        lines.append(f"Pré-mercado & Commodities: {premarket}")
    macro = _build_macro_strip(edition)
    if macro:
        lines.append(f"Macro & Focus: {macro}")
    if m.top_gainers:
        lines.append("Maiores Altas (B3): " + ", ".join(f"{x.ticker} {x.formatted_change}" for x in m.top_gainers[:3]))
    if m.top_losers:
        lines.append("Maiores Baixas (B3): " + ", ".join(f"{x.ticker} {x.formatted_change}" for x in m.top_losers[:3]))

    lines.extend(["", e.resumo_ibov, "", "--- DESTAQUES BRASIL ---"])
    for item in e.noticias_brasil:
        lines.append(f"* [{item.categoria}] {item.titulo} — {item.resumo} ({item.fonte}: {item.url})")
        if item.por_que_importa:
            lines.append(f"  Por que importa: {item.por_que_importa}")

    lines.extend([
        "",
        "--- MACRO ---",
        e.conteudo_economia,
        "",
        "--- MUNDO ---",
        e.mundo_resumo,
        "",
        "--- CRIPTO ---",
        e.cripto_resumo,
        "",
        "--- IMOBILIÁRIO ---",
        e.conteudo_imobiliario,
    ])

    if e.agenda_do_dia:
        lines.extend(["", "--- AGENDA ECONÔMICA ---", *[f"* {ev}" for ev in e.agenda_do_dia]])

    lines.extend([
        "",
        "--- RADAR RÁPIDO ---",
        *[f"* {item}" for item in e.radar_rapido],
        "",
        "--- PONTOS DE ATENÇÃO ---",
        *[f"* {item}" for item in e.pontos_de_atencao],
        "",
        "--- O QUE ISSO MUDA? ---",
        e.o_que_isso_muda,
        "",
        "=" * 60,
        "Tinoco.io | Mercado sem ruído.",
        "Conteúdo informativo. Não é recomendação de investimento.",
    ])
    if unsubscribe_url:
        lines.append(f"Descadastrar: {unsubscribe_url}")
    return "\n".join(lines)
