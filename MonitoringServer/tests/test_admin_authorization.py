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
from models.atm import ATM
from models.branch import Branch
from models.user import User
from services.user_service import password_hasher

TEST_JWT_SECRET = "test-only-admin-auth-secret-key-of-at-least-32-bytes"
TEST_JWT_ALGORITHM = "HS256"
TEST_PASSWORD = "current-password-123"


@pytest.fixture
def api(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[
    tuple[TestClient, sessionmaker[Session], Engine],
    None,
    None,
]:
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("JWT_ALGORITHM", TEST_JWT_ALGORITHM)
    monkeypatch.setenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "15")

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


def create_branch(db_factory: sessionmaker[Session], branch_code: str) -> int:
    with db_factory() as db:
        branch = Branch(
            branch_code=branch_code,
            branch_name=f"{branch_code} Branch",
            city="Test City",
        )
        db.add(branch)
        db.commit()
        return branch.branch_id


def create_user(
    db_factory: sessionmaker[Session],
    *,
    full_name: str,
    role: str,
    branch_id: int | None = None,
    is_active: bool = True,
    hash_password: bool = False,
) -> int:
    with db_factory() as db:
        user = User(
            full_name=full_name,
            email=f"{full_name.lower().replace(' ', '.')}@example.com",
            password_hash=(
                password_hasher.hash(TEST_PASSWORD)
                if hash_password
                else "test-hash"
            ),
            role=role,
            is_active=is_active,
            branch_id=branch_id,
        )
        db.add(user)
        db.commit()
        return user.user_id


def create_atm(
    db_factory: sessionmaker[Session],
    *,
    atm_code: str,
    branch_id: int | None,
) -> int:
    with db_factory() as db:
        atm = ATM(
            atm_code=atm_code,
            branch_id=branch_id,
            operational_status="ONLINE",
        )
        db.add(atm)
        db.commit()
        return atm.atm_id


def create_access_token(
    user_id: int,
    *,
    expires_at: datetime | None = None,
    secret: str = TEST_JWT_SECRET,
    **claims: object,
) -> str:
    payload: dict[str, object] = {
        "sub": str(user_id),
        "exp": expires_at or datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    payload.update(claims)
    return jwt.encode(payload, secret, algorithm=TEST_JWT_ALGORITHM)


def auth_headers(user_id: int, **claims: object) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id, **claims)}"}


def test_manager_is_denied_all_administrative_write_endpoints(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory, "BR-MANAGER")
    atm_id = create_atm(
        db_factory,
        atm_code="ATM-MANAGER",
        branch_id=branch_id,
    )
    target_user_id = create_user(
        db_factory,
        full_name="Target CEO",
        role="CEO",
    )
    manager_id = create_user(
        db_factory,
        full_name="Write Manager",
        role="MANAGER",
        branch_id=branch_id,
    )
    headers = auth_headers(manager_id, role="CEO", branch_id=None)
    update_user_data = {
        "full_name": "Updated Target",
        "email": "updated.target@example.com",
        "role": "CEO",
        "branch_id": None,
        "is_active": True,
    }

    responses = [
        client.post(
            "/api/branches/",
            json={
                "branch_code": "BR-NEW",
                "branch_name": "New Branch",
                "city": "New City",
            },
            headers=headers,
        ),
        client.put(
            f"/api/branches/{branch_id}",
            json={
                "branch_code": "BR-MANAGER-EDIT",
                "branch_name": "Updated Branch",
                "city": "Updated City",
                "address": None,
            },
            headers=headers,
        ),
        client.delete(f"/api/branches/{branch_id}", headers=headers),
        client.post(
            "/api/atms/",
            json={"branch_id": branch_id, "atm_code": "ATM-NEW"},
            headers=headers,
        ),
        client.put(
            f"/api/atms/{atm_id}",
            json={"branch_id": branch_id, "atm_code": "ATM-UPDATED"},
            headers=headers,
        ),
        client.delete(f"/api/atms/{atm_id}", headers=headers),
        client.post(
            "/api/users/",
            json={
                "full_name": "New Manager",
                "email": "new.manager@example.com",
                "password": "secure-password-123",
                "role": "CEO",
                "branch_id": None,
            },
            headers=headers,
        ),
        client.put(
            f"/api/users/{target_user_id}",
            json=update_user_data,
            headers=headers,
        ),
        client.delete(f"/api/users/{target_user_id}", headers=headers),
    ]

    assert [response.status_code for response in responses] == [403] * 9


