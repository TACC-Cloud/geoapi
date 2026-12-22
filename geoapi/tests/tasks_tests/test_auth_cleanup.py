from datetime import datetime, timedelta, timezone

from geoapi.models import User
from geoapi.tasks.auth_cleanup import clear_idle_users_tokens


def test_clear_idle_users_tokens_task(user1, user2, db_session):
    now = datetime.now(timezone.utc)
    db_session.query(User).update({User.last_active_at: now})
    user1.last_active_at = now - timedelta(days=30)
    db_session.commit()

    assert clear_idle_users_tokens() == 1

    db_session.refresh(user1.auth)
    db_session.refresh(user2.auth)
    assert user1.auth.access_token is None
    assert user2.auth.access_token is not None
