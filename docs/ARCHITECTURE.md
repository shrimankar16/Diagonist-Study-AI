# Architecture

## Data flow

```
Upload ──► ingestion.py ──► chunks (600 chars, 100 overlap, page + heading metadata)
                               │ embed
                               ▼
                         ChromaDB  (one collection per user)
                               ▲
   Stage A  RETRIEVE ──────────┘   rag_engine.retrieve(user, topic, doc_type)   no LLM
                │ top 3-5 blocks + metadata
                ▼
   Stage B  GENERATE   rag_engine.generate_*()   prompt contains ONLY those blocks
                │
                ▼
   Quiz ─► Grade ─► TopicResult (+ diagnosis) ─► Gap report ─► Revision plan ─► (new quiz) ─┐
                                                                  ▲_______________________│
```

## The RAG separation

| | Stage A: Retrieval | Stage B: Generation |
| --- | --- | --- |
| Code | `retrieve()`, `index_chunks()` | `generate_quiz_questions()`, `evaluate_short_answer()`, `generate_diagnosis()`, `answer_topic_question()`, `generate_plan_enrichment()` |
| Uses an LLM | No (embeddings + vector search) | Yes |
| Filters | `user_id` (collection) and `doc_type` | None; it only sees what Stage A returned |
| Guard rails | Per-user collection | Grounding rules in every prompt; JSON validated by Pydantic; one retry on bad JSON; citations built from metadata; no LLM call at all when retrieval is empty |

If retrieval returns nothing, chat answers "Your uploaded material does not cover this." without calling the model,
and quiz generation skips the topic and tells the student why.

## Data model (SQLite)

`users`, `auth_tokens`, `documents`, `topics` (self-referencing tree + `past_paper_frequency`), `quiz_attempts`,
`quiz_questions` (with `citation` and `source_text`), `quiz_answers`, `topic_results` (score + diagnosis per topic per attempt),
`revision_plans` (every plan is kept; the newest is active).

The gap report reads each topic's **latest** `topic_results` row. `topic_results` history feeds the dashboard.

## Gap classification and priority

```
accuracy  = points earned / questions asked        (short answers can earn 0.5)
Weak      accuracy < 50%     Medium  50-79%      Strong  >= 80%
weightage = 1 + frequency / max_frequency          (1.0 to 2.0)
priority  = (1 - accuracy) * weightage
```

Unattempted topic: Weak if `frequency > 0`, else Untested (ranked as if accuracy were 50%).

## Revision plan algorithm

1. Take all non-Strong topics, sorted by priority.
2. Budget = `days * hours * 60` minutes. Drop the lowest-priority topics until each remaining topic can get at least 20 minutes.
3. Give each topic 20 minutes, share the rest in proportion to priority, send the rounding remainder to the top topic.
   The total always equals the budget.
4. Cut each topic into sittings of at most 60 minutes, interleave topics round-robin, fill day by day.
5. One LLM call writes a focus line and tasks for each topic (from the diagnosis and the best two source pages).
   If it fails, plain default tasks are used. The schedule never depends on it.
6. After every submitted quiz, if a plan exists it is rebuilt with the same days and hours. Mastered topics drop out.

## Auth

Login returns a random opaque token stored in `auth_tokens` (7-day expiry by default). Logout deletes it.
Passwords: PBKDF2-HMAC-SHA256, random salt, 200,000 iterations. Every query is filtered by the authenticated user's id.

## Swapping the AI vendor

Only `backend/providers.py` talks to a vendor. Add a class with `embed()` and `generate_text()` and return it from
`get_provider()`. Nothing else changes.
