"""
topic_map.py - Step 3: syllabus topic tree + past-paper exam weightage.

1. Read the syllabus document(s) and extract a Topic -> Subtopic tree.
2. Read the past-paper document(s), extract every individual question, and
   match each question to its most similar syllabus topic using embedding
   similarity. The match count is `past_paper_frequency` (the exam weightage).

NOTE: syllabus and past papers are re-read from the stored original files
instead of the overlapping vector chunks. Overlap would duplicate text and
could split one question into two, which would corrupt the frequency counts.
The chunks are still stored (and searchable) for the RAG features.
"""
import numpy as np
from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import offline
from .config import DOC_PAST_PAPER, DOC_SYLLABUS, settings
from .database import (
    Document,
    QuizAnswer,
    QuizAttempt,
    QuizQuestion,
    RevisionPlan,
    Topic,
    TopicResult,
    User,
)
from .ingestion import load_document_text
from .models import QuestionList, TopicTree
from .providers import get_provider

MAX_SYLLABUS_CHARS = 60_000   # safety cap for the prompt size
PAST_PAPER_BATCH_CHARS = 6_000


# ------------------------------------------------------------------ helpers
def leaf_topics(db: Session, user_id: int) -> list[Topic]:
    """Topics that have no children. Quizzes, gaps and plans work on these."""
    topics = db.scalars(select(Topic).where(Topic.user_id == user_id).order_by(Topic.position)).all()
    parents = {t.parent_id for t in topics if t.parent_id is not None}
    return [t for t in topics if t.id not in parents]


def wipe_topics_and_progress(db: Session, user_id: int) -> None:
    """Delete the topic tree and everything that references it
    (attempts, answers, results, plans). Used when the tree is rebuilt."""
    attempt_ids = select(QuizAttempt.id).where(QuizAttempt.user_id == user_id)
    db.execute(delete(QuizAnswer).where(QuizAnswer.attempt_id.in_(attempt_ids)))
    db.execute(delete(QuizQuestion).where(QuizQuestion.attempt_id.in_(attempt_ids)))
    db.execute(delete(TopicResult).where(TopicResult.user_id == user_id))
    db.execute(delete(QuizAttempt).where(QuizAttempt.user_id == user_id))
    db.execute(delete(RevisionPlan).where(RevisionPlan.user_id == user_id))
    # Children first, then parents (self-referencing foreign key).
    db.execute(delete(Topic).where(Topic.user_id == user_id, Topic.parent_id.is_not(None)))
    db.execute(delete(Topic).where(Topic.user_id == user_id))
    db.commit()


def _docs(db: Session, user_id: int, doc_type: str) -> list[Document]:
    return list(db.scalars(select(Document).where(Document.user_id == user_id, Document.doc_type == doc_type)))


# ------------------------------------------------------------------ step 3a
def extract_topic_tree(db: Session, user: User) -> TopicTree:
    """Ask the LLM (or offline parser) to turn the syllabus text into a tree."""
    docs = _docs(db, user.id, DOC_SYLLABUS)
    if not docs:
        raise HTTPException(400, "Upload a syllabus first.")
    text = "\n\n".join(load_document_text(d) for d in docs)[:MAX_SYLLABUS_CHARS]

    provider = get_provider()
    if provider.is_offline:
        tree = offline.extract_topics(text)
    else:
        prompt = f"""Extract the syllabus structure from the text below.
Return ONLY JSON: {{"topics": [{{"name": "...", "subtopics": [{{"name": "..."}}]}}]}}
Rules: at most 2 levels; use the wording from the text; do not invent topics;
skip headers, marks, course codes and administrative text; every topic needs a clear short name.

SYLLABUS:
{text}"""
        tree = provider.generate_json(prompt, TopicTree)

    if not tree.topics:
        raise HTTPException(422, "Could not find any topics in the syllabus. Check that it lists topics line by line.")
    return tree


def save_topic_tree(db: Session, user: User, tree: TopicTree) -> None:
    """Replace the user's topics with the extracted tree."""
    pos = 0
    for node in tree.topics:
        parent = Topic(user_id=user.id, name=node.name[:250], position=pos)
        db.add(parent)
        db.flush()
        pos += 1
        for sub in node.subtopics:
            db.add(Topic(user_id=user.id, parent_id=parent.id, name=sub.name[:250], position=pos))
            pos += 1
    db.commit()


