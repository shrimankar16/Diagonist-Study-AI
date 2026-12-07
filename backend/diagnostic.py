"""
diagnostic.py - Steps 5-7: quizzes, grading, the Gap Report and the Revision Plan.

Flow
----
create_quiz_attempt()   retrieve sources per topic -> generate grounded questions
submit_attempt()        grade answers -> per-topic results + diagnosis -> refresh plan
compute_gap_report()    latest result per topic -> Weak / Medium / Strong
build_revision_plan()   priority-ranked topics -> minutes -> day-by-day schedule
progress_summary()      score history for the dashboard charts
"""
from concurrent.futures import ThreadPoolExecutor

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import rag_engine
from .config import DOC_MATERIAL, settings
from .database import (
    QuizAnswer,
    QuizAttempt,
    QuizQuestion,
    RevisionPlan,
    Topic,
    TopicResult,
    User,
    utcnow,
)
from .topic_map import leaf_topics

# ---- thresholds from the assignment ------------------------------------
STRONG_AT = 0.80   # accuracy >= 80%  -> Strong (green)
MEDIUM_AT = 0.50   # accuracy 50-79%  -> Medium (yellow); below 50% -> Weak (red)

# ---- scheduling constants ------------------------------------------------
MIN_BLOCK_MIN = 20   # smallest useful study block for one topic
SESSION_MAX_MIN = 60  # longest single sitting before a topic is split up

STATUS_ORDER = {"Weak": 0, "Medium": 1, "Untested": 2, "Strong": 3}


def _pool_map(fn, items):
    """Run fn over items in a small thread pool (LLM calls are I/O bound)."""
    with ThreadPoolExecutor(max_workers=max(1, settings.llm_concurrency)) as pool:
        return list(pool.map(fn, items))


# ====================================================================== quiz
def create_quiz_attempt(db: Session, user: User, topic_ids: list[int] | None, per_topic: int) -> dict:
    """Step 5a. For each chosen topic: RETRIEVE source chunks, then GENERATE
    questions from them. Topics with no matching study material are skipped
    (and reported), because a question without a source cannot be cited."""
    leaves = leaf_topics(db, user.id)
    if not leaves:
        raise HTTPException(400, "No topics yet. Upload a syllabus and click 'Analyze documents' first.")

    if topic_ids:
        wanted = set(topic_ids)
        chosen = [t for t in leaves if t.id in wanted]
        if not chosen:
            raise HTTPException(400, "None of the selected topics exist.")
    else:
        # Default: highest exam weightage first, limited to keep the quiz short.
        chosen = sorted(leaves, key=lambda t: (-t.past_paper_frequency, t.position))[: settings.max_quiz_topics]

    # Collect earlier questions so retakes do not repeat them.
    prior = db.execute(
        select(QuizQuestion.topic_id, QuizQuestion.question)
        .join(QuizAttempt, QuizAttempt.id == QuizQuestion.attempt_id)
        .where(QuizAttempt.user_id == user.id, QuizQuestion.topic_id.in_([t.id for t in chosen]))
        .order_by(QuizQuestion.id.desc())
    ).all()
    prior_by_topic: dict[int, list[str]] = {}
    for tid, q in prior:
        prior_by_topic.setdefault(tid, []).append(q)

    def job(topic: Topic):
        blocks = rag_engine.retrieve(user.id, topic.name, DOC_MATERIAL)       # STAGE A
        avoid = prior_by_topic.get(topic.id, [])
        qs = rag_engine.generate_quiz_questions(topic.name, blocks, per_topic, avoid, len(avoid))  # STAGE B
        return topic, qs

    attempt = QuizAttempt(user_id=user.id)
    db.add(attempt)
    db.flush()

    skipped: list[str] = []
    for topic, qs in _pool_map(job, chosen):
        if not qs:
            skipped.append(topic.name)
            continue
        for q in qs:
            db.add(QuizQuestion(attempt_id=attempt.id, topic_id=topic.id, **q))

    if len(skipped) == len(chosen):
        db.rollback()
        raise HTTPException(
            422, "Your study material has no content matching these topics. Upload study material and try again."
        )
    db.commit()
    payload = attempt_payload(db, attempt)
    payload["skipped_topics"] = skipped
    return payload


