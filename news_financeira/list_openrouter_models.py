import requests
import json
import os
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("OPEN_ROUTER_API")

if not api_key:
    print("Erro: OPEN_ROUTER_API não encontrada no arquivo .env")
    exit()

def list_openrouter_models():
    url = "https://openrouter.ai/api/v1/models"
    headers = {
        "Authorization": f"Bearer {api_key}"
    }
    
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        
        models = response.json()['data']
        
        print(f"Total de modelos encontrados: {len(models)}")
        print("\n--- Modelos Gratuitos Populares ---")
        
        free_models = [m for m in models if 'free' in m['id']]
        for model in free_models:
             print(f"- {model['id']}")

        print("\n--- Outros Modelos Populares (Exemplos) ---")
        popular_bases = ['gpt-4', 'claude', 'gemini', 'llama']
        count = 0
        for model in models:
            if any(base in model['id'] for base in popular_bases) and 'free' not in model['id']:
                print(f"- {model['id']}")
                count += 1
                if count >= 10: break

    except Exception as e:
        print(f"Erro ao listar modelos: {e}")

if __name__ == "__main__":
    list_openrouter_models()
