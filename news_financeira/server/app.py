"""API FastAPI e Arquivo Web da Tinoco.io (inscrições, 1-click unsubscribe e edições)."""

from __future__ import annotations

import hmac
import html
import json
import os
import re
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse

from newsletter_core.schemas import EditionRecord
from newsletter_core.subscribers import SubscriberStore

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

_DATE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _load_editions_metadata(editions_dir: Path, limit: int = 20) -> list[dict[str, str]]:
    """Lista metadados das edições salvas em ordem decrescente de data."""
    if not editions_dir.exists():
        return []

    records: list[dict[str, str]] = []
    json_files = sorted(
        (p for p in editions_dir.glob("*.json") if _DATE_ISO_RE.match(p.stem)),
        key=lambda p: p.stem,
        reverse=True,
    )
    for path in json_files[:limit]:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            rec = EditionRecord.model_validate(raw)
            records.append(
                {
                    "date_iso": rec.date_iso,
                    "date_br": rec.date_br,
                    "subject": rec.subject,
                    "saudacao": rec.editorial.saudacao,
                    "regime": rec.market.regime.label,
                    "reading_time": rec.reading_time,
                }
            )
        except Exception:
            continue
    return records


def _render_shell_page(title: str, body_html: str) -> str:
    """Renderiza página institucional minimalista Tinoco.io."""
    esc_title = html.escape(title)
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>{esc_title}</title>
    <style>
        body {{ font-family: Arial, Helvetica, sans-serif; background: #f8fafc; color: #1e293b; margin: 0; padding: 24px 14px; line-height: 1.6; }}
        .wrap {{ max-width: 680px; margin: 0 auto; background: #ffffff; border-radius: 12px; padding: 32px; box-shadow: 0 10px 25px rgba(15,23,42,0.06); }}
        .brand {{ font-family: Georgia, serif; font-size: 28px; font-weight: 700; color: #0f172a; margin: 0; }}
        .tag {{ font-size: 11px; font-weight: 700; color: #b45309; letter-spacing: 1.4px; text-transform: uppercase; margin: 4px 0 18px 0; }}
        .card {{ background: #f1f5f9; border-radius: 10px; padding: 20px; margin: 20px 0; }}
        input[type="email"], input[type="text"] {{ width: 100%; box-sizing: border-box; padding: 11px 12px; margin: 6px 0 12px 0; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 15px; }}
        button {{ background: #0f172a; color: #fdbb2d; font-weight: 700; border: 0; padding: 12px 20px; border-radius: 8px; cursor: pointer; font-size: 14px; }}
        .edition {{ border-bottom: 1px solid #e2e8f0; padding: 12px 0; }}
        .edition:last-child {{ border-bottom: 0; }}
        a {{ color: #1a2a6c; font-weight: 700; text-decoration: none; }}
        a:hover {{ text-decoration: underline; }}
        .muted {{ color: #64748b; font-size: 13px; }}
    </style>
</head>
<body>
    <div class="wrap">
        <div class="brand">Tinoco.io</div>
        <div class="tag">Mercado sem ru&iacute;do</div>
        {body_html}
    </div>
</body>
</html>"""


def create_app(
    editions_dir: Optional[Path] = None,
    db_path: Optional[Path] = None,
    assets_dir: Optional[Path] = None,
) -> FastAPI:
    """Factory do aplicativo FastAPI para servir arquivo web, inscrições e healthcheck."""
    resolved_editions = Path(editions_dir or os.getenv("EDITIONS_DIR", str(BASE_DIR / "edicoes")))
    resolved_db = Path(db_path or os.getenv("DB_PATH", str(BASE_DIR / "data" / "tinoco.db")))
    resolved_assets = Path(assets_dir or str(BASE_DIR / "assets"))

    store = SubscriberStore(resolved_db)
    app = FastAPI(title="Tinoco.io — Mercado sem ruído", version="4.0.0")

    @app.get("/health")
    def health() -> dict:
        stats = store.stats()
        editions = _load_editions_metadata(resolved_editions, limit=1)
        return {
            "status": "ok",
            "active_subscribers": stats["active_subscribers"],
            "latest_edition": editions[0]["date_iso"] if editions else None,
        }

    @app.get("/", response_class=HTMLResponse)
    def home() -> HTMLResponse:
        editions = _load_editions_metadata(resolved_editions, limit=10)
        editions_html = ""
        if editions:
            items_html = []
            for ed in editions:
                items_html.append(
                    f'<div class="edition">'
                    f'<div><a href="/edicoes/{html.escape(ed["date_iso"])}">{html.escape(ed["subject"])}</a></div>'
                    f'<div class="muted">{html.escape(ed["date_br"])} · {html.escape(ed["regime"])} · {html.escape(ed["reading_time"])}</div>'
                    f'<div style="font-size: 14px; color: #334155; margin-top: 4px;">{html.escape(ed["saudacao"])}</div>'
                    f"</div>"
                )
            editions_html = "".join(items_html)
        else:
            editions_html = '<p class="muted">Nenhuma edição publicada ainda.</p>'

        body = f"""
        <p>Resumo di&aacute;rio &agrave;s 07:30 BRT com dados reais de B3, c&acirc;mbio, Focus, juros, mundo e cripto &mdash; direto ao ponto.</p>
        <div class="card">
            <h2 style="margin-top: 0; font-size: 18px; color: #0f172a;">Receber gratuitamente por e-mail</h2>
            <form method="post" action="/subscribe">
                <label for="name" style="font-size: 13px; font-weight: 700;">Nome (opcional)</label>
                <input id="name" name="name" type="text" placeholder="Seu nome" />
                <label for="email" style="font-size: 13px; font-weight: 700;">E-mail</label>
                <input id="email" name="email" type="email" required placeholder="voce@exemplo.com" />
                <button type="submit">Inscrever-se</button>
            </form>
        </div>
        <h2 style="font-size: 18px; color: #0f172a; border-left: 4px solid #1a2a6c; padding-left: 10px;">&Uacute;ltimas Edi&ccedil;&otilde;es</h2>
        {editions_html}
        <p style="margin-top: 20px;"><a href="/edicoes">Ver arquivo completo &rarr;</a></p>
        """
        return HTMLResponse(_render_shell_page("Tinoco.io — Mercado sem ruído", body))

    @app.post("/subscribe")
    async def subscribe(request: Request):
        content_type = (request.headers.get("content-type") or "").lower()
        is_json = "application/json" in content_type

        if is_json:
            try:
                payload = await request.json()
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"JSON inválido: {exc}") from exc
            email = str(payload.get("email", ""))
            name = str(payload.get("name", ""))
        else:
            raw_body = (await request.body()).decode("utf-8", errors="replace")
            parsed = parse_qs(raw_body)
            email = (parsed.get("email") or [""])[0]
            name = (parsed.get("name") or [""])[0]

        try:
            created, token, message = store.add_subscriber(email=email, name=name, source="web")
        except ValueError as exc:
            if is_json:
                return JSONResponse(status_code=400, content={"status": "error", "message": str(exc)})
            return HTMLResponse(
                _render_shell_page(
                    "Erro na inscrição — Tinoco.io",
                    f"<p style='color:#dc2626;font-weight:700;'>{html.escape(str(exc))}</p><p><a href='/'>Voltar</a></p>",
                ),
                status_code=400,
            )

        if is_json:
            return JSONResponse(
                status_code=201 if created else 200,
                content={"status": "ok", "created": created, "message": message, "unsubscribe_token": token},
            )

        return HTMLResponse(
            _render_shell_page(
                "Inscrição confirmada — Tinoco.io",
                f"<h2>Tudo certo!</h2><p>{html.escape(message)}</p><p><a href='/'>Voltar para as edi&ccedil;&otilde;es</a></p>",
            ),
            status_code=200,
        )

    @app.get("/unsubscribe/{token}", response_class=HTMLResponse)
    def unsubscribe_get(token: str) -> HTMLResponse:
        email = store.unsubscribe_by_token(token)
        if not email:
            raise HTTPException(status_code=404, detail="Token de descadastro inválido.")
        return HTMLResponse(
            _render_shell_page(
                "Descadastro confirmado — Tinoco.io",
                f"<h2>Descadastro realizado</h2><p>O e-mail <strong>{html.escape(email)}</strong> foi removido da lista.</p>"
                "<p class='muted'>Se mudou de ideia, voc&ecirc; pode se inscrever novamente na p&aacute;gina inicial.</p>"
                "<p><a href='/'>Ir para o in&iacute;cio</a></p>",
            )
        )

    @app.post("/unsubscribe/{token}")
    def unsubscribe_post(token: str) -> PlainTextResponse:
        """Compatível com RFC 8058 (List-Unsubscribe-Post: List-Unsubscribe=One-Click)."""
        email = store.unsubscribe_by_token(token)
        if not email:
            raise HTTPException(status_code=404, detail="Token inválido.")
        return PlainTextResponse(f"Unsubscribed: {email}", status_code=200)

    @app.get("/edicoes", response_class=HTMLResponse)
    def list_editions() -> HTMLResponse:
        editions = _load_editions_metadata(resolved_editions, limit=100)
        if not editions:
            body = "<p class='muted'>Nenhuma edi&ccedil;&atilde;o publicada ainda.</p><p><a href='/'>Voltar</a></p>"
        else:
            items = "".join(
                f'<div class="edition">'
                f'<a href="/edicoes/{html.escape(ed["date_iso"])}">{html.escape(ed["date_br"])} — {html.escape(ed["subject"])}</a>'
                f'<div class="muted">{html.escape(ed["regime"])} · {html.escape(ed["saudacao"])}</div>'
                f"</div>"
                for ed in editions
            )
            body = f"<h2>Arquivo de Edi&ccedil;&otilde;es</h2>{items}<p style='margin-top:18px;'><a href='/'>&larr; Voltar</a></p>"
        return HTMLResponse(_render_shell_page("Arquivo — Tinoco.io", body))

    @app.get("/edicoes/{date_iso}", response_class=HTMLResponse)
    def read_edition(date_iso: str) -> HTMLResponse:
        if not _DATE_ISO_RE.match(date_iso):
            raise HTTPException(status_code=404, detail="Data inválida.")
        html_path = resolved_editions / f"{date_iso}.html"
        if not html_path.exists():
            raise HTTPException(status_code=404, detail="Edição não encontrada.")
        raw_html = html_path.read_text(encoding="utf-8")
        # Garante que eventuais referências CID funcionem também na visualização web
        web_html = raw_html.replace("cid:tinoco-chart", f"/edicoes/{date_iso}/chart.png")
        web_html = web_html.replace("cid:tinoco-logo", "/assets/logo-header.png")
        return HTMLResponse(web_html)

    @app.get("/edicoes/{date_iso}/chart.png")
    def edition_chart(date_iso: str) -> FileResponse:
        if not _DATE_ISO_RE.match(date_iso):
            raise HTTPException(status_code=404, detail="Data inválida.")
        chart_path = resolved_editions / f"{date_iso}_chart.png"
        if not chart_path.exists():
            raise HTTPException(status_code=404, detail="Gráfico não encontrado.")
        return FileResponse(chart_path, media_type="image/png")

    @app.get("/assets/logo-header.png")
    def logo_asset() -> FileResponse:
        logo_path = resolved_assets / "logo-header.png"
        if not logo_path.exists():
            raise HTTPException(status_code=404, detail="Logo não encontrado.")
        return FileResponse(logo_path, media_type="image/png")

    @app.get("/admin/stats")
    def admin_stats(x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key")) -> dict:
        expected = os.getenv("ADMIN_API_KEY", "").strip()
        if not expected:
            raise HTTPException(status_code=503, detail="ADMIN_API_KEY não configurada no servidor.")
        if not x_admin_key or not hmac.compare_digest(x_admin_key, expected):
            raise HTTPException(status_code=401, detail="Chave administrativa inválida.")

        data = store.stats()
        data["editions_count"] = len(_load_editions_metadata(resolved_editions, limit=1000))
        return data

    return app


app = create_app()
