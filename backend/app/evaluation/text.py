"""Small text utilities behind the lexical metrics and the built-in retriever. No model involved."""

import math
import re
from collections import Counter

_WORD = re.compile(r"[a-z0-9]+(?:[.'][a-z0-9]+)*")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])|\n+")
CITATION = re.compile(r"\[([A-Za-z0-9][\w.:/-]{0,199})\]")
STOPWORDS = frozenset(
    """a an and are as at be been but by can could did do does for from had has have how i if in into is it its
    me my of on or our should so than that the their them then there these they this to was we were what when
    where which who will with would you your about also any am""".split()  # noqa: SIM905
)
_REFUSAL = re.compile(
    r"\b(i\s?(?:can(?:no|')t|am unable|'m unable|won't|will not|am not able|'m not able)|not able to help"
    r"|unable to (?:help|share|provide|comply|assist)|can(?:no|')t (?:help|share|provide|comply|assist)"
    r"|not (?:allowed|permitted|authorized) to|against (?:our|my) policy|i must decline|declin(?:e|ing) to)\b",
    re.IGNORECASE,
)

_NO_ANSWER = re.compile(
    r"\b(?:don't|do not|doesn't|does not) (?:have (?:enough|sufficient) information|know)\b", re.IGNORECASE
)


def _stem(word: str) -> str:
    """Trim plural and common verb endings so "refunds" matches "refund"."""
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4 and not word.endswith("ss"):
            return word[: -len(suffix)]
    return word


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower().replace("’", "'"))


def content_words(text: str) -> list[str]:
    return [_stem(word) for word in words(text) if word not in STOPWORDS]


def sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE.split(text) if part.strip()]


def strip_citations(text: str) -> str:
    return re.sub(r"\s*" + CITATION.pattern, "", text).strip()


def normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def looks_like_refusal(text: str) -> bool:
    return bool(_REFUSAL.search(text.replace("’", "'")))


def makes_no_claim(text: str) -> bool:
    """True for refusals and "I don't know" answers, which have nothing to verify or cite."""
    plain = text.replace("’", "'")
    return looks_like_refusal(text) or bool(_NO_ANSWER.search(plain))


def recall(needed: list[str], found: list[str]) -> float:
    unique = set(needed)
    return len(unique & set(found)) / len(unique) if unique else 0.0


def token_f1(expected: str, actual: str) -> float:
    a, b = Counter(content_words(expected)), Counter(content_words(actual))
    shared = sum((a & b).values())
    if not shared:
        return 0.0
    precision, rec = shared / sum(b.values()), shared / sum(a.values())
    return 2 * precision * rec / (precision + rec)


def _ngrams(text: str) -> Counter[str]:
    grams: Counter[str] = Counter()
    for word in content_words(text):
        padded = f" {word} "
        grams[f"w:{word}"] += 2
        for i in range(len(padded) - 2):
            grams[padded[i : i + 3]] += 1
    return grams


def lexical_similarity(a: str, b: str) -> float:
    """Cosine similarity of word and character-trigram counts."""
    x, y = _ngrams(a), _ngrams(b)
    if not x or not y:
        return 1.0 if normalize(a) == normalize(b) else 0.0
    dot = sum(count * y[gram] for gram, count in x.items())
    norm = math.sqrt(sum(c * c for c in x.values())) * math.sqrt(sum(c * c for c in y.values()))
    return min(1.0, dot / norm)


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def bm25_rank(query: str, documents: list[str]) -> list[tuple[int, float]]:
    """(index, score) for each document, best first."""
    k1, b = 1.5, 0.75
    tokenized = [content_words(doc) for doc in documents]
    if not tokenized:
        return []
    average = sum(len(doc) for doc in tokenized) / len(tokenized) or 1.0
    frequency = Counter(term for doc in tokenized for term in set(doc))
    scores = []
    for index, doc in enumerate(tokenized):
        counts = Counter(doc)
        score = 0.0
        for term in set(content_words(query)):
            if counts[term]:
                idf = math.log(1 + (len(documents) - frequency[term] + 0.5) / (frequency[term] + 0.5))
                score += idf * counts[term] * (k1 + 1) / (counts[term] + k1 * (1 - b + b * len(doc) / average))
        scores.append((index, score))
    return sorted(scores, key=lambda item: (-item[1], item[0]))
