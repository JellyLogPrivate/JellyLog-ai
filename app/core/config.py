import os

class Settings:
    PROJECT_NAME: str = "JellyLog AI Server"
    VERSION: str = "1.0.0"
    
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct") # ollama 모델

settings = Settings()