"""
models.py - Pydantic schemas.

Two groups:
1. API schemas   : what the frontend sends / receives.
2. LLM schemas   : the JSON shape we demand from the language model. Every LLM
                   reply is validated against these, so a malformed reply is
                   caught (and retried) instead of crashing the app.
"""
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


# ------------------------------------------------------------------ API schemas
class LoginRequest(BaseModel):
    email: str
    password: str


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(default="Student", max_length=120)


class QuizGenerateRequest(BaseModel):
    topic_ids: list[int] | None = None          # None => auto-pick the top topics
    questions_per_topic: int = Field(default=2, ge=1, le=3)


class AnswerIn(BaseModel):
    question_id: int
    answer: str = ""


class SubmitRequest(BaseModel):
    answers: list[AnswerIn]


class PlanRequest(BaseModel):
    days_left: int = Field(ge=1, le=120)
    hours_per_day: float = Field(gt=0, le=16)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    topic_id: int | None = None
    history: list[ChatMessage] = Field(default_factory=list)


# ------------------------------------------------------------------ LLM schemas
class SubtopicNode(BaseModel):
    name: str


class TopicNode(BaseModel):
    name: str
    subtopics: list[SubtopicNode] = Field(default_factory=list)


class TopicTree(BaseModel):
    """Result of syllabus extraction."""
    topics: list[TopicNode]


class QuestionList(BaseModel):
    """Result of extracting individual questions from a past paper."""
    questions: list[str]


class QuestionDraft(BaseModel):
    """One quiz question as returned by the LLM (before it is saved)."""
    type: Literal["mcq", "short"] = "mcq"
    question: str
    options: list[str] | None = None
    correct_answer: str
    explanation: str = ""
    source_index: int = 0  # which retrieved source block the question came from

    @model_validator(mode="after")
    def _check_mcq(self):
        """MCQs need 2+ options and the answer must be one of them.
        The model sometimes answers with a letter ("B"); we map it to the text."""
        if self.type == "mcq":
            if not self.options or len(self.options) < 2:
                raise ValueError("MCQ needs at least 2 options")
            ans = self.correct_answer.strip()
            if len(ans) == 1 and ans.upper() in "ABCDEF":
                idx = "ABCDEF".index(ans.upper())
                if idx < len(self.options):
                    self.correct_answer = self.options[idx]
            if self.correct_answer not in self.options:
                raise ValueError("correct_answer is not one of the options")
        return self


class QuizDraft(BaseModel):
    questions: list[QuestionDraft]


class GradeResult(BaseModel):
    """Result of grading one short answer."""
    score: float
    feedback: str

    @field_validator("score")
    @classmethod
    def _snap(cls, v: float) -> float:
        """Force the score to one of 0, 0.5, 1 so accuracy math stays predictable."""
        return 1.0 if v >= 0.75 else 0.5 if v >= 0.25 else 0.0


class DiagnosisResult(BaseModel):
    reason: str


class SessionEnrichment(BaseModel):
    focus: str = ""
    tasks: list[str] = Field(default_factory=list)


class PlanEnrichment(BaseModel):
    """LLM-written advice for each study session, keyed by topic id (as string)."""
    topics: dict[str, SessionEnrichment] = Field(default_factory=dict)
    advice: str = ""
