"""Validasi sitasi: setiap tag [dokumen | bagian] pada jawaban harus berasal dari hasil retrieval."""
import re
from typing import Any, Dict, List

CITE_RE = re.compile(r"\[([^\[\]|]+?)\s*\|\s*([^\[\]]+?)\]")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def extract_citations(text: str) -> List[Dict[str, str]]:
    """Ambil semua tag sitasi berformat [nama_dokumen | bagian] dari teks jawaban."""
    out, seen = [], set()
    for m in CITE_RE.finditer(text or ""):
        doc, sec = m.group(1).strip(), m.group(2).strip()
        key = (_norm(doc), _norm(sec))
        if key not in seen:
            seen.add(key)
            out.append({"tag": m.group(0), "dokumen": doc, "bagian": sec})
    return out


def verify_citations(answer: str, contexts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Cocokkan sitasi pada jawaban dengan konteks yang benar-benar diambil alat RAG.

    Sitasi dianggap valid bila nama dokumen sama dan bagiannya sama atau saling memuat.
    """
    cited = extract_citations(answer)
    for c in cited:
        c["valid"] = False
        for ctx in contexts:
            same_doc = _norm(ctx.get("sumber_dokumen", "")) == _norm(c["dokumen"])
            a, b = _norm(ctx.get("bagian", "")), _norm(c["bagian"])
            if same_doc and (a == b or a in b or b in a):
                c["valid"] = True
                c["sitasi_konteks"] = ctx.get("sitasi")
                break
    n_valid = sum(c["valid"] for c in cited)
    used = {_norm(c.get("sitasi_konteks", "")) for c in cited if c["valid"]}
    return {
        "cited": cited,
        "n_total": len(cited),
        "n_valid": n_valid,
        "all_valid": bool(cited) and n_valid == len(cited),
        "tidak_dikutip": [
            ctx.get("sitasi") for ctx in contexts if _norm(ctx.get("sitasi", "")) not in used
        ],
    }
