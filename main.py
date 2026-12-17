import os
import logging
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from ia import perguntar_ia, analisar_pesquisa
from voz import router as voz_router
from pesquisa import router as pesquisa_router, pesquisar

app = FastAPI(title='J.A.R.V.I.S.')
logger = logging.getLogger('uvicorn.error')
BASE_DIR = Path(__file__).resolve().parent
FRONTEND = BASE_DIR / 'frontend'
app.mount('/static', StaticFiles(directory=FRONTEND), name='static')
app.include_router(voz_router)
app.include_router(pesquisa_router)

class Pergunta(BaseModel):
    mensagem: str
    modo: Literal['auto', 'web', 'chat'] = 'chat'

@app.get('/')
async def pagina_inicial():
    return FileResponse(FRONTEND / 'index.html')

@app.post('/chat')
async def chat(dados: Pergunta):
    mensagem = dados.mensagem.strip()
    if not mensagem or len(mensagem) > 2000:
        raise HTTPException(400, 'Informe uma mensagem de até 2000 caracteres.')
    fontes = []
    pesquisou = False
    aviso = None
    habilitada = os.getenv('TAVILY_SEARCH_ENABLED') == '1'
    try:
        realizar_pesquisa = dados.modo == 'web'
        noticias = False
        consulta = mensagem[:400]
        if dados.modo == 'auto':
            if habilitada:
                try:
                    analise = await analisar_pesquisa(mensagem)
                    realizar_pesquisa = analise['pesquisar']
                    noticias = analise['noticias']
                    consulta = analise['consulta']
                    if not consulta:
                        realizar_pesquisa = False
                except Exception:
                    aviso = 'Não foi possível determinar se a pesquisa era necessária.'
            else:
                aviso = 'Pesquisa na internet desativada.'
        if realizar_pesquisa:
            try:
                fontes = await pesquisar(consulta, noticias=noticias)
                pesquisou = True
                if not fontes:
                    aviso = 'Nenhuma fonte foi encontrada.'
            except HTTPException as erro:
                aviso = erro.detail
            except Exception:
                logger.warning('Falha interna no módulo de pesquisa.')
                aviso = 'Pesquisa temporariamente indisponível.'
        if realizar_pesquisa and not fontes:
            resposta = 'Senhor, não consegui realizar a pesquisa na internet neste momento. Você pode tentar novamente ou utilizar o modo Chat.'
        else:
            resposta = await perguntar_ia(mensagem, fontes=fontes if pesquisou else None)
        return {'resposta': resposta, 'pesquisou': pesquisou, 'origem': 'web' if fontes else 'indisponivel' if realizar_pesquisa else 'interno', 'modo': dados.modo, 'aviso': aviso, 'fontes': [{'numero': i+1, 'titulo': f['titulo'], 'url': f['url']} for i,f in enumerate(fontes)]}
    except Exception:
        logger.warning('Falha ao consultar a IA.')
        raise HTTPException(502, 'Não foi possível consultar a IA.')
