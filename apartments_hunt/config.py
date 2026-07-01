import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Apify
    apify_api_token: str
    apify_proxy_groups: str = ""

    # Supabase
    supabase_url: str
    supabase_service_role_key: str

    # Scraping
    max_concurrent: int = 3
    launch_delay: float = 2.0
    max_posts: int = 50
    batch_size: int = 100

    # LLM API keys
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    xai_api_key: str = ""
    groq_api_key: str = ""

    # Extraction / evaluation
    extraction_max_concurrent: int = 5
    extraction_model: str = "groq/llama-3.3-70b-versatile"
    evaluation_model: str = "groq/llama-3.3-70b-versatile"

    # Telegram
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

settings = Settings()

# LiteLLM resolves each provider's key from its own standard env var name
# (e.g. GROQ_API_KEY for "groq/..." models). Export whichever are configured
# so the right key is used regardless of which provider extraction_model /
# evaluation_model point at.
for _env_var, _key in [
    ("GEMINI_API_KEY", settings.gemini_api_key),
    ("ANTHROPIC_API_KEY", settings.anthropic_api_key),
    ("OPENAI_API_KEY", settings.openai_api_key),
    ("XAI_API_KEY", settings.xai_api_key),
    ("GROQ_API_KEY", settings.groq_api_key),
]:
    if _key:
        os.environ[_env_var] = _key
