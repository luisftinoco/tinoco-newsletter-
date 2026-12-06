"""Armazenamento SQLite de assinantes e histórico de entregas (V4)."""

from __future__ import annotations

import logging
import re
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from .calendar_br import BRT_TZ

logger = logging.getLogger("newsletter")

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def validate_email_address(email: str) -> str:
    """Normaliza e valida formato básico de e-mail sem depender de pacote externo."""
    cleaned = (email or "").strip().lower()
    if not cleaned or len(cleaned) > 254 or not _EMAIL_RE.match(cleaned):
        raise ValueError(f"Endereço de e-mail inválido: '{email}'")
    return cleaned


class SubscriberStore:
    """Gerencia assinantes e logs de entrega em banco SQLite local."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS subscribers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    name TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active',
                    unsubscribe_token TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    unsubscribed_at TEXT DEFAULT '',
                    source TEXT DEFAULT 'web'
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS delivery_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date_iso TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    recipients_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    details TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def add_subscriber(
        self,
        email: str,
        name: str = "",
        source: str = "web",
    ) -> tuple[bool, str, str]:
        """
        Adiciona ou reativa um assinante.

        Returns:
            `(created_or_reactivated, unsubscribe_token, message)`.
        """
        clean_email = validate_email_address(email)
        clean_name = (name or "").strip()[:120]
        now_iso = datetime.now(BRT_TZ).isoformat()

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id, status, unsubscribe_token FROM subscribers WHERE email = ?",
                (clean_email,),
            ).fetchone()

            if existing:
                token = str(existing["unsubscribe_token"])
                if existing["status"] == "active":
                    return False, token, "E-mail já estava inscrito e ativo."
                conn.execute(
                    """
                    UPDATE subscribers
                    SET status = 'active',
                        name = CASE WHEN ? != '' THEN ? ELSE name END,
                        unsubscribed_at = ''
                    WHERE id = ?
                    """,
                    (clean_name, clean_name, existing["id"]),
                )
                conn.commit()
                return True, token, "Assinatura reativada com sucesso."

            token = secrets.token_urlsafe(24)
            conn.execute(
                """
                INSERT INTO subscribers (email, name, status, unsubscribe_token, created_at, source)
                VALUES (?, ?, 'active', ?, ?, ?)
                """,
                (clean_email, clean_name, token, now_iso, source),
            )
            conn.commit()
            return True, token, "Inscrição realizada com sucesso."

    def unsubscribe_by_token(self, token: str) -> Optional[str]:
        """Marca assinante como descadastrado usando seu token único."""
        clean_token = (token or "").strip()
        if not clean_token:
            return None

        now_iso = datetime.now(BRT_TZ).isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, email, status FROM subscribers WHERE unsubscribe_token = ?",
                (clean_token,),
            ).fetchone()
            if not row:
                return None
            if row["status"] != "unsubscribed":
                conn.execute(
                    "UPDATE subscribers SET status = 'unsubscribed', unsubscribed_at = ? WHERE id = ?",
                    (now_iso, row["id"]),
                )
                conn.commit()
            return str(row["email"])

    def list_active(self) -> list[dict[str, str]]:
        """Retorna lista ordenada de assinantes ativos (`email`, `name`, `unsubscribe_token`)."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT email, name, unsubscribe_token FROM subscribers WHERE status = 'active' ORDER BY id ASC"
            ).fetchall()
        return [
            {
                "email": str(r["email"]),
                "name": str(r["name"] or ""),
                "unsubscribe_token": str(r["unsubscribe_token"]),
            }
            for r in rows
        ]

    def seed_from_env(self, emails: list[str]) -> int:
        """Popula o banco a partir de `DESTINATARIOS` somente se não houver assinantes cadastrados."""
        with self._connect() as conn:
            count_row = conn.execute("SELECT COUNT(*) AS cnt FROM subscribers").fetchone()
            if count_row and int(count_row["cnt"]) > 0:
                return 0

        added = 0
        for raw_email in emails:
            try:
                created, _, _ = self.add_subscriber(raw_email, source="env_seed")
                if created:
                    added += 1
            except ValueError as exc:
                logger.warning(f"E-mail inválido ignorado no seed (.env): {exc}")
        if added:
            logger.info(f"Seed inicial no SQLite concluído: {added} assinante(s) importado(s).")
        return added

    def log_delivery(
        self,
        date_iso: str,
        channel: str,
        recipients_count: int,
        status: str,
        details: str = "",
    ) -> None:
        """Registra um evento de envio (email/telegram) no histórico."""
        now_iso = datetime.now(BRT_TZ).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO delivery_log (date_iso, channel, recipients_count, status, details, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (date_iso, channel, recipients_count, status, details[:500], now_iso),
            )
            conn.commit()

    def stats(self) -> dict:
        """Retorna métricas resumidas do banco de assinantes e último envio."""
        with self._connect() as conn:
            active = conn.execute(
                "SELECT COUNT(*) AS cnt FROM subscribers WHERE status = 'active'"
            ).fetchone()["cnt"]
            unsub = conn.execute(
                "SELECT COUNT(*) AS cnt FROM subscribers WHERE status = 'unsubscribed'"
            ).fetchone()["cnt"]
            last_del = conn.execute(
                "SELECT date_iso, channel, recipients_count, status, created_at "
                "FROM delivery_log ORDER BY id DESC LIMIT 1"
            ).fetchone()

        return {
            "active_subscribers": int(active),
            "unsubscribed_total": int(unsub),
            "last_delivery": dict(last_del) if last_del else None,
        }
