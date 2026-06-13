from __future__ import annotations

import re
from collections import Counter

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

STOPWORDS = {
    "the", "and", "for", "are", "with", "that", "this", "from", "shall", "must",
    "have", "has", "been", "will", "their", "they", "which", "such", "into",
    "about", "through", "including", "ensure", "appropriate", "organization",
    "entity", "control", "controls", "system", "information", "process",
}


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def tfidf_overlap(source_text: str, target_text: str) -> float:
    vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=1)
    try:
        matrix = vectorizer.fit_transform([source_text, target_text])
    except ValueError:
        return 0.0
    source_vec = matrix[0].toarray().ravel()
    target_vec = matrix[1].toarray().ravel()
    denom = float(np.linalg.norm(source_vec) * np.linalg.norm(target_vec))
    if denom == 0:
        return 0.0
    return float(np.dot(source_vec, target_vec) / denom)


def calibrate_score(semantic_score: float, keyword_score: float) -> float:
    combined = 0.75 * semantic_score + 0.25 * keyword_score
    calibrated = 100.0 * max(0.0, min(1.0, (combined - 0.15) / 0.70))
    return round(calibrated, 1)


def confidence_label(score: float) -> str:
    if score >= 85:
        return "High"
    if score >= 60:
        return "Medium"
    if score >= 30:
        return "Low"
    return "None"


def extract_rationale(source_text: str, target_text: str, limit: int = 5) -> list[str]:
    tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9-]{2,}", f"{source_text} {target_text}".lower())
    source_tokens = set(re.findall(r"[a-zA-Z][a-zA-Z0-9-]{2,}", source_text.lower()))
    target_tokens = set(re.findall(r"[a-zA-Z][a-zA-Z0-9-]{2,}", target_text.lower()))
    shared = source_tokens & target_tokens
    filtered = [t for t in shared if t not in STOPWORDS and len(t) > 3]
    if not filtered:
        counts = Counter(t for t in tokens if t not in STOPWORDS and len(t) > 3)
        return [word for word, _ in counts.most_common(limit)]
    ranked = sorted(filtered, key=lambda w: (len(w), w), reverse=True)
    return ranked[:limit]
