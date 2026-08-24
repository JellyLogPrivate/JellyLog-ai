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

    def test_resource_saving_llm_defaults(self) -> None:
        environment = os.environ.copy()
        environment["APP_ENV"] = "local"
        environment.pop("INTERNAL_API_KEY", None)
        for name in (
            "OLLAMA_MODEL",
            "MAX_CONCURRENT_LLM_CALLS",
            "QUESTION_OLLAMA_NUM_CTX",
            "CONVERSATION_OLLAMA_NUM_CTX",
            "REPORT_OLLAMA_NUM_CTX",
        ):
            environment.pop(name, None)

        result = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "from app.core.config import settings; "
                    "print(settings.OLLAMA_MODEL); "
                    "print(settings.MAX_CONCURRENT_LLM_CALLS); "
                    "print(settings.QUESTION_OLLAMA_NUM_CTX); "
                    "print(settings.CONVERSATION_OLLAMA_NUM_CTX); "
                    "print(settings.REPORT_OLLAMA_NUM_CTX)"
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
            ["gemma4:e2b-it-qat", "1", "2048", "4096", "8192"],
        )

    def test_non_ascii_or_short_internal_key_fails_at_startup(self) -> None:
        for key in ("비밀키", "too-short"):
            with self.subTest(key=key):
                environment = os.environ.copy()
                environment["APP_ENV"] = "production"
                environment["INTERNAL_API_KEY"] = key

                result = self._import_config(environment)

                self.assertNotEqual(result.returncode, 0)
                self.assertIn("INTERNAL_API_KEY", result.stderr)


if __name__ == "__main__":
    unittest.main()
