import os

os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ.setdefault("OPENAI_SYNTHESIS_MODEL", "gpt-5.6-luna")
os.environ.setdefault("OPENAI_EMBEDDING_MODEL", "text-embedding-3-large")
os.environ.setdefault("OPENAI_EMBEDDING_DIMENSIONS", "1024")
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost/test")
