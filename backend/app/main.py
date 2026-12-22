import asyncio
from contextlib import asynccontextmanager,suppress
import logging
import time
from uuid import uuid4
import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from app.config import Settings
from app.database import Database
from app.errors import AppError
from app.logging_config import setup_logging
from app.provider import GeminiProvider
from app.rag import query_inbox
from app.schemas import IngestRequest,Item,QueryRequest,QueryResponse
from app.web_content import validate_url
from app.worker import run_worker

setup_logging()
log=logging.getLogger(__name__)

def create_app(settings=None, provider_factory=GeminiProvider):
    settings=settings or Settings.from_env()
    db=Database(settings.database_path)
    @asynccontextmanager
    async def lifespan(app):
        await asyncio.to_thread(db.init)
        async with httpx.AsyncClient(timeout=httpx.Timeout(45,connect=10),trust_env=False) as client:
            app.state.provider=provider_factory(settings,client)
            app.state.wake=asyncio.Event()
            worker=asyncio.create_task(run_worker(db,app.state.provider,app.state.wake))
            try:
                yield
            finally:
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker

    app=FastAPI(title="AI Knowledge Inbox",version="1.0.0",lifespan=lifespan)
    app.add_middleware(CORSMiddleware,allow_origins=["http://localhost:5173","http://127.0.0.1:5173"],
                       allow_methods=["GET","POST","DELETE"],allow_headers=["Content-Type"])
    @app.middleware("http")
    async def request_log(request: Request,call_next):
        rid=uuid4().hex[:12]
        start=time.perf_counter()
        response=await call_next(request)
        response.headers["X-Request-ID"]=rid
        log.info("request",extra={"request_id":rid,"method":request.method,"path":request.url.path,
                                  "status":response.status_code,"duration_ms":round((time.perf_counter()-start)*1000)})
        return response

    @app.exception_handler(AppError)
    async def app_error(_request,exc):
        return JSONResponse(status_code=exc.status,content={"detail":exc.message})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request,exc):
        first=exc.errors()[0]
        return JSONResponse(status_code=422,content={"detail":first["msg"]})

    @app.get("/health")
    async def health():
        return {"status":"ok","ai_configured":app.state.provider.configured}

    @app.post("/ingest",response_model=Item,status_code=202)
    async def ingest(body:IngestRequest):
        if body.source_type=="url":
            validate_url(body.content)
        if not app.state.provider.configured:
            raise AppError("Configure GEMINI_API_KEY in backend/.env first.",503)
        item=await asyncio.to_thread(db.add,body.source_type,body.content,body.title)
        app.state.wake.set()
        return item

    @app.get("/items",response_model=list[Item])
    async def items():
        return await asyncio.to_thread(db.list_items)

    @app.delete("/items/{item_id}")
    async def delete_item(item_id: str):
        await asyncio.to_thread(db.delete, item_id)
        log.info("source_deleted", extra={"item_id": item_id})
        return {"deleted": True}

    @app.post("/items/{item_id}/retry",response_model=Item,status_code=202)
    async def retry(item_id:str):
        if not await asyncio.to_thread(db.get,item_id):
            raise AppError("Item not found.",404)
        if not await asyncio.to_thread(db.retry,item_id):
            raise AppError("Only failed items can be retried.",409)
        app.state.wake.set()
        return await asyncio.to_thread(db.get,item_id)

    @app.post("/query",response_model=QueryResponse)
    async def query(body:QueryRequest):
        return await query_inbox(db,app.state.provider,body.question,body.top_k,settings.min_similarity)
    return app

app=create_app()
