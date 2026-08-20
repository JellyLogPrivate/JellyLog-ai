import os


class Settings:
    PROJECT_NAME: str = "JellyLog AI Server"
    VERSION: str = "1.0.0"

    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "gemma4:e4b-it-qat")
    OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://localhost:11434")

    OLLAMA_TIMEOUT: float = float(os.getenv("OLLAMA_TIMEOUT", "8.0"))
    REPORT_OLLAMA_TIMEOUT: float = float(os.getenv("REPORT_OLLAMA_TIMEOUT", "15.0"))

    MAX_CONCURRENT_LLM_CALLS: int = int(os.getenv("MAX_CONCURRENT_LLM_CALLS", "2"))

    MAX_GENERATION_RETRIES: int = int(os.getenv("MAX_GENERATION_RETRIES", "3"))
    MAX_REPORT_GENERATION_RETRIES: int = int(os.getenv("MAX_REPORT_GENERATION_RETRIES", "1"))

    MAX_AUDIO_UPLOAD_BYTES: int = int(os.getenv("MAX_AUDIO_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    MAX_AUDIO_DURATION_SECONDS: float = float(os.getenv("MAX_AUDIO_DURATION_SECONDS", "180"))
    AUDIO_ANALYSIS_SAMPLE_RATE_HZ: int = int(os.getenv("AUDIO_ANALYSIS_SAMPLE_RATE_HZ", "16000"))
    AUDIO_ANALYSIS_TIMEOUT_SECONDS: float = float(os.getenv("AUDIO_ANALYSIS_TIMEOUT_SECONDS", "20"))
    MAX_CONCURRENT_AUDIO_ANALYSES: int = int(os.getenv("MAX_CONCURRENT_AUDIO_ANALYSES", "2"))
    FFMPEG_BINARY: str = os.getenv("FFMPEG_BINARY", "ffmpeg")


settings = Settings()
