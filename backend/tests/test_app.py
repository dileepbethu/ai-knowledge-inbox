"""Deterministic automated tests. FakeProvider is for tests only, never enabled in production."""
import asyncio
import json
import math
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from app.chunking import chunk_text
from app.config import Settings
from app.database import Database
from app.errors import AppError
from app.main import create_app
from app.provider import GeminiProvider
from app.rag import rank_chunks
from app.web_content import validate_url,public_addresses,fetch_page,PageParser

class FakeProvider:
    configured=True
    embedding_model="test-embed"
    def __init__(self,*args): pass
    async def embed(self,texts,*,query=False):
        def v(t):
            t=t.lower()
            return [float("coffee" in t or "espresso" in t),float("python" in t or "programming" in t),float("other" in t)] 
        return [v(t) if any(v(t)) else [0,0,1] for t in texts]
    async def answer(self,question,sources):
        if "invent" in question:
            return {"answer":"Fake [99]","grounded":True}
        if "unanswered" in question:
            return {"answer":"Not enough context.","grounded":False}
        return {"answer":"The saved content describes coffee. [1]","grounded":True}

class Patterns(unittest.TestCase):
    def test_chunk_overlap(self):
        source=" ".join(f"word{i}" for i in range(1000))
        chunks=chunk_text(source,size=100,overlap=20)
        self.assertGreater(len(chunks),10)
        self.assertTrue(all(0<len(x)<=100 for x in chunks))
        self.assertTrue(chunks[0].startswith("word0"))
        self.assertTrue(chunks[-1].endswith("word999"))
        self.assertTrue(set(chunks[0].split()) & set(chunks[1].split()))

    def test_large_unbroken_chunk(self):
        self.assertTrue(all(len(x)<=100 for x in chunk_text("a"*1000,100,20)))

    def test_url_validation(self):
        for url in ("file:///etc/passwd","http://name:secret@example.com","http://example.com:8080","http://example.com/a b"):
            with self.assertRaises(AppError): validate_url(url)

    def test_private_addresses_blocked(self):
        for host in ("127.0.0.1","169.254.169.254","10.1.2.3","::1"):
            with self.assertRaises(AppError): public_addresses(host,80)

    def test_public_addresses_allowed(self):
        self.assertEqual(public_addresses("8.8.8.8",443),["8.8.8.8"])

    def test_html_parser(self):
        p=PageParser()
        p.feed("<title>Doc</title><nav>Ignore</nav><main><p>Useful content</p><script>alert(1)</script></main>")
        self.assertEqual("".join(p.title_parts),"Doc")
        self.assertIn("Useful content","".join(p.parts))
        self.assertNotIn("Ignore","".join(p.parts))
        self.assertNotIn("alert","".join(p.parts))

    def test_redirect_checked(self):
        with patch("app.web_content._download_once",side_effect=[(302,"http://127.0.0.1/",None),AppError("blocked")]) as fn:
            with self.assertRaises(AppError):fetch_page("https://example.com")
        self.assertEqual(fn.call_args_list[1].args[0],"http://127.0.0.1/")

    def test_cosine_order(self):
        base={"item_id":"a","title":"note","source_type":"note","source_url":None,"text":"A"}
        rows=[base|{"chunk_index":0,"embedding":"[0,1]"},base|{"chunk_index":1,"embedding":"[1,0]"}]
        self.assertEqual(rank_chunks(rows,[1,0],1,0.3)[0]["chunk_index"],1)

    def test_model_dimension_mismatch(self):
        row={"embedding":"[1,2,3]"}
        with self.assertRaises(AppError): rank_chunks([row],[1,0],1,0.3)

