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
