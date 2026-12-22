import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.database import Database
from app.errors import AppError
from app.main import create_app


class SourceTestProvider:
    configured = True
    embedding_model = "test-embedding"

    def __init__(self, *args):
        pass

    async def embed(self, texts, *, query=False):
        return [[1.0, 0.0] for _ in texts]

    async def answer(self, question, sources):
        citation = sources[0]["citation"]
        return {"answer": f"Orion uses PostgreSQL. [{citation}]",
                "grounded": True, "citation_ids": [citation]}


class SourceManagementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(str(Path(self.temp.name) / "db.sqlite"))
        self.db.init()

    def tearDown(self):
        self.temp.cleanup()

    def test_concurrent_duplicate_note(self):
        def add(_):
            try:
                self.db.add("note", "A unique note.", None)
                return 202
            except AppError as exc:
                return exc.status
        with ThreadPoolExecutor(max_workers=6) as executor:
            outcomes = list(executor.map(add, range(6)))
        self.assertEqual(outcomes.count(202), 1)
        self.assertEqual(outcomes.count(409), 5)
        self.assertEqual(len(self.db.list_items()), 1)

    def test_active_source_protected_and_failed_source_deletable(self):
        item = self.db.add("note", "Orion", None)
        item_id = item["id"]
        for status in ("queued", "processing"):
            self.assertEqual(self.db.get(item_id)["status"], status)
            with self.assertRaises(AppError) as caught:
                self.db.delete(item_id)
            self.assertEqual(caught.exception.status, 409)
            if status == "queued":
                self.db.claim()
        self.db.fail(item_id, "Test failure")
        self.db.delete(item_id)
        self.assertIsNone(self.db.get(item_id))
        self.assertIsNotNone(self.db.add("note", "Orion", None))

    def test_delete_cascades_and_removes_from_rag(self):
        settings = Settings(database_path=self.db.path, api_key="test")
        with TestClient(create_app(settings, SourceTestProvider)) as client:
            payload = {"source_type": "note", "content": "Orion uses PostgreSQL."}
            item = client.post("/ingest", json=payload)
            self.assertEqual(item.status_code, 202, item.text)
            item_id = item.json()["id"]
            duplicate = client.post("/ingest", json={**payload, "title": "Another title"})
            self.assertEqual(duplicate.status_code, 409)
            for _ in range(100):
                if self.db.get(item_id)["status"] == "ready":
                    break
                time.sleep(.03)
            self.assertEqual(self.db.get(item_id)["status"], "ready")
            self.assertTrue(self.db.ready_chunks("test-embedding"))
            self.assertTrue(client.post("/query", json={"question": "Which database does Orion use?"}).json()["grounded"])
            self.assertEqual(client.delete(f"/items/{item_id}").status_code, 200)
            self.assertEqual(self.db.ready_chunks("test-embedding"), [])
            self.assertEqual(client.get("/items").json(), [])
            self.assertFalse(client.post("/query", json={"question": "Which database does Orion use?"}).json()["grounded"])
            self.assertEqual(client.delete(f"/items/{item_id}").status_code, 404)
            self.assertEqual(client.post("/ingest", json=payload).status_code, 202)

    def test_duplicate_url_even_after_extraction(self):
        settings = Settings(database_path=self.db.path, api_key="test")
        data = {"source_type": "url", "content": "https://example.com/article"}
        with patch("app.worker.fetch_page", return_value=("Orion uses PostgreSQL.", "Example article")):
            with TestClient(create_app(settings, SourceTestProvider)) as client:
                item = client.post("/ingest", json=data)
                self.assertEqual(item.status_code, 202)
                item_id = item.json()["id"]
                for _ in range(100):
                    if self.db.get(item_id)["status"] == "ready":
                        break
                    time.sleep(.03)
                self.assertEqual(self.db.get(item_id)["status"], "ready")
                self.assertEqual(client.post("/ingest", json=data).status_code, 409)
                self.assertEqual(len(client.get("/items").json()), 1)


if __name__ == "__main__":
    unittest.main()