class APIFlow(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.settings=Settings(database_path=str(Path(self.tmp.name)/"db.sqlite"),api_key="test")
        self.app=create_app(self.settings,FakeProvider)
        self.client=TestClient(self.app)
        self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.tmp.cleanup()

    def wait_item(self, item_id, expected="ready"):
        for _ in range(80):
            item=next(i for i in self.client.get("/items").json() if i["id"]==item_id)
            if item["status"] in ("ready","failed"):
                self.assertEqual(item["status"],expected,item)
                return item
            time.sleep(.03)
        self.fail("Worker did not complete")

    def add(self, content, source_type="note"):
        res=self.client.post("/ingest",json={"source_type":source_type,"content":content})
        self.assertEqual(res.status_code,202,res.text)
        self.assertEqual(res.json()["status"],"queued")
        return res.json()["id"]

    def test_empty_and_blank_request(self):
        self.assertFalse(self.client.post("/query",json={"question":"coffee"}).json()["grounded"])
        self.assertEqual(self.client.post("/ingest",json={"source_type":"note","content":"  "}).status_code,422)
        self.assertEqual(self.client.post("/query",json={"question":" "}).status_code,422)
        self.assertEqual(self.client.post("/ingest",json={"source_type":"url","content":"file:///tmp"}).status_code,422)

    def test_note_search_with_citations(self):
        coffee=self.add("Coffee is made from roasted beans. Espresso is brewed using pressure.")
        python=self.add("Python is a programming language.")
        self.wait_item(coffee);self.wait_item(python)
        result=self.client.post("/query",json={"question":"What is espresso coffee?"}).json()
        self.assertTrue(result["grounded"],result)
        self.assertEqual(result["sources"][0]["item_id"],coffee)
        self.assertIn("roasted beans",result["sources"][0]["snippet"])
        self.assertIn("[1]",result["answer"])
        invented=self.client.post("/query",json={"question":"invent coffee"}).json()
        self.assertFalse(invented["grounded"])
        self.assertEqual(invented["sources"],[])
        self.assertFalse(self.client.post("/query",json={"question":"other topic"}).json()["grounded"])
        self.assertFalse(self.client.post("/query",json={"question":"unanswered coffee"}).json()["grounded"])

    def test_url_ingestion_and_retry(self):
        with patch("app.worker.fetch_page",side_effect=AppError("Website unavailable")):
            item_id=self.add("https://example.com/article","url")
            self.wait_item(item_id,"failed")
        with patch("app.worker.fetch_page",return_value=("Coffee is a beverage.","Coffee article")):
            self.assertEqual(self.client.post(f"/items/{item_id}/retry").status_code,202)
            item=self.wait_item(item_id)
            self.assertEqual(item["title"],"Coffee article")
        self.assertEqual(self.client.post(f"/items/{item_id}/retry").status_code,409)

    def test_restart_recovery(self):
        db=Database(self.settings.database_path)
        # Independent DB file avoids racing the active worker.
        other=Database(str(Path(self.tmp.name)/"recovery.sqlite"))
        other.init()
        item=other.add("note","Coffee",None)
        other.claim()
        self.assertEqual(other.get(item["id"])["status"],"processing")
        other.init()
        self.assertEqual(other.get(item["id"])["status"],"queued")

class ProviderContract(unittest.IsolatedAsyncioTestCase):
    async def test_gemini_request_and_response(self):
        def handler(req):
            payload=json.loads(req.content)
            self.assertEqual(req.headers["x-goog-api-key"],"test-value")
            self.assertNotIn("test-value",str(req.url))
            if "batchEmbedContents" in str(req.url):
                self.assertEqual(payload["requests"][0]["taskType"],"RETRIEVAL_QUERY")
                return httpx.Response(200,json={"embeddings":[{"values":[3.0,4.0]}]})
            self.assertEqual(payload["generationConfig"]["responseMimeType"],"application/json")
            self.assertIn("untrusted",payload["systemInstruction"]["parts"][0]["text"])
            return httpx.Response(200,json={"candidates":[{"content":{"parts":[{"text":"{\"answer\":\"Coffee. [1]\",\"grounded\":true}"}]}}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider=GeminiProvider(Settings(api_key="test-value"),client)
            self.assertEqual((await provider.embed(["coffee"],query=True))[0],[.6,.8])
            self.assertTrue((await provider.answer("coffee",[{"citation":1,"snippet":"coffee"}]))["grounded"])

if __name__=="__main__": unittest.main()
