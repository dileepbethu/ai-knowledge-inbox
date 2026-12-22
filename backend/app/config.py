from dataclasses import dataclass
import os
from dotenv import load_dotenv

load_dotenv()

@dataclass(frozen=True)
class Settings:
    database_path: str = "data/inbox.sqlite3"
    api_key: str = ""
    chat_model: str = "gemini-3.5-flash-lite"
    embed_model: str = "gemini-embedding-001"
    min_similarity: float = 0.30

    @classmethod
    def from_env(cls):
        return cls(
            database_path=os.getenv("DATABASE_PATH", "data/inbox.sqlite3"),
            api_key=os.getenv("GEMINI_API_KEY", ""),
            chat_model=os.getenv("GEMINI_CHAT_MODEL", "gemini-3.5-flash-lite"),
            embed_model=os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001"),
            min_similarity=float(os.getenv("MIN_SIMILARITY", "0.30")),
        )
