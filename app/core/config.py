import os


class Settings:
    PROJECT_NAME: str = "JellyLog AI Server"
    VERSION: str = "1.0.0"

    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")
    OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://localhost:11434")

    OLLAMA_TIMEOUT: float = float(os.getenv("OLLAMA_TIMEOUT", "8.0"))

    MAX_CONCURRENT_LLM_CALLS: int = int(os.getenv("MAX_CONCURRENT_LLM_CALLS", "2"))

    MAX_GENERATION_RETRIES: int = int(os.getenv("MAX_GENERATION_RETRIES", "3"))


settings = Settings()