def attempt_payload(db: Session, attempt: QuizAttempt) -> dict:
    """Serialise an attempt. Answers/explanations are hidden until submitted,
    so the correct option can never be read from the network response."""
    submitted = attempt.status == "submitted"
    questions = db.scalars(select(QuizQuestion).where(QuizQuestion.attempt_id == attempt.id).order_by(QuizQuestion.id)).all()
    topics = {t.id: t.name for t in db.scalars(select(Topic).where(Topic.id.in_({q.topic_id for q in questions})))}
    answers = {a.question_id: a for a in db.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == attempt.id))}

    items = []
    for q in questions:
        item = {
            "id": q.id,
            "topic_id": q.topic_id,
            "topic": topics.get(q.topic_id, ""),
            "type": q.q_type,
            "question": q.question,
            "options": q.options,
            "citation": q.citation,
        }
        if submitted:
            a = answers.get(q.id)
            item.update(
                correct_answer=q.correct_answer,
                explanation=q.explanation,
                source_text=q.source_text,
                student_answer=a.student_answer if a else "",
                score=a.score if a else 0,
                is_correct=a.is_correct if a else False,
                feedback=a.feedback if a else "",
            )
        items.append(item)

    out = {
        "attempt_id": attempt.id,
        "status": attempt.status,
        "score_pct": attempt.score_pct,
        "created_at": attempt.created_at.isoformat(),
        "questions": items,
    }
    if submitted:
        out["topic_results"] = [
            {"topic_id": r.topic_id, "topic": topics.get(r.topic_id, ""), "earned": r.earned, "total": r.total,
             "accuracy_pct": round(r.accuracy * 100, 1), "reason": r.reason}
            for r in db.scalars(select(TopicResult).where(TopicResult.attempt_id == attempt.id))
        ]
    return out


def get_attempt(db: Session, user: User, attempt_id: int) -> QuizAttempt:
    attempt = db.get(QuizAttempt, attempt_id)
    if attempt is None or attempt.user_id != user.id:
        raise HTTPException(404, "Quiz not found.")
    return attempt


def list_attempts(db: Session, user: User) -> list[dict]:
    rows = db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == user.id).order_by(QuizAttempt.id.desc()))
    return [
        {"attempt_id": a.id, "status": a.status, "score_pct": a.score_pct, "created_at": a.created_at.isoformat()}
        for a in rows
    ]


def _grade_one(q: QuizQuestion, student_answer: str) -> tuple[float, str]:
    """Grade a single question. Returns (score, feedback)."""
    if q.q_type == "mcq":
        given = student_answer.strip().lower()
        if not given:
            return 0.0, f"No answer given. The correct answer is: {q.correct_answer}. {q.explanation}"
        if given == q.correct_answer.strip().lower():
            return 1.0, f"Correct. {q.explanation}"
        return 0.0, f"Incorrect. The correct answer is: {q.correct_answer}. {q.explanation}"
    result = rag_engine.evaluate_short_answer(q.question, q.correct_answer, q.source_text, student_answer)
    tail = f" Model answer: {q.correct_answer}" if result.score < 1 else ""
    return result.score, result.feedback + tail


