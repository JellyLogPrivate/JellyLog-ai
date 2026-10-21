"""Explicitly agreeing review fixture for tests unrelated to review quality."""
import json

from app.core.prompts import SYSTEM_EMOTION_EVIDENCE_REVIEW_PROMPT
from app.services.emotion_evidence import DIMENSIONS
from app.services.record_evidence import source_sentences


def agreeing_emotion_review(kwargs):
    if kwargs['messages'][0]['content'] != SYSTEM_EMOTION_EVIDENCE_REVIEW_PROMPT:
        return None
    context = json.loads(kwargs['messages'][1]['content'])
    sources = {entry['id']: entry['text'] for entry in context['entries']}
    return {'entries': [
        {
            'id': entry['id'], 'grounded': True,
            'evidence': [
                {'dimension': dimension, 'quote': sorted(source_sentences(sources[entry['id']]))[0]}
                for dimension in DIMENSIONS if (entry[dimension] or 0) > 0
            ],
        }
        for entry in context['candidate_analysis']['entries']
    ]}
