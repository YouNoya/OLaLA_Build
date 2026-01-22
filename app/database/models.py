from sqlalchemy import Column, Integer, String, DateTime, Text
from sqlalchemy.sql import func
from pgvector.sqlalchemy import Vector
from app.database.database import Base
from app.core.utils import generate_uuidn7

class Log(Base):
    __tablename__ = "logs"

    id = Column(String, primary_key=True, index=True, default=generate_uuidn7)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())
    action = Column(String)
    details = Column(Text)

class WikipediaPage(Base):
    __tablename__ = "wiki_pages"

    # PostgreSQL 18의 uuidv7()을 PK로 사용하는 것을 권장합니다 [cite: 1252, 1363]
    id = Column(String, primary_key=True, index=True)
    title = Column(String, index=True)
    content = Column(Text)
    url = Column(String)
    # RAG를 위한 벡터 컬럼 (768차원 - Ollama nomic-embed-text)
    embedding = Column(Vector(768))
    last_updated = Column(DateTime(timezone=True), server_default=func.now())

class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id = Column(String, primary_key=True, index=True) # request_id
    status = Column(String, default="processing") # processing, completed, failed
    result = Column(Text, nullable=True) # JSON stored as text
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())