def submit_attempt(db: Session, user: User, attempt_id: int, answers: dict[int, str]) -> dict:
    """Step 5b + 6. Grade, store per-topic results with a diagnosis, then
    refresh the revision plan if the student already has one."""
    attempt = get_attempt(db, user, attempt_id)
    if attempt.status == "submitted":
        raise HTTPException(409, "This quiz was already submitted.")
    questions = db.scalars(select(QuizQuestion).where(QuizQuestion.attempt_id == attempt.id)).all()

    # Grade every question (short answers go through the LLM, in parallel).
    graded = _pool_map(lambda q: (q, *_grade_one(q, answers.get(q.id, ""))), questions)

    # Aggregate per topic.
    by_topic: dict[int, list[tuple]] = {}
    for q, score, feedback in graded:
        by_topic.setdefault(q.topic_id, []).append((q, score, feedback))
        db.add(
            QuizAnswer(
                attempt_id=attempt.id, question_id=q.id, topic_id=q.topic_id,
                student_answer=answers.get(q.id, ""), score=score,
                is_correct=score >= 0.75, feedback=feedback,
            )
        )

    topics = {t.id: t for t in db.scalars(select(Topic).where(Topic.id.in_(by_topic.keys())))}

    def diagnose(tid: int):
        rows = by_topic[tid]
        earned = sum(s for _, s, _ in rows)
        wrong = [
            {"question": q.question, "student_answer": answers.get(q.id, "") or "(blank)",
             "correct_answer": q.correct_answer, "citation": q.citation}
            for q, s, _ in rows if s < 0.75
        ]
        return tid, earned, len(rows), rag_engine.generate_diagnosis(topics[tid].name, earned, len(rows), wrong)

    total_earned = total_q = 0
    for tid, earned, total, reason in _pool_map(diagnose, list(by_topic)):
        db.add(TopicResult(attempt_id=attempt.id, user_id=user.id, topic_id=tid, earned=earned,
                           total=total, accuracy=earned / total, reason=reason))
        total_earned += earned
        total_q += total

    attempt.status = "submitted"
    attempt.submitted_at = utcnow()
    attempt.score_pct = round(100 * total_earned / total_q, 1) if total_q else 0.0
    db.commit()

    # Adaptive loop: a fresh result changes priorities, so rebuild the plan.
    plan_updated = False
    last = latest_plan_row(db, user)
    if last is not None:
        build_revision_plan(db, user, last.days_left, last.hours_per_day, trigger="auto_after_quiz")
        plan_updated = True

    payload = attempt_payload(db, attempt)
    payload["plan_updated"] = plan_updated
    return payload


# ====================================================================== gap report
def classify_topic_gap(earned: float, total: int, exam_frequency: int, max_frequency: int = 0) -> dict:
    """Step 6 classification + priority score.

    Status thresholds follow the assignment: <50% Weak, 50-79% Medium, >=80% Strong.
    An unattempted topic is Weak if it appears in past papers, otherwise "Untested".

    Priority = (1 - accuracy) * exam_weightage, where
        exam_weightage = 1 + exam_frequency / max_frequency   (range 1.0 - 2.0)
    The "1 +" is deliberate. With a raw weightage of 0 (topic never seen in a
    past paper) a student scoring 0% would get priority 0 and be ignored.
    An untested topic is treated as 50% accuracy for ranking (unknown, not zero).
    """
    attempted = total > 0
    accuracy = earned / total if attempted else 0.0
    weightage = 1.0 + (exam_frequency / max_frequency if max_frequency > 0 else 0.0)

    if not attempted:
        status, color = ("Weak", "red") if exam_frequency > 0 else ("Untested", "gray")
        effective = 0.0 if exam_frequency > 0 else 0.5
    elif accuracy < MEDIUM_AT:
        status, color, effective = "Weak", "red", accuracy
    elif accuracy < STRONG_AT:
        status, color, effective = "Medium", "yellow", accuracy
    else:
        status, color, effective = "Strong", "green", accuracy

    return {
        "accuracy_pct": round(accuracy * 100, 1) if attempted else None,
        "status": status,
        "badge_color": color,
        "exam_weightage": round(weightage, 2),
        "priority_score": round((1.0 - effective) * weightage, 3),
    }


def compute_gap_report(db: Session, user: User) -> dict:
    """Build the Gap Report from each topic's most recent result."""
    leaves = leaf_topics(db, user.id)
    if not leaves:
        return {"topics": [], "summary": {"Weak": 0, "Medium": 0, "Strong": 0, "Untested": 0}, "has_results": False}

    parents = {t.id: t.name for t in db.scalars(select(Topic).where(Topic.user_id == user.id, Topic.parent_id.is_(None)))}
    history: dict[int, list[TopicResult]] = {}
    for r in db.scalars(select(TopicResult).where(TopicResult.user_id == user.id).order_by(TopicResult.id)):
        history.setdefault(r.topic_id, []).append(r)

    max_freq = max((t.past_paper_frequency for t in leaves), default=0)
    rows = []
    for t in leaves:
        runs = history.get(t.id, [])
        latest = runs[-1] if runs else None
        info = classify_topic_gap(latest.earned if latest else 0, latest.total if latest else 0,
                                  t.past_paper_frequency, max_freq)
        if latest:
            reason = latest.reason
        elif t.past_paper_frequency:
            reason = f"Not tested yet, but this topic appeared in {t.past_paper_frequency} past-paper question(s)."
        else:
            reason = "Not tested yet."
        prev = runs[-2] if len(runs) > 1 else None
        rows.append(
            {
                "topic_id": t.id,
                "topic": t.name,
                "parent": parents.get(t.parent_id, ""),
                "exam_frequency": t.past_paper_frequency,
                "questions_attempted": latest.total if latest else 0,
                "attempts": len(runs),
                "reason": reason,
                "previous_accuracy_pct": round(prev.accuracy * 100, 1) if prev else None,
                **info,
            }
        )

    rows.sort(key=lambda r: (STATUS_ORDER[r["status"]], -r["priority_score"], r["topic"]))
    summary = {k: sum(1 for r in rows if r["status"] == k) for k in STATUS_ORDER}
    return {"topics": rows, "summary": summary, "has_results": bool(history)}