# ------------------------------------------------------------------ step 3b
def _extract_questions(text: str) -> list[str]:
    """Split a past paper into questions, batch by batch."""
    provider = get_provider()
    if provider.is_offline:
        return offline.extract_questions(text).questions

    # Cut the text into batches on line boundaries so no single prompt is huge.
    batches, buf, size = [], [], 0
    for line in text.split("\n"):
        buf.append(line)
        size += len(line) + 1
        if size >= PAST_PAPER_BATCH_CHARS:
            batches.append("\n".join(buf))
            buf, size = [], 0
    if buf:
        batches.append("\n".join(buf))

    questions: list[str] = []
    for batch in batches:
        prompt = f"""Extract every individual exam question from this past paper text.
Return ONLY JSON: {{"questions": ["...", "..."]}}
Rules: one string per question (keep its sub-parts together); remove marks like "[5 marks]";
ignore instructions, headers and page numbers; do not invent questions.

PAPER TEXT:
{batch}"""
        questions.extend(provider.generate_json(prompt, QuestionList).questions)
    return [q.strip() for q in questions if len(q.strip()) >= 10]


def map_past_papers(db: Session, user: User) -> dict:
    """Match each past-paper question to its closest leaf topic and store the
    counts in `past_paper_frequency`. Returns a small summary dict."""
    leaves = leaf_topics(db, user.id)
    for t in leaves:
        t.past_paper_frequency = 0

    papers = _docs(db, user.id, DOC_PAST_PAPER)
    questions: list[str] = []
    for p in papers:
        questions.extend(_extract_questions(load_document_text(p)))

    matched = 0
    if questions and leaves:
        provider = get_provider()
        parents = {t.id: t for t in db.scalars(select(Topic).where(Topic.user_id == user.id))}
        topic_texts = [
            f"{parents[t.parent_id].name}: {t.name}" if t.parent_id in parents else t.name for t in leaves
        ]
        t_vecs = np.array(provider.embed(topic_texts, is_query=False))
        q_vecs = np.array(provider.embed(questions, is_query=True))
        # Vectors are (near) unit length, so a dot product equals cosine similarity.
        t_vecs /= np.linalg.norm(t_vecs, axis=1, keepdims=True) + 1e-9
        q_vecs /= np.linalg.norm(q_vecs, axis=1, keepdims=True) + 1e-9
        sims = q_vecs @ t_vecs.T  # shape: (questions, topics)
        for row in sims:
            best = int(np.argmax(row))
            if row[best] >= settings.past_paper_min_similarity:
                leaves[best].past_paper_frequency += 1
                matched += 1
    db.commit()
    return {"past_papers": len(papers), "questions_found": len(questions), "questions_matched": matched}


# ------------------------------------------------------------------ public API
def build_topic_map(db: Session, user: User, rebuild: bool = False) -> dict:
    """Full Step 3. Builds the tree if missing (or `rebuild`), then (re)computes
    exam weightage. Without `rebuild` existing topic ids are kept, so quiz
    history survives when a new past paper is added."""
    has_topics = db.scalar(select(Topic.id).where(Topic.user_id == user.id).limit(1)) is not None
    if rebuild or not has_topics:
        tree = extract_topic_tree(db, user)      # may raise before we delete anything
        wipe_topics_and_progress(db, user.id)
        save_topic_tree(db, user, tree)
    summary = map_past_papers(db, user)
    summary["topics"] = len(leaf_topics(db, user.id))
    return summary


def topic_tree(db: Session, user_id: int) -> list[dict]:
    """Nested topic list for the UI. A parent's frequency is the sum of its children."""
    topics = list(db.scalars(select(Topic).where(Topic.user_id == user_id).order_by(Topic.position)))
    children: dict[int, list[Topic]] = {}
    for t in topics:
        if t.parent_id is not None:
            children.setdefault(t.parent_id, []).append(t)
    out = []
    for t in topics:
        if t.parent_id is not None:
            continue
        subs = children.get(t.id, [])
        out.append(
            {
                "id": t.id,
                "name": t.name,
                "is_leaf": not subs,
                "past_paper_frequency": sum(s.past_paper_frequency for s in subs) if subs else t.past_paper_frequency,
                "subtopics": [
                    {"id": s.id, "name": s.name, "is_leaf": True, "past_paper_frequency": s.past_paper_frequency}
                    for s in subs
                ],
            }
        )
    return out
