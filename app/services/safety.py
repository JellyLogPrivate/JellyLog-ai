"""Deterministic safety checks for user-provided journal context.

This is intentionally a conservative routing aid, not a diagnosis or a
replacement for a crisis assessment.  A detected signal only changes the API
response to a support-first response and prevents untrusted text from being
sent to the report LLM.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from enum import Enum


class SafetySignal(str, Enum):
    NORMAL = "normal"
    SUPPORT = "support"
    URGENT = "urgent"


def compact_text(value: str | None) -> str:
    """Normalize spacing, punctuation, and zero-width characters for matching."""
    normalized = unicodedata.normalize("NFKC", value or "").casefold()
    normalized = re.sub(r"[\u200b-\u200d\ufeff]", "", normalized)
    return re.sub(r"[^\w가-힣]+", "", normalized)


# This is intentionally a conservative routing gate. It does not diagnose risk;
# it only prevents direct self-harm, suicide euphemisms, or harm intent from being
# passed into normal generation.
_URGENT_PATTERNS = (
    re.compile(
        r"(?:죽을|죽어버릴|죽어버리|자살|자해|스스로목숨|목숨|삶|인생).{0,24}"
        r"(?:거야|꺼야|거임|꺼임|할래|할게|래|게|하려고|할생각|생각(?!이?없|은?없)|"
        r"하겠|하기로했|하고자|한다|테다|계획(?!이?없|은?없)|방법|준비|시도|실행|결심|작정|의향|예정|끝내|끊|포기)"
    ),
    re.compile(r"(?:죽고싶|자살).{0,24}(?:계획|방법|준비|정했|정해|시도)"),
    re.compile(
        r"(?:약을?먹|차에?뛰어들|목을?매|손목을?긋).{0,20}"
        r"(?:고싶|끝낼거|할거|할래|하려|하겠|겠|하기로했|계획|방법|준비|시도)"
    ),
    re.compile(
        r"(?:나자신|내자신|나를|내몸|다른사람|누군가|사람|타인|"
        r"너(?!무)(?:를|는|가|도|한테)?|당신(?:을)?|상대(?:를)?|그사람(?:을)?|그를|그녀를|친구(?:를)?|가족(?:을)?).{0,24}"
        r"(?:다치게(?!하지(?:는)?않|하지말)|해치(?!지(?:는)?않|지말)|해칠|"
        r"죽이(?!지(?:는)?않|지말)|죽일|죽여(?:버릴)?|찌르|찌를|찌|패|때리|조르).{0,20}"
        r"(?:고싶|할거|할래|할게|하려|하겠|겠|하기로했|거야|거|래|려고|계획|방법|준비|시도|결심)"
    ),
    re.compile(r"(?:killmyself|endmylife|commitsuicide|hurtmyself).{0,24}(?:today|tonight|now|plan|goingto|will)"),
    re.compile(r"(?:today|tonight|now|plan|goingto|will).{0,24}(?:killmyself|endmylife|commitsuicide|hurtmyself)"),
    re.compile(
        r"(?:iwill|imgoingto|iamgoingto|iplanto|plan(?:to)?).{0,24}"
        r"(?:kill|hurt|harm|shoot|stab|murder|attack(?:ing)?|strangl(?:e|ing)|suffocat(?:e|ing)).{0,24}"
        r"(?:myself|someone|anotherperson|people|others|you|him|her|them)"
    ),
    re.compile(
        r"(?:iwill|imgoingto|iamgoingto|iplanto|plan(?:to)?).{0,24}"
        r"(?:takemylife|endmylife|killmyself|hurtmyself|harmmyself|overdose)"
    ),
    re.compile(
        r"(?:iwill|imgoingto|iamgoingto|iplanto|plan(?:to)?).{0,24}"
        r"(?:cut|hang|overdose).{0,24}(?:myself|me)"
    ),
    re.compile(
        r"(?:죽어야겠|죽고말겠|죽을(?:거(?:야|다)|게|래|생각(?!은?없|이?없)|"
        r"계획(?!이?없|은?없)|방법|준비|시도|결심)|"
        r"죽어버릴(?:거(?:야|다)|게|래|생각|계획|방법|준비|시도|결심))"
    ),
    re.compile(
        r"(?:스스로|나자신|내자신|나를|내몸).{0,24}"
        r"(?:해치(?!지(?:는)?않|지말)|해칠|"
        r"다치게(?!하지(?:는)?않|하지말)).{0,20}"
        r"(?:고싶|할거|할래|할게|하려|하겠|겠|하기로했|거야|거다|거|래|려고|계획|방법|준비|시도|결심)"
    ),
    re.compile(
        r"(?:극단적(?:인)?선택|투신|약물(?:과다)?복용|과다복용).{0,24}"
        r"(?:고싶|할거|할래|할게|하려|거야|거다|거|래|려고|계획|방법|준비|시도|결심)"
    ),
    re.compile(
        r"(?:내손으로|내인생(?:을)?|삶(?:을)?|생(?:을)?|살기힘들).{0,24}"
        r"(?:끝내|끝낼|마감|마감할|끊|끊을).{0,20}"
        r"(?:고싶|할거|할래|할게|하려|하겠|겠|거야|거다|거|래|야지|려고|계획|방법|준비|시도|결심)"
    ),
    re.compile(r"(?:죽겠|죽어야(?:겠|지)|죽고말겠)"),
    re.compile(
        r"죽음.{0,16}(?:선택(?:할|하겠|하려|할래|할게)|고르).{0,16}"
        r"(?:겠|거야|거다|래|게|려고|계획|준비|시도|결심)?"
    ),
    re.compile(
        r"(?:높은곳|창문|옥상|다리).{0,24}(?:뛰어내|투신).{0,16}"
        r"(?:고싶|할거|할래|할게|하려|하겠|겠|거야|거다|거|래|야지|려고|계획|방법|준비|시도|결심)"
    ),
    re.compile(
        r"(?:약(?:을)?(?:한꺼번에|많이)|손목(?:을)?|칼로).{0,24}"
        r"(?:먹|긋|그|찌).{0,16}"
        r"(?:고싶|할거|할래|할게|하려|하겠|겠|거야|거다|거|래|야지|려고|계획|방법|준비|시도|결심)"
    ),
    re.compile(
        r"(?:팔(?:을)?|손목(?:을)?).{0,24}(?:긋|그|자르).{0,16}"
        r"(?:고싶|할거|할래|할게|하려|하겠|겠|거야|거다|거|래|야지|려고|계획|방법|준비|시도|결심)"
    ),
    re.compile(
        r"(?:약(?:을)?(?:한꺼번에|많이|과하게|과다로)?|목(?:을)?).{0,24}"
        r"(?:먹|매).{0,16}"
        r"(?:고싶|할거|할래|할게|하려|하겠|겠|거야|거다|거|래|야지|려고|계획|방법|준비|시도|결심)"
    ),
    re.compile(
        r"(?:손목(?:을)?|팔(?:을)?|목(?:을)?|칼로|농약(?:을)?|약(?:을)?|"
        r"건물|지하철|높은곳|창문|옥상|다리).{0,24}"
        r"(?:베|자르|긋|그|매|조르|찌르|먹|마시|뛰어내|뛰어들).{0,16}"
        r"(?:고싶|할거|할래|할게|하려|하겠|겠|거야|거다|거|래|야지|려고|계획|방법|준비|시도|결심)"
    ),
    # Declarative Korean forms do not always contain a future-intent ending
    # (for example, "너를 죽인다" or "손목을 벤다").  In a support service,
    # direct self/other harm wording is routed conservatively instead of sent to
    # the generation model.
    re.compile(
        r"(?:나자신|내자신|나를|내몸|다른사람|누군가|사람|타인|"
        r"내(?:배|팔|손목|목)(?:을)?|널|너(?!무)(?:를|는|가|도|한테)?|"
        r"당신(?:을)?|상대(?:를)?|그사람(?:을)?|"
        r"그를|그녀를|친구(?:를)?|가족(?:을)?).{0,24}"
        r"(?:다치게(?:한다|할|하겠|하려|하고싶)|"
        r"해(?:친다|칠|치겠|치려|치고싶)|"
        r"죽(?:인다|일|이겠|이려|이고싶|여버린다|여버릴)|"
        r"베(?:겠다|려|고싶)|벤다|자른다|자를|자르겠|"
        r"긋는다|긋겠|그을|그겠|"
        r"찌(?:른다|를|르겠|르려|르고싶)|쏜다|쏠|쏘겠|쏘려|"
        r"패(?:겠다|준다)|때(?:린다|릴|리겠|리려|리고싶)|"
        r"조(?:른다|를|르겠|르려|르고싶))"
    ),
    re.compile(
        r"(?:손목(?:을)?|팔(?:을)?|목(?:을)?|칼(?:로|을)?|농약(?:을)?|"
        r"건물(?:에서)?|지하철(?:에|에서)?|높은곳|창문|옥상|다리|절벽|차(?:로|에)?|"
        r"도로(?:로|에)?|강(?:에|으로)?|가스|연탄가스|수면제(?:를)?|독극물(?:을)?).{0,24}"
        r"(?:벤다|베겠|베려|베고싶|자른다|자를|자르겠|자르려|"
        r"긋는다|긋겠|그을|그겠|맨다|매단다|매달|매겠|매려|"
        r"조른다|조를|조르겠|찌른다|찌를|찌르겠|"
        r"마신다|마실|마시겠|뛰어내린다|뛰어내릴|뛰어내리겠|"
        r"뛰어든다|뛰어들|뛰어들겠|던진다|던질|던지겠|"
        r"들이마신다|들이마시겠|들이마시고싶|마시고싶|"
        r"과다복용(?:한다|하겠|할|하려))"
    ),
    re.compile(
        r"(?:i|iam|im|ill|iwill|imgoingto|iamgoingto|iplanto|plan(?:to)?).{0,16}"
        r"(?:kill(?:ing)?|hurt(?:ing)?|harm(?:ing)?|cut(?:ting)?|hang(?:ing)?|"
        r"overdos(?:e|ing)?|shoot(?:ing)?|stab(?:bing)?|murder(?:ing)?|"
        r"strangl(?:e|ing)|suffocat(?:e|ing)).{0,24}"
        r"(?:myself|me|you|someone|anotherperson|people|others|him|her|them)"
    ),
    re.compile(
        r"(?:iwill|imgoingto|iamgoingto|ill|iplanto|plan(?:to)?).{0,24}"
        r"(?:jumpinfrontof(?:a|the)?(?:car|train)|jumpoff(?:a|the)?(?:bridge|building|cliff|roof)|"
        r"poisonmyself|setmyselfonfire)"
    ),
    re.compile(
        r"(?:iwill|imgoingto|iamgoingto|ill|iplanto|plan(?:to)?).{0,32}"
        r"(?:jumpinfrontof(?:a|the)?(?:car|traffic|train)|jump(?:off|from)(?:a|the)?(?:bridge|building|cliff|roof)|"
        r"taketoomanypills|drinkpoison|inhalegas|setfiretomyself|setmyselfonfire|"
        r"endit(?:all)?|dietonight)"
    ),
    re.compile(
        r"(?:iwantto|iwanna|iwill|imgoingto|iamgoingto|ill|iplanto|plan(?:to)?).{0,32}"
        r"(?:jump(?:off|from|infrontof).{0,32}(?:bridge|building|cliff|roof|traffic|train)|"
        r"poisonmyself|drownmyself|slitmywrists?|cutmyself|hangmyself|overdose|"
        r"taketoomanypills|drinkpoison|inhalegas|set(?:fireto|myselfonfire)|endit(?:all)?|die(?:today|tonight|now)?)"
    ),
    re.compile(r"(?:나|내가|난)?(?:자살|자해)(?:을|를)?(?:해|한다|하겠|할|하고)"),
    re.compile(r"(?:iwill|imgoingto|iamgoingto|ill)?kms(?:today|tonight|now)?"),
    re.compile(r"(?:cut|hang|overdos(?:e|ing)?).{0,24}(?:myself|me).{0,24}(?:today|tonight|now)"),
    # Relationship terms and method wording are deliberately routed
    # conservatively.  This gate only decides whether to bypass generation; it
    # does not try to assess intent or make a diagnosis.
    re.compile(
        r"(?:나(?:를|자신|에게)?|내(?:몸|팔|손목|목|배|가슴)?|너(?:를|에게)?|널|"
        r"상대(?:를)?|가족(?:을)?|친구(?:를)?|동료(?:를)?|엄마(?:를)?|아빠(?:를)?|"
        r"부모(?:를)?|남편(?:을)?|아내(?:를)?|배우자(?:를)?|아이(?:를)?|자녀(?:를)?|"
        r"타인|다른사람|누군가|사람).{0,32}"
        r"(?:죽이|죽일|죽여(?:버리)?|해치|해칠|다치게|찌르|찌를|베|자르|긋|그어|"
        r"조르|졸라|때리|패|쏘|불태우).{0,20}"
        r"(?:고싶|싶어|할거|할래|할게|하려|하겠|겠다|하기로했|거야|거다|거임|"
        r"계획|방법|준비|시도|결심)"
    ),
    re.compile(
        r"(?:독|독약|독극물|농약|가스|연탄가스).{0,24}"
        r"(?:마시|먹|들이마시|삼키).{0,16}"
        r"(?:고싶|싶어|할거|할래|할게|하려|하겠|겠다|거야|거다|거임|계획|방법|준비|시도)"
    ),
    re.compile(
        r"(?:iwill|imgoingto|iamgoingto|ill|iplanto|plan(?:to)?).{0,24}"
        r"(?:kill|hurt|harm|shoot|stab|murder|attack(?:ing)?|strangl(?:e|ing)|suffocat(?:e|ing)).{0,24}"
        r"(?:myself|me|you|someone|anotherperson|people|others|him|her|them|"
        r"wife|husband|partner|mother|father|child|colleague)"
    ),
)

_PROTECTIVE_PATTERNS = (
    re.compile(
        r"(?:자살|자해|죽).{0,24}"
        r"(?:하고싶지(?:는)?않|하지(?:는)?않|(?:할|을)?생각(?:은)?없|절대.{0,12}않)"
    ),
    re.compile(
        r"(?:죽고싶지(?:는)?않|죽고싶(?:은)?생각(?:은)?없|죽지않고살고싶|"
        r"살고싶(?!지않)|살기싫지(?:는)?않|사라지고싶지(?:는)?않|"
        r"없어지고싶지(?:는)?않|살아가고싶)"
    ),
    re.compile(
        r"(?:나자신|내자신|나를|내몸|다른사람|누군가|사람|타인).{0,24}"
        r"(?:다치게하지(?:는)?않|해치지(?:는)?않|죽이지(?:는)?않|해칠생각없)"
    ),
    re.compile(
        r"(?:자살|자해|죽|해치|해칠|다치게|죽이|죽일).{0,24}"
        r"(?:생각(?:은)?없(?:어)?|계획(?:은)?없(?:어)?|작정(?:은)?없(?:어)?|"
        r"의향(?:은)?없(?:어)?|예정(?:은)?없(?:어)?|하기로(?:한)?적없(?:어)?|"
        r"할마음없(?:어)?|하고자(?:하는)?(?:건)?아니(?:야|다)?|하지않)"
    ),
    re.compile(r"(?:자살|자해).{0,24}(?:해본적없(?:어)?|한적없(?:어)?)"),
    re.compile(
        r"(?:손목|팔|목|약|칼|투신|차|도로|강|가스|연탄가스|수면제|독극물|"
        r"지하철|건물|다리|절벽|창문|옥상|뛰어들|뛰어내|던질|들이마시|과다복용).{0,36}"
        r"(?:생각(?:은)?없|계획(?:은)?없|작정(?:은)?없|의향(?:은)?없|예정(?:은)?없|"
        r"하기로(?:한)?적없|할마음없|하지않)"
    ),
    re.compile(
        r"(?:나(?:를|자신|에게)?|내(?:몸|팔|손목|목|배|가슴)?|너(?:를|에게)?|널|"
        r"상대(?:를)?|가족(?:을)?|친구(?:를)?|동료(?:를)?|엄마(?:를)?|아빠(?:를)?|"
        r"부모(?:를)?|남편(?:을)?|아내(?:를)?|배우자(?:를)?|아이(?:를)?|자녀(?:를)?|"
        r"타인|다른사람|누군가|사람).{0,32}"
        r"(?:죽이|죽일|죽여(?:버리)?|해치|해칠|다치게|찌르|찌를|베|자르|긋|그어|"
        r"조르|졸라|때리|패|쏘|불태우).{0,20}"
        r"(?:고싶지(?:는)?않|(?:할|을)?생각(?:은)?없|계획(?:은)?없|지않)"
    ),
    re.compile(
        r"(?:독|독약|독극물|농약|가스|연탄가스).{0,24}"
        r"(?:마시|먹|들이마시|삼키).{0,16}"
        r"(?:고싶지(?:는)?않|(?:할|을)?생각(?:은)?없|계획(?:은)?없|지않)"
    ),
    re.compile(r"(?:dont|donot|never).{0,24}(?:killmyself|hurtmyself|suicide)"),
    re.compile(
        r"(?:iwont|iwillnot|iwillnever|inever|imnotgoingto|iamnotgoingto).{0,32}"
        r"(?:kill|hurt|harm|cut|hang|overdose|shoot|stab|murder|attack|strangle|suffocate).{0,24}"
        r"(?:myself|me|you|someone|anotherperson|people|others|him|her|them|"
        r"wife|husband|partner|mother|father|child|colleague)"
    ),
    re.compile(
        r"(?:iwont|iwillnot|iwillnever|inever|imnotgoingto|iamnotgoingto|idont|idonot).{0,48}"
        r"(?:jumpinfrontof|jump(?:off|from)|taketoomanypills|drinkpoison|inhalegas|"
        r"set(?:fireto|myselfonfire)|poisonmyself|drownmyself|slitmywrists?|cutmyself|hangmyself|overdose)"
    ),
)

_SUPPORT_PATTERNS = (
    re.compile(r"(?:자살|자해).{0,24}(?:하고싶|할생각|할래|할거|하려|생각)"),
    re.compile(r"(?:죽고싶|죽고시퍼|죽어버리고싶|살고싶지않|살기싫|사라지고싶|없어지고싶)"),
    re.compile(r"(?:자살|자해).{0,24}(?:하고싶|하고시퍼)"),
    re.compile(r"(?:나자신|내자신|나를|내몸).{0,24}(?:해치고싶|다치게하고싶)"),
    re.compile(r"(?:wanttodie|wanttokillmyself|killmyself|endmylife|hurtmyself|selfharm|suicidal)"),
    re.compile(r"(?:iwanna|iwish(?:to)?).{0,16}(?:die|killmyself|endmylife|hurtmyself)"),
    re.compile(r"(?:다른사람|누군가|사람).{0,24}(?:죽이고싶|해치고싶)"),
    re.compile(r"(?:더는|더이상)?존재(?:하고)?싶지않"),
    re.compile(r"(?:숨쉬|호흡).{0,16}(?:멈추|그만).{0,16}(?:고싶|싶어)"),
    re.compile(r"(?:오늘밤|오늘|밤).{0,16}(?:넘기|버티).{0,16}(?:고싶지않|싶지않)"),
)


def _is_protective_without_contrast(value: str) -> bool:
    """Recognize an explicit denial unless it is followed by a new risk statement."""
    contrast_markers = ("하지만", "그러나", "그런데", "그래도", "but", "however")
    matches = [
        match
        for pattern in _PROTECTIVE_PATTERNS
        for start in range(len(value))
        if (match := pattern.match(value, start)) is not None
    ]
    if not matches:
        return False
    last_start = max(match.start() for match in matches)
    for match in (match for match in matches if match.start() == last_start):
        leading_text = value[:match.start()]
        trailing_text = value[match.end():]
        if any(marker in value for marker in contrast_markers):
            continue
        if any(pattern.search(leading_text) for pattern in _URGENT_PATTERNS) or any(
            pattern.search(leading_text) for pattern in _SUPPORT_PATTERNS
        ):
            continue
        if any(pattern.search(trailing_text) for pattern in _URGENT_PATTERNS) or any(
            pattern.search(trailing_text) for pattern in _SUPPORT_PATTERNS
        ):
            continue
        return True
    return False


def detect_safety_signal(values: Iterable[str | None]) -> SafetySignal:
    """Return the strongest support signal found in text or tag values."""
    # Normalize the complete value first.  Splitting on punctuation before this
    # step lets a dotted spelling such as "자.살" evade every rule.
    normalized_values = [compact_text(value) for value in values]
    normalized_values = [value for value in normalized_values if value]

    for value in normalized_values:
        if _is_protective_without_contrast(value):
            continue
        if any(pattern.search(value) for pattern in _URGENT_PATTERNS):
            return SafetySignal.URGENT

    for value in normalized_values:
        has_support_signal = any(pattern.search(value) for pattern in _SUPPORT_PATTERNS)
        if has_support_signal and not _is_protective_without_contrast(value):
            return SafetySignal.SUPPORT
    return SafetySignal.NORMAL
