import io
import math
import statistics
import wave
from array import array

from app.schemas.voice_schema import VoiceAnalysisData, VoiceMetrics


class VoiceAnalysisError(Exception):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


class VoiceAnalysisService:
    FRAME_SECONDS = 0.03

    def __init__(self, max_duration_seconds: float):
        self._max_duration_seconds = max_duration_seconds

    def analyze(self, content: bytes, transcript: str | None = None) -> VoiceAnalysisData:
        samples, sample_rate = self._read_wav(content)
        duration = len(samples) / sample_rate
        if duration > self._max_duration_seconds:
            raise VoiceAnalysisError(
                f"녹음은 최대 {self._max_duration_seconds:.0f}초까지 분석할 수 있습니다.",
                status_code=413,
            )
        if duration < 0.3:
            raise VoiceAnalysisError("0.3초 이상의 음성을 녹음해 주세요.")

        frame_size = max(1, int(sample_rate * self.FRAME_SECONDS))
        frames = [samples[index:index + frame_size] for index in range(0, len(samples), frame_size)]
        dbfs_values = [self._dbfs(frame) for frame in frames]
        speech_flags, threshold = self._speech_flags(dbfs_values)
        speech_frames = [frame for frame, is_speech in zip(frames, speech_flags) if is_speech]
        speech_dbfs = [value for value, is_speech in zip(dbfs_values, speech_flags) if is_speech]
        speech_duration = sum(len(frame) for frame in speech_frames) / sample_rate
        silence_ratio = 1 - (speech_duration / duration)

        notes: list[str] = []
        if speech_duration < 1.0:
            notes.append("발화 구간이 1초보다 짧아 일부 지표의 신뢰도가 낮습니다.")
        if len(speech_frames) == 0:
            notes.append("음성으로 판정된 구간이 충분하지 않습니다.")
        non_speech_dbfs = [value for value, is_speech in zip(dbfs_values, speech_flags) if not is_speech]
        if non_speech_dbfs and (statistics.fmean(speech_dbfs) - statistics.fmean(non_speech_dbfs) < 6):
            notes.append("녹음의 음량 대비가 낮아 주변 소음의 영향을 받았을 수 있습니다.")

        loudness = round(statistics.fmean(speech_dbfs), 2) if speech_dbfs else -96.0
        pitch_values = self._estimate_pitch_values(speech_frames, sample_rate)
        pitch_median = round(statistics.median(pitch_values), 1) if pitch_values else None
        pitch_range = (
            round(self._percentile(pitch_values, 90) - self._percentile(pitch_values, 10), 1)
            if len(pitch_values) >= 3
            else None
        )
        if not pitch_values:
            notes.append("피치를 추정할 만큼 선명한 발화 구간이 부족합니다.")

        speaking_rate = None
        if transcript and speech_duration > 0:
            word_count = len(transcript.strip().split())
            speaking_rate = round(word_count / speech_duration, 2) if word_count else 0.0

        metrics = VoiceMetrics(
            duration_seconds=round(duration, 2),
            speech_duration_seconds=round(speech_duration, 2),
            silence_ratio=round(max(0.0, min(1.0, silence_ratio)), 3),
            average_loudness_dbfs=loudness,
            speaking_rate_words_per_second=speaking_rate,
            pitch_median_hz=pitch_median,
            pitch_range_hz=pitch_range,
        )
        has_quality_issue = bool(notes)
        return VoiceAnalysisData(
            sample_rate_hz=sample_rate,
            quality="low" if has_quality_issue else "good",
            quality_notes=notes or [f"발화 감지 임계값: {threshold:.1f} dBFS"],
            metrics=metrics,
        )

    def _read_wav(self, content: bytes) -> tuple[list[float], int]:
        try:
            with wave.open(io.BytesIO(content), "rb") as wav:
                channels = wav.getnchannels()
                sample_width = wav.getsampwidth()
                sample_rate = wav.getframerate()
                frame_count = wav.getnframes()
                compression = wav.getcomptype()
                raw_frames = wav.readframes(frame_count)
        except (wave.Error, EOFError) as exc:
            raise VoiceAnalysisError("손상되지 않은 WAV 파일을 업로드해 주세요.") from exc

        if compression != "NONE" or sample_width != 2:
            raise VoiceAnalysisError("16-bit PCM WAV 형식만 지원합니다. 모바일에서 WAV(16-bit)로 변환해 업로드해 주세요.")
        if channels not in (1, 2) or sample_rate < 8_000 or sample_rate > 48_000:
            raise VoiceAnalysisError("8~48 kHz의 모노 또는 스테레오 WAV 파일만 지원합니다.")

        pcm = array("h")
        pcm.frombytes(raw_frames)
        if pcm.itemsize != 2:
            raise VoiceAnalysisError("현재 서버는 16-bit PCM WAV 파일만 지원합니다.")
        if channels == 2:
            samples = [(pcm[index] + pcm[index + 1]) / 65536.0 for index in range(0, len(pcm), 2)]
        else:
            samples = [value / 32768.0 for value in pcm]
        return samples, sample_rate

    @staticmethod
    def _dbfs(frame: list[float]) -> float:
        if not frame:
            return -96.0
        rms = math.sqrt(sum(sample * sample for sample in frame) / len(frame))
        return max(-96.0, 20 * math.log10(max(rms, 1e-8)))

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

    def _estimate_pitch_values(self, frames: list[list[float]], sample_rate: int) -> list[float]:
        if not frames:
            return []
        chosen = frames[:120] if len(frames) <= 120 else [frames[index] for index in range(0, len(frames), max(1, len(frames) // 120))][:120]
        return [pitch for frame in chosen if (pitch := self._estimate_pitch(frame, sample_rate)) is not None]

    @staticmethod
    def _estimate_pitch(frame: list[float], sample_rate: int) -> float | None:
        values = frame[::2]
        effective_rate = sample_rate / 2
        if len(values) < 100:
            return None
        mean = statistics.fmean(values)
        centered = [value - mean for value in values]
        energy = sum(value * value for value in centered)
        if energy < 1e-5:
            return None
        min_lag = max(1, int(effective_rate / 350))
        max_lag = min(len(centered) // 2, int(effective_rate / 75))
        best_lag, best_score = 0, 0.0
        for lag in range(min_lag, max_lag + 1):
            correlation = sum(centered[index] * centered[index + lag] for index in range(len(centered) - lag))
            score = correlation / energy
            if score > best_score:
                best_lag, best_score = lag, score
        if best_lag == 0 or best_score < 0.25:
            return None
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
