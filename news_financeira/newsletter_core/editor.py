"""Editor estruturado V4 (Pydantic), fallback de LLMs, auditoria semântica/numérica e Quality Gate."""

from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Literal, Optional

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.models.openrouter import OpenRouter
from pydantic import ValidationError

from .market_data import fmt_br
from .schemas import (
    EconomicAgenda,
    EditionRecord,
    EditorialNewsItem,
    FetchedNewsBundle,
    MarketSnapshot,
    NewsItem,
    NewsletterEditorial,
    clean_plain_text,
    normalize_url,
)

logger = logging.getLogger("newsletter")

_FORBIDDEN_CLICHES = (
    "chega no céu",
    "infinito e além",
    "pintou o sete",
    "disparou!",
    "em atualização",
)

_PLACEHOLDER_PATTERNS = (
    "em atualização",
    "dado não disponível",
    "{{",
    "}}",
)

_DATE_FILENAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_THINK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)
_PT_STOPWORDS = {
    "com", "para", "por", "uma", "uns", "das", "dos", "nos", "nas",
    "que", "como", "sobre", "após", "ante", "entre", "mais", "sem",
    "hoje", "ontem", "brasil", "mercado", "the", "and", "for", "with",
}


class QualityGateError(Exception):
    """Erro disparado quando a edição não atinge os critérios mínimos de envio."""

    def __init__(self, reasons: list[str]) -> None:
        self.reasons = reasons
        super().__init__("; ".join(reasons))


def _tokenize(text: str) -> set[str]:
    """Extrai palavras normalizadas (sem acentos, >= 3 chars) para comparação semântica."""
    normalized = unicodedata.normalize("NFKD", text.lower())
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    tokens = re.findall(r"[a-z0-9]{3,}", ascii_text)
    return {t for t in tokens if t not in _PT_STOPWORDS}


def load_previous_edition_summary(editions_dir: Path, today_iso: str) -> str:
    """Carrega um resumo compacto da edição mais recente anterior a `today_iso`."""
    if not editions_dir.exists():
        return ""

    candidates = sorted(
        (p for p in editions_dir.glob("*.json") if _DATE_FILENAME_RE.match(p.stem) and p.stem < today_iso),
        key=lambda p: p.stem,
        reverse=True,
    )

    for path in candidates:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            record = EditionRecord.model_validate(raw)
            bullets = " | ".join(record.editorial.resumo_rapido[:3])
            headlines = " | ".join(n.titulo for n in record.editorial.noticias_brasil[:4])
            return (
                f"MEMÓRIA DA EDIÇÃO ANTERIOR ({record.date_br}):\n"
                f"- Abertura anterior: {record.editorial.saudacao}\n"
                f"- Bullets anteriores: {bullets}\n"
                f"- Manchetes já cobertas: {headlines}\n"
                "REGRA DE CONTINUIDADE: não repita as mesmas manchetes ou abordagens sem fato novo relevante."
            )
        except Exception as exc:
            logger.warning(f"Não foi possível ler edição anterior {path.name}: {exc}")

    return ""


def build_llm_model(
    provider: Optional[str] = None,
    model_id: Optional[str] = None,
) -> tuple[Any, bool]:
    """Constrói o modelo LLM configurado (`openrouter` ou `openai`)."""
    resolved_provider = (provider or os.getenv("LLM_PROVIDER", "openrouter")).strip().lower()

    if resolved_provider == "openrouter":
        api_key = os.getenv("OPEN_ROUTER_API") or os.getenv("OPENROUTER_API_KEY") or ""
        if not api_key:
            raise EnvironmentError("Variável OPEN_ROUTER_API não configurada para provider openrouter.")
        resolved_model = (model_id or os.getenv("MODEL_ID") or "deepseek/deepseek-v3.2").strip()
        model = OpenRouter(
            id=resolved_model,
            api_key=api_key,
            max_tokens=4096,
            temperature=0.3,
        )
        default_json_mode = True
    elif resolved_provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY") or ""
        if not api_key:
            raise EnvironmentError("Variável OPENAI_API_KEY não configurada para provider openai.")
        resolved_model = (model_id or os.getenv("MODEL_ID") or "gpt-4o-mini").strip()
        model = OpenAIChat(
            id=resolved_model,
            api_key=api_key,
            max_tokens=4096,
            temperature=0.3,
        )
        default_json_mode = False
    else:
        raise ValueError(f"LLM_PROVIDER inválido: '{resolved_provider}'. Use 'openrouter' ou 'openai'.")

    env_json_mode = os.getenv("USE_JSON_MODE", "").strip().lower()
    if env_json_mode in ("true", "1", "yes"):
        use_json_mode = True
    elif env_json_mode in ("false", "0", "no"):
        use_json_mode = False
    else:
        use_json_mode = default_json_mode

    return model, use_json_mode


