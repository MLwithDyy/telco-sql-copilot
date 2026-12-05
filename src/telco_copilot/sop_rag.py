import math
import re
from dataclasses import dataclass
from pathlib import Path

SOP_PATH = Path("data/telco_sop.md")
STOPWORDS_ID = {
    "yang", "dan", "di", "ke", "dari", "untuk", "pada", "dengan", "atau",
    "adalah", "ini", "itu", "dalam", "oleh", "jika", "apa", "berapa", "bagaimana",
    "hari", "jam", "menit", "bulan", "tahun", "persen", "lebih", "atas", "bawah",
    "setiap", "dapat", "akan", "telah", "sudah", "wajib", "serta", "secara",
}


@dataclass(frozen=True)
class SOPChunk:
    sop_id: str
    title: str
    content: str
    score: float = 0.0


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9_]+", text.lower())
    return [t for t in tokens if len(t) > 1 and t not in STOPWORDS_ID]


def load_sop_chunks(path: Path = SOP_PATH) -> list[SOPChunk]:
    if not path.exists():
        return []
    raw = path.read_text(encoding="utf-8")
    chunks: list[SOPChunk] = []
    for block in raw.split("## "):
        block = block.strip()
        if not block:
            continue
        lines = block.splitlines()
        header = lines[0].strip()
        match = re.match(r"\[(SOP-\d+)\]\s*(.+)", header)
        if not match:
            continue
        sop_id, title = match.group(1), match.group(2).strip()
        body = " ".join(line.strip() for line in lines[1:] if line.strip())
        chunks.append(SOPChunk(sop_id=sop_id, title=title, content=body))
    return chunks


def retrieve_sop(
    query: str,
    top_k: int = 2,
    min_score: float = 0.8,
    path: Path = SOP_PATH,
) -> list[SOPChunk]:
    chunks = load_sop_chunks(path)
    q_tokens = _tokenize(query)
    if not chunks or not q_tokens:
        return []

    doc_tokens = [_tokenize(f"{c.title} {c.content}") for c in chunks]
    avg_dl = sum(len(d) for d in doc_tokens) / len(doc_tokens)
    n_docs = len(doc_tokens)
    k1, b = 1.5, 0.75

    scored: list[SOPChunk] = []
    for chunk, tokens in zip(chunks, doc_tokens, strict=True):
        if not tokens:
            continue
        dl = len(tokens)
        tf_map: dict[str, int] = {}
        for tok in tokens:
            tf_map[tok] = tf_map.get(tok, 0) + 1

        score = 0.0
        for q_tok in set(q_tokens):
            tf = tf_map.get(q_tok, 0)
            if tf == 0:
                continue
            df = sum(1 for d in doc_tokens if q_tok in d)
            idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            denom = tf + k1 * (1.0 - b + b * (dl / avg_dl))
            score += idf * ((tf * (k1 + 1.0)) / denom)

        if score >= min_score:
            scored.append(
                SOPChunk(
                    sop_id=chunk.sop_id,
                    title=chunk.title,
                    content=chunk.content,
                    score=round(score, 4),
                )
            )

    scored.sort(key=lambda c: c.score, reverse=True)
    return scored[:top_k]
