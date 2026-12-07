"""Unit tests for pure logic: chunking, classification, scheduling."""
from backend.diagnostic import allocate_minutes, classify_topic_gap, schedule_sessions
from backend.ingestion import build_chunks, is_heading, split_text


def test_split_text_overlaps_and_keeps_words_whole():
    text = " ".join(f"word{i}" for i in range(400))
    parts = split_text(text, size=600, overlap=100)
    assert len(parts) > 2
    assert all(len(p) <= 600 for p in parts)
    # every part starts and ends on a whole word
    assert all(p.split()[0].startswith("word") and p.split()[-1].startswith("word") for p in parts)
    # consecutive parts share text (the overlap)
    assert parts[1].split()[0] in parts[0].split()


def test_headings_detected():
    assert is_heading("2.1 Entropy")
    assert is_heading("THERMODYNAMICS")
    assert is_heading("Heat Engines")
    assert not is_heading("This is a normal sentence that ends with a full stop.")


def test_chunks_carry_page_and_heading():
    pages = [(1, "Entropy\nEntropy measures disorder in a closed physical system and always grows."),
             (2, "More text about entropy continuing on the next page of the notes here.")]
    chunks = build_chunks(pages, "n.txt", "study_material")
    assert chunks[0]["metadata"]["page"] == 1
    assert chunks[0]["metadata"]["section_heading"] == "Entropy"
    assert chunks[-1]["metadata"]["page"] == 2
    assert chunks[-1]["metadata"]["section_heading"] == "Entropy"  # carried over


def test_classification_thresholds():
    assert classify_topic_gap(1, 4, 0)["status"] == "Weak"        # 25%
    assert classify_topic_gap(2, 4, 0)["status"] == "Medium"      # 50%
    assert classify_topic_gap(3, 4, 0)["status"] == "Medium"      # 75%
    assert classify_topic_gap(4, 5, 0)["status"] == "Strong"      # 80%
    assert classify_topic_gap(0, 0, 3, 3)["status"] == "Weak"     # unattempted + in past papers
    assert classify_topic_gap(0, 0, 0, 3)["status"] == "Untested"


def test_priority_prefers_weak_high_weightage():
    weak_hot = classify_topic_gap(0, 2, 5, 5)["priority_score"]
    weak_cold = classify_topic_gap(0, 2, 0, 5)["priority_score"]
    medium_hot = classify_topic_gap(1.5, 2, 5, 5)["priority_score"]
    assert weak_hot > weak_cold > 0          # weightage 0 does not zero out a failing topic
    assert weak_hot > medium_hot


def test_allocation_matches_budget_and_drops_low_priority():
    items = [{"priority_score": p} for p in (2.0, 1.0, 0.5)]
    chosen, mins = allocate_minutes(items, 300)
    assert len(chosen) == 3 and sum(mins) == 300 and mins[0] > mins[2]
    chosen, mins = allocate_minutes(items, 45)       # only two 20-min blocks fit
    assert len(chosen) == 2 and sum(mins) == 45


def test_schedule_fills_days_without_overflow():
    items = [{"priority_score": 2.0}, {"priority_score": 1.0}]
    chosen, mins = allocate_minutes(items, 240)
    days = schedule_sessions(chosen, mins, days=4, per_day=60)
    assert len(days) == 4
    assert all(d["total_minutes"] <= 60 for d in days)
    assert sum(d["total_minutes"] for d in days) == 240