def build_llm_candidates(fallbacks_spec: Optional[str] = None) -> list[tuple[str, Any, bool]]:
    """
    Monta lista ordenada de candidatos LLM a partir de `MODEL_FALLBACKS`.

    Formato esperado: `openrouter:deepseek/deepseek-v3.2,openrouter:google/gemini-2.5-flash,openai:gpt-4o-mini`.
    Pula candidatos cuja chave de API não esteja configurada no ambiente.
    """
    spec = (fallbacks_spec if fallbacks_spec is not None else os.getenv("MODEL_FALLBACKS", "")).strip()
    if not spec:
        provider = os.getenv("LLM_PROVIDER", "openrouter").strip().lower()
        model_id = os.getenv("MODEL_ID") or (
            "deepseek/deepseek-v3.2" if provider == "openrouter" else "gpt-4o-mini"
        )
        model, use_json = build_llm_model(provider=provider, model_id=model_id)
        return [(f"{provider}:{model_id}", model, use_json)]

    candidates: list[tuple[str, Any, bool]] = []
    errors: list[str] = []
    for raw_entry in spec.split(","):
        entry = raw_entry.strip()
        if not entry:
            continue
        if ":" in entry:
            prov, mod = entry.split(":", 1)
        else:
            prov, mod = os.getenv("LLM_PROVIDER", "openrouter"), entry
        prov = prov.strip().lower()
        mod = mod.strip()
        try:
            model, use_json = build_llm_model(provider=prov, model_id=mod)
            candidates.append((f"{prov}:{mod}", model, use_json))
        except Exception as exc:
            errors.append(f"{entry}: {exc}")

    if not candidates:
        raise EnvironmentError(
            "Nenhum modelo válido disponível em MODEL_FALLBACKS: " + "; ".join(errors)
        )
    return candidates


def safe_parse_editorial_json(raw: str) -> NewsletterEditorial:
    """
    Faz parsing seguro de JSON retornado por LLM sem corromper aspas curvas dentro de strings.

    NÃO converte aspas tipográficas (“ ”) para aspas retas (").
    """
    text = _THINK_RE.sub("", raw or "").strip().lstrip("\ufeff")

    try:
        return NewsletterEditorial.model_validate_json(text)
    except (ValidationError, ValueError):
        pass

    fence_match = _FENCE_RE.search(text)
    if fence_match:
        fenced = fence_match.group(1).strip()
        try:
            return NewsletterEditorial.model_validate_json(fenced)
        except (ValidationError, ValueError):
            text = fenced

    first_brace = text.find("{")
    last_brace = text.rfind("}")
    candidate = text[first_brace : last_brace + 1] if (first_brace != -1 and last_brace > first_brace) else text

    try:
        return NewsletterEditorial.model_validate_json(candidate)
    except (ValidationError, ValueError):
        pass

    cleaned = candidate.replace("\ufeff", "")
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", cleaned)
    cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
    cleaned_single_line = cleaned.replace("\r\n", " ").replace("\n", " ").replace("\r", " ").replace("\t", " ")

    for attempt_str in (cleaned, cleaned_single_line):
        try:
            data = json.loads(attempt_str)
            return NewsletterEditorial.model_validate(data)
        except (json.JSONDecodeError, ValidationError):
            continue

    data = json.loads(cleaned_single_line)
    return NewsletterEditorial.model_validate(data)


