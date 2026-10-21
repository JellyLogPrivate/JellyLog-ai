"""Check cited research identities without treating every product link as a paper.

This is a publication guard against unsupported source identities, not a claim
that a listed study proves an answer or that research intent can be inferred
perfectly from free text. Applicability and causal limits remain prompt policy.
"""

import re
from urllib.parse import urlsplit


_URL = re.compile(r"https?://[^\s\"'<>가-힣]+", re.IGNORECASE)
_DOI = re.compile(r"10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+")
_SENTENCE_BOUNDARY = re.compile(r"[.!?。！？\n]")
_RESEARCH_LABEL = re.compile(
    r"논문|연구(?!실|소|원|팀|자|비|과제|계획|일정)|문헌|학술|메타\s*분석|체계적\s*(?:문헌)?\s*고찰"
    r"|\b(?:research|stud(?:y|ies)|paper|citations?|references?|journal|meta[- ]analysis)\b",
    re.IGNORECASE,
)
_SCHOLARLY_HOSTS = frozenset({
    "doi.org", "europepmc.org", "ncbi.nlm.nih.gov", "journals.plos.org",
    "frontiersin.org", "nature.com", "science.org", "sciencedirect.com",
    "springer.com", "wiley.com", "tandfonline.com", "bmj.com",
    "jamanetwork.com", "nejm.org", "thelancet.com", "academic.oup.com",
    "sagepub.com", "arxiv.org", "biorxiv.org", "medrxiv.org", "psyarxiv.com",
})


def _trim_url(value: str) -> str:
    # Keep balanced parentheses within legitimate paths while removing Markdown
    # wrappers and ordinary sentence punctuation that is outside a URL.
    value = value.rstrip(".,!?。！？;:`]}")
    while value.endswith(")") and value.count(")") > value.count("("):
        value = value[:-1].rstrip(".,!?。！？;:`]}")
    return value


def _scholarly_host(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").casefold().rstrip(".")
    except ValueError:
        return False
    return any(host == domain or host.endswith("." + domain) for domain in _SCHOLARLY_HOSTS)


def contains_unverified_reference(reply: str, *, research_library: dict) -> bool:
    """Reject unknown DOI tokens and URLs that present themselves as research.

    Plain links to calendars, notes and other everyday tools are allowed. A
    URL is research-bearing if it uses a scholarly host or its own sentence
    (including a Markdown label, before or after the link) calls it research.
    URL text is masked before sentence splitting so DOI/host dots cannot break
    the local context or make a citation in another sentence taint a tool link.
    """
    studies = research_library["studies"]
    allowed_urls = {
        url for study in studies
        for url in (study["url"], "https://doi.org/" + study["doi"])
    }
    allowed_dois = {study["doi"].casefold() for study in studies}
    if any(doi.rstrip(".,;)").casefold() not in allowed_dois for doi in _DOI.findall(reply)):
        return True

    urls = []
    masked = list(reply)
    for match in _URL.finditer(reply):
        url = _trim_url(match.group())
        start, end = match.start(), match.start() + len(url)
        urls.append((url, start, end))
        masked[start:end] = " " * (end - start)
    masked_reply = "".join(masked)
    boundaries = [match.start() for match in _SENTENCE_BOUNDARY.finditer(masked_reply)]
    for url, start, end in urls:
        if url in allowed_urls:
            continue
        sentence_start = max((position + 1 for position in boundaries if position < start), default=0)
        sentence_end = min((position for position in boundaries if position >= end), default=len(reply))
        local_context = masked_reply[sentence_start:sentence_end]
        if _scholarly_host(url) or _RESEARCH_LABEL.search(local_context):
            return True
    return False
