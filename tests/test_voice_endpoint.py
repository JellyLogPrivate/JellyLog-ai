import io
import math
import shutil
import unittest
import wave

from fastapi.testclient import TestClient

from app.main import app


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required for voice endpoint tests")
class VoiceEndpointTests(unittest.TestCase):
    def _wav_bytes(self) -> bytes:
        sample_rate = 16_000
        samples = [
            int(10_000 * math.sin(2 * math.pi * 180 * index / sample_rate))
            for index in range(sample_rate)
        ]
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(sample_rate)
            output.writeframes(b"".join(sample.to_bytes(2, "little", signed=True) for sample in samples))
        return buffer.getvalue()

    def test_analyze_voice_upload(self) -> None:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/voice/analyze",
                files={"audio": ("answer.wav", self._wav_bytes(), "audio/wav")},
                data={"transcript": "오늘은 조금 피곤했지만 점심은 맛있게 먹었어요"},
            )

        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()["data"]
        self.assertEqual(data["format"], "wav")
        self.assertEqual(data["transcript_source"], "client")
        self.assertIsNotNone(data["metrics"]["pitch_median_hz"])

    def test_rejects_unsupported_upload(self) -> None:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/voice/analyze",
                files={"audio": ("answer.txt", b"not audio", "text/plain")},
            )

        self.assertEqual(response.status_code, 415)

    def test_accepts_content_type_parameters(self) -> None:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/voice/analyze",
                files={"audio": ("answer", self._wav_bytes(), "audio/webm; codecs=opus")},
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["data"]["format"], "webm")