def _extract_raw_text(response: Any) -> str:
    """Extrai texto bruto de um RunOutput do Agno."""
    if hasattr(response, "content") and response.content is not None:
        if isinstance(response.content, str):
            return response.content
        if hasattr(response.content, "model_dump_json"):
            return response.content.model_dump_json()
        return str(response.content)
    if hasattr(response, "get_content_as_string"):
        return response.get_content_as_string()
    return str(response)


class EditorialGenerator:
    """Agente Editor único da Tinoco.io V4 usando Structured Output com Pydantic."""

    def __init__(self, model: Any, use_json_mode: bool = True) -> None:
        self.model = model
        self.use_json_mode = use_json_mode
        self.agent = Agent(
            name="Editor Tinoco.io V4",
            role="Editor-chefe da newsletter financeira Tinoco.io — Mercado sem ruído",
            model=self.model,
            output_schema=NewsletterEditorial,
            use_json_mode=self.use_json_mode,
            instructions=[
                "Você é o editor-chefe da Tinoco.io. Sua marca é 'Mercado sem ruído'.",
                "Tom editorial: direto, analítico, levemente irônico quando oportuno, zero hype.",
                "",
                "REGRAS DE CONSTRUÇÃO DE INFORMAÇÃO (V4 — obrigatório):",
                "- Não apenas resuma manchetes: CRUZAR notícias com OS NOSSOS DADOS e ANÁLISES CALCULADAS.",
                "- Em `resumo_ibov`, cite os principais papéis que puxaram alta/baixa (B3 movers) quando disponíveis.",
                "- Em `conteudo_economia`, conecte câmbio e juros ao Boletim Focus, juro real (ex-post/ex-ante) e spread BR-EUA.",
                "- Em `mundo_resumo`, conecte fechamento dos EUA, Treasuries, futuros da manhã, Brent e Ouro ao impacto no Brasil.",
                "- Em `conteudo_imobiliario`, cite o IFIX/XFIX11 e a relação com CDI/Selic.",
                "- Em `noticias_brasil`, classifique cada item (`categoria`: B3, MACRO, CORP ou FII), inclua `por_que_importa` em 1 frase e use APENAS URLs literais do campo 'URL EXATA'.",
                "- Em `assunto`, escreva uma linha de assunto específica para hoje (máx. 68 chars, sem 'Tinoco.io |').",
                "- Em `agenda_do_dia`, liste os eventos da AGENDA ECONÔMICA fornecida (ou lista vazia se não houver).",
                "- PROIBIDO: tags HTML (<b>, <a>, <ul>, <br>), clichês ('chega no céu', 'infinito e além', 'pintou o sete', 'disparou!'), emojis excessivos e placeholders.",
            ],
        )

    def generate(
        self,
        market: MarketSnapshot,
        news_bundle: FetchedNewsBundle,
        agenda: Optional[EconomicAgenda] = None,
        previous_summary: str = "",
        max_attempts: int = 3,
    ) -> NewsletterEditorial:
        """Gera a edição estruturada com re-prompt automático caso haja erro de schema."""
        agenda_block = agenda.to_prompt_context() if agenda else "Sem eventos coletados."
        base_prompt = (
            "Escreva a edição de hoje da newsletter Tinoco.io com base estrita nos dados e notícias abaixo.\n\n"
            f"=== NOSSOS DADOS & ANÁLISES CALCULADAS ===\n{market.to_prompt_context()}\n\n"
            f"=== AGENDA ECONÔMICA ===\n{agenda_block}\n\n"
            f"=== NOTÍCIAS COLETADAS ===\n{news_bundle.to_prompt_context()}\n"
        )
        if previous_summary:
            base_prompt += f"\n=== CONTEXTO DE CONTINUIDADE ===\n{previous_summary}\n"

        last_error: Optional[Exception] = None
        prompt = base_prompt

        for attempt in range(1, max_attempts + 1):
            logger.info(f"Editor LLM tentativa {attempt}/{max_attempts}...")
            response = self.agent.run(prompt)
            content = getattr(response, "content", None)

            if isinstance(content, NewsletterEditorial):
                return content

            if hasattr(content, "model_dump"):
                try:
                    return NewsletterEditorial.model_validate(content.model_dump())
                except ValidationError as exc:
                    last_error = exc
            elif isinstance(content, dict):
                try:
                    return NewsletterEditorial.model_validate(content)
                except ValidationError as exc:
                    last_error = exc
            else:
                raw_text = _extract_raw_text(response)
                try:
                    return safe_parse_editorial_json(raw_text)
                except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                    last_error = exc

            logger.warning(f"Editor tentativa {attempt}/{max_attempts} falhou na validação: {last_error}")
            prompt = (
                f"{base_prompt}\n\n"
                f"CORREÇÃO OBRIGATÓRIA (tentativa anterior falhou):\n{last_error}\n"
                "Responda estritamente no schema JSON solicitado, respeitando limites de caracteres, "
                "quantidades de itens e URLs exatas da lista."
            )

        raise RuntimeError(f"Editor falhou após {max_attempts} tentativas: {last_error}")


