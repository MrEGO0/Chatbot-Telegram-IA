
import os
import hashlib
import logging
import re
from urllib.parse import urlsplit
from datetime import datetime, timezone

import httpx
import psycopg
from psycopg.types.json import Jsonb
from fastapi import APIRouter, HTTPException

router = APIRouter()
logger = logging.getLogger("uvicorn.error")

API_URL = "https://api.tavily.com/search"


def ciclo():
    return os.getenv("TAVILY_CYCLE_ID") or datetime.now(timezone.utc).strftime("%Y-%m")


def limite():
    return min(950, max(0, int(
        os.getenv("TAVILY_MONTHLY_LIMIT", "950")
    )))


async def conectar():
    url = os.getenv("DATABASE_URL")
    if not url:
        raise HTTPException(503, "Banco não configurado.")

    return await psycopg.AsyncConnection.connect(
        url, sslmode="require", connect_timeout=10
    )


@router.get("/pesquisa/consumo")
async def consumo():
    async with await conectar() as db:
        cursor = await db.execute(
            "SELECT used FROM public.search_usage WHERE cycle = %s",
            (ciclo(),)
        )
        row = await cursor.fetchone()

    return {
        "usado": row[0] if row else 0,
        "limite": limite(),
        "habilitada": os.getenv("TAVILY_SEARCH_ENABLED") == "1",
        "ciclo": ciclo()
    }


def url_segura(url):
    try:
        u = urlsplit(url)
        return u.scheme in ('http', 'https') and bool(u.hostname) and not u.username and not u.password
    except (ValueError, TypeError):
        return False


async def pesquisar(pergunta: str, noticias: bool = False):
    if os.getenv("TAVILY_SEARCH_ENABLED") != "1":
        raise HTTPException(503, "Pesquisa desativada.")
    # Bloqueio conservador de padrões comuns de credenciais.
    if re.search(r'(?i)(bearer\s+|api[_ -]?key\s*[:=]|senha\s*[:=]|password\s*[:=]|(?:gsk_|tvly-|sk-)[a-z0-9_-]{10,}|postgres(?:ql)?://)', pergunta):
        raise HTTPException(400, 'Remova credenciais da consulta.')
    # Lock global por sessão: impede chamadas externas simultâneas entre workers.
    async with await conectar() as lock_db:
        cur = await lock_db.execute('SELECT pg_try_advisory_lock(421950)')
        if not (await cur.fetchone())[0]:
            raise HTTPException(429, 'Outra pesquisa está em andamento. Aguarde.')
        await lock_db.commit()
        return await _pesquisar(pergunta, noticias)


async def _pesquisar(pergunta: str, noticias: bool = False):
    if os.getenv("TAVILY_SEARCH_ENABLED") != "1":
        raise HTTPException(503, "Pesquisa desativada.")

    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        raise HTTPException(503, "Pesquisa não configurada.")

    pergunta = " ".join(pergunta.split())
    if not pergunta or len(pergunta) > 400:
        raise HTTPException(400, "Consulta inválida.")

    topico = "news" if noticias else "general"
    ttl = 10 if noticias else 60

    chave = hashlib.sha256(
        f"basic:{topico}:{pergunta}".encode("utf-8")
    ).hexdigest()

    periodo = ciclo()

    async with await conectar() as db:
        cursor = await db.execute(
            """
            SELECT results FROM public.search_cache
            WHERE key = %s AND expires_at > NOW()
            """,
            (chave,)
        )

        cache = await cursor.fetchone()
        if cache:
            return cache[0]

        cursor = await db.execute("SELECT COUNT(*) FROM public.search_logs WHERE status = 'reserved' AND created_at > NOW() - INTERVAL '1 minute'")
        if (await cursor.fetchone())[0] >= 5:
            raise HTTPException(429, "Limite de cinco pesquisas por minuto atingido.")

        if limite() == 0:
            raise HTTPException(429, "Limite atingido.")

        cursor = await db.execute(
            """
            INSERT INTO public.search_usage (cycle, used)
            VALUES (%s, 1)
            ON CONFLICT (cycle) DO UPDATE
            SET used = search_usage.used + 1,
                updated_at = NOW()
            WHERE search_usage.used < %s
            RETURNING used
            """,
            (periodo, limite())
        )

        if not await cursor.fetchone():
            raise HTTPException(429, "Limite atingido.")

        await db.execute(
            """
            INSERT INTO public.search_logs
            (status, credits_used)
            VALUES ('reserved', 1)
            """
        )

    try:
        async with httpx.AsyncClient(
            timeout=20,
            follow_redirects=False
        ) as client:
            resposta = await client.post(
                API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}"
                },
                json={
                    "query": pergunta,
                    "search_depth": "basic",
                    "auto_parameters": False,
                    "topic": topico,
                    "max_results": 5,
                    "include_answer": False,
                    "include_raw_content": False,
                    "include_images": False
                }
            )

        resposta.raise_for_status()

        resultados = resposta.json().get("results", [])

        fontes = [
            {
                "titulo": str(item.get("title") or "")[:300],
                "url": item.get("url", ""),
                "conteudo": str(item.get("content") or "")[:3000]
            }
            for item in resultados[:5]
            if isinstance(item, dict)
            and isinstance(item.get("url"), str)
            and url_segura(item["url"])
        ]

    except (httpx.HTTPError, ValueError) as erro:
        logger.warning(
            "Tavily | Falha: %s",
            type(erro).__name__
        )

        async with await conectar() as db:
            await db.execute(
                """
                INSERT INTO public.search_logs
                (status, credits_used)
                VALUES ('error', 0)
                """
            )

        raise HTTPException(
            502, "Pesquisa temporariamente indisponível."
        )

    async with await conectar() as db:
        await db.execute(
            """
            INSERT INTO public.search_cache
            (key, results, expires_at)
            VALUES (
                %s, %s,
                NOW() + (%s * INTERVAL '1 minute')
            )
            ON CONFLICT (key) DO UPDATE
            SET results = EXCLUDED.results,
                created_at = NOW(),
                expires_at = EXCLUDED.expires_at
            """,
            (chave, Jsonb(fontes), ttl)
        )

        await db.execute(
            """
            INSERT INTO public.search_logs
            (status, credits_used)
            VALUES ('success', 0)
            """
        )

    return fontes
