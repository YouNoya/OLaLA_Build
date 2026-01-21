from sqlalchemy import Column, Integer, String, DateTime, Text
from sqlalchemy.sql import func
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

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, index=True)
    content = Column(Text)
    url = Column(String)
    last_updated = Column(DateTime(timezone=True), server_default=func.now())
