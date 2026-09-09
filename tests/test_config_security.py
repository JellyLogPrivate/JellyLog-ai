import os
import subprocess
import sys
import unittest


class ConfigSecurityTests(unittest.TestCase):
    @staticmethod
    def _import_config(environment: dict[str, str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-c", "import app.core.config"],
            cwd=os.getcwd(),
            env=environment,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_missing_environment_fails_closed(self) -> None:
        environment = os.environ.copy()
        environment.pop("APP_ENV", None)
        environment.pop("INTERNAL_API_KEY", None)

        result = self._import_config(environment)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("INTERNAL_API_KEY", result.stderr)

    def test_explicit_local_environment_allows_keyless_development(self) -> None:
        environment = os.environ.copy()
        environment["APP_ENV"] = "local"
        environment.pop("INTERNAL_API_KEY", None)

        result = self._import_config(environment)

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_gemini_llm_defaults(self) -> None:
        environment = os.environ.copy()
        environment["APP_ENV"] = "local"
        environment.pop("INTERNAL_API_KEY", None)
        for name in (
            "GEMINI_API_KEY",
            "GEMINI_MODEL",
            "MAX_CONCURRENT_LLM_CALLS",
            "GEMINI_TIMEOUT_SECONDS",
            "GEMINI_REPORT_TIMEOUT_SECONDS",
            "LLM_REQUEST_TIMEOUT_SECONDS",
            "REPORT_REQUEST_TIMEOUT_SECONDS",
        ):
            environment.pop(name, None)

        result = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "from app.core.config import settings; "
                    "print(settings.GEMINI_MODEL); "
                    "print(settings.MAX_CONCURRENT_LLM_CALLS); "
                    "print(settings.GEMINI_TIMEOUT_SECONDS); "
                    "print(settings.GEMINI_REPORT_TIMEOUT_SECONDS); "
                    "print(settings.LLM_REQUEST_TIMEOUT_SECONDS); "
                    "print(settings.REPORT_REQUEST_TIMEOUT_SECONDS)"
                ),
            ],
            cwd=os.getcwd(),
            env=environment,
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.splitlines(),
            ["gemini-2.5-flash", "1", "30.0", "60.0", "25.0", "80.0"],
        )

    def test_production_requires_gemini_api_key(self) -> None:
        environment = os.environ.copy()
        environment["APP_ENV"] = "production"
        environment["INTERNAL_API_KEY"] = "a" * 16
        environment.pop("GEMINI_API_KEY", None)

        result = self._import_config(environment)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("GEMINI_API_KEY", result.stderr)

    def test_non_ascii_or_short_internal_key_fails_at_startup(self) -> None:
        for key in ("비밀키", "too-short"):
            with self.subTest(key=key):
                environment = os.environ.copy()
                environment["APP_ENV"] = "production"
                environment["INTERNAL_API_KEY"] = key

                result = self._import_config(environment)

                self.assertNotEqual(result.returncode, 0)
                self.assertIn("INTERNAL_API_KEY", result.stderr)

    def test_non_ascii_gemini_api_key_fails_at_startup(self) -> None:
        environment = os.environ.copy()
        environment["APP_ENV"] = "production"
        environment["INTERNAL_API_KEY"] = "a" * 16
        environment["GEMINI_API_KEY"] = "AQ.test≈"

        result = self._import_config(environment)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("GEMINI_API_KEY", result.stderr)


if __name__ == "__main__":
    unittest.main()
