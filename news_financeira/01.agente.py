import os
from agno.agent import Agent
from agno.tools.tavily import TavilyTools
from agno.models.openrouter import OpenRouter
from dotenv import load_dotenv

load_dotenv()

agente = Agent(
    model=OpenRouter(
        id="nvidia/nemotron-3-nano-30b-a3b:free",
        api_key=os.getenv("OPEN_ROUTER_API"),
        extra_headers={
            "HTTP-Referer": "http://localhost:3000",
            "X-Title": "Agno Agent",
        },
    ),
    tools=[TavilyTools()],
    debug_mode=True
)

agente.print_response("Use suas ferramentas para pesquisar possiveis oportunidades de investimento dia 12/fev/2025")