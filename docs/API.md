# API reference

Base URL `/api`. JSON in, JSON out. Interactive docs: `/docs` (Swagger UI).
All routes except login, register and health need `Authorization: Bearer <token>`.

| Method | Path | Body / params | Returns |
| --- | --- | --- | --- |
| GET | `/health` | none | `{status, ai_provider}` |
| POST | `/auth/login` | `{email, password}` | `{token, user}` |
| POST | `/auth/register` | `{email, password (6+), name}` | `{token, user}` |
| GET | `/auth/me` | none | `{id, email, name}` |
| POST | `/auth/logout` | none | `{ok}` |
| POST | `/documents` | multipart: `file` (.pdf/.txt), `doc_type` = `syllabus` / `study_material` / `past_paper` | document |
| GET | `/documents` | none | list of documents |
| DELETE | `/documents/{id}` | none | `{ok}` (also removes its vectors) |
| POST | `/topics/build?rebuild=false` | none | summary + topic tree. `rebuild=true` re-extracts topics and **resets quizzes and plans** |
| GET | `/topics` | none | topic tree with `past_paper_frequency` |
| POST | `/quiz/generate` | `{topic_ids?: [int], questions_per_topic: 1-3}` | attempt with questions (no answers) and `skipped_topics` |
| GET | `/quiz` | none | list of attempts |
| GET | `/quiz/{id}` | none | attempt (answers shown only after submit) |
| POST | `/quiz/{id}/submit` | `{answers: [{question_id, answer}]}` | graded attempt, `topic_results`, `plan_updated` |
| GET | `/gap-report` | none | `{topics[], summary, has_results}` sorted weakest first |
| POST | `/plan` | `{days_left: 1-120, hours_per_day: >0, <=16}` | plan |
| GET | `/plan` | none | newest plan or `null` |
| GET | `/progress` | none | attempts with overall and per-topic scores |
| POST | `/chat` | `{message, topic_id?, history[]}` | `{answer, sources[]}` |

Errors use `{"detail": "..."}` with 400 (bad input), 401 (not logged in), 404, 409 (quiz already submitted),
413 (file too big), 422 (nothing usable found), 503 (AI service failed).
