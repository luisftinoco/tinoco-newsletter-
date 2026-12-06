"""
Tinoco.io — Newsletter "Mercado sem ruído" (V4)

Pipeline completo no servidor próprio:
1. Coleta paralela determinística: BCB SGS + Boletim Focus + Yahoo Finance (B3, Futuros, Brent, Ouro, XFIX11, Top Movers) + Cripto + Agenda IBGE + RSS curado + Tavily
2. Cálculos proprietários (Juro real ex-post/ex-ante, Spread BR-EUA, desvio vs Focus, Termômetro Risk-On/Risk-Off, série 5 pregões)
3. Editor único Pydantic + memória entre edições + fallback LLM + checagem semântica/numérica + Quality Gate
4. Gráfico PNG minimalista (`matplotlib`) + HTML compacto Jinja2 (CSS inline + tags + Por que importa)
5. Entrega privada via SQLite + SMTP/Resend (`List-Unsubscribe` RFC 8058) + espelhamento Telegram + arquivo web FastAPI

Uso:
    python 05.newsletter_v2.py --now                              # Execução imediata e envio
    python 05.newsletter_v2.py --preview                          # Gera HTML + gráfico local sem enviar
    python 05.newsletter_v2.py --preview --mock-llm --no-open     # Testa APIs reais + gráfico + HTML sem LLM
    python 05.newsletter_v2.py --force --now                      # Ignora .sent e calendário B3
    python 05.newsletter_v2.py --now --no-telegram                # Envia apenas e-mail
"""

from __future__ import annotations

import argparse
import base64
import logging
import os
import sys
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Optional

