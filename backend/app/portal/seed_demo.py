"""Create demo accounts and one project (safe to run again).

    python -m app.portal.seed_demo

All accounts use the password in DEMO_USER_PASSWORD (environment or
backend/.env). Rows that already exist are left as they are.
"""
from __future__ import annotations

import asyncio
import os
import sys
import uuid

from dotenv import dotenv_values
from sqlalchemy import select

from app.auth import bootstrap
from app.auth.security import hash_password
from app.core.config import settings
from app.db.lifespan import shutdown_database, startup_database
from app.db.models import FacultyScope, Project, Team, TeamMember, User
from app.db.session import get_sessionmaker

DEPARTMENT = "Computer Science"
PEOPLE = {
    "admin@example.com": ("admin", "Demo Admin"),
    "faculty@example.com": ("faculty", "Dr. Demo Faculty"),
    "student@example.com": ("student", "Demo Student"),
    "teammate@example.com": ("student", "Demo Teammate"),
}


async def seed(password: str) -> None:
    async with get_sessionmaker()() as session:
        has_admin = await session.scalar(select(User.id).where(User.role == "admin").limit(1))
    if has_admin is None:
        email = "admin@example.com"
        await bootstrap.claim(email, PEOPLE[email][1], await bootstrap.issue_token(), password)

    async with get_sessionmaker()() as session, session.begin():
        ids = {}
        for email, (role, name) in PEOPLE.items():
            ids[email] = await session.scalar(select(User.id).where(User.email == email))
            if ids[email] is None and role != "admin":
                ids[email] = uuid.uuid4()
                session.add(User(id=ids[email], email=email, role=role, display_name=name,
                                 password_hash=hash_password(password), is_active=True))
        await session.flush()

        faculty, student, mate = (ids[f"{who}@example.com"] for who in ("faculty", "student", "teammate"))
        if await session.scalar(select(FacultyScope.id).where(FacultyScope.faculty_id == faculty).limit(1)) is None:
            session.add(FacultyScope(id=uuid.uuid4(), faculty_id=faculty, department=DEPARTMENT))
        if await session.scalar(select(TeamMember.team_id).where(TeamMember.user_id == student)) is None:
            team = Team(id=uuid.uuid4(), name="Demo Team", created_by=student, is_active=True)
            session.add(team)
            await session.flush()
            session.add(TeamMember(team_id=team.id, user_id=student))
            if await session.scalar(select(TeamMember.team_id).where(TeamMember.user_id == mate)) is None:
                session.add(TeamMember(team_id=team.id, user_id=mate))
            session.add(Project(id=uuid.uuid4(), team_id=team.id, title="Demo Capstone Project",
                                status="draft", current_stage="R0", department=DEPARTMENT))


async def main() -> None:
    if settings.app_env == "production":
        sys.exit("Demo accounts are not created when APP_ENV=production.")
    password = os.environ.get("DEMO_USER_PASSWORD") or dotenv_values(".env").get("DEMO_USER_PASSWORD")
    if not password or len(password) < 10:
        sys.exit("Set DEMO_USER_PASSWORD (10 or more characters) in backend/.env first.")
    await startup_database()
    try:
        await seed(password)
    finally:
        await shutdown_database()
    print("Demo accounts ready (password: DEMO_USER_PASSWORD in backend/.env):")
    for email, (role, _) in PEOPLE.items():
        print(f"  {role:8} {email}")


if __name__ == "__main__":
    asyncio.run(main())
