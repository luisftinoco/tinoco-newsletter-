# Deploy em Servidor Próprio — Tinoco.io Newsletter (V4)

Este guia descreve como rodar a newsletter **e o servidor web (inscrições + arquivo web + 1-click unsubscribe)** no seu servidor Linux próprio, sem depender de GitHub Actions.

---

## Pré-requisitos no servidor

1. Copie a pasta `news_financeira` para `/opt/tinoco-newsletter/news_financeira`.
2. Crie o `.env` a partir de `.env.example` e proteja as permissões:
   ```bash
   cp .env.example .env
   chmod 600 .env
   ```
   > Configure `PUBLIC_BASE_URL=https://seudominio.com.br` (ou URL do seu servidor) para habilitar **"Ler no navegador"** e **descadastro com 1 clique (`List-Unsubscribe`)**.
3. Valide o pipeline antes de agendar (gera HTML + gráfico local sem enviar e-mail):
   ```bash
   python 05.newsletter_v2.py --preview --ignore-calendar --no-open
   ```

---

## Opção 1: systemd (Timer diário + Serviço Web FastAPI) — Recomendado

```bash
# 1. Criar usuário de serviço e ambiente Python
sudo useradd -r -m -d /opt/tinoco-newsletter -s /bin/bash tinoco || true
python3 -m venv /opt/tinoco-newsletter/venv
/opt/tinoco-newsletter/venv/bin/pip install -r /opt/tinoco-newsletter/news_financeira/requirements.txt

# 2. Instalar serviço diário da newsletter (07:30 BRT seg-sex)
sudo cp deploy/tinoco-newsletter.service /etc/systemd/system/
sudo cp deploy/tinoco-newsletter.timer /etc/systemd/system/

# 3. Instalar servidor web FastAPI (porta 127.0.0.1:8000 — coloque Caddy/Nginx na frente)
sudo cp deploy/tinoco-web.service /etc/systemd/system/

sudo systemctl daemon-reload
sudo systemctl enable --now tinoco-newsletter.timer
sudo systemctl enable --now tinoco-web.service

# 4. Verificar
systemctl list-timers tinoco-newsletter.timer
curl -s http://127.0.0.1:8000/health
```

---

## Opção 2: Docker / Docker Compose (Web sempre ativo + Job diário)

```bash
# Subir servidor web em background (porta 8000)
docker compose up -d web

# Testar preview sem enviar e-mail
docker compose run --rm newsletter python 05.newsletter_v2.py --preview --ignore-calendar --no-open

# Disparar envio diário (agendar no cron/systemd)
docker compose run --rm newsletter
```

Os dados ficam persistidos nos volumes `./edicoes`, `./data` (SQLite `tinoco.db`), `./previews` e `./logs`.

---

## Opção 3: Cron com `flock`

Veja `deploy/cron.example` para exemplos prontos com `CRON_TZ=America/Sao_Paulo` e `flock` contra execuções duplicadas.
