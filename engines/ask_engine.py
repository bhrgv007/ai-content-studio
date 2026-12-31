"""Engine 6 · Ask-the-book Engine — cited RAG search, honest refusal, publisher insight log."""

from __future__ import annotations

import re
from typing import Any, Dict, List

from .core import SAMPLE_BOOK, compute_idf_weights, now_iso
from .llm_adapter import chat_json

_STOP = {
    "the", "is", "are", "was", "were", "a", "an", "of", "to", "in", "on", "for", "and",
    "or", "how", "what", "why", "does", "do", "can", "me", "my", "i", "it", "this", "that",
    "through", "from", "with", "into", "about",
}

_MEDICAL_ADVICE_TERMS = {"prescribe", "dosage", "chest pain", "my symptoms", "cure my", "should i take", "diagnose"}

_QUESTION_LOG: List[Dict[str, Any]] = [
    {
        "id": "QL-01",
        "question": "Why does blood flow only one way through the heart?",
        "language": "en",
        "answered": True,
        "sources": [{"page": 212, "block": "p-9-4"}, {"figure": "fig-9-1"}],
        "helpful": True,
        "ts": "2026-12-30T09:14:00Z",
    },
    {
        "id": "QL-02",
        "question": "How thick is the left ventricle wall compared to the right?",
        "language": "en",
        "answered": True,
        "sources": [{"page": 213, "block": "p-9-5"}, {"block": "tbl-9-1"}],
        "helpful": True,
        "ts": "2026-12-30T09:22:00Z",
    },
    {
        "id": "QL-03",
        "question": "How do coronary artery stents work during surgery?",
        "language": "en",
        "answered": False,
        "sources": [],
        "helpful": None,
        "ts": "2026-12-30T10:05:00Z",
    },
]


