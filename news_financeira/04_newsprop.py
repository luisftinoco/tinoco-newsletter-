import os
from agno.agent import Agent
from agno.tools.tavily import TavilyTools
from agno.models.openrouter import OpenRouter
from email.message import EmailMessage
from dotenv import load_dotenv
import os, smtplib

load_dotenv()
EMAIL_ADDRESS= os.getenv("EMAIL_ADDRESS")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")
DESTINATARIOS = os.getenv("DESTINATARIOS", "")

def envia_email_tool(assunto, conteudo):
    """Envio de emails"""
    try:
        msg= EmailMessage()
        msg['Subject']= assunto
        msg['From']= EMAIL_ADDRESS
        msg['To'] = DESTINATARIOS

        msg.set_content(conteudo, charset='utf-8')

        with smtplib.SMTP("smtp.gmail.com", 587) as smtp:
            smtp.starttls()
            smtp.login(EMAIL_ADDRESS, EMAIL_PASSWORD)
            smtp.send_message(msg)
        
        return "Email enviado com sucesso!!!"

    except Exception as e:
        return f'Erro: {e}'





agente = Agent(
    model=OpenRouter(
        id="deepseek/deepseek-v3.2",
        api_key=os.getenv("OPEN_ROUTER_API"),
        extra_headers={
            "HTTP-Referer": "http://localhost:3000",
            "X-Title": "Agno Agent",
        },
    ),
    tools=[TavilyTools(),envia_email_tool],
    debug_mode=True
)

if __name__ == '__main__':
    from prompt import prompt_pro_agente
    from datetime import datetime

    print("Iniciando agente...")
    try:
        # Capture the response from the agent
        response = agente.run(prompt_pro_agente)
        
        # Check if content was generated (handling different attribute names in RunOutput)
        content_to_send = None
        if hasattr(response, 'content') and response.content:
            content_to_send = response.content
        elif hasattr(response, 'get_content_as_string'):
            content_to_send = response.get_content_as_string()
        
        # If still empty, check last assistant message
        if not content_to_send and hasattr(response, 'messages') and response.messages:
             last_msg = response.messages[-1]
             if last_msg.role == 'assistant' and last_msg.content:
                 content_to_send = last_msg.content

        if content_to_send:
            print("Conteúdo gerado com sucesso. Tentando enviar email...")
            
            # Prepare email details
            data_atual = datetime.now().strftime("%d/%m/%Y")
            assunto = f"Newsletter Financeiro AI - {data_atual}"
            
            # Manually call the email tool
            resultado = envia_email_tool(assunto, content_to_send)
            print(f"Resultado do envio: {resultado}")
        else:
            print("Aviso: O agente não retornou nenhum conteúdo no campo esperado.")

        print("Agente finalizou com sucesso.")
    except Exception as e:
        print(f"Erro ao executar agente: {e}")
    