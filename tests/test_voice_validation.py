import io
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from unittest.mock import patch

from pydantic import ValidationError

from app.services.voice_analysis_service import VoiceAnalysisService
from app.services.voice_validation import ValidationManifest, transcript_errors, validate_recordings


class VoiceValidationContractTests(unittest.TestCase):
    def test_requires_consent_for_declared_human_recordings(self):
        with self.assertRaises(ValidationError):
            ValidationManifest.model_validate({"recordings": [{"id": "sample-1", "audio_path": "sample.wav", "audio_kind": "human_recording"}]})

    def test_rejects_duplicate_ids_and_nonfinite_annotations(self):
        record = {"id": "sample-1", "audio_path": "sample.wav", "audio_kind": "synthetic"}
        with self.assertRaises(ValidationError):
            ValidationManifest.model_validate({"recordings": [record, record]})
        with self.assertRaises(ValidationError):
            ValidationManifest.model_validate({"recordings": [{**record, "reference_metrics": {"pitch_median_hz": float("nan")}}]})

    def test_word_character_errors_preserve_whitespace_and_handle_insertions(self):
        result = transcript_errors("오늘은\n좋아요.", "오늘은 좋아요")
        self.assertEqual(result["wer"], 0)
        self.assertEqual(result["cer"], 0)
        result = transcript_errors("하나", "하나 둘 셋")
        self.assertEqual(result["wer"], 2)
        self.assertIsNone(transcript_errors("...", "문장")["cer"])


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required")
class OfflineVoiceValidationTests(unittest.TestCase):
    def setUp(self):
        self.service = VoiceAnalysisService(600, 16000, "ffmpeg", 10)

    @staticmethod
    def audio_bytes():
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(16000)
            output.writeframes(b"".join(int(10000 * math.sin(2 * math.pi * 180 * i / 16000)).to_bytes(2, "little", signed=True) for i in range(32000)))
        return buffer.getvalue()

    def test_evaluates_annotations_and_supplied_stt_without_external_calls_or_transcript_output(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "private-recording.wav").write_bytes(self.audio_bytes())
            manifest = ValidationManifest.model_validate({"recordings": [{
                "id": "sample-1", "audio_path": "private-recording.wav", "audio_kind": "synthetic",
                "reference_transcript": "PRIVATE_TEST_TRANSCRIPT 하나 둘 셋", "hypothesis_transcript": "PRIVATE_TEST_TRANSCRIPT 하나 둘 셋",
                "reference_metrics": {"pitch_median_hz": 180, "speech_duration_seconds": 2},
            }]})
            with patch("socket.create_connection", side_effect=AssertionError("No network allowed")):
                result = validate_recordings(manifest, path, self.service)
            self.assertEqual(result["analyzed"], 1)
            self.assertFalse(result["external_calls"])
            self.assertEqual(result["stt"]["wer"], 0)
            self.assertLess(result["annotation_errors"]["pitch_median_hz"]["mean_absolute_error"], 3)
            self.assertLess(result["annotation_errors"]["speech_duration_seconds"]["mean_absolute_error"], 0.05)
            self.assertGreaterEqual(result["recordings"][0]["real_time_factor"], 0)
            self.assertNotIn("PRIVATE_TEST_TRANSCRIPT", json.dumps(result))
            self.assertNotIn("private-recording.wav", json.dumps(result))
            self.assertNotIn(str(path), json.dumps(result))

    def test_missing_annotations_are_not_fabricated_and_decode_failures_remain_visible(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "invalid.wav").write_bytes(b"invalid")
            (path / "valid.wav").write_bytes(self.audio_bytes())
            manifest = ValidationManifest.model_validate({"recordings": [
                {"id": "sample-1", "audio_path": "invalid.wav", "audio_kind": "synthetic"},
                {"id": "sample-2", "audio_path": "valid.wav", "audio_kind": "synthetic"},
                {"id": "sample-3", "audio_path": "missing.wav", "audio_kind": "synthetic"},
            ]})
            result = validate_recordings(manifest, path, self.service)
            self.assertEqual(result["analyzed"], 1)
            self.assertEqual(result["recordings"][0]["error_code"], "AUDIO_DECODE_FAILED")
            self.assertIsNone(result["annotation_errors"]["pitch_median_hz"]["mean_absolute_error"])
            self.assertEqual(result["stt"]["evaluated_count"], 0)

    def test_cli_runs_without_api_keys_and_refuses_to_overwrite_a_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "tone.wav").write_bytes(self.audio_bytes())
            (path / "manifest.json").write_text(json.dumps({"recordings": [{"id": "sample-1", "audio_path": "tone.wav", "audio_kind": "synthetic"}]}))
            command = [sys.executable, str(Path(__file__).resolve().parents[1] / "scripts/validate_voice_recordings.py"),
                       "--manifest", str(path / "manifest.json"), "--output", str(path / "result.json")]
            result = subprocess.run(command, capture_output=True, text=True, timeout=30,
                                    env={"PATH": str(Path(shutil.which("ffmpeg")).parent) + ":/usr/bin:/bin"})
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads((path / "result.json").read_text())
            self.assertEqual(report["analyzed"], 1)
            second = subprocess.run(command, capture_output=True, text=True, timeout=30)
            self.assertNotEqual(second.returncode, 0)
            self.assertEqual(json.loads((path / "result.json").read_text()), report)
