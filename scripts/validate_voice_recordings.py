import argparse
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError
from app.services.voice_analysis_service import VoiceAnalysisService
from app.services.voice_validation import ValidationManifest, validate_recordings


def main() -> int:
    parser = argparse.ArgumentParser(description="로컬 음성 지표·정답 주석 검증. 외부 API를 호출하지 않음.")
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.resolve() == args.manifest.resolve():
        parser.error("기존 파일을 덮어쓰지 않음. 새 output 경로를 지정해야 함.")
    if not shutil.which("ffmpeg"):
        parser.error("FFmpeg 설치가 필요함.")
    try:
        if args.manifest.stat().st_size > 1024 * 1024:
            raise ValueError("Manifest exceeded byte limit")
        manifest = ValidationManifest.model_validate_json(args.manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError, ValidationError):
        print("검증 manifest를 읽지 못했음. 형식·파일·동의 확인값을 확인해야 함.", file=sys.stderr)
        return 2
    audio_paths = {(args.manifest.parent / sample.audio_path).resolve() for sample in manifest.recordings}
    if args.output.resolve() in audio_paths:
        parser.error("output은 입력 음성 경로와 다르게 지정해야 함.")
    service = VoiceAnalysisService(600, 16000, "ffmpeg", 30)
    result = validate_recordings(manifest, args.manifest.parent, service)
    try:
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, indent=2, allow_nan=False)
    except OSError:
        print("검증 결과 파일을 저장하지 못했음.", file=sys.stderr)
        return 2
    print(f"로컬 분석 {result['analyzed']}/{result['total']}건. 외부 API 호출 없음. 실제 임상 검증 결과가 아님.")
    return 0 if result["analyzed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
