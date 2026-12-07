"""
seed_demo.py - Create the demo login and (optionally) load sample study files.

Run from the project root:
    python -m backend.seed_demo                 # demo user only
    python -m backend.seed_demo --with-sample   # + upload sample files and build the topic map

Demo credentials: student@demo.com / demo123
"""
import argparse
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import hash_password
from .config import BASE_DIR, DOC_MATERIAL, DOC_PAST_PAPER, DOC_SYLLABUS
from .database import Document, SessionLocal, User, init_db

DEMO_EMAIL = "student@demo.com"
DEMO_PASSWORD = "demo123"

SAMPLE_FILES = [
    ("physics_syllabus.txt", DOC_SYLLABUS),
    ("physics_notes.txt", DOC_MATERIAL),
    ("physics_past_paper_2024.txt", DOC_PAST_PAPER),
]


def ensure_demo_user(db: Session) -> User:
    """Create the demo account if it does not exist yet (idempotent)."""
    user = db.scalars(select(User).where(User.email == DEMO_EMAIL)).first()
    if user is None:
        user = User(email=DEMO_EMAIL, name="Demo Student", password_hash=hash_password(DEMO_PASSWORD))
        db.add(user)
        db.commit()
    return user


def seed_sample_data(db: Session, user: User) -> None:
    """Upload the bundled sample files (skipping ones already uploaded) and build the topic map."""
    # Imported here: these modules pull in the vector store, which we only need now.
    from .ingestion import ingest_document
    from .topic_map import build_topic_map

    existing = {d.filename for d in db.scalars(select(Document).where(Document.user_id == user.id))}
    for name, doc_type in SAMPLE_FILES:
        if name in existing:
            continue
        path = Path(BASE_DIR / "sample_data" / name)
        ingest_document(db, user, name, doc_type, path.read_bytes())
        print(f"  uploaded {name} as {doc_type}")
    print("  building topic map:", build_topic_map(db, user))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--with-sample", action="store_true", help="also load the sample physics files")
    args = parser.parse_args()

    init_db()
    with SessionLocal() as db:
        user = ensure_demo_user(db)
        print(f"Demo user ready: {DEMO_EMAIL} / {DEMO_PASSWORD}")
        if args.with_sample:
            seed_sample_data(db, user)


if __name__ == "__main__":
    main()
