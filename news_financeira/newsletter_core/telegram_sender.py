"""Espelhamento automático da newsletter e alertas técnicos via Telegram Bot API."""

from __future__ import annotations

import html
import logging
import os
from pathlib import Path
from typing import Optional

import httpx

from .schemas import EditionRecord

logger = logging.getLogger("newsletter")


class TelegramSender:
    """Envia resumo formatado da edição e gráfico para um canal/chat Telegram."""

    def __init__(
        self,
        bot_token: Optional[str] = None,
        chat_id: Optional[str] = None,
        admin_chat_id: Optional[str] = None,
        enabled: Optional[bool] = None,
    ) -> None:
        self.bot_token = (bot_token if bot_token is not None else os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
        self.chat_id = (chat_id if chat_id is not None else os.getenv("TELEGRAM_CHAT_ID", "")).strip()
        self.admin_chat_id = (
            admin_chat_id if admin_chat_id is not None else (os.getenv("TELEGRAM_ADMIN_CHAT_ID") or self.chat_id)
        ).strip()

        if enabled is not None:
            self.enabled = enabled
        else:
            raw_flag = os.getenv("TELEGRAM_ENABLED", "").strip().lower()
            if raw_flag in ("true", "1", "yes"):
                self.enabled = bool(self.bot_token and self.chat_id)
            elif raw_flag in ("false", "0", "no"):
                self.enabled = False
            else:
                self.enabled = bool(self.bot_token and self.chat_id)

    @staticmethod
    def format_edition_message(edition: EditionRecord) -> str:
        """Formata o resumo compacto da edição em HTML seguro para Telegram."""
        m = edition.market
        e = edition.editorial
        esc = html.escape

        panel_parts: list[str] = []
        if m.ibov.available:
            panel_parts.append(f"Ibov {esc(m.ibov.formatted_value)} ({esc(m.ibov.formatted_change)})")
        if m.dolar.available:
            panel_parts.append(f"Dólar {esc(m.dolar.formatted_value)} ({esc(m.dolar.formatted_change)})")
        if m.sp500.available:
            panel_parts.append(f"S&amp;P {esc(m.sp500.formatted_value)} ({esc(m.sp500.formatted_change)})")
        if m.btc.available:
            panel_parts.append(f"BTC {esc(m.btc.formatted_value)} ({esc(m.btc.formatted_change)})")

        bullets_txt = "\n".join(f"• {esc(b)}" for b in e.resumo_rapido[:3])

        lines = [
            f"<b>Tinoco.io | Mercado sem ruído</b> — {esc(edition.date_br)}",
            f"<b>Regime:</b> {esc(m.regime.label)}",
            "",
            f"<i>{esc(e.saudacao)}</i>",
            "",
            "<b>Painel:</b> " + " | ".join(panel_parts),
            "",
            "<b>Em 30 segundos:</b>",
            bullets_txt,
            "",
            f"<b>O que isso muda?</b>\n{esc(e.o_que_isso_muda)}",
        ]
        if edition.web_url:
            safe_url = html.escape(edition.web_url, quote=True)
            lines.extend(["", f'<a href="{safe_url}">Ler edição completa no navegador →</a>'])

        return "\n".join(lines)[:4000]

    def send_edition(
        self,
        edition: EditionRecord,
        chart_path: Optional[Path] = None,
        client: Optional[httpx.Client] = None,
    ) -> bool:
        """Publica a edição (opcionalmente com gráfico PNG) no chat/canal Telegram."""
        if not self.enabled or not self.bot_token or not self.chat_id:
            logger.info("Telegram desabilitado ou sem credenciais; pulando espelhamento.")
            return False

        own_client = client is None
        if own_client:
            client = httpx.Client(timeout=20.0)

        assert client is not None
        base_url = f"https://api.telegram.org/bot{self.bot_token}"
        try:
            if chart_path is not None and chart_path.exists():
                caption = (
                    f"<b>Tinoco.io | {html.escape(edition.date_br)}</b> — "
                    f"Regime {html.escape(edition.market.regime.label)}"
                )
                with chart_path.open("rb") as fh:
                    resp_photo = client.post(
                        f"{base_url}/sendPhoto",
                        data={"chat_id": self.chat_id, "caption": caption, "parse_mode": "HTML"},
                        files={"photo": (chart_path.name, fh, "image/png")},
                    )
                    resp_photo.raise_for_status()

            text_msg = self.format_edition_message(edition)
            resp_msg = client.post(
                f"{base_url}/sendMessage",
                json={
                    "chat_id": self.chat_id,
                    "text": text_msg,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
            )
            resp_msg.raise_for_status()
            logger.info(f"Edição espelhada no Telegram (chat_id={self.chat_id}).")
            return True
        except Exception as exc:
            logger.warning(f"Falha ao enviar edição no Telegram: {exc}")
            return False
        finally:
            if own_client:
                client.close()

    def send_admin_alert(self, text: str, client: Optional[httpx.Client] = None) -> bool:
        """Envia alerta técnico para o chat administrativo no Telegram."""
        if not self.bot_token or not self.admin_chat_id:
            return False

        own_client = client is None
        if own_client:
            client = httpx.Client(timeout=15.0)
        assert client is not None
        try:
            resp = client.post(
                f"https://api.telegram.org/bot{self.bot_token}/sendMessage",
                json={"chat_id": self.admin_chat_id, "text": text[:4000]},
            )
            resp.raise_for_status()
            return True
        except Exception as exc:
            logger.warning(f"Falha ao enviar alerta Telegram: {exc}")
            return False
        finally:
            if own_client:
                client.close()
