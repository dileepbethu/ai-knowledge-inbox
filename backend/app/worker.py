import asyncio
import logging
from app.chunking import chunk_text
from app.errors import AppError
from app.web_content import fetch_page

log=logging.getLogger(__name__)

async def process_item(db, provider, item):
    item_id=item["id"]
    try:
        if item["source_type"]=="url":
            text,title=await asyncio.to_thread(fetch_page,item["source_url"])
            if item["title"] != item["source_url"][:150]:
                title=item["title"]
        else:
            text,title=item["raw_content"],item["title"]
        chunks=chunk_text(text)
        if not chunks:
            raise AppError("No readable content to index.")
        vectors=await provider.embed(chunks)
        await asyncio.to_thread(db.index,item_id,text,title,chunks,vectors,provider.embedding_model)
        log.info("ingestion_ready",extra={"item_id":item_id,"chunk_count":len(chunks)})
    except AppError as exc:
        await asyncio.to_thread(db.fail,item_id,exc.message)
        log.warning("ingestion_failed",extra={"item_id":item_id,"error":exc.message})
    except Exception:
        await asyncio.to_thread(db.fail,item_id,"Unexpected ingestion error. Retry or check server logs.")
        log.exception("ingestion_unexpected",extra={"item_id":item_id})

async def run_worker(db,provider,wake):
    while True:
        item=await asyncio.to_thread(db.claim)
        if item:
            await process_item(db,provider,item)
            continue
        try:
            await asyncio.wait_for(wake.wait(),timeout=1)
        except asyncio.TimeoutError:
            pass
        wake.clear()
