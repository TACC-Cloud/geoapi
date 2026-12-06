from sqlalchemy import text

from geoapi.utils.tenants import get_tapis_api_server
from geoapi.settings import settings
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from litestar import Litestar
    from litestar.testing import TestClient


def test_login(test_client: "TestClient[Litestar]"):
    tapis_server = get_tapis_api_server("TEST")
    resp = test_client.get(
        "/auth/login?to=/somewhere",
        headers={"Referer": "http://localhost:4200/"},
    )
    sess = test_client.get_session_data()
    resp_url = (
        f"{resp.url.scheme}://{resp.url.netloc.decode()}{resp.url.raw_path.decode()}"
    )
    assert resp.history[-1].status_code == 302
    assert "auth_state" in sess
    assert "clientBaseUrl" in sess
    assert sess["clientBaseUrl"] == "http://localhost:4200"
    assert sess["to"] == "/somewhere"
    assert (
        f"{tapis_server}/v3/oauth2/authorize?"
        f"client_id={settings.TAPIS_CLIENT_ID}"
        f"&redirect_uri=http://test:8888/auth/callback"
        f"&response_type=code"
    ) in resp_url
    assert f'state={sess["auth_state"]}' in resp_url


def test_callback(test_client_user1: "TestClient[Litestar]", requests_mock, user1):
    current_time = datetime.now(timezone.utc)
    access_token = user1.auth.access_token
    access_token_expires_in = 14400
    access_token_expires_at = (
        current_time + timedelta(seconds=access_token_expires_in)
    ).isoformat()
    refresh_token_expires_at = (
        current_time + timedelta(days=365)
    ).isoformat()  # 1 year from now

    tapis_server = get_tapis_api_server("TEST")
    requests_mock.post(
        f"{tapis_server}/v3/oauth2/tokens",
        json={
            "result": {
                "access_token": {
                    "access_token": access_token,
                    "expires_in": access_token_expires_in,
                    "expires_at": access_token_expires_at,
                },
                "refresh_token": {
                    "refresh_token": "mocked_refresh_token",
                    "expires_at": refresh_token_expires_at,
                },
            }
        },
    )

    test_client_user1.set_session_data(
        {
            "auth_state": "mocked_auth_state",
            "to": "/somewhere",
            "clientBaseUrl": "http://localhost:4200",
        }
    )

    resp = test_client_user1.get(
        "/auth/callback?state=mocked_auth_state&code=mocked_code"
    )
    resp_url = str(resp.url)
    assert resp.history[-1].status_code == 302
    assert resp_url.startswith("http://localhost:4200/somewhere")

    sess = test_client_user1.get_session_data()
    assert "auth_state" not in sess
    assert "to" not in sess
    assert "clientBaseUrl" not in sess


def test_callback_missing_state_or_code(test_client):
    resp = test_client.get("/auth/callback?state=mocked_auth_state")
    assert resp.status_code == 400
    resp2 = test_client.get("/auth/callback?code=mocked_code")
    assert resp2.status_code == 400


def test_callback_invalid_state(test_client):
    test_client.set_session_data({"auth_state": "expected_state"})
    resp = test_client.get("/auth/callback?state=wrong_state&code=mocked_code")
    assert resp.status_code == 400


def test_jwt_request_creates_new_user_with_auth(test_client, user1, db_session):
    # A valid JWT for a user GeoAPI hasn't seen yet (e.g. first MCP call, before any
    # Hazmapper login) must create the user AND their auth row holding the JWT string.
    import jwt

    from geoapi.models import User
    from geoapi.utils.jwt_utils import PRIVATE_KEY_FOR_TESTING

    claims = jwt.decode(user1.jwt, options={"verify_signature": False})
    claims["tapis/username"] = "brand_new_user"
    token = jwt.encode(claims, PRIVATE_KEY_FOR_TESTING, algorithm="RS256")

    resp = test_client.get("/status/", headers={"X-Tapis-Token": token})
    assert resp.status_code == 200

    new_user = (
        db_session.query(User).filter(User.username == "brand_new_user").one_or_none()
    )
    assert new_user is not None
    assert new_user.auth is not None
    assert new_user.auth.access_token == token


