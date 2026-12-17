"""Disambiguate canonical user IDs before legacy authentication-subject aliases."""

from sqlalchemy import select
from ..persistence.orm import User


def lookup_user(session, owner, *, lock=False):
    user = session.get(User, owner, with_for_update=lock)
    if user is None:
        statement = select(User).where(User.auth_subject == owner)
        user = session.scalar(statement.with_for_update() if lock else statement)
    return user if user is not None and user.deleted_at is None else None