def _find_best_matching_news(
    item: EditorialNewsItem,
    candidates: list[NewsItem],
) -> Optional[NewsItem]:
    """Encontra a notícia real mais compatível por tokens do título/resumo e domínio."""
    item_tokens = _tokenize(f"{item.titulo} {item.resumo}")
    fonte_tokens = _tokenize(item.fonte)
    if not item_tokens:
        return None

    best_score = 0.0
    best_candidate: Optional[NewsItem] = None

    for cand in candidates:
        cand_tokens = _tokenize(f"{cand.title} {cand.snippet}")
        shared = len(item_tokens & cand_tokens)
        if shared == 0:
            continue
        overlap_ratio = shared / max(1, min(len(item_tokens), len(cand_tokens)))
        domain_bonus = 0.25 if any(tok in cand.domain for tok in fonte_tokens) else 0.0
        score = overlap_ratio + domain_bonus + (0.05 * shared)
        if shared >= 2 and overlap_ratio >= 0.25 and score > best_score:
            best_score = score
            best_candidate = cand

    return best_candidate


def audit_numeric_consistency(editorial: NewsletterEditorial, market: MarketSnapshot) -> list[str]:
    """
    Compara valores explícitos citados (Dólar, Selic, CDI) com o MarketSnapshot.

    Considera tanto o valor spot quanto projeções do Boletim Focus para evitar falsos positivos.
    """
    warnings: list[str] = []
    full_text = " ".join(
        [
            editorial.saudacao,
            *editorial.resumo_rapido,
            editorial.resumo_ibov,
            editorial.conteudo_economia,
            editorial.mundo_resumo,
            editorial.cripto_resumo,
            editorial.conteudo_imobiliario,
            editorial.o_que_isso_muda,
        ]
    )

    def _to_float(br_num: str) -> Optional[float]:
        try:
            return float(br_num.replace(".", "").replace(",", "."))
        except ValueError:
            return None

    # Dólar explícito "R$ X,XX" próximo da palavra "dólar"
    if market.dolar.available and market.dolar.value is not None:
        valid_fx = [market.dolar.value]
        if market.ptax.available and market.ptax.value is not None:
            valid_fx.append(market.ptax.value)
        if market.focus.available and market.focus.cambio_current:
            valid_fx.append(market.focus.cambio_current)
        if market.focus.available and market.focus.cambio_next:
            valid_fx.append(market.focus.cambio_next)

        for match in re.finditer(r"d[oó]lar[^.\n]{0,35}?R\$\s*(\d{1,2},\d{2})", full_text, re.IGNORECASE):
            cited = _to_float(match.group(1))
            if cited is not None and min(abs(cited - ref) for ref in valid_fx) > 0.20:
                warnings.append(
                    f"Divergência numérica de Dólar detectada no texto (citado R$ {match.group(1)}, spot {market.dolar.formatted_value})."
                )

    # Selic explícita "Selic ... X,XX%"
    if market.selic.available and market.selic.value is not None:
        valid_selic = [market.selic.value]
        if market.focus.available and market.focus.selic_current:
            valid_selic.append(market.focus.selic_current)
        if market.focus.available and market.focus.selic_next:
            valid_selic.append(market.focus.selic_next)

        for match in re.finditer(r"selic[^.\n]{0,30}?(\d{1,2},\d{1,2})\s*%", full_text, re.IGNORECASE):
            cited = _to_float(match.group(1))
            if cited is not None and min(abs(cited - ref) for ref in valid_selic) > 0.50:
                warnings.append(
                    f"Divergência numérica de Selic detectada no texto (citado {match.group(1)}%, BCB {market.selic.formatted_value})."
                )

    return warnings


