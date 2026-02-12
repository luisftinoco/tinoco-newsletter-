"""
Tinoco.io — Newsletter "Mercado sem ruído"

Pipeline de 3 agentes IA (Pesquisador → Analista → Redator) que pesquisa
dados do mercado (Brasil + Global + Cripto), gera conteúdo estruturado
e envia email HTML com identidade Tinoco.io.

Uso:
    python 05.newsletter_v2.py --now      # Execução imediata
    python 05.newsletter_v2.py --force    # Ignora check de duplicata
    python 05.newsletter_v2.py            # Modo agendado (SEND_AT no .env)
"""

import os
import sys
import smtplib
import json
import re
import time
import functools
import logging
from datetime import datetime
from email.message import EmailMessage
from typing import Optional

import schedule
from dotenv import load_dotenv
from agno.agent import Agent
from agno.tools.tavily import TavilyTools
from agno.models.openrouter import OpenRouter

from templates import HTML_TEMPLATE

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------
REQUIRED_FIELDS = [
    "SAUDACAO", "TEMPO_LEITURA", "RESUMO_RAPIDO", "RESUMO_IBOV",
    "NOTICIAS_IBOV", "DOLAR_VALOR", "DOLAR_VARIACAO", "DOLAR_CLASSE",
    "IBOV_VALOR", "IBOV_VARIACAO", "IBOV_CLASSE", "CONTEUDO_ECONOMIA",
    "CONTEUDO_IMOBILIARIO", "BITE_SIZED", "OPORTUNIDADES",
    "CDI_VALOR", "IPCA_VALOR",
    "MUNDO_RESUMO", "CRIPTO_RESUMO", "O_QUE_ISSO_MUDA",
]

REQUIRED_ENV_VARS = [
    "OPEN_ROUTER_API", "EMAIL_ADDRESS", "EMAIL_PASSWORD",
    "DESTINATARIOS", "TAVILY_API_KEY",
]

SOURCE_ALLOWLIST = (
    "Fontes preferenciais (use sempre que possível): "
    "valor.globo.com, infomoney.com.br, b3.com.br, bcb.gov.br, ibge.gov.br, "
    "reuters.com, bloomberg.com, ft.com, investing.com, exame.com, estadao.com.br, "
    "coindesk.com, theblock.co, cointelegraph.com. "
    "Evite fontes fracas, agregadores desconhecidos ou sites de baixa credibilidade."
)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

def setup_logging(level_name: str = "INFO") -> logging.Logger:
    """Configura logging com saída em console e arquivo."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    logger = logging.getLogger("newsletter")
    logger.setLevel(level)

    if not logger.handlers:
        ch = logging.StreamHandler()
        ch.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S"
        ))
        logger.addHandler(ch)

        fh = logging.FileHandler("newsletter.log", encoding="utf-8")
        fh.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s"
        ))
        logger.addHandler(fh)

    return logger

logger = setup_logging(os.getenv("LOG_LEVEL", "INFO"))

# ---------------------------------------------------------------------------
# Retry decorator
# ---------------------------------------------------------------------------

def retry(max_attempts: int = 3, base_delay: float = 2.0):
    """Decorator para retry com backoff exponencial."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    if attempt == max_attempts:
                        logger.error(f"{func.__name__} falhou após {max_attempts} tentativas: {e}")
                        raise
                    delay = base_delay * (2 ** (attempt - 1))
                    logger.warning(
                        f"{func.__name__} — tentativa {attempt}/{max_attempts} falhou: {e}. "
                        f"Retry em {delay:.0f}s..."
                    )
                    time.sleep(delay)
        return wrapper
    return decorator


# ===========================================================================
# Classe Principal
# ===========================================================================

