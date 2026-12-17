import logging
import os
import hashlib
import httpx
import psycopg
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

logger = logging.getLogger("uvicorn.error")
router = APIRouter()
MODEL = 's3-pro-free'

class Texto(BaseModel):
    texto: str

def config():
    url = os.getenv('DATABASE_URL')
    cycle = os.getenv('FISH_CYCLE_ID', '').strip()
    try:
        limit = min(8000, max(0, int(os.getenv('FISH_CHAR_LIMIT', '8000'))))
    except ValueError:
        raise HTTPException(503, 'Limite de voz inválido.')
    if not url or not cycle:
        raise HTTPException(503, 'Banco ou ciclo de voz não configurado.')
    return url, cycle, limit

async def connect(url):
    return await psycopg.AsyncConnection.connect(url, sslmode='require', connect_timeout=10)

@router.get('/voz/consumo')
async def consumo():
    url, cycle, limit = config()
    try:
        async with await connect(url) as db:
            cur = await db.execute('SELECT used FROM public.voice_usage WHERE cycle=%s', (cycle,))
            row = await cur.fetchone()
        return {'usado': row[0] if row else 0, 'limite': limit}
    except psycopg.Error:
        raise HTTPException(503, 'Banco de voz indisponível.')

@router.post('/voz')
async def voz(body: Texto):
    text = body.texto.strip()
    if not text or len(text) > 1000:
        raise HTTPException(400, 'Áudio limitado a 1.000 caracteres.')
    key, voice = os.getenv('FISH_API_KEY'), os.getenv('FISH_VOICE_ID')
    if not key or not voice or os.getenv('FISH_MODEL') != MODEL or os.getenv('FISH_VOICE_ENABLED') != '1':
        raise HTTPException(503, 'Voz gratuita indisponível.')
    url, cycle, limit = config()
    digest = hashlib.sha256((MODEL + ':' + voice + ':' + text).encode()).hexdigest()
    cost = len(text.encode('utf-8'))
    try:
        async with await connect(url) as db:
            # Session lock serializes identical requests across workers.
            await db.execute('SELECT pg_advisory_lock(hashtextextended(%s, 0))', (digest,))
            async with db.transaction():
                cur = await db.execute('SELECT data FROM public.voice_cache WHERE key=%s', (digest,))
                cached = await cur.fetchone()
                if cached:
                    return Response(bytes(cached[0]), media_type='audio/mpeg')
                await db.execute('INSERT INTO public.voice_usage(cycle, used) VALUES (%s, 0) ON CONFLICT DO NOTHING', (cycle,))
                cur = await db.execute('UPDATE public.voice_usage SET used=used+%s, updated_at=NOW() WHERE cycle=%s AND used+%s<=%s RETURNING used', (cost, cycle, cost, limit))
                if not await cur.fetchone():
                    raise HTTPException(429, 'Limite de voz atingido.')
                await db.execute("INSERT INTO public.voice_logs(status, bytes_used) VALUES ('reserved', %s)", (cost,))
            # Commit reservation before any external request; never retry or refund automatically.
            await db.commit()
            try:
                async with httpx.AsyncClient(timeout=40, follow_redirects=False) as client:
                    r = await client.post('https://api.fish.audio/v1/tts', headers={'Authorization': 'Bearer '+key, 'model': MODEL}, json={'text': text, 'reference_id': voice, 'format': 'mp3'})
                if r.status_code != 200 or not r.headers.get('content-type', '').startswith('audio/') or not r.content:
                    logger.error('Fish Audio | HTTP: %s | Content-Type: %s | Modelo: %s', r.status_code, r.headers.get('content-type'), MODEL)
                    try:
                        payload = r.json()
                        if isinstance(payload, dict):
                            detail = payload.get('detail', payload.get('message', payload.get('error', '')))
                            if isinstance(detail, dict):
                                detail = detail.get('message', detail.get('code', ''))
                            if isinstance(detail, str):
                                for secret in (key, text, voice, url):
                                    if secret:
                                        detail = detail.replace(secret, '[redacted]')
                                logger.error('Fish Audio | Detalhe: %s', ' '.join(detail.split())[:500])
                            else:
                                logger.error('Fish Audio | Detalhe estruturado omitido')
                    except ValueError:
                        logger.error('Fish Audio | Resposta sem JSON válido')
                    raise HTTPException(502, 'Modelo gratuito indisponível. Nenhum modelo pago será usado.')
            except httpx.HTTPError as exc:
                logger.error("Fish Audio | Falha de transporte: %s", type(exc).__name__)
                raise HTTPException(502, 'Serviço de voz indisponível.')
            await db.execute('INSERT INTO public.voice_cache(key,data) VALUES (%s,%s) ON CONFLICT DO NOTHING', (digest, r.content))
            await db.execute("INSERT INTO public.voice_logs(status, bytes_used) VALUES ('success', 0)")
            await db.commit()
            return Response(r.content, media_type='audio/mpeg')
    except psycopg.Error:
        raise HTTPException(503, 'Banco de voz indisponível.')
