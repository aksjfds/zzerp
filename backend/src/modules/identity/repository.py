from datetime import datetime

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from modules.identity.persistence import User, UserSession


def find_user_for_login(session: Session, username: str) -> User | None:
    return (
        session.query(User)
        .filter(User.username == username, User.enabled.is_(True), User.deleted_at.is_(None))
        .with_for_update()
        .one_or_none()
    )


def delete_user_sessions(session: Session, user_id: int) -> None:
    session.query(UserSession).filter(UserSession.user_id == user_id).delete()


def delete_expired_sessions(session: Session, now: datetime) -> None:
    session.query(UserSession).filter(UserSession.idle_expires_at <= now).delete()


def delete_session(session: Session, session_id: int) -> None:
    session.execute(delete(UserSession).where(UserSession.id == session_id))


def find_session_user(session: Session, token_hash: str) -> tuple[UserSession, User] | None:
    return (
        session.query(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .filter(UserSession.token_hash == token_hash)
        .one_or_none()
    )


def extend_session_idle_deadline(
    session: Session, session_id: int, *, now: datetime, deadline: datetime, renewal_cutoff: datetime,
) -> None:
    session.execute(
        update(UserSession)
        .where(
            UserSession.id == session_id,
            UserSession.idle_expires_at > now,
            UserSession.idle_expires_at <= renewal_cutoff,
        )
        .values(idle_expires_at=deadline)
        .execution_options(synchronize_session=False)
    )
