import unittest
from unittest.mock import patch

from app.core.config import settings
from app.core.runtime import validate_runtime_dependencies


class RuntimeDependencyTests(unittest.TestCase):
    def test_local_environment_does_not_require_ffmpeg_at_startup(self) -> None:
        with (
            patch.object(settings, "APP_ENV", "local"),
            patch("app.core.runtime.shutil.which") as which,
        ):
            validate_runtime_dependencies()

        which.assert_not_called()

    def test_production_fails_fast_when_ffmpeg_is_missing(self) -> None:
        with (
            patch.object(settings, "APP_ENV", "production"),
            patch.object(settings, "FFMPEG_BINARY", "missing-ffmpeg"),
            patch("app.core.runtime.shutil.which", return_value=None),
            self.assertRaisesRegex(RuntimeError, "missing-ffmpeg"),
        ):
            validate_runtime_dependencies()

    def test_production_accepts_an_available_ffmpeg_binary(self) -> None:
        with (
            patch.object(settings, "APP_ENV", "production"),
            patch.object(settings, "FFMPEG_BINARY", "/usr/bin/ffmpeg"),
            patch("app.core.runtime.shutil.which", return_value="/usr/bin/ffmpeg"),
        ):
            validate_runtime_dependencies()
