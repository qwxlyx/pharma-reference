"""Локальные эмбеддинги без сети и внешней модели.

Хеширующий векторизатор объединяет слова, короткие стемы и пары слов.
Он детерминирован, работает с русской и английской лексикой и позволяет
честно продемонстрировать косинусное сходство без скачивания больших весов.
"""

from __future__ import annotations

import hashlib
import re

import numpy as np

DIMENSION = 2048
_TOKEN = re.compile(r"[a-zA-Zа-яА-ЯёЁ0-9]+")
_STOPWORDS = {
    "и", "в", "во", "как", "что", "где", "при", "для", "на", "или",
    "не", "по", "с", "со", "из", "у", "о", "от", "до", "это", "его",
    "её", "the", "a", "an", "and", "or", "of", "to", "in", "is",
}


def _features(text: str):
    tokens = [t.lower() for t in _TOKEN.findall(text)
              if t.lower() not in _STOPWORDS]
    for token in tokens:
        yield f"w:{token}", 1.0
        # Короткий учебный стем помогает формам «почки/почечной» и
        # «амиодарон/амиодарона», но не создаёт шум символьных n-грамм.
        if len(token) >= 6:
            yield f"s:{token[:6]}", 0.45
    for left, right in zip(tokens, tokens[1:]):
        yield f"b:{left}_{right}", 0.75


def embed(text: str, dimension: int = DIMENSION) -> np.ndarray:
    """Вернуть нормированный float32-вектор; косинус затем равен dot product."""
    vector = np.zeros(dimension, dtype=np.float32)
    for feature, weight in _features(text):
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        number = int.from_bytes(digest, "little")
        index = number % dimension
        sign = 1.0 if (number >> 9) & 1 else -1.0
        vector[index] += sign * weight
    norm = float(np.linalg.norm(vector))
    if norm:
        vector /= norm
    return vector


def vector_to_blob(vector: np.ndarray) -> bytes:
    return np.asarray(vector, dtype=np.float32).tobytes()


def blob_to_vector(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)
