from __future__ import annotations

import shutil

from app.core.config import settings


def validate_runtime_dependencies() -> None:
    """Fail deployment startup when a required production executable is absent."""

    if settings.APP_ENV not in {"staging", "production"}:
        return
    if shutil.which(settings.FFMPEG_BINARY) is None:
        raise RuntimeError(
            f"FFMPEG_BINARY={settings.FFMPEG_BINARY!r} 실행 파일을 찾을 수 없습니다. "
            "음성 분석 기능을 위해 FFmpeg를 설치하거나 경로를 설정하세요."
        )
