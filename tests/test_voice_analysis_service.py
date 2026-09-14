import io
import math
import shutil
import subprocess
import unittest
import wave

from app.services.voice_analysis_service import VoiceAnalysisError, VoiceAnalysisService


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required for voice-analysis tests")
class VoiceAnalysisServiceTests(unittest.TestCase):
    SAMPLE_RATE = 16_000

    def setUp(self) -> None:
        self.service = VoiceAnalysisService(
            max_duration_seconds=5,
            sample_rate_hz=self.SAMPLE_RATE,
            ffmpeg_binary="ffmpeg",
            decode_timeout_seconds=10,
        )

    def _wav_bytes(self, samples: list[int]) -> bytes:
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(self.SAMPLE_RATE)
            output.writeframes(b"".join(sample.to_bytes(2, "little", signed=True) for sample in samples))
        return buffer.getvalue()

    def _tone(self, frequency: int, seconds: float, amplitude: int = 10_000) -> list[int]:
        return [
            int(amplitude * math.sin(2 * math.pi * frequency * index / self.SAMPLE_RATE))
            for index in range(int(self.SAMPLE_RATE * seconds))
        ]

    def test_analyzes_speech_pause_and_client_transcript(self) -> None:
        samples = [0] * (self.SAMPLE_RATE // 2)
        samples += self._tone(180, 1)
        samples += [0] * int(self.SAMPLE_RATE * 0.8)
        samples += self._tone(210, 1)

        result = self.service.analyze(
            self._wav_bytes(samples),
            source_format="wav",
            transcript="오늘은 조금 피곤했지만 점심은 맛있게 먹었어요",
        )

        self.assertEqual(result.quality, "good")
        self.assertEqual(result.transcript_source, "client")
        self.assertGreaterEqual(result.metrics.long_pause_count, 1)
        self.assertIsNotNone(result.metrics.speaking_rate_words_per_second)
        self.assertIsNotNone(result.metrics.pitch_median_hz)
        self.assertGreater(result.metrics.pitch_median_hz, 150)
        self.assertLess(result.metrics.pitch_median_hz, 240)

    def test_silence_returns_insufficient_quality_not_server_error(self) -> None:
        result = self.service.analyze(
            self._wav_bytes([0] * self.SAMPLE_RATE),
            source_format="wav",
        )

        self.assertEqual(result.quality, "insufficient")
        self.assertEqual(result.metrics.speech_duration_seconds, 0)
        self.assertIsNone(result.metrics.average_loudness_dbfs)
        self.assertIsNone(result.metrics.pitch_median_hz)

    def test_accepts_mp3_after_ffmpeg_normalization(self) -> None:
        wav_content = self._wav_bytes(self._tone(180, 1))
        converted = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-f", "mp3", "pipe:1"],
            input=wav_content,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )

        result = self.service.analyze(converted.stdout, source_format="mp3")

        self.assertEqual(result.format, "mp3")
        self.assertEqual(result.sample_rate_hz, self.SAMPLE_RATE)
        self.assertGreater(result.metrics.speech_duration_seconds, 0.5)

    def test_rejects_audio_longer_than_configured_limit(self) -> None:
        content = self._wav_bytes(self._tone(180, 6))

        with self.assertRaises(VoiceAnalysisError) as raised:
            self.service.analyze(content, source_format="wav")

        self.assertEqual(raised.exception.status_code, 413)

    def test_rejects_invalid_audio(self) -> None:
        with self.assertRaises(VoiceAnalysisError) as raised:
            self.service.analyze(b"not an audio file", source_format="mp3")

        self.assertEqual(raised.exception.status_code, 422)

    def test_excludes_implausible_transcript_speaking_rate(self) -> None:
        result = self.service.analyze(
            self._wav_bytes(self._tone(180, 1)),
            source_format="wav",
            transcript="단어 " * 2_500,
        )

        self.assertIsNone(result.metrics.speaking_rate_words_per_second)
        self.assertEqual(result.quality, "low")
        self.assertTrue(any("말하기 속도" in note for note in result.quality_notes))

    def test_flat_pitch_alone_does_not_prove_invalid_speech(self) -> None:
        result = self.service.analyze(
            self._wav_bytes(self._tone(180, 2)),
            source_format="wav",
        )

        self.assertEqual(result.quality, "good")
        self.assertFalse(any("단일 음색" in note for note in result.quality_notes))
        self.assertEqual(result.methodology.clinical_validation, "not_validated")

    def test_evidence_and_parameters_are_attached_to_measurements(self) -> None:
        result = self.service.analyze(self._wav_bytes(self._tone(180, 2)), "wav")
        self.assertEqual(result.analysis_version, "descriptive-acoustics-v2")
        self.assertEqual(result.methodology.interpretation_scope, "descriptive_only")
        self.assertEqual(result.methodology.parameters["long_pause_seconds"], self.service.LONG_PAUSE_SECONDS)
        self.assertEqual(len(result.methodology.references), 3)
        self.assertTrue(all(ref.url.startswith("https://") for ref in result.methodology.references))

    def test_overall_rate_includes_pauses_while_legacy_rate_excludes_them(self) -> None:
        samples = self._tone(180, 1) + [0] * self.SAMPLE_RATE + self._tone(210, 1)
        result = self.service.analyze(self._wav_bytes(samples), "wav", "하나 둘 셋 넷 다섯 여섯")
        self.assertEqual(result.metrics.speaking_rate_eojeol_per_second, 2.0)
        self.assertGreater(result.metrics.articulation_rate_eojeol_per_second, 2.0)
        self.assertEqual(result.metrics.speaking_rate_words_per_second, result.metrics.articulation_rate_eojeol_per_second)
