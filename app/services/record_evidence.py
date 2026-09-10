import re


def source_sentences(text: str) -> set[str]:
    return {
        part.strip()
        for part in re.split(r"(?<=[.!?。])\s+|[\r\n]+", text)
        if part.strip()
    }
