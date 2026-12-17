import os

from dotenv import load_dotenv
from groq import AsyncGroq

load_dotenv()

client = AsyncGroq(api_key=os.getenv("GROQ_API_KEY"))
MODELO = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

PROMPT_SISTEMA = """
Você é um assistente educacional.
Responda sempre em português do Brasil.
Explique de forma clara e didática.
Utilize exemplos quando necessário.
Se não souber a resposta, informe isso.
Seja objetivo.
Limite-se a repostas curtas evitando que 
ultrapasse 2.000 caracteres quando possível.
"""

async def perguntar_ia(pergunta: str) -> str:
    resposta = await client.chat.completions.create(
        model=MODELO,
        messages=[
            {"role": "system", "content": PROMPT_SISTEMA},
            {"role": "user", "content": pergunta},
        ],
        temperature=0.5,
        max_completion_tokens=500,
    )
    return (
        resposta.choices[0].message.content
        or "Não foi possível gerar uma resposta."
    )