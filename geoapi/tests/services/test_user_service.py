from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import text

from geoapi.models import User
from geoapi.services.users import UserService, RefreshTokenExpired
from geoapi.utils.external_apis import TapisUtils


def test_is_admin_or_creator(
    user1, user2, projects_fixture, projects_fixture2, db_session
):
    assert UserService.canAccess(db_session, user1, projects_fixture.id)
    assert UserService.is_admin_or_creator(db_session, user1, projects_fixture.id)
    assert not UserService.canAccess(db_session, user2, projects_fixture.id)
    assert not UserService.is_admin_or_creator(db_session, user2, projects_fixture.id)


def test_is_admin_or_creator2(
    user1, user2, projects_fixture, projects_fixture2, db_session
):
    assert UserService.canAccess(db_session, user1, projects_fixture2.id)
    assert UserService.is_admin_or_creator(db_session, user1, projects_fixture2.id)
    assert UserService.canAccess(db_session, user2, projects_fixture2.id)
    assert not UserService.is_admin_or_creator(db_session, user2, projects_fixture2.id)


def _set_tokens(db_session, user, refresh_token_expires_at=None):
    now = datetime.now(timezone.utc)
    user.auth.access_token_expires_at = now - timedelta(hours=1)
    user.auth.refresh_token = "refresh_token"
    user.auth.refresh_token_expires_at = refresh_token_expires_at or (
        now + timedelta(days=365)
    )
    db_session.commit()


def test_touch_activity_sets_and_throttles(user1, db_session):
    assert user1.last_active_at is None
    UserService.touch_activity(db_session, user1)
    first = user1.last_active_at
    assert first is not None

    # within the interval: not rewritten
    UserService.touch_activity(db_session, user1)
    assert user1.last_active_at == first

    # older than the interval: rewritten
    user1.last_active_at = first - timedelta(hours=2)
    db_session.commit()
    UserService.touch_activity(db_session, user1)
    assert user1.last_active_at > first - timedelta(hours=2)


def test_clear_refresh_token(user1, db_session):
    _set_tokens(db_session, user1)
    access_token = user1.auth.access_token
    UserService.clear_refresh_token(db_session, user1)
    db_session.refresh(user1.auth)
    assert user1.auth.refresh_token is None
    assert user1.auth.refresh_token_expires_at is None
    assert not user1.has_unexpired_refresh_token()
    assert user1.auth.access_token == access_token


def _mark_all_users_active(db_session):
    db_session.query(User).update({User.last_active_at: datetime.now(timezone.utc)})
    db_session.commit()


def test_clear_idle_users_tokens(user1, user2, db_session):
    now = datetime.now(timezone.utc)
    _mark_all_users_active(db_session)
    _set_tokens(db_session, user1)
    _set_tokens(db_session, user2)
    user1.last_active_at = now - timedelta(days=8)
    user2.last_active_at = now - timedelta(days=6)
    db_session.commit()

    assert UserService.clear_idle_users_tokens(db_session, idle_days=7) == 1

    db_session.refresh(user1.auth)
    db_session.refresh(user2.auth)
    assert user1.auth.access_token is None
    assert user1.auth.refresh_token is None
    assert user2.auth.access_token is not None
    assert user2.auth.refresh_token == "refresh_token"

    # already cleared users are not counted again
    assert UserService.clear_idle_users_tokens(db_session, idle_days=7) == 0


def test_clear_idle_users_tokens_includes_users_without_activity(user1, db_session):
    _mark_all_users_active(db_session)
    _set_tokens(db_session, user1)
    user1.last_active_at = None
    db_session.commit()
    assert user1.last_active_at is None
    assert UserService.clear_idle_users_tokens(db_session, idle_days=7) == 1
    db_session.refresh(user1.auth)
    assert user1.auth.refresh_token is None


def test_refresh_access_token_does_not_record_activity(
    user1, db_session, requests_mock, tapis_url
):
    _set_tokens(db_session, user1)
    now = datetime.now(timezone.utc)
    requests_mock.put(
        f"{tapis_url}/v3/tokens",
        json={
            "result": {
                "access_token": {
                    "access_token": user1.auth.access_token,
                    "expires_at": (now + timedelta(hours=4)).isoformat(),
                },
                "refresh_token": {
                    "refresh_token": "new_refresh_token",
                    "expires_at": (now + timedelta(days=365)).isoformat(),
                },
            }
        },
    )
    with patch("geoapi.utils.jwt_utils.send_refreshed_token_websocket"):
        UserService.refresh_access_token(db_session, user1)

    assert user1.auth.refresh_token == "new_refresh_token"
    assert user1.last_active_at is None


def test_refresh_access_token_when_tokens_cleared_under_lock(user1, db_session):
    _set_tokens(db_session, user1)
    # cleared by another process; the in-memory user still holds the old tokens
    db_session.execute(
        text("UPDATE auth SET refresh_token = NULL WHERE user_id = :id"),
        {"id": user1.id},
    )
    db_session.commit()
    assert user1.has_unexpired_refresh_token()

    with pytest.raises(RefreshTokenExpired):
        UserService.refresh_access_token(db_session, user1)


def test_ensure_valid_token_after_refresh_token_cleared(user1, db_session, caplog):
    user1.auth.refresh_token = "refresh_token"
    user1.auth.refresh_token_expires_at = datetime.now(timezone.utc) + timedelta(
        days=365
    )
    db_session.commit()
    # cleared by logout in another process; the in-memory user still holds it
    db_session.execute(
        text("UPDATE auth SET refresh_token = NULL WHERE user_id = :id"),
        {"id": user1.id},
    )
    db_session.commit()

    tapis = TapisUtils(db_session, user1)
    # a large buffer makes the still-valid access token look due for refresh
    tapis._ensure_valid_token(buffer=60 * 60 * 24 * 365)

    assert "Something went wrong" not in caplog.text
    assert "as stored tokens were cleared" in caplog.text
