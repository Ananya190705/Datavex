from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BACKEND_DIR / ".env"), extra="ignore")

    APP_NAME: str = "AI Functional Application Assistant"
    JWT_SECRET_KEY: str = "dev-secret-change-in-env"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    FERNET_KEY: str = ""
    GEMINI_API_KEY: str = ""
    LLM_MODEL: str = "gemini-3.8-flash"
    EMBEDDING_MODEL: str = "gemini-embedding-001"

    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-20b"

    MAX_FILE_SIZE_BYTES: int = 200_000
    MAX_FILES_PER_REPO: int = 1500

    STORAGE_DIR: Path = ROOT_DIR / "storage"
    REPOS_DIR: Path = ROOT_DIR / "storage" / "repositories"
    CHROMA_DIR: Path = ROOT_DIR / "storage" / "chroma"
    SQLITE_PATH: Path = ROOT_DIR / "storage" / "app.db"

    @property
    def SQLALCHEMY_DATABASE_URL(self) -> str:
        return f"sqlite:///{self.SQLITE_PATH}"


settings = Settings()

for folder in (settings.STORAGE_DIR, settings.REPOS_DIR, settings.CHROMA_DIR):
    folder.mkdir(parents=True, exist_ok=True)