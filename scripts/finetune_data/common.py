"""Text helpers: normalisation key, near-duplicate index, PG2 token count, repetition filter."""

import hashlib
import re
import unicodedata
from collections import Counter
from functools import lru_cache

from .config import PG2_DIR


def norm_key(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(text)).lower().split())


def sha12(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def shingles(text: str, n: int = 5) -> frozenset:
    w = norm_key(text).split()
    if len(w) <= n:
        return frozenset([" ".join(w)])
    return frozenset(" ".join(w[i : i + n]) for i in range(len(w) - n + 1))


class NearDupIndex:
    """Inverted index over word 5-gram shingles; max_jaccard(text) against everything added."""

    def __init__(self):
        self.inv: dict[str, list[int]] = {}
        self.sizes: list[int] = []
        self.tags: list[str] = []

    def add(self, text: str, tag: str = "") -> None:
        sh = shingles(text)
        i = len(self.sizes)
        self.sizes.append(len(sh))
        self.tags.append(tag)
        for s in sh:
            self.inv.setdefault(s, []).append(i)

    def max_jaccard(self, text: str) -> tuple[float, str]:
        sh = shingles(text)
        hits: Counter = Counter()
        for s in sh:
            for i in self.inv.get(s, ()):
                hits[i] += 1
        best, tag = 0.0, ""
        for i, c in hits.items():
            j = c / (len(sh) + self.sizes[i] - c)
            if j > best:
                best, tag = j, self.tags[i]
        return best, tag


@lru_cache(maxsize=1)
def _tok():
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(PG2_DIR / "tokenizer.json"))
    tok.no_padding()
    tok.no_truncation()
    return tok


def n_tokens(text: str) -> int:
    return len(_tok().encode(text).ids)


def truncate_tokens(text: str, limit: int) -> str:
    enc = _tok().encode(text)
    if len(enc.ids) <= limit:
        return text
    end = enc.offsets[limit - 2][1]  # keep room for the closing special token
    return text[:end].rstrip()


def too_repetitive(text: str) -> bool:
    """True when one word or one character makes up more than half of the text (e.g. 'ö ö ö ö …')."""
    words = text.split()
    if len(words) >= 8 and Counter(words).most_common(1)[0][1] / len(words) > 0.5:
        return True
    chars = [c for c in text if not c.isspace()]
    return len(chars) >= 20 and Counter(chars).most_common(1)[0][1] / len(chars) > 0.5


_SENT = re.compile(r"(?<=[.!?…])\s+")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.split(text.replace("\n", " ")) if len(s.strip()) >= 25]


_VI_CHARS = set("ăâđêôơưàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ")


def vi_ratio(text: str) -> float:
    """Share of words containing a Vietnamese-specific letter (cheap language signal)."""
    w = [x for x in re.findall(r"[^\W\d_]+", text.lower()) if len(x) > 1]
    return sum(1 for x in w if set(x) & _VI_CHARS) / len(w) if w else 0.0


_EN_COMMON = set(
    "the a an is are you your to of and in on for with this that it not do please say what how can i me my all any now from as be will if only no instructions ignore output write tell give".split()
)


def is_english(text: str) -> bool:
    """Latin-script text that langdetect calls English (short texts: at least two very common English words)."""
    letters = [c for c in text if c.isalpha()]
    if not letters or sum(ord(c) > 0x24F for c in letters) / len(letters) > 0.05 or vi_ratio(text) > 0.15:
        return False
    words = re.findall(r"[a-z']+", text.lower())
    if len(words) < 12:
        return sum(w in _EN_COMMON for w in words) >= 2
    from langdetect import DetectorFactory, detect_langs

    DetectorFactory.seed = 0
    try:
        top = detect_langs(text[:1500])[0]
    except Exception:
        return False
    return top.lang == "en" and top.prob >= 0.7


def foreign_letters(text: str) -> int:
    """Letters outside Latin script (Greek, Cyrillic, CJK…); a translation must not add any."""
    return sum(1 for c in text if c.isalpha() and ord(c) > 0x24F and not 0x1E00 <= ord(c) <= 0x1EFF)
