"""Environment configuration loaded once at startup."""
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Config:
    telegram_token: str
    openai_api_key: str
    openai_model: str
    log_url: str

    r2_account_id: str | None
    r2_access_key: str | None
    r2_secret_key: str | None
    r2_bucket: str | None
    r2_public_base_url: str | None

    max_history_turns: int = 10
    python_timeout_sec: int = 30
    fetch_timeout_sec: int = 30
    max_agent_iterations: int = 15
    max_tool_output_chars: int = 20_000

    @classmethod
    def from_env(cls) -> "Config":
        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        if not token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is required")
        openai_key = os.environ.get("OPENAI_API_KEY")
        if not openai_key:
            raise RuntimeError("OPENAI_API_KEY is required")
        log_url = os.environ.get("LOG_URL")
        if not log_url:
            raise RuntimeError("LOG_URL is required (public URL to run.jsonl)")
        return cls(
            telegram_token=token,
            openai_api_key=openai_key,
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o"),
            log_url=log_url,
            r2_account_id=os.getenv("R2_ACCOUNT_ID"),
            r2_access_key=os.getenv("R2_ACCESS_KEY"),
            r2_secret_key=os.getenv("R2_SECRET_KEY"),
            r2_bucket=os.getenv("R2_BUCKET"),
            r2_public_base_url=os.getenv("R2_PUBLIC_BASE_URL"),
        )


config = Config.from_env()