def _tokens(text: str) -> List[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [w for w in words if len(w) > 2 and w not in _STOP]


def ask_book(question: str, language: str = "en", book: Dict[str, Any] | None = None, llm_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Retrieve grounded passages from active book (or SAMPLE_BOOK), cite exact blocks, or honestly refuse."""
    active = book or SAMPLE_BOOK
    q_clean = (question or "").strip()
    if not q_clean:
        return {"answered": False, "refusal_reason": "empty", "answer": "Enter a question about Chapter 9.", "citations": [], "figure_highlight": None}

    q_low = q_clean.lower()

    # Safety refusal: no personal medical advice
    if any(term in q_low for term in _MEDICAL_ADVICE_TERMS):
        entry = {
            "id": f"QL-{len(_QUESTION_LOG)+1:02d}",
            "question": q_clean,
            "language": language,
            "answered": False,
            "sources": [],
            "helpful": None,
            "ts": now_iso(),
        }
        _QUESTION_LOG.insert(0, entry)
        return {
            "answered": False,
            "refusal_reason": "medical_safety",
            "answer": "Not answered: this tutor explains the textbook only and does not give personal medical advice.",
            "citations": [],
            "figure_highlight": None,
            "claim_check": "blocked_by_policy",
        }

    q_toks = _tokens(q_clean)
    q_set = set(q_toks)
    idf = compute_idf_weights(active["blocks"])
    scored = []
    for b in active["blocks"]:
        if b["type"] == "heading":
            continue
        b_toks = _tokens(b["text"])
        b_set = set(b_toks)
        overlap = q_set & b_set
        if overlap:
            idf_score = sum(idf.get(t, 1.0) for t in overlap)
            coverage = len(overlap) / max(1, len(q_set))
            # Prefer dense, rare-term matches while honoring query coverage
            score = (idf_score * (0.5 + 0.5 * coverage)) / max(1.0, len(q_set))
            scored.append((coverage, score, len(overlap), b))

    scored.sort(key=lambda x: (x[1], x[0], x[2]), reverse=True)

    # Require meaningful grounding (at least 1 strong match >= 0.34 or >= 2 overlapping tokens)
    if not scored or (scored[0][0] < 0.34 and scored[0][2] < 2):
        entry = {
            "id": f"QL-{len(_QUESTION_LOG)+1:02d}",
            "question": q_clean,
            "language": language,
            "answered": False,
            "sources": [],
            "helpful": None,
            "ts": now_iso(),
        }
        _QUESTION_LOG.insert(0, entry)
        return {
            "answered": False,
            "refusal_reason": "not_in_book",
            "answer": f"Not in this book. No passage in '{active.get('title', 'active document')}' covers this question.",
            "citations": [],
            "figure_highlight": None,
            "claim_check": "refused_ungrounded",
        }

    top = [x[3] for x in scored[:2]]
    context_text = " ".join(b["text"] for b in top)
    answer_text = context_text
    claim_mode = "all_claims_grounded_in_source"
    if llm_config and llm_config.get("api_key"):
        try:
            llm_out = chat_json(
                system_prompt=(
                    "Answer the user question ONLY using the provided textbook excerpts. "
                    "Do not invent facts or add outside medical advice. "
                    f"Write the answer clearly in language '{language}'. "
                    'Respond strictly as JSON: {"answer": "..."}'
                ),
                user_prompt=f"Excerpts:\n{context_text}\n\nQuestion: {q_clean}",
                user_cfg=llm_config,
                timeout=20,
            )
            synthesized = str(llm_out["data"].get("answer") or "").strip()
            if synthesized:
                answer_text = synthesized
                claim_mode = f"llm_grounded ({llm_out['model']})"
        except Exception:
            claim_mode = "all_claims_grounded_in_source"
    citations = [{"page": b["page"], "block": b["id"], "type": b["type"], "excerpt": b["text"][:90]} for b in top]

    # Map figure highlight if a heart structure is mentioned
    fig_highlight = None
    for term in ["Aorta", "Superior vena cava", "Right atrium", "Left atrium", "Right ventricle", "Left ventricle", "Pulmonary trunk", "Mitral valve"]:
        if term.lower() in q_low or term.lower() in answer_text.lower():
            fig_highlight = term
            break

    entry = {
        "id": f"QL-{len(_QUESTION_LOG)+1:02d}",
        "question": q_clean,
        "language": language,
        "answered": True,
        "sources": [{"page": c["page"], "block": c["block"]} for c in citations],
        "helpful": True,
        "ts": now_iso(),
    }
    _QUESTION_LOG.insert(0, entry)

    return {
        "answered": True,
        "language": language,
        "answer": answer_text,
        "citations": citations,
        "figure_highlight": fig_highlight,
        "claim_check": claim_mode,
    }


def generate_quiz_me(book: Dict[str, Any] | None = None, count: int = 3) -> List[Dict[str, Any]]:
    """Quiz-Me mode: generate active-recall prompts grounded in the active book's highest-IDF domain terms."""
    active = book or SAMPLE_BOOK
    idf = compute_idf_weights(active["blocks"])
    questions: List[Dict[str, Any]] = []
    for b in active["blocks"]:
        if b["type"] != "paragraph" or len(questions) >= count:
            continue
        raw_toks = [t for t in set(_tokens(b["text"])) if len(t) >= 5]
        if not raw_toks:
            raw_toks = list(set(_tokens(b["text"])))
        toks = sorted(raw_toks, key=lambda t: (idf.get(t, 1.0), len(t)), reverse=True)
        if not toks:
            continue
        target = toks[0]
        clue = re.sub(rf"\b{re.escape(target)}\b", "______", b["text"], count=1, flags=re.I)
        # Ensure the blank is always visible even on long paragraphs
        pos = clue.find("______")
        if pos > 180:
            clue = "…" + clue[max(0, pos - 90) : pos + 130]
        else:
            clue = clue[:240]
        questions.append({
            "source_block": b["id"],
            "page": b["page"],
            "prompt": f"Fill in the key term from p.{b['page']}: {clue}",
            "answer": target,
        })
    return questions


def get_insights() -> Dict[str, Any]:
    total = len(_QUESTION_LOG)
    answered = sum(1 for q in _QUESTION_LOG if q["answered"])
    unanswered = [q["question"] for q in _QUESTION_LOG if not q["answered"]]
    return {
        "total_questions": total,
        "answered_count": answered,
        "unanswered_gaps": unanswered,
        "log": _QUESTION_LOG[:20],
    }