def verify_and_sanitize_editorial(
    editorial: NewsletterEditorial,
    news_bundle: FetchedNewsBundle,
    market: Optional[MarketSnapshot] = None,
) -> tuple[NewsletterEditorial, list[str]]:
    """
    Audita URLs (inclusive trocas entre notícias do próprio bundle), clichês e consistência numérica.
    """
    warnings: list[str] = []
    allowed = news_bundle.allowed_urls()
    all_candidates = news_bundle.items

    verified_news: list[EditorialNewsItem] = []
    seen_verified_urls: set[str] = set()

    if allowed:
        for news_item in editorial.noticias_brasil:
            norm = normalize_url(news_item.url)
            matched = allowed.get(norm)
            if matched is not None:
                # Mesmo se a URL existe no bundle, verificar afinidade semântica notícia <-> URL
                item_tokens = _tokenize(f"{news_item.titulo} {news_item.resumo}")
                cand_tokens = _tokenize(f"{matched.title} {matched.snippet}")
                if item_tokens and cand_tokens and len(item_tokens & cand_tokens) == 0:
                    better = _find_best_matching_news(news_item, all_candidates)
                    if better is not None and normalize_url(better.url) != norm:
                        warnings.append(
                            f"Troca semântica detectada: URL '{matched.url}' não condiz com '{news_item.titulo}'; "
                            f"corrigida para '{better.url}'."
                        )
                        b_norm = normalize_url(better.url)
                        if b_norm not in seen_verified_urls:
                            verified_news.append(
                                news_item.model_copy(update={"url": better.url, "fonte": better.domain})
                            )
                            seen_verified_urls.add(b_norm)
                        continue

                if norm not in seen_verified_urls:
                    verified_news.append(news_item.model_copy(update={"url": matched.url}))
                    seen_verified_urls.add(norm)
                continue

            fallback = _find_best_matching_news(news_item, all_candidates)
            if fallback is not None:
                fb_norm = normalize_url(fallback.url)
                warnings.append(
                    f"URL não autorizada para '{news_item.titulo}' substituída pelo match '{fallback.domain}' ({fallback.url})."
                )
                if fb_norm not in seen_verified_urls:
                    verified_news.append(
                        news_item.model_copy(update={"url": fallback.url, "fonte": fallback.domain})
                    )
                    seen_verified_urls.add(fb_norm)
            else:
                warnings.append(
                    f"Notícia descartada por URL não verificada sem correspondência: '{news_item.titulo}' ({news_item.url})."
                )
    else:
        verified_news = list(editorial.noticias_brasil)

    all_text_blocks = [
        ("assunto", editorial.assunto),
        ("saudacao", editorial.saudacao),
        ("resumo_ibov", editorial.resumo_ibov),
        ("conteudo_economia", editorial.conteudo_economia),
        ("mundo_resumo", editorial.mundo_resumo),
        ("cripto_resumo", editorial.cripto_resumo),
        ("conteudo_imobiliario", editorial.conteudo_imobiliario),
        ("o_que_isso_muda", editorial.o_que_isso_muda),
    ]
    for field_name, content in all_text_blocks:
        lower = content.lower()
        for cliche in _FORBIDDEN_CLICHES:
            if cliche in lower:
                warnings.append(f"Clichê/termo indesejado detectado em {field_name}: '{cliche}'.")

    if market is not None:
        warnings.extend(audit_numeric_consistency(editorial, market))

    sanitized = editorial.model_copy(update={"noticias_brasil": verified_news})
    for w in warnings:
        logger.warning(f"[Sanitizer] {w}")

    return sanitized, warnings


