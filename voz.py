import os, sqlite3, hashlib, asyncio
from pathlib import Path
from datetime import datetime, timezone
import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

router = APIRouter()
lock = asyncio.Lock()
MODEL = 's3-pro-free'
class Texto(BaseModel):
    texto: str

def database():
    # Require an explicitly configured durable directory; never reset on deploy.
    directory = os.getenv('FISH_DATA_DIR')
    if not directory or not Path(directory).is_dir():
        raise HTTPException(503, 'Armazenamento persistente de voz não configurado.')
    db = sqlite3.connect(Path(directory) / 'voice.sqlite3', timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS usage (cycle TEXT PRIMARY KEY, used INTEGER NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS audio (key TEXT PRIMARY KEY, data BLOB NOT NULL)')
    return db

def cycle():
    # Explicit cycle identifier: change only after confirming renewal.
    value = os.getenv('FISH_CYCLE_ID', '').strip()
    if not value:
        raise HTTPException(503, 'Ciclo de voz não configurado.')
    return value

def limit():
    return min(8000, max(0, int(os.getenv('FISH_CHAR_LIMIT', '8000'))))

@router.get('/voz/consumo')
async def consumo():
    with database() as db:
        row = db.execute('SELECT used FROM usage WHERE cycle=?', (cycle(),)).fetchone()
    return {'usado': row[0] if row else 0, 'limite': limit()}

@router.post('/voz')
async def voz(body: Texto):
    text = body.texto.strip()
    if not text or len(text) > 1000:
        raise HTTPException(400, 'Áudio limitado a 1.000 caracteres.')
    key, voice = os.getenv('FISH_API_KEY'), os.getenv('FISH_VOICE_ID')
    if not key or not voice or os.getenv('FISH_MODEL') != MODEL or os.getenv('FISH_VOICE_ENABLED') != '1':
        raise HTTPException(503, 'Voz gratuita indisponível.')
    digest = hashlib.sha256((MODEL + ':' + voice + ':' + text).encode()).hexdigest()
    async with lock:
        with database() as db:
            db.execute('BEGIN IMMEDIATE')
            cached = db.execute('SELECT data FROM audio WHERE key=?', (digest,)).fetchone()
            if cached:
                return Response(cached[0], media_type='audio/mpeg')
            period = cycle()
            row = db.execute('SELECT used FROM usage WHERE cycle=?', (period,)).fetchone()
            used = row[0] if row else 0
            cost = len(text.encode('utf-8'))
            if used + cost > limit():
                raise HTTPException(429, 'Limite de voz atingido.')
            db.execute('INSERT INTO usage VALUES (?,?) ON CONFLICT(cycle) DO UPDATE SET used=excluded.used', (period, used+cost))
        # Reserve before request; do not refund ambiguous failures or retry.
        try:
            async with httpx.AsyncClient(timeout=40, follow_redirects=False) as client:
                r = await client.post('https://api.fish.audio/v1/tts', headers={'Authorization': 'Bearer '+key, 'model': MODEL}, json={'text': text, 'reference_id': voice, 'format': 'mp3'})
            if r.status_code != 200 or not r.headers.get('content-type','').startswith('audio/') or not r.content:
                raise HTTPException(502, 'Modelo gratuito indisponível. Nenhum modelo pago será usado.')
        except httpx.HTTPError:
            raise HTTPException(502, 'Serviço de voz indisponível.')
        with database() as db:
            db.execute('INSERT OR IGNORE INTO audio VALUES (?,?)', (digest, r.content))
        return Response(r.content, media_type='audio/mpeg')
