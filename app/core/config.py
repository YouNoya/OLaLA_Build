from pydantic_settings import BaseSettings
from pydantic import Field

class Settings(BaseSettings):
    PROJECT_NAME: str = "OLaLA"
    API_V1_STR: str = "/api/v1"
    
    # Database
    DB_USER: str
    DB_PASSWORD: str
    DB_NAME: str
    DB_HOST: str
    DB_PORT: str

    MAX_REWORK_LIMIT: int = 3

    # OpenAI API (Optional)
    OPENAI_API_KEY: str | None = None


    # Naver Search
    NAVER_CLIENT_ID: str | None = None
    NAVER_CLIENT_SECRET: str | None = None

    # Google Search (Deprecated)
    GOOGLE_API_KEY: str | None = None
    GOOGLE_SEARCH_ENGINE_ID: str | None = None

    # SLM Engine
    SLM_ENGINE_URL: str = Field(default="http://localhost:11434/api/generate")
    SLM_MODEL: str = Field(default="mistral")
    SLM_EMBEDDING_MODEL: str = Field(default="nomic-embed-text")
    EMBEDDING_DIMENSION: int = Field(default=768)
    
    # Naver Search API
    NAVER_CLIENT_ID: str | None = None

    @property
    def DATABASE_URL(self) -> str:
        return f"postgresql://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"

    class Config:
        env_file = ".env"
settings = Settings()