class NewsletterV2:
    """Orquestra o pipeline de geração e envio da newsletter Tinoco.io."""

    def __init__(self) -> None:
        load_dotenv()
        self._validate_env()

        self.email_address: str = os.getenv("EMAIL_ADDRESS")
        self.email_password: str = os.getenv("EMAIL_PASSWORD")
        self.destinatarios: list[str] = [
            e.strip()
            for e in os.getenv("DESTINATARIOS", "").split(",")
            if e.strip()
        ]
        self.api_key: str = os.getenv("OPEN_ROUTER_API")
        self.model_id: str = os.getenv("MODEL_ID", "deepseek/deepseek-v3.2")
        self.logo_url: str = os.getenv("LOGO_URL", "")
        self.send_at: str = os.getenv("SEND_AT", "07:30")

        logger.info(f"Modelo: {self.model_id}")
        logger.info(f"Destinatários: {', '.join(self.destinatarios)}")
        logger.info(f"Horário agendado: {self.send_at}")

    # ------------------------------------------------------------------
    # Validação
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_env() -> None:
        """Verifica se todas as variáveis de ambiente obrigatórias existem."""
        missing = [v for v in REQUIRED_ENV_VARS if not os.getenv(v)]
        if missing:
            raise EnvironmentError(
                f"Variáveis de ambiente faltando: {', '.join(missing)}. "
                "Verifique seu arquivo .env"
            )

    # ------------------------------------------------------------------
    # Email
    # ------------------------------------------------------------------

    @retry(max_attempts=3, base_delay=3.0)
    def envia_email_html(self, assunto: str, html_content: str, text_plain: str = "") -> str:
        """Envia email HTML para todos os destinatários configurados."""
        msg = EmailMessage()
        msg["Subject"] = assunto
        msg["From"] = self.email_address
        msg["To"] = ", ".join(self.destinatarios)

        fallback_text = text_plain or (
            "Tinoco.io | Mercado sem ruído. "
            "Para ver o conteúdo formatado, use um cliente de e-mail compatível com HTML."
        )
        msg.set_content(fallback_text)
        msg.add_alternative(html_content, subtype="html")

        with smtplib.SMTP("smtp.gmail.com", 587) as smtp:
            smtp.starttls()
            smtp.login(self.email_address, self.email_password)
            smtp.send_message(msg)

        logger.info(f"Email enviado para: {', '.join(self.destinatarios)}")
        return "Email HTML enviado com sucesso!"

    # ------------------------------------------------------------------
    # Agentes
    # ------------------------------------------------------------------

    def setup_agents(self) -> None:
        """Inicializa os 3 agentes do pipeline."""

        # 1. Agente Pesquisador — 3 eixos: Brasil + Global + Cripto
        self.researcher = Agent(
            name="Pesquisador de Mercado",
            role="Pesquisa dados e notícias em tempo real cobrindo Brasil, mercado global e cripto",
            model=OpenRouter(id=self.model_id, api_key=self.api_key, max_tokens=8192),
            tools=[TavilyTools()],
            instructions=[
                "Colete dados ATUAIS do mercado financeiro organizados em 3 BLOCOS:",
                "",
                "BLOCO 1 — BRASIL:",
                "- Ibovespa: pontuação, variação % do dia, principais altas/baixas.",
                "- Dólar comercial: cotação R$ e variação %.",
                "- CDI: taxa anual (ex: 14,15% a.a.).",
                "- IPCA acumulado 12 meses.",
                "- Selic: taxa atual.",
                "- 3-4 notícias principais do dia (B3, política monetária, fiscal, corporativo).",
                "- 1-2 notícias sobre mercado imobiliário e FIIs.",
                "",
                "BLOCO 2 — GLOBAL:",
                "- S&P 500 e Nasdaq: variação % do dia.",
                "- DXY (Dollar Index): valor e variação.",
                "- US Treasury 10Y: yield atual.",
                "- 1-2 eventos macro relevantes (Fed, CPI, payroll, earnings, China, Europa).",
                "",
                "BLOCO 3 — CRIPTO:",
                "- BTC: preço USD e variação % 24h.",
                "- ETH: preço USD e variação % 24h.",
                "- Narrativa principal do dia (ETF flows, onchain, regulação, etc.).",
                "- 1-2 notícias cripto relevantes.",
                "",
                "REGRAS:",
                f"- {SOURCE_ALLOWLIST}",
                "- Sempre forneça fonte (nome + URL) para cada informação.",
                "- Indique horário de referência dos dados (BRT).",
                "- Se um dado não estiver disponível, escreva 'Dado não disponível'.",
            ],
        )

        # 2. Agente Analista — tom "Mercado sem ruído"
        self.analyst = Agent(
            name="Analista Editorial Tinoco.io",
            role="Analista editorial com tom direto, preciso e leve — Tinoco.io: Mercado sem ruído",
            model=OpenRouter(id=self.model_id, api_key=self.api_key, max_tokens=8192),
            instructions=[
                "Você é o editor da Tinoco.io. Sua marca: 'Mercado sem ruído'.",
                "Seu tom: direto, inteligente, levemente irônico, sem hype.",
                "",
                "REGRAS EDITORIAIS (obrigatório):",
                "- PROIBIDO: metáforas genéricas ('escalando o Everest'), hype ('disparou!'), emojis excessivos.",
                "- OBRIGATÓRIO: cada bloco deve ter causa → efeito → implicação.",
                "- Regra de ouro: se o texto não muda a decisão do leitor, reescreva.",
                "- Use emojis com extrema moderação (máximo 1 por seção, se necessário).",
                "- Linguagem: clara, econômica, técnica sem ser pedante.",
                "",
                "Produza conteúdo para CADA seção abaixo:",
                "",
                "1. SAUDACAO: Entrada curta e direta (1 frase). Sem clichês.",
                "   Ex: 'Ibovespa bateu recorde. O detalhe importante: com fluxo estrangeiro.'",
                "2. TEMPO_LEITURA: Apenas o texto (ex: '4 min').",
                "3. RESUMO_RAPIDO: 3 bullets curtos com o essencial. Use HTML: <ul><li>...</li></ul>",
                "4. RESUMO_IBOV: Como foi o dia na B3. Causa e contexto. (3-4 frases).",
                "5. NOTICIAS_IBOV: 3-4 notícias com links. Formato: <b>título</b> - resumo - <a href='url'>Fonte</a>",
                "6. CONTEUDO_ECONOMIA: Dólar, juros, cenário macro Brasil. Causa → efeito. (3-4 frases).",
                "7. MUNDO_RESUMO: Mercado global (S&P, Nasdaq, DXY, Treasuries, eventos). (3-4 frases).",
                "8. CRIPTO_RESUMO: BTC, ETH, narrativa do dia. Sem hype. (2-3 frases).",
                "9. CONTEUDO_IMOBILIARIO: FIIs e mercado imobiliário. (2-3 frases).",
                "10. BITE_SIZED: 2-3 fatos rápidos e interessantes. Formato curto.",
                "11. OPORTUNIDADES: 2-3 pontos de atenção para posicionamento. Inclua riscos.",
                "12. O_QUE_ISSO_MUDA: Fechamento obrigatório. 1 parágrafo respondendo:",
                "    'O que muda na vida do investidor com tudo isso?' Implicação prática e direta.",
                "",
                "VALORES NUMÉRICOS (forneça separadamente):",
                "- DOLAR_VALOR: apenas número (ex: '5,42')",
                "- DOLAR_VARIACAO: com sinal (ex: '+0,85' ou '-1,20')",
                "- DOLAR_CLASSE: 'up' ou 'down'",
                "- IBOV_VALOR: apenas número (ex: '128.450')",
                "- IBOV_VARIACAO: com sinal (ex: '+1,35')",
                "- IBOV_CLASSE: 'up' ou 'down'",
                "- CDI_VALOR: taxa (ex: '14,15% a.a.')",
                "- IPCA_VALOR: acumulado (ex: '5,53%')",
            ],
        )

        # 3. Agente Redator (JSON Generator)
        self.copywriter = Agent(
            name="Estruturador JSON",
            role="Converte análise editorial em JSON puro com 20 campos obrigatórios",
            model=OpenRouter(id=self.model_id, api_key=self.api_key, max_tokens=8192),
            instructions=[
                "Transforme a análise em um objeto JSON com exatamente 20 chaves.",
                "",
                "REGRAS ABSOLUTAS:",
                "- Retorne APENAS o JSON puro. Sem markdown, sem ```, sem texto antes ou depois.",
                "- Todas as 20 chaves são OBRIGATÓRIAS.",
                "- Se faltar info, use dados brutos ou escreva 'Em atualização'.",
                "- Use HTML mínimo: apenas <b>, <a>, <ul><li> onde indicado.",
                "",
                "REGRAS DE TAMANHO (crítico — respeite rigorosamente):",
                "- Campos narrativos (RESUMO_IBOV, CONTEUDO_ECONOMIA, MUNDO_RESUMO, CRIPTO_RESUMO, etc.): máximo 2 frases curtas.",
                "- RESUMO_RAPIDO: máximo 3 bullets de 1 frase cada.",
                "- NOTICIAS_IBOV: máximo 3 notícias, formato ultra-conciso. Use URLs curtas.",
                "- Campos numéricos (DOLAR_VALOR, IBOV_VALOR, etc.): apenas o número, nada mais.",
                "- O JSON COMPLETO deve caber em menos de 4000 caracteres.",
                "- Se precisar cortar, corte texto — NUNCA omita uma chave.",
                "",
                "CHAVES (20):",
                '- "SAUDACAO": string (1 frase)',
                '- "TEMPO_LEITURA": string (ex: "4 min")',
                '- "RESUMO_RAPIDO": string HTML (<ul><li>3 bullets</li></ul>)',
                '- "RESUMO_IBOV": string (parágrafo B3)',
                '- "NOTICIAS_IBOV": string HTML (notícias com <b> e <a>)',
                '- "DOLAR_VALOR": string (ex: "5,42")',
                '- "DOLAR_VARIACAO": string (ex: "+0,85")',
                '- "DOLAR_CLASSE": "up" ou "down"',
                '- "IBOV_VALOR": string (ex: "128.450")',
                '- "IBOV_VARIACAO": string (ex: "+1,35")',
                '- "IBOV_CLASSE": "up" ou "down"',
                '- "CONTEUDO_ECONOMIA": string (macro Brasil)',
                '- "MUNDO_RESUMO": string (mercado global)',
                '- "CRIPTO_RESUMO": string (BTC/ETH/narrativa)',
                '- "CONTEUDO_IMOBILIARIO": string (FIIs)',
                '- "BITE_SIZED": string (fatos rápidos)',
                '- "OPORTUNIDADES": string (pontos de atenção)',
                '- "O_QUE_ISSO_MUDA": string (fechamento com implicação prática)',
                '- "CDI_VALOR": string (ex: "14,15% a.a.")',
                '- "IPCA_VALOR": string (ex: "5,53%")',
                "",
                "EXEMPLO:",
                '{"SAUDACAO":"Ibovespa em recorde. O detalhe: fluxo estrangeiro.","TEMPO_LEITURA":"5 min","RESUMO_RAPIDO":"<ul><li>Ibovespa +1,8%</li><li>Dólar cai</li><li>Fed mantém</li></ul>","RESUMO_IBOV":"B3 fechou em alta...","NOTICIAS_IBOV":"<b>Petrobras</b> - resumo <a href=\\"url\\">Valor</a>","DOLAR_VALOR":"5,19","DOLAR_VARIACAO":"-0,56","DOLAR_CLASSE":"down","IBOV_VALOR":"186.241","IBOV_VARIACAO":"+1,80","IBOV_CLASSE":"up","CONTEUDO_ECONOMIA":"Cenário macro...","MUNDO_RESUMO":"S&P subiu...","CRIPTO_RESUMO":"BTC a US$ 97k...","CONTEUDO_IMOBILIARIO":"FIIs...","BITE_SIZED":"Fato 1. Fato 2.","OPORTUNIDADES":"Atenção a...","O_QUE_ISSO_MUDA":"Para o investidor...","CDI_VALOR":"14,15% a.a.","IPCA_VALOR":"4,44%"}',
            ],
        )

        logger.info("Agentes configurados com sucesso.")

    # ------------------------------------------------------------------
    # Utilitários de parsing
    # ------------------------------------------------------------------

    @staticmethod
    def get_content(response) -> str:
        """Extrai o conteúdo textual da resposta de um agente Agno."""
        if hasattr(response, "content") and response.content:
            return response.content
        if hasattr(response, "get_content_as_string"):
            return response.get_content_as_string()
        if hasattr(response, "messages") and response.messages:
            last_msg = response.messages[-1]
            if last_msg.role == "assistant" and last_msg.content:
                return last_msg.content
        return str(response)

    def parse_json_response(self, raw: str) -> dict:
        """
        Tenta extrair JSON válido com múltiplas estratégias.

        1. Parse direto
        2. Remoção de markdown fences
        3. Extração de { ... } mais externo
        4. Limpeza de caracteres de controle
        5. Correção de aspas curvas, trailing commas, BOM
        6. Recuperação de JSON truncado (extrai campos completos)
        7. Fallback: dict vazio + log de diagnóstico
        """
        text = raw.strip()

        # Estratégia 1: parse direto
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Estratégia 2: remover markdown fences
        if "```" in text:
            match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
            if match:
                try:
                    return json.loads(match.group(1).strip())
                except json.JSONDecodeError:
                    pass

        # Estratégia 3: extrair { ... } mais externo
        first_brace = text.find("{")
        last_brace = text.rfind("}")
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            candidate = text[first_brace:last_brace + 1]
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                pass

        # Estratégia 4: limpar caracteres de controle
        if first_brace != -1 and last_brace != -1:
            candidate = text[first_brace:last_brace + 1]
            cleaned = candidate.replace("\n", " ").replace("\r", "").replace("\t", " ")
            cleaned = re.sub(r"[\x00-\x1f\x7f]", "", cleaned)
            try:
                return json.loads(cleaned)
            except json.JSONDecodeError as e:
                logger.error(f"JSON parse falhou mesmo após limpeza: {e}")

        # Estratégia 5: corrigir problemas comuns de LLMs
        if first_brace != -1 and last_brace != -1:
            candidate = text[first_brace:last_brace + 1]
            fixed = candidate.replace("\u201c", '"').replace("\u201d", '"')
            fixed = fixed.replace("\u2018", "'").replace("\u2019", "'")
            fixed = fixed.replace("\ufeff", "")
            fixed = re.sub(r",\s*([}\]])", r"\1", fixed)
            fixed = fixed.replace("\n", " ").replace("\r", "").replace("\t", " ")
            fixed = re.sub(r"[\x00-\x1f\x7f]", "", fixed)
            try:
                return json.loads(fixed)
            except json.JSONDecodeError:
                pass

        # Estratégia 6: recuperar JSON truncado
        if first_brace != -1:
            partial = text[first_brace:]
            # Limpar caracteres problemáticos
            partial = partial.replace("\u201c", '"').replace("\u201d", '"')
            partial = partial.replace("\u2018", "'").replace("\u2019", "'")
            partial = partial.replace("\ufeff", "")
            partial = partial.replace("\n", " ").replace("\r", "").replace("\t", " ")
            partial = re.sub(r"[\x00-\x1f\x7f]", "", partial)

            # Encontrar a última chave-valor completa (padrão: "KEY": "value")
            # Procurar última ocorrência de ", " seguido de aspas (separador entre campos)
            last_complete = None
            for m in re.finditer(r',\s*"[A-Z_]+":\s*"', partial):
                last_complete = m.start()

            if last_complete:
                # Cortar no último separador e fechar a string + objeto
                truncated = partial[:last_complete]
                # Verificar se o último valor está aberto (string não fechada)
                if truncated.count('"') % 2 != 0:
                    truncated += '"'
                truncated += "}"
                # Remover trailing commas
                truncated = re.sub(r",\s*}", "}", truncated)
                try:
                    recovered = json.loads(truncated)
                    logger.warning(
                        f"JSON truncado recuperado parcialmente: "
                        f"{len(recovered)} de 20 campos extraídos."
                    )
                    return recovered
                except json.JSONDecodeError:
                    pass

        # Estratégia 7: fallback vazio
        logger.error("Todas as estratégias de parse JSON falharam. Usando fallback vazio.")
        logger.error(f"Conteúdo bruto recebido (primeiros 2000 chars):\n{text[:2000]}")
        return {}

    def validate_newsletter_data(self, data: dict) -> dict:
        """Valida e preenche campos faltantes com mensagens de fallback."""
        for field in REQUIRED_FIELDS:
            value = data.get(field)
            if not value or value == "null" or str(value).strip() == "":
                data[field] = "Em atualização."
                logger.warning(f"Campo '{field}' ausente ou vazio — usando fallback.")
        return data

    # ------------------------------------------------------------------
    # Prevenção de envio duplicado
    # ------------------------------------------------------------------

    @staticmethod
    def _sent_marker() -> str:
        return f".sent_{datetime.now().strftime('%Y-%m-%d')}"

    def already_sent_today(self) -> bool:
        """Verifica se a newsletter já foi enviada hoje."""
        return os.path.exists(self._sent_marker())

    def mark_as_sent(self) -> None:
        """Marca que a newsletter foi enviada hoje."""
        with open(self._sent_marker(), "w") as f:
            f.write(datetime.now().isoformat())

    # ------------------------------------------------------------------
    # Pipeline principal
    # ------------------------------------------------------------------

    @retry(max_attempts=2, base_delay=5.0)
    def _run_agent(self, agent: Agent, prompt: str) -> str:
        """Executa um agente com retry automático."""
        response = agent.run(prompt)
        return self.get_content(response)

    def run(self) -> None:
        """Executa o pipeline completo: pesquisa → análise → JSON → template → email."""
        if self.already_sent_today() and "--force" not in sys.argv:
            logger.info("Newsletter já foi enviada hoje. Pulando. (use --force para forçar)")
            return

        data_hoje = datetime.now().strftime("%d/%m/%Y")
        logger.info(f"=== Tinoco.io | Iniciando newsletter — {data_hoje} ===")
        start_time = time.time()

        try:
            # Passo 1: Pesquisa (3 eixos)
            logger.info("Passo 1/5 — Pesquisando mercado (BR + Global + Cripto)...")
            research_content = self._run_agent(
                self.researcher,
                "Colete dados e notícias do mercado financeiro para hoje, cobrindo 3 eixos: "
                "BRASIL (Ibovespa, Dólar, CDI, IPCA, Selic, notícias corporativas, FIIs), "
                "GLOBAL (S&P 500, Nasdaq, DXY, UST 10Y, eventos macro) e "
                "CRIPTO (BTC, ETH, narrativa principal). "
                "Inclua fontes confiáveis e horários BRT.",
            )
            logger.debug(f"Pesquisa concluída ({len(research_content)} chars)")

            # Passo 2: Análise editorial
            logger.info("Passo 2/5 — Criando narrativa editorial...")
            analysis_content = self._run_agent(
                self.analyst,
                f"Crie o roteiro completo da newsletter Tinoco.io com base nestes dados.\n"
                f"Lembre-se: tom 'Mercado sem ruído' — direto, causal, sem hype.\n\n"
                f"{research_content}",
            )
            logger.debug(f"Análise concluída ({len(analysis_content)} chars)")

            # Passo 3: Geração de JSON (com retry de re-prompt)
            logger.info("Passo 3/5 — Estruturando JSON...")
            data = {}

            for json_attempt in range(1, 4):
                if json_attempt == 1:
                    prompt_json = (
                        "Gere o JSON da newsletter com TODAS as 20 chaves obrigatórias. "
                        "Retorne APENAS o JSON puro, sem markdown. "
                        "Máximo 2 frases por campo narrativo. JSON total < 4000 chars.\n\n"
                        f"Análise:\n{analysis_content}\n\n"
                        f"Dados brutos de referência:\n{research_content}"
                    )
                elif json_attempt == 2:
                    prompt_json = (
                        "ATENÇÃO: Sua resposta anterior foi TRUNCADA (JSON incompleto). "
                        "Gere um JSON MAIS CURTO. Regras estritas:\n"
                        "- Máximo 1 frase por campo narrativo.\n"
                        "- NOTICIAS_IBOV: máximo 2 notícias, sem URLs longas.\n"
                        "- O JSON COMPLETO deve ter menos de 3000 caracteres.\n"
                        "- Comece com { e TERMINE com }.\n\n"
                        "As 20 chaves: SAUDACAO, TEMPO_LEITURA, RESUMO_RAPIDO, "
                        "RESUMO_IBOV, NOTICIAS_IBOV, DOLAR_VALOR, DOLAR_VARIACAO, DOLAR_CLASSE, "
                        "IBOV_VALOR, IBOV_VARIACAO, IBOV_CLASSE, CONTEUDO_ECONOMIA, "
                        "MUNDO_RESUMO, CRIPTO_RESUMO, CONTEUDO_IMOBILIARIO, BITE_SIZED, "
                        "OPORTUNIDADES, O_QUE_ISSO_MUDA, CDI_VALOR, IPCA_VALOR\n\n"
                        f"Dados:\n{analysis_content}"
                    )
                else:
                    prompt_json = (
                        "EMERGÊNCIA: JSON foi truncado 2 vezes. Gere um JSON ULTRA-CURTO.\n"
                        "Regras: máximo 15 palavras por campo. Sem URLs. Sem HTML.\n"
                        "APENAS texto mínimo e números. JSON < 2000 caracteres.\n\n"
                        "Chaves: SAUDACAO, TEMPO_LEITURA, RESUMO_RAPIDO, "
                        "RESUMO_IBOV, NOTICIAS_IBOV, DOLAR_VALOR, DOLAR_VARIACAO, DOLAR_CLASSE, "
                        "IBOV_VALOR, IBOV_VARIACAO, IBOV_CLASSE, CONTEUDO_ECONOMIA, "
                        "MUNDO_RESUMO, CRIPTO_RESUMO, CONTEUDO_IMOBILIARIO, BITE_SIZED, "
                        "OPORTUNIDADES, O_QUE_ISSO_MUDA, CDI_VALOR, IPCA_VALOR\n\n"
                        f"Dados:\n{analysis_content}"
                    )

                json_raw = self._run_agent(self.copywriter, prompt_json)
                logger.info(f"JSON tentativa {json_attempt}/3 — recebido ({len(json_raw)} chars)")

                data = self.parse_json_response(json_raw)
                if data:
                    logger.info(f"JSON parseado com sucesso na tentativa {json_attempt}.")
                    break
                logger.warning(
                    f"JSON tentativa {json_attempt}/3 falhou. "
                    f"{'Tentando novamente com prompt mais restritivo...' if json_attempt < 3 else 'Usando fallbacks.'}"
                )

            data = self.validate_newsletter_data(data)
            logger.info(f"JSON validado — {len(data)} campos preenchidos.")

            # Passo 4: Renderização do template
            logger.info("Passo 4/5 — Renderizando template...")
            html_final = HTML_TEMPLATE.replace("{{DATA}}", data_hoje)
            html_final = html_final.replace("{{LOGO_URL}}", self.logo_url)

            for field in REQUIRED_FIELDS:
                placeholder = f"{{{{{field}}}}}"
                html_final = html_final.replace(placeholder, str(data.get(field, "")))

            text_plain = self._build_text_plain(data, data_hoje)

            # Passo 5: Envio
            logger.info("Passo 5/5 — Enviando newsletter...")
            assunto = f"Tinoco.io | Mercado Hoje: {data_hoje}"

            resultado = self.envia_email_html(assunto, html_final, text_plain)
            self.mark_as_sent()

            elapsed = time.time() - start_time
            logger.info(f"=== Newsletter concluída em {elapsed:.1f}s — {resultado} ===")

        except Exception as e:
            elapsed = time.time() - start_time
            logger.error(f"=== Pipeline falhou após {elapsed:.1f}s: {e} ===", exc_info=True)

    @staticmethod
    def _build_text_plain(data: dict, data_hoje: str) -> str:
        """Gera versão texto puro da newsletter com branding Tinoco.io."""
        lines = [
            f"Tinoco.io | Mercado sem ruído — {data_hoje}",
            "=" * 50,
            "",
            data.get("SAUDACAO", ""),
            "",
            "--- PAINEL ---",
            f"Ibovespa: {data.get('IBOV_VALOR', 'N/D')} ({data.get('IBOV_VARIACAO', '')}%)",
            f"Dólar: R$ {data.get('DOLAR_VALOR', 'N/D')} ({data.get('DOLAR_VARIACAO', '')}%)",
            f"CDI: {data.get('CDI_VALOR', 'N/D')}",
            f"IPCA 12m: {data.get('IPCA_VALOR', 'N/D')}",
            "",
            "--- BRASIL ---",
            data.get("RESUMO_IBOV", ""),
            "",
            "--- MACRO ---",
            data.get("CONTEUDO_ECONOMIA", ""),
            "",
            "--- MUNDO ---",
            data.get("MUNDO_RESUMO", "Em atualização."),
            "",
            "--- CRIPTO ---",
            data.get("CRIPTO_RESUMO", "Em atualização."),
            "",
            "--- O QUE ISSO MUDA? ---",
            data.get("O_QUE_ISSO_MUDA", "Em atualização."),
            "",
            "=" * 50,
            "Tinoco.io | Mercado sem ruído",
            "Conteúdo informativo. Não é recomendação de investimento.",
        ]
        text = "\n".join(lines)
        text = re.sub(r"<[^>]+>", "", text)
        return text


# ===========================================================================
# Ponto de entrada
# ===========================================================================

if __name__ == "__main__":
    app = NewsletterV2()
    app.setup_agents()

    if "--now" in sys.argv or "--force" in sys.argv:
        logger.info("Modo execução imediata (--now)")
        app.run()
    else:
        logger.info(
            f"Modo agendado ativo. Newsletter será enviada às {app.send_at} diariamente. "
            "Use --now para execução imediata."
        )
        schedule.every().day.at(app.send_at).do(app.run)

        try:
            while True:
                schedule.run_pending()
                time.sleep(30)
        except KeyboardInterrupt:
            logger.info("Scheduler interrompido pelo usuário.")
