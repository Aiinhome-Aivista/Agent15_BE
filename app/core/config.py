from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional


class Settings(BaseSettings):
    DATABASE_URL: str = "mysql+aiomysql://spend_user:spend_pass@localhost:3306/spend_exception_db"

    REDIS_URL: str = "redis://localhost:6379/0"

    OLLAMA_URL: str = "http://localhost:11434"

    CHROMA_URL: str = "http://localhost:8001"

    SECRET_KEY: str = "your-super-secret-key-change-in-production"

    ALGORITHM: str = "HS256"

    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASS: Optional[str] = None

    SLACK_WEBHOOK_URL: Optional[str] = None

    ENCRYPTION_KEY: str = "your-32-byte-encryption-key-here!"

    MISTRAL_API_KEY: str = "IotlgX9OC7gWRj0WqHuT5xdhT1LNkNne"
    MISTRAL_URL: str = "https://api.mistral.ai/v1/chat/completions"
    MODEL_NAME: str = "mistral-small-latest"

    ARANGO_HOST: str = "http://157.173.221.226:8529"
    ARANGO_DB: str = "knowledge_graph"
    ARANGO_USER: str = "root"
    ARANGO_PASSWORD: str = "Aiinhome@2026"

    # Ignore extra env variables
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )


settings = Settings()