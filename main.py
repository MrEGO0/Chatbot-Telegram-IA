from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from ia import perguntar_ia
from voz import router

app = FastAPI(title='Chatbot IA - Aula')
BASE_DIR = Path(__file__).resolve().parent
FRONTEND = BASE_DIR / 'frontend'
app.mount('/static', StaticFiles(directory=FRONTEND), name='static')
app.include_router(router)

class Pergunta(BaseModel):
    mensagem: str

@app.get('/')
async def pagina_inicial():
    return FileResponse(FRONTEND / 'index.html')

@app.post('/chat')
async def chat(dados: Pergunta):
    mensagem = dados.mensagem.strip()
    if not mensagem or len(mensagem) > 2000:
        raise HTTPException(400, 'Informe uma mensagem de até 2000 caracteres.')
    try:
        return {'resposta': await perguntar_ia(mensagem)}
    except Exception:
        raise HTTPException(502, 'Não foi possível consultar a IA.')
