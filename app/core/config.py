from pydantic_settings import BaseSettings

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

    # OpenAI
    OPENAI_API_KEY: str

    # Google Search
    GOOGLE_API_KEY: str | None = None
    GOOGLE_SEARCH_ENGINE_ID: str | None = None

    # SLM Engine
    SLM_ENGINE_URL: str = "http://slm-engine:11434/api/generate"

    @property
    def DATABASE_URL(self) -> str:
        return f"postgresql://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"

    class Config:
        env_file = ".env"
settings = Settings()
