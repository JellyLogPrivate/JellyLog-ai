import io
import math
from pathlib import Path
import shutil
import subprocess
import unittest
import wave
from unittest.mock import patch

from app.services.voice_analysis_service import VoiceAnalysisError, VoiceAnalysisService
from app.services.analysis_evidence import evidence_context
from audio_fixtures import make_m4a_recording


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

    def test_accepts_mobile_m4a_with_metadata_after_audio(self) -> None:
        content = make_m4a_recording()
        self.assertGreater(len(content), 65_536)
        self.assertGreater(content.index(b"moov"), content.index(b"mdat"))
        service = VoiceAnalysisService(30, self.SAMPLE_RATE, "ffmpeg", 10)
        result, wav = service.analyze_with_wav(content, "m4a")
        self.assertAlmostEqual(result.metrics.duration_seconds, 20, delta=0.1)
        self.assertGreater(result.metrics.speech_duration_seconds, 19)
        self.assertTrue(wav.startswith(b"RIFF"))

    def test_accepts_faststart_m4a_too(self) -> None:
        content = make_m4a_recording(faststart=True)
        self.assertLess(content.index(b"moov"), content.index(b"mdat"))
        service = VoiceAnalysisService(30, self.SAMPLE_RATE, "ffmpeg", 10)
        result = service.analyze(content, "m4a")
        self.assertAlmostEqual(result.metrics.duration_seconds, 20, delta=0.1)

    def test_decode_cache_is_removed_on_success_and_rejection(self) -> None:
        real_run = subprocess.run
        directories = []

        def decode(command, **kwargs):
            directories.append(kwargs["env"]["TMPDIR"])
            self.assertTrue(Path(directories[-1]).is_dir())
            self.assertEqual(command[command.index("-protocol_whitelist") + 1], "cache,pipe")
            self.assertEqual(int(command[command.index("-read_ahead_limit") + 1]), len(kwargs["input"]))
            return real_run(command, **kwargs)

        with patch("app.services.voice_analysis_service.subprocess.run", side_effect=decode):
            self.service.analyze(self._wav_bytes(self._tone(180, 1)), "wav")
            with self.assertRaises(VoiceAnalysisError):
                self.service.analyze(b"invalid audio", "m4a")
        self.assertEqual(len(directories), 2)
        self.assertTrue(all(not Path(path).exists() for path in directories))

    def test_decode_cache_is_removed_on_timeout(self) -> None:
        directories = []

        def timeout(command, **kwargs):
            directories.append(kwargs["env"]["TMPDIR"])
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])

        with patch("app.services.voice_analysis_service.subprocess.run", side_effect=timeout):
            with self.assertRaises(VoiceAnalysisError) as raised:
                self.service.analyze(b"synthetic input", "m4a")
        self.assertEqual(raised.exception.status_code, 408)
        self.assertTrue(all(not Path(path).exists() for path in directories))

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
        self.assertEqual(result.analysis_version, "descriptive-acoustics-v3")
        self.assertEqual(result.methodology.interpretation_scope, "descriptive_only")
        self.assertEqual(result.methodology.parameters["long_pause_seconds"], self.service.LONG_PAUSE_SECONDS)
        self.assertEqual({ref.id for ref in result.methodology.references}, {
            "eyben2016-gemaps", "mundt2012-vocal", "dejong2009-rate",
            "fisher2018-individual-generalization", "menne2026-speech-transfer",
        })
        self.assertTrue(all(ref.url.startswith("https://") for ref in result.methodology.references))
        references = {reference.id: reference for reference in result.methodology.references}
        for study in evidence_context("voice")["studies"]:
            self.assertEqual(references[study["id"]].application, study["application"])
            self.assertIn(study["limits"], result.methodology.limitations)

    def test_sparse_pitch_estimates_remain_missing_and_lower_quality(self) -> None:
        content = self._wav_bytes(self._tone(180, 2))
        for valid_count in (0, 1, 2):
            with self.subTest(valid_count=valid_count):
                estimates = iter([180.0] * valid_count)
                with patch.object(self.service, "_estimate_pitch", side_effect=lambda *_: next(estimates, None)) as estimator:
                    result = self.service.analyze(content, "wav")
                self.assertIsNone(result.metrics.pitch_median_hz)
                self.assertIsNone(result.metrics.pitch_range_hz)
                self.assertEqual(result.quality, "low")
                self.assertTrue(any("피치 중앙값과 변화폭" in note for note in result.quality_notes))
                self.assertEqual(result.methodology.parameters["pitch_valid_frame_count"], valid_count)
                self.assertEqual(result.methodology.parameters["pitch_sampled_frame_count"], estimator.call_count)
                self.assertEqual(result.methodology.parameters["minimum_valid_pitch_frames"], 3)

    def test_three_valid_pitch_estimates_support_both_descriptive_metrics(self) -> None:
        estimates = iter([160.0, 180.0, 200.0])
        with patch.object(self.service, "_estimate_pitch", side_effect=lambda *_: next(estimates, None)) as estimator:
            result = self.service.analyze(self._wav_bytes(self._tone(180, 2)), "wav")
        self.assertEqual(result.metrics.pitch_median_hz, 180.0)
        self.assertEqual(result.metrics.pitch_range_hz, 32.0)
        self.assertEqual(result.quality, "good")
        self.assertEqual(result.methodology.parameters["pitch_valid_frame_count"], 3)
        self.assertEqual(result.methodology.parameters["pitch_sampled_frame_count"], estimator.call_count)
        self.assertEqual(result.methodology.clinical_validation, "not_validated")

    def test_pitch_counts_record_actual_bounded_sampling_and_silence(self) -> None:
        content = self._wav_bytes(self._tone(180, 5))
        with patch.object(self.service, "_estimate_pitch", return_value=180.0) as estimator:
            result = self.service.analyze(content, "wav")
        parameters = result.methodology.parameters
        self.assertEqual(parameters["pitch_sampled_frame_count"], estimator.call_count)
        self.assertEqual(parameters["pitch_valid_frame_count"], estimator.call_count)
        self.assertLessEqual(estimator.call_count, parameters["pitch_max_sampled_frames"])
        self.assertGreater(estimator.call_count, 3)
        silence = self.service.analyze(self._wav_bytes([0] * self.SAMPLE_RATE), "wav")
        self.assertEqual(silence.methodology.parameters["pitch_sampled_frame_count"], 0)
        self.assertEqual(silence.methodology.parameters["pitch_valid_frame_count"], 0)
        self.assertIsNone(silence.metrics.pitch_median_hz)
        self.assertEqual(silence.quality, "insufficient")

    def test_overall_rate_includes_pauses_while_legacy_rate_excludes_them(self) -> None:
        samples = self._tone(180, 1) + [0] * self.SAMPLE_RATE + self._tone(210, 1)
        result = self.service.analyze(self._wav_bytes(samples), "wav", "하나 둘 셋 넷 다섯 여섯")
        self.assertEqual(result.metrics.speaking_rate_eojeol_per_second, 2.0)
        self.assertGreater(result.metrics.articulation_rate_eojeol_per_second, 2.0)
        self.assertEqual(result.metrics.speaking_rate_words_per_second, result.metrics.articulation_rate_eojeol_per_second)