# ====================================================================== revision plan
def latest_plan_row(db: Session, user: User) -> RevisionPlan | None:
    return db.scalars(
        select(RevisionPlan).where(RevisionPlan.user_id == user.id).order_by(RevisionPlan.id.desc()).limit(1)
    ).first()


def plan_payload(row: RevisionPlan | None) -> dict | None:
    if row is None:
        return None
    return {
        "id": row.id, "days_left": row.days_left, "hours_per_day": row.hours_per_day,
        "trigger": row.trigger, "created_at": row.created_at.isoformat(), **row.plan,
    }


def _round5(x: float) -> int:
    return int(x // 5 * 5)


def allocate_minutes(items: list[dict], total_min: int) -> tuple[list[dict], list[int]]:
    """Split the time budget across topics in proportion to priority.

    1. Drop the lowest-priority topics until each of the rest can get at least
       MIN_BLOCK_MIN (a 5-minute slot teaches nothing).
    2. Give every topic MIN_BLOCK_MIN, then share the spare time by priority.
    3. The rounding remainder goes to the top-priority topic so the total
       matches the budget exactly.
    `items` must already be sorted by priority, highest first."""
    items = list(items)
    while items and len(items) * MIN_BLOCK_MIN > total_min:
        items.pop()
    if not items:
        return [], []
    spare = total_min - len(items) * MIN_BLOCK_MIN
    weight_sum = sum(i["priority_score"] for i in items) or 1.0
    minutes = [MIN_BLOCK_MIN + _round5(spare * i["priority_score"] / weight_sum) for i in items]
    minutes[0] += total_min - sum(minutes)
    return items, minutes


def schedule_sessions(items: list[dict], minutes: list[int], days: int, per_day: int) -> list[dict]:
    """Lay the allocated minutes onto days.

    Each topic is cut into sittings of at most SESSION_MAX_MIN. Sittings are
    then interleaved round-robin (highest priority first) so one day mixes
    topics instead of being one long block, and filled day by day."""
    queues: list[list[int]] = []
    for m in minutes:
        parts, left = [], m
        while left > 0:
            parts.append(min(SESSION_MAX_MIN, left))
            left -= parts[-1]
        if len(parts) > 1 and parts[-1] < 15:  # avoid a useless tiny tail
            parts[-2] += parts.pop()
        queues.append(parts)

    order: list[tuple[int, int]] = []
    while any(queues):
        for idx, q in enumerate(queues):
            if q:
                order.append((idx, q.pop(0)))

    days_out: list[list[dict]] = []
    today: list[dict] = []
    used = 0
    for idx, mins in order:
        while mins > 0:
            if used >= per_day:
                days_out.append(today)
                today, used = [], 0
            take = min(mins, per_day - used)
            if today and today[-1]["idx"] == idx:  # merge back-to-back sittings of one topic
                today[-1]["minutes"] += take
            else:
                today.append({"idx": idx, "minutes": take})
            used += take
            mins -= take
    if today:
        days_out.append(today)

    return [
        {"day": n + 1, "total_minutes": sum(s["minutes"] for s in sessions),
         "sessions": [{"item": items[s["idx"]], "minutes": s["minutes"]} for s in sessions]}
        for n, sessions in enumerate(days_out[:days])
    ]


def build_revision_plan(db: Session, user: User, days_left: int, hours_per_day: float, trigger: str = "manual") -> dict:
    """Step 7. Rank topics, allocate time, build the schedule, enrich it with
    LLM-written focus/tasks, and store it as the newest plan."""
    report = compute_gap_report(db, user)
    if not report["topics"]:
        raise HTTPException(400, "No topics yet. Upload a syllabus first.")

    per_day = max(int(round(hours_per_day * 60)), 10)
    total_min = per_day * days_left

    need = sorted((t for t in report["topics"] if t["status"] != "Strong"), key=lambda t: -t["priority_score"])
    mastered = [t["topic"] for t in report["topics"] if t["status"] == "Strong"]
    chosen, minutes = allocate_minutes(need, total_min)
    not_scheduled = [t["topic"] for t in need[len(chosen):]]

    # Where to read: the best 2 distinct sources for each scheduled topic (pure retrieval).
    def sources(t: dict) -> list[str]:
        seen: list[str] = []
        for b in rag_engine.retrieve(user.id, t["topic"], DOC_MATERIAL, top_k=3):
            if b.citation not in seen:
                seen.append(b.citation)
        return seen[:2]

    read_from = _pool_map(sources, chosen)
    enrich_input = [
        {"topic_id": t["topic_id"], "topic": t["topic"], "status": t["status"], "reason": t["reason"], "read_from": r}
        for t, r in zip(chosen, read_from)
    ]
    try:
        enrich = rag_engine.generate_plan_enrichment(enrich_input) if enrich_input else None
    except Exception:  # advice is a nice-to-have; never fail the plan because of it
        enrich = None

    days = schedule_sessions(chosen, minutes, days_left, per_day)
    src = {t["topic_id"]: r for t, r in zip(chosen, read_from)}
    for d in days:
        for s in d["sessions"]:
            t = s.pop("item")
            extra = (enrich.topics.get(str(t["topic_id"])) if enrich else None)
            s.update(
                topic_id=t["topic_id"], topic=t["topic"], status=t["status"], accuracy_pct=t["accuracy_pct"],
                priority_score=t["priority_score"], read_from=src[t["topic_id"]],
                focus=(extra.focus if extra and extra.focus else "Work through the weak points"),
                tasks=(extra.tasks if extra and extra.tasks else ["Re-read the source pages.", "Redo missed questions."]),
            )

    plan = {
        "days": days,
        "topics": [{"topic_id": t["topic_id"], "topic": t["topic"], "status": t["status"], "minutes": m}
                   for t, m in zip(chosen, minutes)],
        "mastered": mastered,
        "not_scheduled": not_scheduled,
        "total_minutes": total_min,
        "advice": (enrich.advice if enrich and enrich.advice else ""),
        "message": "" if chosen else "Every topic is Strong. Nothing to revise - keep practising with past papers.",
    }
    row = RevisionPlan(user_id=user.id, days_left=days_left, hours_per_day=hours_per_day, trigger=trigger, plan=plan)
    db.add(row)
    db.commit()
    return plan_payload(row)


# ====================================================================== dashboard
def progress_summary(db: Session, user: User) -> dict:
    """Score history for the dashboard: one row per submitted attempt, with the
    overall score and one column per topic (ready for a line chart)."""
    attempts = db.scalars(
        select(QuizAttempt).where(QuizAttempt.user_id == user.id, QuizAttempt.status == "submitted")
        .order_by(QuizAttempt.id)
    ).all()
    topics = {t.id: t.name for t in db.scalars(select(Topic).where(Topic.user_id == user.id))}
    results: dict[int, dict[str, float]] = {}
    for r in db.scalars(select(TopicResult).where(TopicResult.user_id == user.id)):
        results.setdefault(r.attempt_id, {})[topics.get(r.topic_id, "?")] = round(r.accuracy * 100, 1)

    rows = [
        {"attempt_id": a.id, "label": f"Attempt {i + 1}", "date": a.submitted_at.isoformat() if a.submitted_at else "",
         "overall": a.score_pct, "topics": results.get(a.id, {})}
        for i, a in enumerate(attempts)
    ]
    first = rows[0]["overall"] if rows else None
    last = rows[-1]["overall"] if rows else None
    return {
        "attempts": rows,
        "topic_names": sorted({n for r in rows for n in r["topics"]}),
        "summary": {
            "attempts": len(rows), "first_score": first, "latest_score": last,
            "improvement": round(last - first, 1) if len(rows) > 1 else None,
        },
    }
