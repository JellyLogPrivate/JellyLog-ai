import io
import asyncio
import math
import shutil
import unittest
import wave
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.core.config import settings
from audio_fixtures import make_m4a_recording


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required for voice endpoint tests")
class VoiceEndpointTests(unittest.TestCase):
    def test_research_candidates_are_attached_without_changing_metrics_or_sending_audio(self):
        from test_live_research_integration import live_result
        provider = AsyncMock()
        provider.context.return_value = live_result()
        with TestClient(app) as client:
            baseline = client.post("/api/v1/voice/analyze", files={"audio": ("answer.wav", self._wav_bytes(), "audio/wav")})
            client.app.state.research_provider = provider
            response = client.post("/api/v1/voice/analyze", files={"audio": ("answer.wav", self._wav_bytes(), "audio/wav")})
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()["data"]
        self.assertEqual(data["metrics"], baseline.json()["data"]["metrics"])
        self.assertEqual(data["methodology"]["clinical_validation"], "not_validated")
        self.assertEqual(data["methodology"]["references"][-1]["id"], "pmid-123456")
        self.assertIn("검색 초록 후보", data["methodology"]["references"][-1]["application"])
        provider.context.assert_awaited_once_with("voice")

    def setUp(self):
        self.transcribe = AsyncMock(return_value='{"transcript":"오늘 점심은 맛있게 먹었어요"}')
        patcher = patch('app.clients.gemini_client.GeminiAsyncClient.transcribe_audio', self.transcribe)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _wav_bytes(self, amplitude=10_000) -> bytes:
        sample_rate = 16_000
        samples = [
            int(amplitude * math.sin(2 * math.pi * 180 * index / sample_rate))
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
        self.assertEqual(data["transcript_source"], "server")
        self.assertEqual(data["analysis_version"], "descriptive-acoustics-v3")
        self.assertEqual(data["methodology"]["clinical_validation"], "not_validated")
        self.assertEqual(data["metrics"]["articulation_rate_eojeol_per_second"], data["metrics"]["speaking_rate_words_per_second"])
        self.assertIsNotNone(data["metrics"]["speaking_rate_eojeol_per_second"])
        self.assertEqual(data["transcript"], "오늘 점심은 맛있게 먹었어요")
        self.assertIsNotNone(data["metrics"]["speaking_rate_words_per_second"])
        self.assertTrue(self.transcribe.call_args.kwargs['audio'].startswith(b'RIFF'))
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

    def test_no_client_transcript_needed(self):
        with TestClient(app) as client:
            response = client.post('/api/v1/voice/analyze', files={
                'audio': ('answer.wav', self._wav_bytes(), 'audio/wav'),
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['transcript_source'], 'server')

    def test_mobile_m4a_upload_decodes_and_transcribes_without_client_text(self):
        content = make_m4a_recording()
        with TestClient(app) as client:
            response = client.post('/api/v1/voice/analyze', files={
                'audio': ('recording.m4a', content, 'audio/mp4'),
            })
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()['data']
        self.assertEqual(data['transcript_source'], 'server')
        self.assertAlmostEqual(data['metrics']['duration_seconds'], 20, delta=0.1)
        wav = self.transcribe.call_args.kwargs['audio']
        with wave.open(io.BytesIO(wav), 'rb') as decoded:
            self.assertEqual(decoded.getframerate(), 16000)
            self.assertEqual(decoded.getnchannels(), 1)
            self.assertAlmostEqual(decoded.getnframes() / 16000, 20, delta=0.1)

    def test_silence_does_not_call_transcription(self):
        with TestClient(app) as client:
            response = client.post('/api/v1/voice/analyze', files={
                'audio': ('answer.wav', self._wav_bytes(0), 'audio/wav'),
            }, data={'transcript': '조작된 전사문'})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.headers['X-Voice-Error-Code'], 'NO_SPEECH_DETECTED')
        self.assertTrue(response.headers['X-Request-Id'])
        self.transcribe.assert_not_called()

    def test_quiet_wav_attempts_transcription_without_promoting_acoustic_quality(self):
        with TestClient(app) as client:
            response = client.post('/api/v1/voice/analyze', files={
                'audio': ('quiet.wav', self._wav_bytes(40), 'audio/wav'),
            })
        self.assertEqual(response.status_code, 200, response.text)
        self.transcribe.assert_awaited_once()
        data = response.json()['data']
        self.assertEqual(data['transcript_source'], 'server')
        self.assertEqual(data['quality'], 'insufficient')
        self.assertEqual(data['metrics']['speech_duration_seconds'], 0)
        self.assertIsNone(data['metrics']['speaking_rate_words_per_second'])

    def test_quiet_wav_with_no_recognized_words_is_still_rejected(self):
        self.transcribe.return_value = '{"transcript":""}'
        with TestClient(app) as client:
            response = client.post('/api/v1/voice/analyze', files={
                'audio': ('quiet.wav', self._wav_bytes(40), 'audio/wav'),
            })
        self.transcribe.assert_awaited_once()
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.headers['X-Voice-Error-Code'], 'TRANSCRIPT_EMPTY')

    def test_empty_transcript_returns_a_specific_reason(self):
        self.transcribe.return_value = '{"transcript":""}'
        with TestClient(app) as client:
            response = client.post('/api/v1/voice/analyze', files={
                'audio': ('answer.wav', self._wav_bytes(), 'audio/wav'),
            })
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.headers['X-Voice-Error-Code'], 'TRANSCRIPT_EMPTY')

    def test_corrupt_audio_is_distinct_from_unrecognized_speech(self):
        with TestClient(app) as client:
            response = client.post('/api/v1/voice/analyze', files={
                'audio': ('answer.wav', b'RIFF0000WAVEinvalid', 'audio/wav'),
            })
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.headers['X-Voice-Error-Code'], 'AUDIO_DECODE_FAILED')
        self.transcribe.assert_not_called()

    def test_transcription_timeout_releases_capacity(self):
        async def slow(**kwargs):
            await asyncio.sleep(1)
        self.transcribe.side_effect = slow
        with patch.object(settings, 'AUDIO_TRANSCRIPTION_TIMEOUT_SECONDS', 0.01), TestClient(app) as client:
            response = client.post('/api/v1/voice/analyze', files={
                'audio': ('answer.wav', self._wav_bytes(), 'audio/wav'),
            })
            self.assertEqual(response.status_code, 408)
            self.transcribe.side_effect = None
            response = client.post('/api/v1/voice/analyze', files={
                'audio': ('answer.wav', self._wav_bytes(), 'audio/wav'),
            })
            self.assertEqual(response.status_code, 200)

    def test_transcription_failure_is_not_a_successful_placeholder(self):
        for result, expected in [('{"transcript":""}', 422), ('not json', 502),
                                 ('{"transcript":"' + '가' * 5001 + '"}', 502)]:
            with self.subTest(expected=expected), TestClient(app) as client:
                self.transcribe.return_value = result
                response = client.post('/api/v1/voice/analyze', files={
                    'audio': ('answer.wav', self._wav_bytes(), 'audio/wav'),
                })
                self.assertEqual(response.status_code, expected)
                self.assertNotIn('data', response.json())