def test_ceo_can_manage_branches_atms_and_users(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    ceo_id = create_user(db_factory, full_name="System CEO", role="CEO")
    headers = auth_headers(ceo_id, role="MANAGER", branch_id=999)

    branch_response = client.post(
        "/api/branches/",
        json={
            "branch_code": "BR-CEO-1",
            "branch_name": "CEO Branch",
            "city": "Test City",
            "address": None,
        },
        headers=headers,
    )
    assert branch_response.status_code == 201
    branch_id = branch_response.json()["branch_id"]

    branch_update = client.put(
        f"/api/branches/{branch_id}",
        json={
            "branch_code": "BR-CEO-1",
            "branch_name": "Updated CEO Branch",
            "city": "Updated City",
            "address": None,
        },
        headers=headers,
    )
    assert branch_update.status_code == 200
    assert branch_update.json()["branch_name"] == "Updated CEO Branch"

    second_branch_id = create_branch(db_factory, "BR-CEO-2")
    atm_response = client.post(
        "/api/atms/",
        json={"branch_id": branch_id, "atm_code": "ATM-CEO"},
        headers=headers,
    )
    assert atm_response.status_code == 201
    atm_id = atm_response.json()["atm_id"]
    moved_atm = client.put(
        f"/api/atms/{atm_id}",
        json={"branch_id": second_branch_id, "atm_code": "ATM-CEO"},
        headers=headers,
    )
    assert moved_atm.status_code == 200
    assert moved_atm.json()["branch_id"] == second_branch_id

    user_response = client.post(
        "/api/users/",
        json={
            "full_name": "Managed User",
            "email": "managed.user@example.com",
            "password": "a-secure-password-123",
            "role": "MANAGER",
            "branch_id": second_branch_id,
        },
        headers=headers,
    )
    assert user_response.status_code == 201
    user_id = user_response.json()["user_id"]
    updated_user = client.put(
        f"/api/users/{user_id}",
        json={
            "full_name": "Updated Managed User",
            "email": "managed.user.updated@example.com",
            "role": "MANAGER",
            "branch_id": second_branch_id,
            "is_active": True,
        },
        headers=headers,
    )
    assert updated_user.status_code == 200
    assert updated_user.json()["full_name"] == "Updated Managed User"
    deleted_user = client.delete(f"/api/users/{user_id}", headers=headers)
    assert deleted_user.status_code == 200

    unreferenced_branch_id = create_branch(db_factory, "BR-CEO-UNUSED")
    assert client.delete(
        f"/api/branches/{unreferenced_branch_id}",
        headers=headers,
    ).status_code == 204
    assert client.delete(f"/api/atms/{atm_id}", headers=headers).status_code == 204

    with db_factory() as db:
        updated_record = db.query(User).filter(User.user_id == user_id).one()
        assert updated_record.is_active is False
        assert updated_record.branch_id == second_branch_id


def test_manager_reads_only_assigned_branch_resources(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    own_branch_id = create_branch(db_factory, "BR-OWN")
    other_branch_id = create_branch(db_factory, "BR-OTHER")
    own_atm_id = create_atm(
        db_factory,
        atm_code="ATM-OWN-READ",
        branch_id=own_branch_id,
    )
    other_atm_id = create_atm(
        db_factory,
        atm_code="ATM-OTHER-READ",
        branch_id=other_branch_id,
    )
    unassigned_atm_id = create_atm(
        db_factory,
        atm_code="ATM-NULL-READ",
        branch_id=None,
    )
    own_user_id = create_user(
        db_factory,
        full_name="Own Branch User",
        role="MANAGER",
        branch_id=own_branch_id,
    )
    other_user_id = create_user(
        db_factory,
        full_name="Other Branch User",
        role="MANAGER",
        branch_id=other_branch_id,
    )
    manager_id = create_user(
        db_factory,
        full_name="Scoped Manager",
        role="MANAGER",
        branch_id=own_branch_id,
    )
    headers = auth_headers(manager_id, role="CEO", branch_id=other_branch_id)

    branches = client.get("/api/branches/", headers=headers)
    assert branches.status_code == 200
    assert [branch["branch_id"] for branch in branches.json()] == [own_branch_id]
    assert client.get(
        f"/api/branches/{other_branch_id}",
        headers=headers,
    ).status_code == 404

    atms = client.get("/api/atms/", headers=headers)
    assert atms.status_code == 200
    assert [atm["atm_id"] for atm in atms.json()] == [own_atm_id]
    assert client.get(f"/api/atms/{other_atm_id}", headers=headers).status_code == 404
    assert client.get(
        f"/api/atms/{unassigned_atm_id}",
        headers=headers,
    ).status_code == 404

    users = client.get("/api/users/", headers=headers)
    assert users.status_code == 200
    assert {user["user_id"] for user in users.json()} == {
        own_user_id,
        manager_id,
    }
    assert client.get(
        f"/api/users/{other_user_id}",
        headers=headers,
    ).status_code == 404


def test_ceo_can_read_across_branches(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    first_branch = create_branch(db_factory, "BR-CEO-READ-1")
    second_branch = create_branch(db_factory, "BR-CEO-READ-2")
    first_atm = create_atm(
        db_factory,
        atm_code="ATM-CEO-READ-1",
        branch_id=first_branch,
    )
    second_atm = create_atm(
        db_factory,
        atm_code="ATM-CEO-READ-2",
        branch_id=second_branch,
    )
    first_user = create_user(
        db_factory,
        full_name="First Branch User",
        role="MANAGER",
        branch_id=first_branch,
    )
    second_user = create_user(
        db_factory,
        full_name="Second Branch User",
        role="MANAGER",
        branch_id=second_branch,
    )
    ceo_id = create_user(db_factory, full_name="Cross Branch CEO", role="CEO")
    headers = auth_headers(ceo_id)

    assert {item["branch_id"] for item in client.get(
        "/api/branches/",
        headers=headers,
    ).json()} == {first_branch, second_branch}
    assert {item["atm_id"] for item in client.get(
        "/api/atms/",
        headers=headers,
    ).json()} == {first_atm, second_atm}
    assert {item["user_id"] for item in client.get(
        "/api/users/",
        headers=headers,
    ).json()} == {first_user, second_user, ceo_id}


@pytest.mark.parametrize(
    ("headers", "expected_status"),
    [
        ({}, 401),
        ({"Authorization": "Bearer malformed"}, 401),
    ],
)
def test_missing_and_invalid_tokens_are_rejected(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    headers: dict[str, str],
    expected_status: int,
) -> None:
    client, _, _ = api

    response = client.get("/api/branches/", headers=headers)

    assert response.status_code == expected_status


def test_expired_token_is_rejected(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    ceo_id = create_user(db_factory, full_name="Expired CEO", role="CEO")
    token = create_access_token(
        ceo_id,
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )

    response = client.post(
        "/api/branches/",
        json={
            "branch_code": "BR-EXPIRED",
            "branch_name": "Expired Token Branch",
            "city": "Test City",
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_inactive_ceo_is_denied(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    inactive_ceo = create_user(
        db_factory,
        full_name="Inactive CEO",
        role="CEO",
        is_active=False,
    )

    response = client.get(
        "/api/branches/",
        headers=auth_headers(inactive_ceo),
    )

    assert response.status_code == 403


def test_manager_can_change_own_password_but_not_another_users(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory, "BR-PASSWORD")
    manager_id = create_user(
        db_factory,
        full_name="Password Manager",
        role="MANAGER",
        branch_id=branch_id,
        hash_password=True,
    )
    other_user_id = create_user(
        db_factory,
        full_name="Password Other",
        role="MANAGER",
        branch_id=branch_id,
        hash_password=True,
    )
    headers = auth_headers(manager_id)
    payload = {
        "current_password": TEST_PASSWORD,
        "new_password": "updated-password-456",
    }

    own_response = client.put(
        f"/api/users/{manager_id}/password",
        json=payload,
        headers=headers,
    )
    assert own_response.status_code == 200

    other_response = client.put(
        f"/api/users/{other_user_id}/password",
        json=payload,
        headers=headers,
    )
    assert other_response.status_code == 403
    with db_factory() as db:
        manager = db.query(User).filter(User.user_id == manager_id).one()
        other_user = db.query(User).filter(User.user_id == other_user_id).one()
        assert PasswordHasher().verify(
            manager.password_hash,
            "updated-password-456",
        )
        assert PasswordHasher().verify(
            other_user.password_hash,
            TEST_PASSWORD,
        )
