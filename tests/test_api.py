"""End-to-end test of the whole product through the HTTP API (offline AI mode)."""
from pathlib import Path

SAMPLES = Path(__file__).resolve().parent.parent / "sample_data"


def upload(client, auth, name, doc_type):
    return client.post(
        "/api/documents", headers=auth, data={"doc_type": doc_type},
        files={"file": (name, (SAMPLES / name).read_bytes(), "text/plain")},
    )


def test_auth_required_and_login_errors(client):
    assert client.get("/api/documents").status_code == 401
    bad = client.post("/api/auth/login", json={"email": "student@demo.com", "password": "nope"})
    assert bad.status_code == 401


def test_register_and_isolation(client):
    r = client.post("/api/auth/register", json={"email": "new@x.com", "password": "secret1", "name": "N"})
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/documents", headers=h).json() == []   # a new user sees none of the demo data
    assert client.post("/api/auth/register", json={"email": "new@x.com", "password": "secret1"}).status_code == 409


def test_upload_validation(client, auth):
    r = client.post("/api/documents", headers=auth, data={"doc_type": "syllabus"},
                    files={"file": ("a.exe", b"abc", "application/octet-stream")})
    assert r.status_code == 400
    r = client.post("/api/documents", headers=auth, data={"doc_type": "bogus"},
                    files={"file": ("a.txt", b"abc def ghi", "text/plain")})
    assert r.status_code == 400


def test_full_flow(client, auth):
    # 1. upload the three document types
    for name, dtype in [("physics_syllabus.txt", "syllabus"), ("physics_notes.txt", "study_material"),
                        ("physics_past_paper_2024.txt", "past_paper")]:
        assert upload(client, auth, name, dtype).status_code == 200
    assert len(client.get("/api/documents", headers=auth).json()) == 3

    # 2. topic map + weightage
    r = client.post("/api/topics/build", headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["questions_found"] == 10 and body["questions_matched"] == 10
    tree = body["tree"]
    assert [t["name"] for t in tree] == ["Thermodynamics", "Kinematics", "Optics"]
    thermo = next(t for t in tree if t["name"] == "Thermodynamics")
    assert thermo["past_paper_frequency"] >= 4        # most past questions are about thermodynamics

    # 3. quiz: questions are cited and answers are hidden
    quiz = client.post("/api/quiz/generate", headers=auth, json={"questions_per_topic": 2}).json()
    qs = quiz["questions"]
    assert len(qs) >= 10
    assert all(q["citation"].startswith("physics_notes.txt, Page") for q in qs)
    assert all("correct_answer" not in q for q in qs)

    # 4. answer everything: read the truth straight from the DB so we can force a known outcome
    from backend.database import QuizQuestion, SessionLocal
    with SessionLocal() as db:
        truth = {q.id: q for q in db.query(QuizQuestion).filter_by(attempt_id=quiz["attempt_id"])}
    answers = []
    for q in qs:
        t = truth[q["id"]]
        topic_is_thermo = q["topic"] in {"First Law of Thermodynamics", "Second Law and Entropy", "Heat Engines"}
        if q["type"] == "mcq":
            wrong = next(o for o in t.options if o != t.correct_answer)
            answers.append({"question_id": q["id"], "answer": t.correct_answer if topic_is_thermo else wrong})
        else:
            answers.append({"question_id": q["id"], "answer": t.correct_answer if topic_is_thermo else "no idea"})
    res = client.post(f"/api/quiz/{quiz['attempt_id']}/submit", headers=auth, json={"answers": answers}).json()
    assert res["status"] == "submitted" and 0 < res["score_pct"] < 100
    assert all("explanation" in q and "feedback" in q for q in res["questions"])
    assert client.post(f"/api/quiz/{quiz['attempt_id']}/submit", headers=auth, json={"answers": []}).status_code == 409

    # 5. gap report
    gap = client.get("/api/gap-report", headers=auth).json()
    status = {t["topic"]: t["status"] for t in gap["topics"]}
    assert status["First Law of Thermodynamics"] == "Strong"
    assert status["Projectile Motion"] == "Weak"
    assert gap["topics"][0]["status"] == "Weak"        # weakest topics are listed first

    # 6. plan: fits the budget and excludes the Strong topics
    plan = client.post("/api/plan", headers=auth, json={"days_left": 5, "hours_per_day": 2}).json()
    assert sum(d["total_minutes"] for d in plan["days"]) == 5 * 120
    scheduled = {s["topic"] for d in plan["days"] for s in d["sessions"]}
    assert "First Law of Thermodynamics" not in scheduled and "Projectile Motion" in scheduled
    first_plan_id = plan["id"]

    # 7. adaptive loop: a second, perfect attempt must refresh the plan and shrink it
    quiz2 = client.post("/api/quiz/generate", headers=auth, json={"questions_per_topic": 2}).json()
    with SessionLocal() as db:
        truth2 = {q.id: q for q in db.query(QuizQuestion).filter_by(attempt_id=quiz2["attempt_id"])}
    answers2 = [{"question_id": q["id"], "answer": truth2[q["id"]].correct_answer} for q in quiz2["questions"]]
    res2 = client.post(f"/api/quiz/{quiz2['attempt_id']}/submit", headers=auth, json={"answers": answers2}).json()
    assert res2["plan_updated"] is True and res2["score_pct"] > res["score_pct"]
    new_plan = client.get("/api/plan", headers=auth).json()
    assert new_plan["id"] != first_plan_id and new_plan["trigger"] == "auto_after_quiz"

    # 8. dashboard shows the improvement
    prog = client.get("/api/progress", headers=auth).json()
    assert prog["summary"]["attempts"] == 2 and prog["summary"]["improvement"] > 0

    # 9. grounded chat returns sources; an unrelated user has no material -> "not covered"
    chat = client.post("/api/chat", headers=auth, json={"message": "What is entropy?"}).json()
    assert chat["sources"] and "entropy" in chat["answer"].lower()
    other = client.post("/api/auth/register", json={"email": "empty@x.com", "password": "secret1"}).json()
    empty = client.post("/api/chat", headers={"Authorization": f"Bearer {other['token']}"}, json={"message": "What is entropy?"}).json()
    assert empty["answer"] == "Your uploaded material does not cover this." and empty["sources"] == []
