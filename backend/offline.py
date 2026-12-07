"""
offline.py - Rule-based replacements for the LLM tasks (no API key needed).

Used ONLY when the active provider is OfflineProvider. The quality is far
below a real LLM; the point is that every screen of the app works end-to-end
for demos, automated tests and CI. Each function mirrors one LLM task in
rag_engine.py / topic_map.py / diagnostic.py and returns the same schema.
"""
import hashlib
import random
import re

from .models import (
    GradeResult,
    QuestionDraft,
    QuestionList,
    SubtopicNode,
    TopicNode,
    TopicTree,
)
from .providers import _STOP, tokenize

_BULLET = re.compile(r"^\s*([-*•–]|\(?[a-z]\))\s+")
_NUM = re.compile(r"^\s*(\d+(?:\.\d+)*)[.)]?\s+(.+)$")
_UNIT = re.compile(r"^\s*(?:unit|chapter|module|section|topic)\s+\d+\s*[:.\-–]?\s*(.+)$", re.I)
_SKIP_LINE = re.compile(r"syllabus|course (code|title)|semester|total marks|marking scheme|^page \d+", re.I)


def _clean(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip(" -–:.,;•*")


# ------------------------------------------------------------ syllabus -> tree
def extract_topics(text: str) -> TopicTree:
    """Parse a syllabus by its visual structure (numbering, bullets, indentation)."""
    tops: list[TopicNode] = []
    for raw in text.split("\n"):
        if not raw.strip() or _SKIP_LINE.search(raw):
            continue
        line = raw.rstrip()
        level, name = 0, None

        if m := _UNIT.match(line):
            level, name = 0, m.group(1)
        elif m := _NUM.match(line):
            level, name = (0 if "." not in m.group(1) else 1), m.group(2)
        elif _BULLET.match(line) or (line.startswith((" ", "\t")) and tops):
            level, name = 1, _BULLET.sub("", line)
        elif len(line.strip()) <= 80:
            level, name = 0, line

        name = _clean(name or "")
        if len(name) < 3:
            continue
        if level == 0 or not tops:
            if not any(t.name.lower() == name.lower() for t in tops):
                tops.append(TopicNode(name=name))
        else:
            parent = tops[-1]
            if not any(s.name.lower() == name.lower() for s in parent.subtopics):
                parent.subtopics.append(SubtopicNode(name=name))
    return TopicTree(topics=tops)


# ------------------------------------------------------------ past paper split
_Q_START = re.compile(r"^\s*(?:q(?:uestion)?\.?\s*)?\(?(\d{1,2})[.)]\s+(.+)$", re.I)


def extract_questions(text: str) -> QuestionList:
    """Split a past paper into individual questions (numbered lines + wraps)."""
    questions: list[str] = []
    current: list[str] = []
    for line in text.split("\n"):
        if m := _Q_START.match(line):
            if current:
                questions.append(" ".join(current))
            current = [m.group(2).strip()]
        elif current and line.strip():
            current.append(line.strip())
    if current:
        questions.append(" ".join(current))
    if not questions:  # unnumbered paper: fall back to sentences ending in '?'
        questions = [s.strip() for s in re.findall(r"[^.?!\n][^?\n]{15,}\?", text)]
    cleaned = [re.sub(r"[\[(]\s*\d+\s*marks?\s*[\])]", "", q, flags=re.I).strip() for q in questions]
    return QuestionList(questions=[q for q in cleaned if len(q) >= 15])


# ------------------------------------------------------------ quiz generation
def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def _candidates(sentence: str) -> list[str]:
    """Words that make good 'blanks': long, not stop-words."""
    words = re.findall(r"[A-Za-z][A-Za-z-]{5,}", sentence)
    return [w for w in words if w.lower() not in _STOP]


def generate_quiz(topic: str, blocks: list, n: int, variation: int = 0) -> list[QuestionDraft]:
    """Build cloze (fill-in-the-blank) MCQs from the retrieved sentences.
    `variation` rotates which sentence is used so retakes ask new questions.
    When n >= 2 the last question is a short-answer question."""
    pool: dict[str, str] = {}  # lower-case word -> original spelling, for distractors
    for b in blocks:
        for w in _candidates(b.text):
            pool.setdefault(w.lower(), w)

    drafts: list[QuestionDraft] = []
    want_short = n >= 2
    n_mcq = n - 1 if want_short else n

    # All usable (block_index, sentence) pairs, rotated by `variation`.
    usable = [
        (i, s) for i, b in enumerate(blocks) for s in _sentences(b.text)
        if 50 <= len(s) <= 260 and _candidates(s)
    ]
    if not usable:
        return []
    usable = usable[variation % len(usable):] + usable[: variation % len(usable)]

    for idx, sentence in usable[:n_mcq]:
        cands = _candidates(sentence)
        answer = max(cands, key=len)
        blanked = re.sub(rf"\b{re.escape(answer)}\b", "_____", sentence, count=1)
        rng = random.Random(hashlib.md5(sentence.encode()).hexdigest())
        distractors = sorted(
            (w for k, w in pool.items() if k != answer.lower()),
            key=lambda w: (abs(len(w) - len(answer)), w.lower()),
        )[:6]
        rng.shuffle(distractors)
        options = [answer] + distractors[:3]
        for filler in ("None of the above", "Not covered in the material", "All of the above"):
            if len(options) >= 4:
                break
            options.append(filler)
        rng.shuffle(options)
        drafts.append(
            QuestionDraft(
                type="mcq",
                question=f"Fill in the blank using your study material: {blanked}",
                options=options,
                correct_answer=answer,
                explanation=(
                    f'The source states: "{sentence}" '
                    "The other options are terms from the same material that do not fit this sentence."
                ),
                source_index=idx,
            )
        )

    if want_short:
        used = {d.source_index for d in drafts}
        idx = next((i for i in range(len(blocks)) if i not in used), 0)
        b = blocks[idx]
        model_answer = " ".join(_sentences(b.text)[:2])[:400]
        subject = b.section_heading or topic
        drafts.append(
            QuestionDraft(
                type="short",
                question=f'In your own words, explain what the study material says about "{subject}".',
                correct_answer=model_answer,
                explanation=f"Key points from the source: {model_answer}",
                source_index=idx,
            )
        )
    return drafts


# ------------------------------------------------------------ grading
def grade_short(model_answer: str, student_answer: str) -> GradeResult:
    """Score a written answer by key-term overlap with the model answer."""
    keys = {t for t in tokenize(model_answer) if len(t) >= 5} or set(tokenize(model_answer))
    student = {t[:5] for t in tokenize(student_answer)}
    hits = [k for k in keys if k[:5] in student]
    ratio = len(hits) / len(keys) if keys else 0
    score = 1.0 if ratio >= 0.5 else 0.5 if ratio >= 0.25 else 0.0
    missing = [k for k in keys if k not in hits][:5]
    verdict = {1.0: "Good answer.", 0.5: "Partly correct."}.get(score, "Not correct.")
    tail = f" Missing key terms: {', '.join(missing)}." if missing and score < 1 else ""
    return GradeResult(score=score, feedback=f"{verdict} You covered {len(hits)} of {len(keys)} key terms.{tail}")


# ------------------------------------------------------------ text generation
def diagnose(topic: str, correct: float, total: int, wrong: list[dict]) -> str:
    """One-sentence diagnosis of why the student lost marks on a topic."""
    if not wrong:
        return f"Answered every question on {topic} correctly. Keep it fresh with a quick review before the exam."
    missed = "; ".join(w["question"][:90].rstrip() + "..." for w in wrong[:2])
    cites = ", ".join(sorted({w["citation"] for w in wrong}))
    return f"Lost marks on {len(wrong)} of {total} questions in {topic}. Missed: {missed} Re-read: {cites}."


def chat_answer(question: str, blocks: list) -> str:
    """Offline 'tutor': quote the best-matching passages with their sources."""
    parts = [f'- "{b.text[:350].strip()}" ({b.citation})' for b in blocks[:2]]
    return (
        "Offline mode (no AI key) can only quote your material. The most relevant passages are:\n\n"
        + "\n".join(parts)
    )


def session_tasks(topic: str, status: str, citations: list[str]) -> dict:
    """Template focus/tasks for a study session."""
    read = f"Read {', '.join(citations)}." if citations else "Read your notes on this topic."
    focus = "Rebuild the basics" if status == "Weak" else "Close the remaining gaps"
    return {"focus": focus, "tasks": [read, "Redo the quiz questions you missed.", "Write a 3-line summary from memory."]}
