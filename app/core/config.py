import os


def _int_env(name: str, default: int, *, minimum: int, maximum: int) -> int:
    raw_value = os.getenv(name, str(default))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"{name}은(는) 정수여야 합니다.") from exc
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name}은(는) {minimum}~{maximum} 범위여야 합니다.")
    return value


def _float_env(name: str, default: float, *, minimum: float, maximum: float) -> float:
    raw_value = os.getenv(name, str(default))
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"{name}은(는) 숫자여야 합니다.") from exc
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name}은(는) {minimum}~{maximum} 범위여야 합니다.")
    return value


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name, str(default)).strip().lower()
    if value not in {"true", "false"}:
        raise RuntimeError(f"{name}은(는) true 또는 false여야 합니다.")
    return value == "true"


class Settings:
    PROJECT_NAME: str = "JellyLog AI Server"
    VERSION: str = "1.0.0"
    APP_ENV: str = os.getenv("APP_ENV", "production").strip().lower()
    LIVE_RESEARCH_ENABLED: bool = _bool_env("LIVE_RESEARCH_ENABLED", APP_ENV != "local")
    LIVE_RESEARCH_TIMEOUT_SECONDS: float = _float_env("LIVE_RESEARCH_TIMEOUT_SECONDS", 0.8, minimum=0.05, maximum=1.0)
    LIVE_RESEARCH_CACHE_TTL_SECONDS: int = _int_env("LIVE_RESEARCH_CACHE_TTL_SECONDS", 86400, minimum=60, maximum=604800)

    GEMINI_API_KEY: str | None = os.getenv("GEMINI_API_KEY", "").strip() or None
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    GEMINI_TIMEOUT_SECONDS: float = _float_env(
        "GEMINI_TIMEOUT_SECONDS", 30.0, minimum=1.0, maximum=120.0
    )
    GEMINI_REPORT_TIMEOUT_SECONDS: float = _float_env(
        "GEMINI_REPORT_TIMEOUT_SECONDS", 60.0, minimum=1.0, maximum=180.0
    )
    LLM_REQUEST_TIMEOUT_SECONDS: float = _float_env(
        "LLM_REQUEST_TIMEOUT_SECONDS", 25.0, minimum=3.0, maximum=115.0
    )
    REPORT_REQUEST_TIMEOUT_SECONDS: float = _float_env(
        "REPORT_REQUEST_TIMEOUT_SECONDS", 80.0, minimum=5.0, maximum=170.0
    )
    LLM_QUEUE_TIMEOUT_SECONDS: float = _float_env("LLM_QUEUE_TIMEOUT_SECONDS", 2.0, minimum=0.1, maximum=30.0)
    MAX_CONCURRENT_LLM_CALLS: int = _int_env("MAX_CONCURRENT_LLM_CALLS", 1, minimum=1, maximum=16)
    MAX_GENERATION_RETRIES: int = _int_env("MAX_GENERATION_RETRIES", 3, minimum=1, maximum=5)
    MAX_REPORT_GENERATION_RETRIES: int = _int_env("MAX_REPORT_GENERATION_RETRIES", 1, minimum=1, maximum=3)

    MAX_AUDIO_UPLOAD_BYTES: int = _int_env(
        "MAX_AUDIO_UPLOAD_BYTES",
        10 * 1024 * 1024,
        minimum=1_024,
        maximum=25 * 1024 * 1024,
    )
    MAX_AUDIO_DURATION_SECONDS: float = _float_env(
        "MAX_AUDIO_DURATION_SECONDS",
        180.0,
        minimum=0.3,
        maximum=600.0,
    )
    AUDIO_ANALYSIS_SAMPLE_RATE_HZ: int = _int_env(
        "AUDIO_ANALYSIS_SAMPLE_RATE_HZ",
        16_000,
        minimum=8_000,
        maximum=48_000,
    )
    AUDIO_ANALYSIS_TIMEOUT_SECONDS: float = _float_env(
        "AUDIO_ANALYSIS_TIMEOUT_SECONDS",
        20.0,
        minimum=1.0,
        maximum=120.0,
    )
    AUDIO_TRANSCRIPTION_TIMEOUT_SECONDS: float = _float_env(
        "AUDIO_TRANSCRIPTION_TIMEOUT_SECONDS", 25.0, minimum=1.0, maximum=30.0,
    )
    AUDIO_UPLOAD_TIMEOUT_SECONDS: float = _float_env(
        "AUDIO_UPLOAD_TIMEOUT_SECONDS",
        30.0,
        minimum=1.0,
        maximum=300.0,
    )
    AUDIO_QUEUE_TIMEOUT_SECONDS: float = _float_env(
        "AUDIO_QUEUE_TIMEOUT_SECONDS",
        3.0,
        minimum=0.1,
        maximum=30.0,
    )
    MAX_CONCURRENT_AUDIO_ANALYSES: int = _int_env(
        "MAX_CONCURRENT_AUDIO_ANALYSES",
        2,
        minimum=1,
        maximum=8,
    )
    MAX_CONCURRENT_VOICE_REQUESTS: int = _int_env(
        "MAX_CONCURRENT_VOICE_REQUESTS",
        2,
        minimum=1,
        maximum=16,
    )
    FFMPEG_BINARY: str = os.getenv("FFMPEG_BINARY", "ffmpeg").strip()
    MAX_DECODED_PCM_BYTES: int = int(
        (MAX_AUDIO_DURATION_SECONDS + 1) * AUDIO_ANALYSIS_SAMPLE_RATE_HZ * 2
    )

    MAX_QUESTION_REQUEST_BYTES: int = _int_env(
        "MAX_QUESTION_REQUEST_BYTES",
        16 * 1024,
        minimum=1_024,
        maximum=128 * 1024,
    )
    MAX_CONVERSATION_REQUEST_BYTES: int = _int_env(
        "MAX_CONVERSATION_REQUEST_BYTES",
        48 * 1024,
        minimum=4 * 1024,
        maximum=256 * 1024,
    )
    MAX_CONVERSATION_CONTEXT_CHARS: int = _int_env(
        "MAX_CONVERSATION_CONTEXT_CHARS",
        8_000,
        minimum=1_000,
        maximum=32_000,
    )
    API_BODY_TIMEOUT_SECONDS: float = _float_env(
        "API_BODY_TIMEOUT_SECONDS",
        15.0,
        minimum=1.0,
        maximum=120.0,
    )
    MAX_REPORT_REQUEST_BYTES: int = _int_env(
        "MAX_REPORT_REQUEST_BYTES",
        256 * 1024,
        minimum=8 * 1024,
        maximum=2 * 1024 * 1024,
    )
    MAX_REPORT_LLM_CONTEXT_CHARS: int = _int_env(
        "MAX_REPORT_LLM_CONTEXT_CHARS",
        24_000,
        minimum=4_000,
        maximum=100_000,
    )
    MAX_VOICE_REQUEST_BYTES: int = MAX_AUDIO_UPLOAD_BYTES + _int_env(
        "VOICE_MULTIPART_OVERHEAD_BYTES",
        256 * 1024,
        minimum=4 * 1024,
        maximum=2 * 1024 * 1024,
    )

    INTERNAL_API_KEY: str | None = os.getenv("INTERNAL_API_KEY", "").strip() or None

    def __init__(self) -> None:
        if self.APP_ENV not in {"local", "development", "staging", "production"}:
            raise RuntimeError("APP_ENV는 local, development, staging, production 중 하나여야 합니다.")
        if not self.GEMINI_MODEL:
            raise RuntimeError("GEMINI_MODEL은 비워둘 수 없습니다.")
        if not self.FFMPEG_BINARY:
            raise RuntimeError("FFMPEG_BINARY는 비워둘 수 없습니다.")
        if self.INTERNAL_API_KEY is not None:
            try:
                self.INTERNAL_API_KEY.encode("ascii")
            except UnicodeEncodeError as exc:
                raise RuntimeError("INTERNAL_API_KEY는 ASCII 문자로 설정해야 합니다.") from exc
            if len(self.INTERNAL_API_KEY) < 16:
                raise RuntimeError("INTERNAL_API_KEY는 16자 이상으로 설정해야 합니다.")
        if self.GEMINI_API_KEY is not None:
            try:
                self.GEMINI_API_KEY.encode("ascii")
            except UnicodeEncodeError as exc:
                raise RuntimeError(
                    "GEMINI_API_KEY에 ASCII 이외 문자가 포함되어 있습니다. "
                    "Google AI Studio에서 발급한 키를 서식 없이 다시 입력하세요."
                ) from exc
        if self.MAX_DECODED_PCM_BYTES > 20 * 1024 * 1024:
            raise RuntimeError(
                "MAX_AUDIO_DURATION_SECONDS와 AUDIO_ANALYSIS_SAMPLE_RATE_HZ 조합은 "
                "디코딩 PCM 20MB 이하여야 합니다."
            )
        if self.APP_ENV != "local" and self.INTERNAL_API_KEY is None:
            raise RuntimeError("local이 아닌 환경에서는 INTERNAL_API_KEY가 필요합니다.")
        if self.APP_ENV != "local" and self.GEMINI_API_KEY is None:
            raise RuntimeError("local이 아닌 환경에서는 GEMINI_API_KEY가 필요합니다.")


settings = Settings()
