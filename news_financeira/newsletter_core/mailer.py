"""Envio seguro de e-mails HTML/texto (SMTP com privacidade, CID múltiplo, List-Unsubscribe e Resend)."""

from __future__ import annotations

import functools
import logging
import os
import smtplib
import time
from email.message import EmailMessage
from pathlib import Path
from typing import Optional

import httpx

logger = logging.getLogger("newsletter")


def retry(max_attempts: int = 3, base_delay: float = 3.0):
    """Decorator para retry com backoff exponencial."""

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as exc:
                    if attempt == max_attempts:
                        logger.error(f"{func.__name__} falhou após {max_attempts} tentativas: {exc}")
                        raise
                    delay = base_delay * (2 ** (attempt - 1))
                    logger.warning(
                        f"{func.__name__} — tentativa {attempt}/{max_attempts} falhou: {exc}. "
                        f"Retry em {delay:.0f}s..."
                    )
                    time.sleep(delay)

        return wrapper

    return decorator


class EmailSender:
    """Gerencia o envio via SMTP (individual ou BCC) ou API Resend."""

    def __init__(
        self,
        provider: Optional[str] = None,
        send_mode: Optional[str] = None,
        email_address: Optional[str] = None,
        email_password: Optional[str] = None,
        email_from: Optional[str] = None,
        smtp_host: Optional[str] = None,
        smtp_port: Optional[int] = None,
        resend_api_key: Optional[str] = None,
        admin_email: Optional[str] = None,
    ) -> None:
        self.provider = (provider or os.getenv("EMAIL_PROVIDER", "smtp")).strip().lower()
        self.send_mode = (send_mode or os.getenv("EMAIL_SEND_MODE", "individual")).strip().lower()
        self.email_address = (email_address if email_address is not None else os.getenv("EMAIL_ADDRESS", "")).strip()
        self.email_password = email_password if email_password is not None else os.getenv("EMAIL_PASSWORD", "")
        self.email_from = (email_from or os.getenv("EMAIL_FROM") or self.email_address).strip()
        self.smtp_host = (smtp_host or os.getenv("SMTP_HOST", "smtp.gmail.com")).strip()
        self.smtp_port = int(smtp_port if smtp_port is not None else os.getenv("SMTP_PORT", "587"))
        self.resend_api_key = (resend_api_key if resend_api_key is not None else os.getenv("RESEND_API_KEY", "")).strip()
        self.admin_email = (admin_email or os.getenv("ADMIN_EMAIL") or self.email_address).strip()

    def build_email_message(
        self,
        subject: str,
        html_content: str,
        text_content: str,
        to_addr: str,
        bcc_addrs: Optional[list[str]] = None,
        cid_logo_path: Optional[Path] = None,
        cid_attachments: Optional[dict[str, Path]] = None,
        unsubscribe_url: str = "",
    ) -> EmailMessage:
        """Constrói EmailMessage multipart/alternative com CIDs opcionais e headers RFC 8058."""
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.email_from
        msg["To"] = to_addr
        if bcc_addrs:
            msg["Bcc"] = ", ".join(bcc_addrs)

        clean_unsub = (unsubscribe_url or "").strip()
        if clean_unsub.startswith(("http://", "https://")):
            msg["List-Unsubscribe"] = f"<{clean_unsub}>"
            msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"

        fallback_text = text_content or (
            "Tinoco.io | Mercado sem ruído. "
            "Para visualizar esta edição, use um cliente de e-mail compatível com HTML."
        )
        msg.set_content(fallback_text, subtype="plain", charset="utf-8")
        msg.add_alternative(html_content, subtype="html", charset="utf-8")

        merged_cids: dict[str, Path] = {}
        if cid_logo_path is not None:
            merged_cids["tinoco-logo"] = cid_logo_path
        if cid_attachments:
            merged_cids.update(cid_attachments)

        html_part = msg.get_payload()[-1]
        for cid_name, file_path in merged_cids.items():
            if file_path is not None and file_path.exists():
                ext = file_path.suffix.lstrip(".").lower() or "png"
                subtype = "jpeg" if ext in ("jpg", "jpeg") else ext
                clean_cid = cid_name.strip("<>")
                html_part.add_related(
                    file_path.read_bytes(),
                    maintype="image",
                    subtype=subtype,
                    cid=f"<{clean_cid}>",
                    disposition="inline",
                    filename=file_path.name,
                )

        return msg

    @staticmethod
    def build_resend_payload(
        from_addr: str,
        to_addr: str,
        subject: str,
        html_content: str,
        text_content: str,
        unsubscribe_url: str = "",
    ) -> dict:
        """Monta o payload JSON esperado pela API do Resend (com List-Unsubscribe opcional)."""
        payload: dict = {
            "from": from_addr,
            "to": [to_addr],
            "subject": subject,
            "html": html_content,
            "text": text_content,
        }
        clean_unsub = (unsubscribe_url or "").strip()
        if clean_unsub.startswith(("http://", "https://")):
            payload["headers"] = {
                "List-Unsubscribe": f"<{clean_unsub}>",
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
            }
        return payload

    @retry(max_attempts=3, base_delay=3.0)
    def send_newsletter(
        self,
        recipients: list[str],
        subject: str,
        html_content: str,
        text_content: str,
        cid_logo_path: Optional[Path] = None,
        cid_attachments: Optional[dict[str, Path]] = None,
        per_recipient_content: Optional[dict[str, tuple[str, str, str]]] = None,
    ) -> str:
        """
        Envia a newsletter respeitando privacidade dos destinatários.

        `per_recipient_content` mapeia `email -> (html, text, unsubscribe_url)` quando cada
        assinante possui link exclusivo de descadastro.
        """
        clean_recipients = [r.strip() for r in recipients if r.strip()]
        if not clean_recipients:
            raise ValueError("Nenhum destinatário válido configurado para envio.")

        if self.provider == "resend":
            return self._send_via_resend(
                clean_recipients,
                subject,
                html_content,
                text_content,
                per_recipient_content=per_recipient_content,
            )
        if self.provider == "smtp":
            return self._send_via_smtp(
                clean_recipients,
                subject,
                html_content,
                text_content,
                cid_logo_path=cid_logo_path,
                cid_attachments=cid_attachments,
                per_recipient_content=per_recipient_content,
            )
        raise ValueError(f"EMAIL_PROVIDER inválido: '{self.provider}'. Use 'smtp' ou 'resend'.")

    def _send_via_smtp(
        self,
        recipients: list[str],
        subject: str,
        html_content: str,
        text_content: str,
        cid_logo_path: Optional[Path] = None,
        cid_attachments: Optional[dict[str, Path]] = None,
        per_recipient_content: Optional[dict[str, tuple[str, str, str]]] = None,
    ) -> str:
        if not self.email_address or not self.email_password:
            raise EnvironmentError("EMAIL_ADDRESS e EMAIL_PASSWORD são obrigatórios para provider smtp.")

        effective_mode = "individual" if per_recipient_content else self.send_mode

        with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=30) as smtp:
            smtp.starttls()
            smtp.login(self.email_address, self.email_password)

            if effective_mode == "bcc" and len(recipients) > 1:
                msg = self.build_email_message(
                    subject=subject,
                    html_content=html_content,
                    text_content=text_content,
                    to_addr=self.email_from,
                    bcc_addrs=recipients,
                    cid_logo_path=cid_logo_path,
                    cid_attachments=cid_attachments,
                )
                smtp.send_message(msg)
            else:
                for recipient in recipients:
                    r_html, r_text, r_unsub = (
                        per_recipient_content.get(recipient, (html_content, text_content, ""))
                        if per_recipient_content
                        else (html_content, text_content, "")
                    )
                    msg = self.build_email_message(
                        subject=subject,
                        html_content=r_html,
                        text_content=r_text,
                        to_addr=recipient,
                        cid_logo_path=cid_logo_path,
                        cid_attachments=cid_attachments,
                        unsubscribe_url=r_unsub,
                    )
                    smtp.send_message(msg)

        logger.info(f"Newsletter enviada via SMTP ({effective_mode}) para {len(recipients)} destinatário(s).")
        return f"Email HTML enviado via SMTP ({len(recipients)} destinatário(s))"

    def _send_via_resend(
        self,
        recipients: list[str],
        subject: str,
        html_content: str,
        text_content: str,
        per_recipient_content: Optional[dict[str, tuple[str, str, str]]] = None,
    ) -> str:
        if not self.resend_api_key:
            raise EnvironmentError("RESEND_API_KEY é obrigatório quando EMAIL_PROVIDER=resend.")
        if not self.email_from:
            raise EnvironmentError("EMAIL_FROM (ou EMAIL_ADDRESS) é obrigatório para Resend.")

        headers = {
            "Authorization": f"Bearer {self.resend_api_key}",
            "Content-Type": "application/json",
        }
        with httpx.Client(timeout=20.0) as client:
            for recipient in recipients:
                r_html, r_text, r_unsub = (
                    per_recipient_content.get(recipient, (html_content, text_content, ""))
                    if per_recipient_content
                    else (html_content, text_content, "")
                )
                payload = self.build_resend_payload(
                    from_addr=self.email_from,
                    to_addr=recipient,
                    subject=subject,
                    html_content=r_html,
                    text_content=r_text,
                    unsubscribe_url=r_unsub,
                )
                resp = client.post("https://api.resend.com/emails", json=payload, headers=headers)
                resp.raise_for_status()

        logger.info(f"Newsletter enviada via Resend para {len(recipients)} destinatário(s).")
        return f"Email HTML enviado via Resend ({len(recipients)} destinatário(s))"

    def send_admin_alert(self, subject: str, body: str) -> bool:
        """Envia alerta técnico exclusivamente ao administrador quando o Quality Gate falha."""
        target = self.admin_email or self.email_address
        if not target:
            logger.warning("ADMIN_EMAIL não configurado; alerta técnico não enviado.")
            return False

        try:
            if self.provider == "resend":
                if not self.resend_api_key or not self.email_from:
                    return False
                with httpx.Client(timeout=20.0) as client:
                    resp = client.post(
                        "https://api.resend.com/emails",
                        json={
                            "from": self.email_from,
                            "to": [target],
                            "subject": subject,
                            "text": body,
                        },
                        headers={
                            "Authorization": f"Bearer {self.resend_api_key}",
                            "Content-Type": "application/json",
                        },
                    )
                    resp.raise_for_status()
            else:
                if not self.email_address or not self.email_password:
                    return False
                msg = EmailMessage()
                msg["Subject"] = subject
                msg["From"] = self.email_from
                msg["To"] = target
                msg.set_content(body, subtype="plain", charset="utf-8")
                with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=30) as smtp:
                    smtp.starttls()
                    smtp.login(self.email_address, self.email_password)
                    smtp.send_message(msg)

            logger.info(f"Alerta técnico enviado ao administrador: {target}")
            return True
        except Exception as exc:
            logger.error(f"Falha ao enviar alerta ao administrador ({target}): {exc}")
            return False