def run_quality_gate(
    market: MarketSnapshot,
    editorial: NewsletterEditorial,
    news_bundle: FetchedNewsBundle,
    min_panel_indicators: int = 3,
) -> None:
    """Impede o envio de newsletter incompleta, quebrada ou com links não verificados."""
    reasons: list[str] = []

    available_panel = market.available_panel_count()
    if available_panel < min_panel_indicators:
        reasons.append(
            f"Painel de mercado insuficiente: {available_panel}/6 indicadores disponíveis (mínimo {min_panel_indicators})."
        )

    has_brasil_news = bool(news_bundle.by_axis("brasil"))
    if has_brasil_news and len(editorial.noticias_brasil) < 2:
        reasons.append(
            f"Menos de 2 notícias verificadas em Destaques Brasil ({len(editorial.noticias_brasil)} válidas)."
        )

    allowed = news_bundle.allowed_urls()
    if allowed:
        for item in editorial.noticias_brasil:
            if normalize_url(item.url) not in allowed:
                reasons.append(f"URL não pertence à coleta atual: {item.url}")

    texts_to_check = [
        editorial.assunto,
        editorial.saudacao,
        *editorial.resumo_rapido,
        editorial.resumo_ibov,
        *[f"{n.titulo} {n.resumo} {n.por_que_importa} {n.fonte}" for n in editorial.noticias_brasil],
        editorial.conteudo_economia,
        editorial.mundo_resumo,
        editorial.cripto_resumo,
        editorial.conteudo_imobiliario,
        *editorial.agenda_do_dia,
        *editorial.radar_rapido,
        *editorial.pontos_de_atencao,
        editorial.o_que_isso_muda,
    ]
    for text in texts_to_check:
        clean = clean_plain_text(text).lower()
        for pat in _PLACEHOLDER_PATTERNS:
            if pat in clean:
                reasons.append(f"Placeholder detectado no conteúdo final: '{pat}'")
                break

    if reasons:
        raise QualityGateError(reasons)