import schedule
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def setup_logging(level_name: str = "INFO") -> logging.Logger:
    """Configura logging com saída em console e arquivo em BASE_DIR (ou LOG_DIR)."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    log_dir = Path(os.getenv("LOG_DIR", str(BASE_DIR)))
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "newsletter.log"

    logger_instance = logging.getLogger("newsletter")
    logger_instance.setLevel(level)

    if not logger_instance.handlers:
        ch = logging.StreamHandler()
        ch.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S"))
        logger_instance.addHandler(ch)

        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger_instance.addHandler(fh)

    return logger_instance


logger = setup_logging(os.getenv("LOG_LEVEL", "INFO"))

from newsletter_core import (  # noqa: E402
    BRT_TZ,
    AgendaEvent,
    EconomicAgenda,
    EditionRecord,
    EmailSender,
    FetchedNewsBundle,
    FocusExpectations,
    IndicatorData,
    MarketSnapshot,
    NewsItem,
    QualityGateError,
    RelativeSeries,
    StockMover,
    SubscriberStore,
    TelegramSender,
    collect_market_snapshot,
    compute_market_analytics,
    compute_market_regime,
    estimate_reading_time,
    fetch_economic_agenda,
    fetch_news_bundle,
    generate_editorial,
    generate_performance_chart,
    is_b3_business_day,
)
from templates import render_newsletter_html, render_newsletter_text  # noqa: E402

EDITIONS_DIR = Path(os.getenv("EDITIONS_DIR", str(BASE_DIR / "edicoes")))
PREVIEWS_DIR = BASE_DIR / "previews"
LOCAL_LOGO_PATH = BASE_DIR / "assets" / "logo-header.png"
DEFAULT_DB_PATH = Path(os.getenv("DB_PATH", str(BASE_DIR / "data" / "tinoco.db")))


def _build_offline_fixtures(
    now_brt: datetime,
) -> tuple[MarketSnapshot, FetchedNewsBundle, EconomicAgenda]:
    """Cria snapshot, notícias e agenda determinísticas para testes totalmente offline."""
    ts = now_brt.strftime("%d/%m/%Y %H:%M")
    d = now_brt.strftime("%d/%m/%Y")
    market = MarketSnapshot(
        collected_at_brt=ts,
        dolar=IndicatorData(
            symbol="BRL=X", label="Dólar", value=5.66, change_pct=0.45,
            formatted_value="R$ 5,66", formatted_change="+0,45%", direction="up",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        ibov=IndicatorData(
            symbol="^BVSP", label="Ibovespa", value=170285.0, change_pct=-0.24,
            formatted_value="170.285", formatted_change="-0,24%", direction="down",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        cdi=IndicatorData(
            symbol="SGS:4389", label="CDI", value=13.65,
            formatted_value="13,65% a.a.", formatted_change="", direction="flat",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        ipca_12m=IndicatorData(
            symbol="SGS:13522", label="IPCA 12m", value=4.63,
            formatted_value="4,63%", formatted_change="", direction="flat",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        selic=IndicatorData(
            symbol="SGS:432", label="Selic", value=13.75,
            formatted_value="13,75% a.a.", formatted_change="", direction="flat",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        sp500=IndicatorData(
            symbol="^GSPC", label="S&P 500", value=7297.0, change_pct=-1.47,
            formatted_value="7.297", formatted_change="-1,47%", direction="down",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        nasdaq=IndicatorData(
            symbol="^IXIC", label="Nasdaq", value=24187.0, change_pct=-2.37,
            formatted_value="24.187", formatted_change="-2,37%", direction="down",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        dxy=IndicatorData(
            symbol="DX-Y.NYB", label="DXY", value=104.90, change_pct=-0.13,
            formatted_value="104,90", formatted_change="-0,13%", direction="down",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        ust10y=IndicatorData(
            symbol="^TNX", label="US 10Y", value=5.02, change_bps=-5.4,
            formatted_value="5,02%", formatted_change="-5 bps", direction="down",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        btc=IndicatorData(
            symbol="BTCUSDT", label="Bitcoin", value=43346.0, change_pct=-2.10,
            formatted_value="US$ 43.346", formatted_change="-2,10%", direction="down",
            reference_date=ts, source="Offline Fixture", available=True,
        ),
        eth=IndicatorData(
            symbol="ETHUSDT", label="Ethereum", value=1317.0, change_pct=-3.20,
            formatted_value="US$ 1.317", formatted_change="-3,20%", direction="down",
            reference_date=ts, source="Offline Fixture", available=True,
        ),
        sp500_fut=IndicatorData(
            symbol="ES=F", label="S&P 500 Fut", value=7305.0, change_pct=0.28,
            formatted_value="7.305", formatted_change="+0,28%", direction="up",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        brent=IndicatorData(
            symbol="BZ=F", label="Brent", value=91.63, change_pct=-1.41,
            formatted_value="US$ 91,63", formatted_change="-1,41%", direction="down",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        gold=IndicatorData(
            symbol="GC=F", label="Ouro", value=3783.0, change_pct=0.33,
            formatted_value="US$ 3.783", formatted_change="+0,33%", direction="up",
            reference_date=d, source="Offline Fixture", available=True,
        ),
        ifix=IndicatorData(
            symbol="XFIX11.SA", label="IFIX (XFIX11)", value=12.67, change_pct=-0.08,
            formatted_value="R$ 12,67", formatted_change="-0,08%", direction="down",
            reference_date=d, source="Offline Fixture", available=True,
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
            reference_date=d, year_current="2026", year_next="2027",
            ipca_current=5.17, ipca_next=5.19, selic_current=13.75, selic_next=13.00,
            pib_current=1.70, pib_next=0.90, cambio_current=5.60, cambio_next=5.50,
            available=True,
        ),
        chart_series=RelativeSeries(
            dates=["28/11", "01/12", "02/12", "03/12", "04/12"],
            ibov_pct=[0.0, 0.4, -0.3, -0.5, -0.8],
            sp500_pct=[0.0, 0.2, 0.5, -0.4, -1.5],
            dolar_pct=[0.0, -0.3, 0.2, 0.8, 1.3],
        ),
    )
    market.regime = compute_market_regime(market)
    market.analytics = compute_market_analytics(market)

    bundle = FetchedNewsBundle(
        collected_at_brt=ts,
        items=[
            NewsItem(
                id="BR1", axis="brasil",
                title="Ibovespa recua com cautela externa e ajustes na curva DI",
                url="https://valor.globo.com/financas/offline-demo-1",
                domain="valor.globo.com",
                snippet="Investidores calibram exposição em bolsa diante de juros longos nos EUA e fluxo estrangeiro moderado.",
            ),
            NewsItem(
                id="BR2", axis="brasil",
                title="Copom mantém postura vigilante para inflação de serviços",
                url="https://www.infomoney.com.br/mercados/offline-demo-2",
                domain="infomoney.com.br",
                snippet="Com Selic em patamar restritivo, mercado monitora leitura de atividade e metas fiscais.",
            ),
            NewsItem(
                id="IM1", axis="imobiliario",
                title="IFIX mostra resiliência com foco em fundos de papel pós-fixados",
                url="https://valorinveste.globo.com/produtos/fundos-imobiliarios/offline-demo-3",
                domain="valorinveste.globo.com",
                snippet="Distribuições atreladas ao CDI mantêm atratividade frente aos títulos públicos.",
            ),
        ],
    )
    agenda = EconomicAgenda(
        collected_at_brt=ts,
        events=[
            AgendaEvent(when_brt="08/12 09:00 BRT", region="BR", event="Pesquisa Mensal de Comércio (IBGE)", impact="MÉDIO", source="IBGE"),
            AgendaEvent(when_brt="10/12 09:00 BRT", region="BR", event="Pesquisa Mensal de Serviços (IBGE)", impact="ALTO", source="IBGE"),
        ],
    )
    return market, bundle, agenda


class NewsletterV4:
    """Orquestrador da newsletter Tinoco.io V4."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.destinatarios: list[str] = [
            e.strip() for e in os.getenv("DESTINATARIOS", "").split(",") if e.strip()
        ]
        self.logo_url: str = os.getenv("LOGO_URL", "").strip()
        self.public_base_url: str = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
        self.send_at: str = os.getenv("SEND_AT", "07:30").strip()
        self.skip_non_business_days: bool = (
            os.getenv("SKIP_NON_BUSINESS_DAYS", "true").strip().lower() not in ("false", "0", "no")
        )
        self.sender = EmailSender()
        self.telegram = TelegramSender()
        self.store = SubscriberStore(db_path or DEFAULT_DB_PATH)

        logger.info(
            f"Tinoco.io V4 pronto | Email={self.sender.provider} ({self.sender.send_mode}) | "
            f"Telegram={'ativo' if self.telegram.enabled else 'inativo'} | Agendado={self.send_at} BRT"
        )

    @staticmethod
    def _sent_marker(date_iso: str) -> Path:
        return BASE_DIR / f".sent_{date_iso}"

    def already_sent_today(self, date_iso: str) -> bool:
        return self._sent_marker(date_iso).exists()

    def mark_as_sent(self, date_iso: str) -> None:
        self._sent_marker(date_iso).write_text(datetime.now(BRT_TZ).isoformat(), encoding="utf-8")

    def _validate_runtime_env(
        self,
        preview: bool,
        mock_llm: bool,
        offline: bool,
        recipients: list[str],
    ) -> None:
        """Valida variáveis necessárias ao modo escolhido."""
        missing: list[str] = []

        if not mock_llm:
            fallbacks = os.getenv("MODEL_FALLBACKS", "").strip()
            if not fallbacks:
                provider = os.getenv("LLM_PROVIDER", "openrouter").strip().lower()
                if provider == "openrouter" and not (os.getenv("OPEN_ROUTER_API") or os.getenv("OPENROUTER_API_KEY")):
                    missing.append("OPEN_ROUTER_API")
                elif provider == "openai" and not os.getenv("OPENAI_API_KEY"):
                    missing.append("OPENAI_API_KEY")

        if not preview:
            if not recipients:
                missing.append("DESTINATARIOS (ou assinantes ativos no SQLite)")
            if self.sender.provider == "resend":
                if not self.sender.resend_api_key:
                    missing.append("RESEND_API_KEY")
                if not self.sender.email_from:
                    missing.append("EMAIL_FROM")
            else:
                if not self.sender.email_address:
                    missing.append("EMAIL_ADDRESS")
                if not self.sender.email_password:
                    missing.append("EMAIL_PASSWORD")

        if missing:
            raise EnvironmentError(
                f"Variáveis de ambiente obrigatórias ausentes: {', '.join(missing)}"
            )

    def _resolve_logo(self, preview: bool) -> tuple[str, bool, Optional[Path]]:
        """Resolve logo para URL externa, base64 (preview), CID (e-mail) ou fallback tipográfico."""
        if self.logo_url.startswith(("http://", "https://")):
            return self.logo_url, False, None

        if LOCAL_LOGO_PATH.exists():
            if preview:
                b64 = base64.b64encode(LOCAL_LOGO_PATH.read_bytes()).decode("ascii")
                return f"data:image/png;base64,{b64}", True, None
            return "cid:tinoco-logo", True, LOCAL_LOGO_PATH

        return "", False, None

    @staticmethod
    def _encode_png_data_uri(png_path: Optional[Path]) -> str:
        if png_path is not None and png_path.exists():
            b64 = base64.b64encode(png_path.read_bytes()).decode("ascii")
            return f"data:image/png;base64,{b64}"
        return ""

    @staticmethod
    def _should_open_browser(no_open: bool) -> bool:
        if no_open:
            return False
        if sys.platform.startswith("linux") and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
            return False
        return True

    def run(
        self,
        preview: bool = False,
        mock_llm: bool = False,
        offline: bool = False,
        force: bool = False,
        ignore_calendar: bool = False,
        no_open: bool = False,
        no_telegram: bool = False,
    ) -> int:
        """Executa o pipeline V4 completo e retorna código de saída (0 = ok/pulado, 1 = erro)."""
        now_brt = datetime.now(BRT_TZ)
        date_iso = now_brt.strftime("%Y-%m-%d")
        date_br = now_brt.strftime("%d/%m/%Y")

        if self.skip_non_business_days and not (force or ignore_calendar):
            is_biz, reason = is_b3_business_day(now_brt.date())
            if not is_biz:
                logger.info(f"Execução ignorada ({reason}). Use --ignore-calendar ou --force para rodar.")
                return 0

        if not preview and not force and self.already_sent_today(date_iso):
            logger.info(f"Newsletter de {date_br} já enviada (.sent_{date_iso}). Pulando.")
            return 0

        logger.info(f"=== Tinoco.io V4 | Iniciando {date_br} (preview={preview}, mock_llm={mock_llm}) ===")
        start_time = time.time()

        try:
            active_subs: list[dict[str, str]] = []
            recipient_emails: list[str] = []
            if not preview:
                self.store.seed_from_env(self.destinatarios)
                active_subs = self.store.list_active()
                recipient_emails = [s["email"] for s in active_subs]

            self._validate_runtime_env(
                preview=preview,
                mock_llm=mock_llm,
                offline=offline,
                recipients=recipient_emails,
            )

            # 1. Coleta concorrente: Mercado + Notícias RSS/Tavily + Agenda IBGE/Macro
            if offline:
                logger.info("Passo 1/5 — Carregando fixtures offline V4...")
                market, news_bundle, agenda = _build_offline_fixtures(now_brt)
            else:
                logger.info("Passo 1/5 — Coletando mercado, notícias (RSS+Tavily) e agenda em paralelo...")
                with ThreadPoolExecutor(max_workers=3) as pool:
                    f_market = pool.submit(collect_market_snapshot)
                    f_news = pool.submit(fetch_news_bundle)
                    f_agenda = pool.submit(fetch_economic_agenda)
                    market = f_market.result()
                    news_bundle = f_news.result()
                    agenda = f_agenda.result()

            # 2. Editorial Estruturado + Memória + Fallback LLM + Quality Gate
            logger.info("Passo 2/5 — Gerando editorial contextualizado e executando Quality Gate...")
            editorial, warnings = generate_editorial(
                market=market,
                news_bundle=news_bundle,
                editions_dir=EDITIONS_DIR,
                today_iso=date_iso,
                agenda=agenda,
                mock_llm=mock_llm,
            )

            # 3. Geração do gráfico de desempenho 5d
            logger.info("Passo 3/5 — Gerando gráfico relativo de pregões...")
            target_dir = PREVIEWS_DIR if preview else EDITIONS_DIR
            target_dir.mkdir(parents=True, exist_ok=True)
            chart_name = f"preview_{date_iso}_chart.png" if preview else f"{date_iso}_chart.png"
            chart_file = generate_performance_chart(market.chart_series, target_dir / chart_name)

            sources_used = sorted({n.fonte for n in editorial.noticias_brasil})
            subject = f"Tinoco.io | {editorial.assunto}"
            web_url = f"{self.public_base_url}/edicoes/{date_iso}" if self.public_base_url else ""

            edition = EditionRecord(
                date_iso=date_iso,
                date_br=date_br,
                generated_at_brt=now_brt.strftime("%d/%m/%Y %H:%M"),
                reading_time=estimate_reading_time(editorial),
                subject=subject,
                market=market,
                editorial=editorial,
                agenda=agenda,
                sources_used=sources_used,
                quality_warnings=warnings,
                web_url=web_url,
                chart_path=chart_file.name if chart_file else "",
                sent=False,
            )

            # 4. Renderização
            logger.info("Passo 4/5 — Renderizando template V4 (HTML e texto puro)...")
            logo_src, logo_is_cid, cid_logo_path = self._resolve_logo(preview=preview)

            if preview:
                chart_src = self._encode_png_data_uri(chart_file)
                html_final = render_newsletter_html(
                    edition,
                    logo_src=logo_src,
                    logo_is_cid=logo_is_cid,
                    chart_src=chart_src,
                )
                preview_html = PREVIEWS_DIR / f"preview_{date_iso}.html"
                preview_json = PREVIEWS_DIR / f"preview_{date_iso}.json"
                preview_html.write_text(html_final, encoding="utf-8")
                preview_json.write_text(edition.model_dump_json(indent=2), encoding="utf-8")
                elapsed = time.time() - start_time
                logger.info(f"=== Preview V4 salvo em {preview_html} ({elapsed:.1f}s) — Nenhum e-mail enviado ===")
                if self._should_open_browser(no_open=no_open):
                    webbrowser.open(preview_html.resolve().as_uri())
                return 0

            # Versão Web (salva para o FastAPI servir em /edicoes/{date_iso})
            web_logo_src = self.logo_url if self.logo_url.startswith(("http://", "https://")) else (
                "/assets/logo-header.png" if LOCAL_LOGO_PATH.exists() else ""
            )
            web_chart_src = f"/edicoes/{date_iso}/chart.png" if chart_file else ""
            html_web = render_newsletter_html(
                edition,
                logo_src=web_logo_src,
                logo_is_cid=False,
                chart_src=web_chart_src,
            )
            edition_html_path = EDITIONS_DIR / f"{date_iso}.html"
            edition_json_path = EDITIONS_DIR / f"{date_iso}.json"
            edition_html_path.write_text(html_web, encoding="utf-8")
            edition_json_path.write_text(edition.model_dump_json(indent=2), encoding="utf-8")

            # Versão E-mail (CID em SMTP, HTTPS em Resend; link de descadastro individual quando houver PUBLIC_BASE_URL)
            if self.sender.provider == "resend":
                email_chart_src = f"{self.public_base_url}/edicoes/{date_iso}/chart.png" if (self.public_base_url and chart_file) else ""
                cid_attachments: dict[str, Path] = {}
            else:
                email_chart_src = "cid:tinoco-chart" if chart_file else ""
                cid_attachments = {}
                if cid_logo_path is not None:
                    cid_attachments["tinoco-logo"] = cid_logo_path
                if chart_file is not None:
                    cid_attachments["tinoco-chart"] = chart_file

            per_recipient_content: dict[str, tuple[str, str, str]] = {}
            for sub in active_subs:
                unsub_url = (
                    f"{self.public_base_url}/unsubscribe/{sub['unsubscribe_token']}"
                    if self.public_base_url
                    else ""
                )
                r_html = render_newsletter_html(
                    edition,
                    logo_src=logo_src,
                    logo_is_cid=logo_is_cid,
                    chart_src=email_chart_src,
                    unsubscribe_url=unsub_url,
                )
                r_text = render_newsletter_text(edition, unsubscribe_url=unsub_url)
                per_recipient_content[sub["email"]] = (r_html, r_text, unsub_url)

            default_html = render_newsletter_html(
                edition,
                logo_src=logo_src,
                logo_is_cid=logo_is_cid,
                chart_src=email_chart_src,
            )
            default_text = render_newsletter_text(edition)

            # 5. Envio e Espelhamento Telegram
            logger.info("Passo 5/5 — Enviando e-mails e espelhando no Telegram...")
            resultado = self.sender.send_newsletter(
                recipients=recipient_emails,
                subject=subject,
                html_content=default_html,
                text_content=default_text,
                cid_attachments=cid_attachments,
                per_recipient_content=per_recipient_content,
            )
            self.store.log_delivery(date_iso, "email", len(recipient_emails), "sent", resultado)

            if not no_telegram and self.telegram.enabled:
                tg_ok = self.telegram.send_edition(edition, chart_path=chart_file)
                self.store.log_delivery(
                    date_iso,
                    "telegram",
                    1 if tg_ok else 0,
                    "sent" if tg_ok else "failed",
                )

            edition.sent = True
            edition_json_path.write_text(edition.model_dump_json(indent=2), encoding="utf-8")
            self.mark_as_sent(date_iso)

            elapsed = time.time() - start_time
            logger.info(f"=== Newsletter V4 concluída em {elapsed:.1f}s — {resultado} ===")
            return 0

        except QualityGateError as qg_err:
            elapsed = time.time() - start_time
            logger.error(f"=== QUALITY GATE BLOQUEOU ENVIO ({elapsed:.1f}s): {qg_err} ===")
            if not preview:
                self.store.log_delivery(date_iso, "pipeline", 0, "blocked", str(qg_err))
                alert_body = (
                    f"A edição de {date_br} foi bloqueada antes do envio aos assinantes.\n\n"
                    "Motivos:\n- " + "\n- ".join(qg_err.reasons)
                )
                self.sender.send_admin_alert(
                    subject=f"[ALERTA Tinoco.io] Envio bloqueado pelo Quality Gate — {date_br}",
                    body=alert_body,
                )
                self.telegram.send_admin_alert(f"[ALERTA Tinoco.io] {alert_body}")
            return 1

        except Exception as exc:
            elapsed = time.time() - start_time
            logger.error(f"=== Pipeline falhou após {elapsed:.1f}s: {exc} ===", exc_info=True)
            if not preview:
                self.store.log_delivery(date_iso, "pipeline", 0, "failed", str(exc))
                self.sender.send_admin_alert(
                    subject=f"[ERRO Tinoco.io] Falha no pipeline — {date_br}",
                    body=f"O pipeline falhou após {elapsed:.1f}s.\n\nErro: {exc}",
                )
                self.telegram.send_admin_alert(f"[ERRO Tinoco.io {date_br}] {exc}")
            return 1


