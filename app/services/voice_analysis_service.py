import logging
import io
import os
import wave
import math
import statistics
import subprocess
import sys
import tempfile
from array import array
from collections.abc import Sequence

from app.schemas.voice_schema import VoiceAnalysisData, VoiceMetrics
from app.services.voice_methodology import ANALYSIS_VERSION, MAX_TRANSCRIPT_TOKENS_PER_SECOND, methodology, transcript_rates

logger = logging.getLogger(__name__)


class VoiceAnalysisError(Exception):
    def __init__(self, message: str, status_code: int = 422, error_code: str = "VOICE_ANALYSIS_FAILED"):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code


class VoiceAnalysisService:

    FRAME_SECONDS = 0.03
    LONG_PAUSE_SECONDS = 0.6
    MIN_PITCH_HZ = 75
    MAX_PITCH_HZ = 350
    MAX_PITCH_SAMPLED_FRAMES = 120
    MIN_VALID_PITCH_FRAMES = 3
    MAX_SPEAKING_RATE_WORDS_PER_SECOND = MAX_TRANSCRIPT_TOKENS_PER_SECOND

    def __init__(
        self,
        max_duration_seconds: float,
        sample_rate_hz: int,
        ffmpeg_binary: str,
        decode_timeout_seconds: float,
    ):
        self._max_duration_seconds = max_duration_seconds
        self._sample_rate_hz = sample_rate_hz
        self._ffmpeg_binary = ffmpeg_binary
        self._decode_timeout_seconds = decode_timeout_seconds
        self._max_pcm_bytes = int((max_duration_seconds + 1) * sample_rate_hz * 2)

    def analyze(
        self,
        content: bytes,
        source_format: str,
        transcript: str | None = None,
    ) -> VoiceAnalysisData:
        pcm_samples = self._decode_to_pcm(content)
        return self._analyze_pcm(pcm_samples, source_format, transcript)

    def analyze_with_wav(self, content: bytes, source_format: str) -> tuple[VoiceAnalysisData, bytes]:
        pcm_samples = self._decode_to_pcm(content)
        data = self._analyze_pcm(pcm_samples, source_format)
        output = io.BytesIO()
        if sys.byteorder != "little":
            pcm_samples.byteswap()
        with wave.open(output, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self._sample_rate_hz)
            wav.writeframes(pcm_samples.tobytes())
        return data, output.getvalue()

    def _analyze_pcm(self, pcm_samples: array, source_format: str, transcript: str | None = None) -> VoiceAnalysisData:
        duration = len(pcm_samples) / self._sample_rate_hz
        if duration > self._max_duration_seconds:
            raise VoiceAnalysisError(
                f"녹음은 최대 {self._max_duration_seconds:.0f}초까지 분석할 수 있습니다.",
                status_code=413,
            )
        if duration < 0.3:
            raise VoiceAnalysisError("0.3초 이상의 음성을 녹음해 주세요.", error_code="AUDIO_TOO_SHORT")

        frame_size = max(1, int(self._sample_rate_hz * self.FRAME_SECONDS))
        frame_ranges = [
            (start, min(start + frame_size, len(pcm_samples)))
            for start in range(0, len(pcm_samples), frame_size)
        ]
        dbfs_values = [self._dbfs(pcm_samples[start:end]) for start, end in frame_ranges]
        speech_flags, speech_threshold = self._speech_flags(dbfs_values)
        speech_dbfs = [value for value, is_speech in zip(dbfs_values, speech_flags) if is_speech]
        non_speech_dbfs = [value for value, is_speech in zip(dbfs_values, speech_flags) if not is_speech]
        speech_duration = sum(
            end - start
            for (start, end), is_speech in zip(frame_ranges, speech_flags)
            if is_speech
        ) / self._sample_rate_hz
        silence_ratio = 1 - (speech_duration / duration)
        long_pause_count, long_pause_duration = self._long_pause_metrics(speech_flags, frame_ranges)

        average_loudness = round(statistics.fmean(speech_dbfs), 2) if speech_dbfs else None
        noise_floor = round(statistics.fmean(non_speech_dbfs), 2) if non_speech_dbfs else None
        signal_to_noise = (
            round(average_loudness - noise_floor, 2)
            if average_loudness is not None and noise_floor is not None
            else None
        )
        clipping_ratio = sum(abs(sample) >= 32_440 for sample in pcm_samples) / len(pcm_samples)

        notes: list[str] = []
        if speech_duration < 0.5:
            notes.append("음량 기반 발화 구간 추정이 충분하지 않아 음향 비교 지표로 사용하지 않습니다. 음성 전사 가능 여부와는 별개입니다.")
        elif speech_duration < 1.0:
            notes.append("발화 구간이 1초보다 짧아 일부 지표의 신뢰도가 낮습니다.")
        if signal_to_noise is not None and signal_to_noise < 8:
            notes.append("발화와 배경 소리의 차이가 작아 주변 소음의 영향을 받았을 수 있습니다.")
        if average_loudness is not None and average_loudness < -50:
            notes.append("녹음 음량이 낮아 일부 지표의 신뢰도가 낮습니다.")
        if clipping_ratio > 0.01:
            notes.append("녹음 음량이 너무 커 일부 구간이 잘렸을 수 있습니다.")

        pitch_values, pitch_sampled_count = self._estimate_pitch_values(pcm_samples, frame_ranges, speech_flags)
        sufficient_pitch = len(pitch_values) >= self.MIN_VALID_PITCH_FRAMES
        pitch_median = round(statistics.median(pitch_values), 1) if sufficient_pitch else None
        pitch_range = (
            round(self._percentile(pitch_values, 90) - self._percentile(pitch_values, 10), 1)
            if sufficient_pitch
            else None
        )
        if speech_duration >= 0.5 and not sufficient_pitch:
            notes.append("피치를 추정할 수 있는 구간이 부족해 피치 중앙값과 변화폭은 제공하지 않습니다.")

        cleaned_transcript = (transcript or "").strip()
        speaking_rate, overall_rate = transcript_rates(cleaned_transcript, speech_duration, duration)
        if cleaned_transcript and speech_duration >= 0.5 and speaking_rate is None:
            notes.append("전사문 길이와 발화 길이가 크게 달라 말하기 속도 지표는 이번 분석에서 제외했어요.")

        quality = "insufficient" if speech_duration < 0.5 else ("low" if notes else "good")
        metrics = VoiceMetrics(
            duration_seconds=round(duration, 2),
            speech_duration_seconds=round(speech_duration, 2),
            silence_ratio=round(max(0.0, min(1.0, silence_ratio)), 3),
            long_pause_count=long_pause_count,
            long_pause_duration_seconds=round(long_pause_duration, 2),
            average_loudness_dbfs=average_loudness,
            noise_floor_dbfs=noise_floor,
            signal_to_noise_db=signal_to_noise,
            clipping_ratio=round(clipping_ratio, 4),
            speaking_rate_words_per_second=speaking_rate,
            articulation_rate_eojeol_per_second=speaking_rate,
            speaking_rate_eojeol_per_second=overall_rate,
            pitch_median_hz=pitch_median,
            pitch_range_hz=pitch_range,
        )
        return VoiceAnalysisData(
            analysis_version=ANALYSIS_VERSION,
            methodology=methodology({
                "frame_seconds": self.FRAME_SECONDS,
                "long_pause_seconds": self.LONG_PAUSE_SECONDS,
                "pitch_min_hz": self.MIN_PITCH_HZ,
                "pitch_max_hz": self.MAX_PITCH_HZ,
                "pitch_max_sampled_frames": self.MAX_PITCH_SAMPLED_FRAMES,
                "minimum_valid_pitch_frames": self.MIN_VALID_PITCH_FRAMES,
                "pitch_sampled_frame_count": pitch_sampled_count,
                "pitch_valid_frame_count": len(pitch_values),
                "speech_energy_threshold_dbfs": speech_threshold,
                "minimum_speech_seconds": 0.5,
                "good_quality_minimum_speech_seconds": 1.0,
                "low_energy_contrast_db": 8,
                "low_recording_level_dbfs": -50,
                "clipping_sample_threshold": 32440,
                "clipping_ratio_warning": 0.01,
                "maximum_transcript_tokens_per_second": self.MAX_SPEAKING_RATE_WORDS_PER_SECOND,
            }),
            format=source_format,
            sample_rate_hz=self._sample_rate_hz,
            quality=quality,
            quality_notes=notes,
            transcript_source="client" if cleaned_transcript else "not_provided",
            metrics=metrics,
        )

    def _decode_to_pcm(self, content: bytes) -> array:
        decode_limit = self._max_duration_seconds + 1
        command = [
            self._ffmpeg_binary,
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "cache,pipe",
            "-read_ahead_limit",
            str(len(content)),
            "-i",
            "cache:pipe:0",
            "-map",
            "0:a:0?",
            "-vn",
            "-t",
            str(decode_limit),
            "-ac",
            "1",
            "-ar",
            str(self._sample_rate_hz),
            "-f",
            "s16le",
            "pipe:1",
        ]
        try:
            with tempfile.TemporaryDirectory(prefix="jellylog-decode-") as cache_directory:
                completed = subprocess.run(
                    command,
                    input=content,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=self._decode_timeout_seconds,
                    env={**os.environ, "TMPDIR": cache_directory},
                )
        except FileNotFoundError as exc:
            logger.error("FFmpeg binary not found: %s", self._ffmpeg_binary)
            raise VoiceAnalysisError("음성 분석 서버에 FFmpeg가 설치되어 있지 않습니다.", status_code=503) from exc
        except OSError as exc:
            logger.error("FFmpeg could not be started: %s", exc)
            raise VoiceAnalysisError("음성 분석 서버를 현재 사용할 수 없습니다.", status_code=503) from exc
        except subprocess.TimeoutExpired as exc:
            logger.warning("Audio decoding timed out after %.1fs", self._decode_timeout_seconds)
            raise VoiceAnalysisError("음성 파일을 처리하는 데 시간이 너무 오래 걸립니다.", status_code=408) from exc

        if completed.returncode != 0 or not completed.stdout:
            logger.info("Audio decoding rejected (ffmpeg exit=%s)", completed.returncode)
            raise VoiceAnalysisError("지원하지 않거나 손상된 음성 파일입니다.", error_code="AUDIO_DECODE_FAILED")
        if len(completed.stdout) > self._max_pcm_bytes:
            logger.warning("Audio decoding exceeded the configured PCM byte budget.")
            raise VoiceAnalysisError("음성 파일이 분석 가능한 길이를 초과했습니다.", status_code=413)
        if len(completed.stdout) % 2:
            raise VoiceAnalysisError("음성 파일을 정상적으로 변환하지 못했습니다.", error_code="AUDIO_DECODE_FAILED")

        pcm_samples = array("h")
        pcm_samples.frombytes(completed.stdout)
        if sys.byteorder != "little":
            pcm_samples.byteswap()
        return pcm_samples

    @staticmethod
    def _dbfs(frame: Sequence[int]) -> float:
        if not frame:
            return -96.0
        mean_square = sum(sample * sample for sample in frame) / len(frame)
        normalized_rms = math.sqrt(mean_square) / 32_768.0
        return max(-96.0, 20 * math.log10(max(normalized_rms, 1e-8)))

    def _speech_flags(self, dbfs_values: list[float]) -> tuple[list[bool], float]:
        upper_energy = self._percentile(dbfs_values, 90)
        threshold = max(-55.0, min(-25.0, upper_energy - 25.0))
        flags = [value >= threshold for value in dbfs_values]

        for index in range(1, len(flags) - 1):
            if not flags[index] and flags[index - 1] and flags[index + 1]:
                flags[index] = True
        for index in range(1, len(flags) - 1):
            if flags[index] and not flags[index - 1] and not flags[index + 1]:
                flags[index] = False
        return flags, threshold

    def _long_pause_metrics(
        self,
        speech_flags: list[bool],
        frame_ranges: list[tuple[int, int]],
    ) -> tuple[int, float]:
        speech_indexes = [index for index, is_speech in enumerate(speech_flags) if is_speech]
        if len(speech_indexes) < 2:
            return 0, 0.0

        pause_count = 0
        pause_duration = 0.0
        current_pause = 0.0
        for index in range(speech_indexes[0], speech_indexes[-1] + 1):
            start, end = frame_ranges[index]
            if speech_flags[index]:
                if current_pause >= self.LONG_PAUSE_SECONDS:
                    pause_count += 1
                    pause_duration += current_pause
                current_pause = 0.0
            else:
                current_pause += (end - start) / self._sample_rate_hz
        return pause_count, pause_duration

    def _estimate_pitch_values(
        self,
        pcm_samples: array,
        frame_ranges: list[tuple[int, int]],
        speech_flags: list[bool],
    ) -> tuple[list[float], int]:
        speech_ranges = [
            frame_range
            for frame_range, is_speech in zip(frame_ranges, speech_flags)
            if is_speech
        ]
        if not speech_ranges:
            return [], 0
        step = max(1, math.ceil(len(speech_ranges) / self.MAX_PITCH_SAMPLED_FRAMES))
        sampled_ranges = speech_ranges[::step][:self.MAX_PITCH_SAMPLED_FRAMES]
        pitches: list[float] = []
        for start, end in sampled_ranges:
            pitch = self._estimate_pitch(pcm_samples[start:end], self._sample_rate_hz)
            if pitch is not None:
                pitches.append(pitch)
        return pitches, len(sampled_ranges)

    def _estimate_pitch(self, frame: Sequence[int], sample_rate: int) -> float | None:
        values = frame[::2]
        effective_rate = sample_rate / 2
        if len(values) < 100:
            return None
        mean = statistics.fmean(values)
        centered = [value - mean for value in values]
        energy = sum(value * value for value in centered)
        if energy < 1e5:
            return None

        min_lag = max(1, int(effective_rate / self.MAX_PITCH_HZ))
        max_lag = min(len(centered) // 2, int(effective_rate / self.MIN_PITCH_HZ))
        scores: list[tuple[int, float]] = []
        for lag in range(min_lag, max_lag + 1):
            left = centered[:-lag]
            right = centered[lag:]
            numerator = sum(a * b for a, b in zip(left, right))
            denominator = math.sqrt(sum(a * a for a in left) * sum(b * b for b in right))
            score = numerator / denominator if denominator else 0.0
            scores.append((lag, score))
        best_score = max(score for _, score in scores)
        if best_score < 0.35:
            return None
        best_lag = next(lag for lag, score in scores if score >= best_score * 0.98)
        return effective_rate / best_lag

    @staticmethod
    def _percentile(values: list[float], percentile: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        position = (len(ordered) - 1) * percentile / 100
        lower, upper = math.floor(position), math.ceil(position)
        if lower == upper:
            return ordered[lower]
        return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)