def build_mock_editorial(
    market: MarketSnapshot,
    news_bundle: FetchedNewsBundle,
    agenda: Optional[EconomicAgenda] = None,
) -> NewsletterEditorial:
    """Gera editorial determinístico V4 cruzando nossos dados reais, Focus, movers e notícias."""
    ibov_str = f"{market.ibov.formatted_value} pts ({market.ibov.formatted_change})" if market.ibov.available else "estável na sessão"
    dolar_str = f"{market.dolar.formatted_value} ({market.dolar.formatted_change})" if market.dolar.available else "em faixa lateral"
    sp_str = f"{market.sp500.formatted_value} ({market.sp500.formatted_change})" if market.sp500.available else "sem referência recente"
    btc_str = f"{market.btc.formatted_value} ({market.btc.formatted_change})" if market.btc.available else "em consolidação"
    selic_str = market.selic.formatted_value if market.selic.available else "13,75% a.a."
    cdi_str = market.cdi.formatted_value if market.cdi.available else "13,65% a.a."
    ipca_str = market.ipca_12m.formatted_value if market.ipca_12m.available else "4,63%"
    ust_str = f"{market.ust10y.formatted_value} ({market.ust10y.formatted_change})" if market.ust10y.available else "5,02%"

    movers_note = ""
    if market.top_gainers and market.top_losers:
        g = market.top_gainers[0]
        l_item = market.top_losers[0]
        movers_note = f" Entre as blue chips, destaque positivo para {g.ticker} ({g.formatted_change}) e pressão em {l_item.ticker} ({l_item.formatted_change})."

    focus_note = ""
    if market.focus.available and market.focus.ipca_current is not None and market.focus.cambio_current is not None:
        focus_note = (
            f" No Focus, o consenso projeta IPCA de {fmt_br(market.focus.ipca_current, 2)}% "
            f"e câmbio de R$ {fmt_br(market.focus.cambio_current, 2)} em {market.focus.year_current}."
        )

    real_note = ""
    if market.analytics.real_rate_ex_post is not None:
        real_note = f" Isso mantém o juro real ex-post em {fmt_br(market.analytics.real_rate_ex_post, 2)}% a.a."
    if market.analytics.br_us_spread_pp is not None:
        real_note += f", com diferencial nominal de {fmt_br(market.analytics.br_us_spread_pp, 2)} p.p. sobre o Treasury de 10 anos."

    comm_note = ""
    if market.brent.available or market.gold.available:
        parts = []
        if market.sp500_fut.available:
            parts.append(f"S&P futuro em {market.sp500_fut.formatted_value} ({market.sp500_fut.formatted_change})")
        if market.brent.available:
            parts.append(f"Brent a {market.brent.formatted_value} ({market.brent.formatted_change})")
        if market.gold.available:
            parts.append(f"Ouro a {market.gold.formatted_value} ({market.gold.formatted_change})")
        if parts:
            comm_note = " No pré-mercado e commodities: " + ", ".join(parts) + "."

    ifix_note = ""
    if market.ifix.available:
        ifix_note = f" O ETF de FIIs (XFIX11) marcou {market.ifix.formatted_value} ({market.ifix.formatted_change})."

    br_items = news_bundle.by_axis("brasil")
    if len(br_items) < 2:
        br_items = news_bundle.items[:3]

    noticias_brasil: list[EditorialNewsItem] = []
    for item in br_items[:3]:
        titulo = item.title[:140].strip() or "Movimento relevante do mercado brasileiro"
        resumo = item.snippet[:280].strip()
        if len(resumo) < 15:
            resumo = f"Cobertura em {item.domain} acompanha os impactos diretos sobre ativos locais."
        lower_t = f"{titulo} {resumo}".lower()
        cat: Literal["B3", "MACRO", "CORP", "FII"] = (
            "MACRO" if any(k in lower_t for k in ("selic", "copom", "ipca", "pib", "bcb", "juros", "dólar", "fiscal"))
            else "FII" if any(k in lower_t for k in ("fii", "ifix", "imobiliár"))
            else "CORP" if any(k in lower_t for k in ("lucro", "balanço", "petrobras", "vale", "itaú"))
            else "B3"
        )
        noticias_brasil.append(
            EditorialNewsItem(
                categoria=cat,
                titulo=titulo,
                resumo=resumo,
                por_que_importa=(
                    f"Impacta diretamente a precificação da curva local com o CDI em {cdi_str} e o câmbio em {dolar_str}."
                ),
                fonte=item.domain[:60] or "Fonte",
                url=item.url,
            )
        )

    if len(noticias_brasil) < 2:
        noticias_brasil = [
            EditorialNewsItem(
                categoria="B3",
                titulo="Fluxo externo e curva de juros seguem ditando o ritmo da B3",
                resumo="Investidores ajustam posições entre ativos defensivos e ações ligadas a commodities.",
                por_que_importa=f"Com Ibovespa em {ibov_str}, fluxo estrangeiro define o fôlego de curto prazo.",
                fonte="b3.com.br",
                url="https://www.b3.com.br",
            ),
            EditorialNewsItem(
                categoria="MACRO",
                titulo="Diferencial de juros entre Brasil e EUA segue no centro do câmbio",
                resumo="Oscilações nos Treasuries americanos continuam sendo o principal gatilho para o dólar.",
                por_que_importa=f"Treasury de 10 anos em {ust_str} baliza a atratividade de emergentes.",
                fonte="bcb.gov.br",
                url="https://www.bcb.gov.br",
            ),
        ]

    agenda_lines: list[str] = []
    if agenda and agenda.events:
        for ev in agenda.events[:4]:
            agenda_lines.append(f"[{ev.region}] {ev.when_brt} — {ev.event}")

    assunto = (
        f"Dólar {market.dolar.formatted_value}, regime {market.regime.label} e o recado dos juros"
        if market.dolar.available
        else f"Regime {market.regime.label}: leitura de juros, B3 e exterior"
    )

    return NewsletterEditorial(
        assunto=assunto[:72],
        saudacao=f"Regime {market.regime.label}: Ibovespa a {ibov_str} e dólar a {dolar_str} refletem a disputa entre carrego local e juros externos.",
        resumo_rapido=[
            f"Ibovespa marcou {ibov_str} e opera em regime {market.regime.label}.{movers_note}".strip(),
            f"Dólar a {dolar_str} convive com Selic em {selic_str} e CDI em {cdi_str}.{real_note}".strip(),
            f"No exterior, S&P 500 fechou em {sp_str} com US 10Y em {ust_str}, e Bitcoin em {btc_str}.",
        ],
        resumo_ibov=(
            f"O Ibovespa encerrou em {ibov_str}, calibrando risco doméstico frente às taxas americanas.{movers_note} "
            "Para o investidor local, múltiplos descontados continuam dependentes de alívio nos vértices longos da curva DI."
        ),
        noticias_brasil=noticias_brasil,
        conteudo_economia=(
            f"O câmbio a {dolar_str} convive com Selic em {selic_str}, CDI em {cdi_str} e IPCA 12m em {ipca_str}.{real_note}{focus_note} "
            "Qualquer ruído fiscal tende a pressionar primeiro o câmbio e a ponta longa de juros."
        ),
        mundo_resumo=(
            f"Nos EUA, S&P 500 marcou {sp_str} com Treasury de 10 anos em {ust_str}.{comm_note} "
            "Juros longos elevados seguem exigindo seletividade em ações globais e limitam apetite por risco em emergentes."
        ),
        cripto_resumo=(
            f"O Bitcoin opera em {btc_str}, acompanhando de perto a liquidez global e a reação dos ativos de risco às taxas americanas. "
            "Em sessões defensivas, cripto mantém correlação elevada com tecnologia."
        ),
        conteudo_imobiliario=(
            f"Com CDI em {cdi_str} e Selic em {selic_str}, fundos de papel indexados ao CDI mantêm carrego competitivo frente aos tijolos.{ifix_note} "
            "Para fundos de tijolo, a seleção exige vacância controlada e alavancagem baixa."
        ),
        agenda_do_dia=agenda_lines,
        radar_rapido=[
            f"Termômetro Tinoco.io em {market.regime.label} (score {market.regime.score}): {market.regime.rationale}",
            f"Spread nominal Brasil-EUA com US 10Y em {ust_str} segue como principal amortecedor cambial.",
            f"Bitcoin cotado a {btc_str} testa sensibilidade à liquidez em dólar.",
        ],
        pontos_de_atencao=[
            "Evite alongar vencimentos prefixados sem prêmio claro sobre o juro real ex-ante.",
            "Priorize balanços líquidos e geração de caixa em ações e FIIs caso a Treasury 10Y volte a subir.",
        ],
        o_que_isso_muda=(
            "Juro real ainda alto no Brasil premia liquidez pós-fixada no CDI, enquanto a compra de bolsa e FIIs de tijolo "
            "exige margem de segurança e paciência com a curva externa."
        ),
    )