NewsletterV3 = NewsletterV4


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    """Interpreta os argumentos de linha de comando."""
    parser = argparse.ArgumentParser(description="Tinoco.io — Newsletter Mercado sem ruído (V4)")
    parser.add_argument("--now", action="store_true", help="Executa imediatamente e encerra (ideal para systemd/cron).")
    parser.add_argument("--preview", "--dry-run", dest="preview", action="store_true", help="Gera preview HTML e gráfico local sem enviar e-mail.")
    parser.add_argument("--mock-llm", action="store_true", help="Usa conteúdo editorial determinístico V4 com dados reais coletados.")
    parser.add_argument("--offline", action="store_true", help="Usa fixtures offline (sem consultas externas; útil com --preview --mock-llm).")
    parser.add_argument("--force", action="store_true", help="Ignora marcador .sent_YYYY-MM-DD e calendário B3.")
    parser.add_argument("--ignore-calendar", action="store_true", help="Executa mesmo em fins de semana e feriados B3.")
    parser.add_argument("--no-open", action="store_true", help="Não abre o navegador após gerar o preview.")
    parser.add_argument("--no-telegram", action="store_true", help="Desabilita espelhamento automático no Telegram.")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    """Ponto de entrada da CLI."""
    args = parse_args(argv)
    app = NewsletterV4()

    if args.now or args.preview or args.force:
        return app.run(
            preview=args.preview,
            mock_llm=args.mock_llm,
            offline=args.offline,
            force=args.force,
            ignore_calendar=args.ignore_calendar,
            no_open=args.no_open,
            no_telegram=args.no_telegram,
        )

    logger.info(
        f"Modo agendado ativo. Execução diária configurada para {app.send_at} BRT. "
        "Em servidores Linux, prefira systemd timer ou cron com `--now`."
    )
    schedule.every().day.at(app.send_at).do(
        app.run,
        ignore_calendar=args.ignore_calendar,
        no_telegram=args.no_telegram,
    )

    try:
        while True:
            schedule.run_pending()
            time.sleep(30)
    except KeyboardInterrupt:
        logger.info("Scheduler interrompido pelo usuário.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