def test_callback_records_activity(
    test_client_user1: "TestClient[Litestar]", requests_mock, user1, db_session
):
    current_time = datetime.now(timezone.utc)
    requests_mock.post(
        f"{get_tapis_api_server('TEST')}/v3/oauth2/tokens",
        json={
            "result": {
                "access_token": {
                    "access_token": user1.auth.access_token,
                    "expires_at": (current_time + timedelta(hours=4)).isoformat(),
                },
                "refresh_token": {
                    "refresh_token": "mocked_refresh_token",
                    "expires_at": (current_time + timedelta(days=365)).isoformat(),
                },
            }
        },
    )
    test_client_user1.set_session_data(
        {
            "auth_state": "mocked_auth_state",
            "to": "/somewhere",
            "clientBaseUrl": "http://localhost:4200",
        }
    )
    assert user1.last_active_at is None

    test_client_user1.get("/auth/callback?state=mocked_auth_state&code=mocked_code")

    db_session.refresh(user1)
    assert user1.last_active_at is not None


def test_session_request_records_activity(
    test_client_user1: "TestClient[Litestar]", user1, db_session
):
    assert user1.last_active_at is None
    resp = test_client_user1.get("/projects/")
    assert resp.status_code == 200
    db_session.refresh(user1)
    assert user1.last_active_at is not None


def test_session_requests_record_activity_at_most_hourly(
    test_client_user1: "TestClient[Litestar]", user1, db_session
):
    recent = datetime.now(timezone.utc) - timedelta(minutes=30)
    user1.last_active_at = recent
    db_session.commit()
    test_client_user1.get("/projects/")
    db_session.refresh(user1)
    assert user1.last_active_at == recent

    stale = datetime.now(timezone.utc) - timedelta(hours=2)
    user1.last_active_at = stale
    db_session.commit()
    test_client_user1.get("/projects/")
    db_session.refresh(user1)
    assert user1.last_active_at > stale + timedelta(hours=1)


def test_jwt_request_records_activity(test_client, user1, db_session):
    assert user1.last_active_at is None
    resp = test_client.get("/projects/", headers={"X-Tapis-Token": user1.jwt})
    assert resp.status_code == 200
    db_session.refresh(user1)
    assert user1.last_active_at is not None


def test_webhook_request_does_not_record_activity(test_client, user1, db_session):
    resp = test_client.post(
        "/webhooks/task-update",
        headers={"X-Tapis-Token": user1.jwt},
        json={"task_id": "1", "status": "SUCCESS", "message": "done"},
    )
    assert resp.status_code == 201
    db_session.refresh(user1)
    assert user1.last_active_at is None


def test_logout_clears_stored_refresh_token(
    test_client_user1: "TestClient[Litestar]", user1, db_session
):
    user1.auth.refresh_token = "refresh_token"
    user1.auth.refresh_token_expires_at = datetime.now(timezone.utc) + timedelta(
        days=365
    )
    db_session.commit()

    resp = test_client_user1.get(
        "/auth/logout",
        headers={"Referer": "http://localhost:4200/"},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 307)

    db_session.refresh(user1.auth)
    assert user1.auth.refresh_token is None
    assert user1.auth.refresh_token_expires_at is None
    # kept so running tasks can finish; it expires on its own
    assert user1.auth.access_token is not None
    assert test_client_user1.get_session_data() == {}


def test_get_user_info_without_stored_tokens(
    test_client_user1: "TestClient[Litestar]", user1, db_session, caplog
):
    db_session.execute(
        text("UPDATE auth SET access_token = NULL WHERE user_id = :id"),
        {"id": user1.id},
    )
    db_session.commit()

    resp = test_client_user1.get("/auth/user")

    assert resp.status_code == 401
    assert "No usable stored token" in caplog.text
    assert "Error ensuring valid token" not in caplog.text
