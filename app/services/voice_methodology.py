from app.schemas.voice_schema import VoiceMethodology, VoiceReference

ANALYSIS_VERSION = "descriptive-acoustics-v2"
MAX_TRANSCRIPT_TOKENS_PER_SECOND = 10.0


def methodology(parameters: dict[str, float]) -> VoiceMethodology:
    return VoiceMethodology(
        parameters=parameters,
        references=[
            VoiceReference(
                id="eyben2016-gemaps",
                title="The Geneva Minimalistic Acoustic Parameter Set (GeMAPS) for Voice Research and Affective Computing",
                url="https://doi.org/10.1109/TAFFC.2015.2457417",
                application="피치·에너지·시간 지표의 선정 및 측정 정의 공개 원칙 참고. GeMAPS/eGeMAPS 구현이나 동일 수치가 아님.",
            ),
            VoiceReference(
                id="mundt2012-vocal",
                title="Vocal Acoustic Biomarkers of Depression Severity and Treatment Response",
                url="https://pmc.ncbi.nlm.nih.gov/articles/PMC3409931/",
                application="속도·쉼의 연구 활용과 개인 내 반복 관찰 참고. 임상 연구의 상관관계를 앱 사용자 진단 기준으로 전용하지 않음.",
            ),
            VoiceReference(
                id="dejong2009-rate",
                title="Praat script to detect syllable nuclei and measure speech rate automatically",
                url="https://doi.org/10.3758/BRM.41.2.385",
                application="말하기 속도의 단위·측정 방법 구분 참고. 본 구현은 음절 검출/Praat가 아닌 전사 공백 단위 토큰 계산임.",
            ),
        ],
        limitations=[
            "한국어 앱 자유 발화 및 실제 기기에 대한 임상 검증을 수행하지 않았음. 감정·우울·번아웃 점수나 진단을 생성하지 않음.",
            "에너지 기반 발화 구분은 음악·잡음도 포함할 수 있음. 피치 자기상관 추정은 성별·연령·발성·추정 범위에 영향을 받음.",
            "dBFS와 구간 간 에너지 차이는 마이크 거리·자동 이득·압축에 영향을 받으며 음압이나 보정된 SNR이 아님.",
            "프레임·쉼·음질 기준은 서비스의 공학적 설정이며 논문에서 검증된 임상 절단값이 아님. good은 진단 신뢰도가 아님.",
            "비교는 같은 사람의 유사한 과제·기기·환경·측정 버전이 전제임. 기록 수만으로 통계적 유의성이나 회복을 판정하지 않음.",
        ],
    )


def transcript_rates(text: str, speech_seconds: float, duration_seconds: float) -> tuple[float | None, float | None]:
    if not text.strip() or speech_seconds < 0.5 or duration_seconds <= 0:
        return None, None
    tokens = len(text.split())
    articulation = tokens / speech_seconds
    if articulation > MAX_TRANSCRIPT_TOKENS_PER_SECOND:
        return None, None
    return round(articulation, 2), round(tokens / duration_seconds, 2)