def generate_editorial(
    market: MarketSnapshot,
    news_bundle: FetchedNewsBundle,
    editions_dir: Path,
    today_iso: str,
    agenda: Optional[EconomicAgenda] = None,
    mock_llm: bool = False,
) -> tuple[NewsletterEditorial, list[str]]:
    """Orquestra geração editorial + memória + fallback LLM + verificação + Quality Gate."""
    if mock_llm:
        logger.info("Modo --mock-llm ativo: gerando editorial determinístico V4 a partir dos dados reais.")
        raw_editorial = build_mock_editorial(market, news_bundle, agenda=agenda)
    else:
        previous_summary = load_previous_edition_summary(editions_dir, today_iso)
        if previous_summary:
            logger.info("Memória da edição anterior carregada para evitar repetição.")

        candidates = build_llm_candidates()
        raw_editorial = None
        last_exc: Optional[Exception] = None

        for label, model, use_json_mode in candidates:
            try:
                logger.info(f"Tentando geração editorial com {label}...")
                generator = EditorialGenerator(model=model, use_json_mode=use_json_mode)
                raw_editorial = generator.generate(
                    market=market,
                    news_bundle=news_bundle,
                    agenda=agenda,
                    previous_summary=previous_summary,
                )
                logger.info(f"Editorial gerado com sucesso via {label}.")
                break
            except Exception as exc:
                last_exc = exc
                logger.warning(f"Modelo {label} falhou ({exc}); tentando próximo fallback...")

        if raw_editorial is None:
            raise RuntimeError(f"Todos os modelos configurados falharam: {last_exc}")

    sanitized, warnings = verify_and_sanitize_editorial(raw_editorial, news_bundle, market=market)
    run_quality_gate(market=market, editorial=sanitized, news_bundle=news_bundle)
    return sanitized, warnings
