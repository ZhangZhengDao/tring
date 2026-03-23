from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

# .env is at the project root (one level up from this file's directory)
_ENV_FILE = Path(__file__).parent.parent / ".env"

# Load .env with override=True so project values win over any pre-existing system env vars
load_dotenv(_ENV_FILE, override=True, encoding="utf-8")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(_ENV_FILE), env_file_encoding="utf-8", extra="ignore")

    # Database (defaults to SQLite for local dev; set to postgresql+asyncpg://... for production)
    database_url: str = "sqlite+aiosqlite:///./stockmind.db"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Claude API
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"  # 可改为代理地址

    # Tushare
    tushare_token: str = ""
    tushare_api_url: str = "http://api.tushare.pro"  # 可改为镜像/代理地址

    # App
    debug: bool = False
    secret_key: str = "change-me-in-production"

    # Demo user (for development)
    demo_user_id: str = "00000000-0000-0000-0000-000000000001"
    demo_portfolio_id: str = "00000000-0000-0000-0000-000000000002"

    # WeChat (optional)
    wechat_app_id: str = ""
    wechat_app_secret: str = ""


settings = Settings()
