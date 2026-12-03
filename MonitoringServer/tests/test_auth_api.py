from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, get_db
from main import app
from models.branch import Branch
from models.user import User


TEST_JWT_SECRET = "test-only-secret-key-for-isolated-authentication-tests-32-bytes"
TEST_JWT_ALGORITHM = "HS256"
TEST_JWT_EXPIRES_MINUTES = 15
TEST_PASSWORD = "correct-password-123"


@pytest.fixture
def api() -> Generator[
    tuple[TestClient, sessionmaker[Session], Engine],
    None,
    None,
]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    event.listen(
        engine,
        "connect",
        lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"),
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db() -> Generator[Session, None, None]:
        db = test_session()
        try:
            yield db
        finally:
            db.close()

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, test_session, engine
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def jwt_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("JWT_ALGORITHM", TEST_JWT_ALGORITHM)
    monkeypatch.setenv(
        "JWT_ACCESS_TOKEN_EXPIRE_MINUTES",
        str(TEST_JWT_EXPIRES_MINUTES),
    )


def create_branch(db_factory: sessionmaker[Session]) -> int:
    with db_factory() as db:
        branch = Branch(
            branch_code="AUTH-BRANCH",
            branch_name="Authentication Branch",
            city="Test City",
        )
        db.add(branch)
        db.commit()
        return branch.branch_id


def create_user(
    db_factory: sessionmaker[Session],
    *,
    email: str,
    role: str,
    is_active: bool = True,
    branch_id: int | None = None,
) -> int:
    with db_factory() as db:
        user = User(
            full_name="Authentication Test User",
            email=email,
            password_hash=PasswordHasher().hash(TEST_PASSWORD),
            role=role,
            is_active=is_active,
            branch_id=branch_id,
        )
        db.add(user)
        db.commit()
        return user.user_id


def create_access_token(
    user_id: int,
    *,
    expires_at: datetime | None = None,
    **claims: object,
) -> str:
    payload: dict[str, object] = {
        "sub": str(user_id),
        "exp": expires_at or datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    payload.update(claims)
    return jwt.encode(
        payload,
        TEST_JWT_SECRET,
        algorithm=TEST_JWT_ALGORITHM,
    )


def test_ceo_login_normalizes_email_and_returns_valid_jwt(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, db_factory, _ = api
    user_id = create_user(
        db_factory,
        email="ceo@example.com",
        role="CEO",
    )

    response = client.post(
        "/api/auth/login",
        json={
            "email": "  CEO@EXAMPLE.COM  ",
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "token_type", "expires_in"}
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == TEST_JWT_EXPIRES_MINUTES * 60
    assert "password" not in body
    assert "password_hash" not in body
    claims = jwt.decode(
        body["access_token"],
        TEST_JWT_SECRET,
        algorithms=[TEST_JWT_ALGORITHM],
    )
    now = int(datetime.now(timezone.utc).timestamp())
    assert claims["sub"] == str(user_id)
    assert claims["exp"] > now
    assert claims["exp"] <= now + body["expires_in"] + 1
    assert "role" not in claims


def test_manager_login_returns_access_token(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory)
    create_user(
        db_factory,
        email="manager@example.com",
        role="MANAGER",
        branch_id=branch_id,
    )

    response = client.post(
        "/api/auth/login",
        json={
            "email": "manager@example.com",
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 200
    assert response.json()["access_token"]


def test_login_rejects_incorrect_password_with_generic_401(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, db_factory, _ = api
    create_user(db_factory, email="known@example.com", role="CEO")

    response = client.post(
        "/api/auth/login",
        json={
            "email": "known@example.com",
            "password": "wrong-password",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"
    assert "wrong-password" not in response.text


def test_login_rejects_unknown_email_with_generic_401(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, _, _ = api

    response = client.post(
        "/api/auth/login",
        json={
            "email": "unknown@example.com",
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"
    assert "unknown@example.com" not in response.text
    assert TEST_PASSWORD not in response.text


def test_login_rejects_inactive_user(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, db_factory, _ = api
    create_user(
        db_factory,
        email="inactive@example.com",
        role="CEO",
        is_active=False,
    )

    response = client.post(
        "/api/auth/login",
        json={
            "email": "inactive@example.com",
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 403
    assert "inactive@example.com" not in response.text
    assert TEST_PASSWORD not in response.text


def test_login_fails_safely_when_jwt_configuration_is_missing(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _, _ = api
    for setting in (
        "JWT_SECRET_KEY",
        "JWT_ALGORITHM",
        "JWT_ACCESS_TOKEN_EXPIRE_MINUTES",
    ):
        monkeypatch.delenv(setting, raising=False)

    response = client.post(
        "/api/auth/login",
        json={
            "email": "nobody@example.com",
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Authentication service is not configured correctly"
    )
    assert TEST_PASSWORD not in response.text


def test_login_openapi_contract() -> None:
    operation = app.openapi()["paths"]["/api/auth/login"]["post"]
    request_ref = operation["requestBody"]["content"]["application/json"][
        "schema"
    ]["$ref"].split("/")[-1]
    request_fields = set(
        app.openapi()["components"]["schemas"][request_ref]["properties"]
    )
    response_ref = operation["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"].split("/")[-1]
    response_fields = set(
        app.openapi()["components"]["schemas"][response_ref]["properties"]
    )

    assert request_fields == {"email", "password"}
    assert response_fields == {"access_token", "token_type", "expires_in"}
    assert "401" in operation["responses"]
    assert "403" in operation["responses"]


def test_me_returns_current_ceo_fields_without_password_data(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, db_factory, _ = api
    user_id = create_user(
        db_factory,
        email="current-ceo@example.com",
        role="CEO",
    )
    token = create_access_token(user_id)

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "user_id",
        "full_name",
        "email",
        "role",
        "branch_id",
        "is_active",
    }
    assert body["user_id"] == user_id
    assert body["role"] == "CEO"
    assert body["branch_id"] is None
    assert body["is_active"] is True
    assert "password" not in body
    assert "password_hash" not in body


def test_me_returns_current_manager_fields(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory)
    user_id = create_user(
        db_factory,
        email="current-manager@example.com",
        role="MANAGER",
        branch_id=branch_id,
    )
    token = create_access_token(user_id)

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["role"] == "MANAGER"
    assert response.json()["branch_id"] == branch_id


def test_me_rejects_missing_authorization_header(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, _, _ = api

    response = client.get("/api/auth/me")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_me_rejects_invalid_signature(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, _, _ = api
    token = jwt.encode(
        {
            "sub": "1",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        "different-secret-key-for-signature-testing-123456789",
        algorithm=TEST_JWT_ALGORITHM,
    )

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_me_rejects_expired_token(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, db_factory, _ = api
    user_id = create_user(
        db_factory,
        email="expired-token@example.com",
        role="CEO",
    )
    token = create_access_token(
        user_id,
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_me_rejects_malformed_token(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, _, _ = api

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": "Bearer not-a-jwt"},
    )

    assert response.status_code == 401


def test_me_rejects_token_for_nonexistent_user(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, _, _ = api
    token = create_access_token(999)

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_me_rejects_inactive_user(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, db_factory, _ = api
    user_id = create_user(
        db_factory,
        email="inactive-current@example.com",
        role="CEO",
        is_active=False,
    )
    token = create_access_token(user_id)

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_me_uses_latest_database_role_and_branch_not_token_claims(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    jwt_config: None,
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory)
    user_id = create_user(
        db_factory,
        email="updated-current-user@example.com",
        role="CEO",
    )
    token = create_access_token(
        user_id,
        role="CEO",
        branch_id=None,
    )
    with db_factory() as db:
        user = db.query(User).filter(User.user_id == user_id).one()
        user.role = "MANAGER"
        user.branch_id = branch_id
        db.commit()

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["role"] == "MANAGER"
    assert response.json()["branch_id"] == branch_id


def test_me_openapi_contract_has_no_user_id_parameter_or_request_body() -> None:
    operation = app.openapi()["paths"]["/api/auth/me"]["get"]
    response_ref = operation["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"].split("/")[-1]
    response_fields = set(
        app.openapi()["components"]["schemas"][response_ref]["properties"]
    )

    assert not operation.get("parameters")
    assert "requestBody" not in operation
    assert response_fields == {
        "user_id",
        "full_name",
        "email",
        "role",
        "branch_id",
        "is_active",
    }
    assert operation["security"]
