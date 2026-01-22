from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from app.core.config import settings

engine = create_engine(settings.DATABASE_URL) # DB서버 접속연결
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine) # 데이터를 읽고 쓰는 일회용 작업공간


Base = declarative_base() # 모든 데이터 모델(User, WikipediaPage 등)이 상속받아야 하는 부모 클래스

def get_db():  # FastAPI가 요청을 받을 때마다 임시 DB세션을 하나 빌려주고 작업이 끝나면 close
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
