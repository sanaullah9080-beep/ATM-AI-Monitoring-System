from collections.abc import Generator

import pytest
from auth_dependencies import get_authenticated_user
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, get_db
from main import app
from models.branch import Branch
from models.user import User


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

    def override_authenticated_user(
        request: Request,
        db: Session = Depends(override_get_db),
    ) -> User:
        if request.url.path.endswith("/password"):
            user_id = int(request.url.path.split("/")[-2])
            user = db.query(User).filter(User.user_id == user_id).first()
            if user is not None:
                return user
            return User(
                user_id=user_id,
                full_name="Test CEO",
                email="test-ceo@example.com",
                role="CEO",
                is_active=True,
            )
        return User(
            user_id=1,
            full_name="Test CEO",
            email="test-ceo@example.com",
            role="CEO",
            is_active=True,
        )

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_authenticated_user] = override_authenticated_user
    try:
        with TestClient(app) as client:
            yield client, test_session, engine
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        Base.metadata.drop_all(engine)
        engine.dispose()


def create_branch(
    db_factory: sessionmaker[Session],
    branch_code: str = "BR-TEST",
) -> int:
    with db_factory() as db:
        branch = Branch(
            branch_code=branch_code,
            branch_name="Test Branch",
            city="Test City",
        )
        db.add(branch)
        db.commit()
        return branch.branch_id


def seed_user(
    db_factory: sessionmaker[Session],
    *,
    email: str,
    role: str,
    is_active: bool = True,
    branch_id: int | None = None,
) -> int:
    with db_factory() as db:
        user = User(
            full_name=email.split("@", maxsplit=1)[0],
            email=email,
            password_hash="test-hash",
            role=role,
            is_active=is_active,
            branch_id=branch_id,
        )
        db.add(user)
        db.commit()
        return user.user_id


def seed_user_with_password(
    db_factory: sessionmaker[Session],
    *,
    email: str,
    role: str,
    password: str,
) -> int:
    with db_factory() as db:
        user = User(
            full_name=email.split("@", maxsplit=1)[0],
            email=email,
            password_hash=PasswordHasher().hash(password),
            role=role,
            is_active=True,
        )
        db.add(user)
        db.commit()
        return user.user_id


def user_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "full_name": "  Test User  ",
        "email": "  TEST.USER@example.com ",
        "password": "a-very-secure-password",
        "role": "ceo",
    }
    payload.update(overrides)
    return payload


def user_update_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "full_name": "Updated User",
        "email": "updated@example.com",
        "role": "CEO",
        "branch_id": None,
        "is_active": True,
    }
    payload.update(overrides)
    return payload


def test_create_ceo_normalizes_fields_hashes_password_and_sanitizes_response(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    response = client.post("/api/users/", json=user_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["full_name"] == "Test User"
    assert body["email"] == "test.user@example.com"
    assert body["role"] == "CEO"
    assert body["branch_id"] is None
    assert "password" not in body
    assert "password_hash" not in body

    with db_factory() as db:
        user = db.query(User).one()
        assert user.password_hash != "a-very-secure-password"
        assert PasswordHasher().verify(
            user.password_hash,
            "a-very-secure-password",
        )


def test_create_manager_with_existing_branch(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory)

    response = client.post(
        "/api/users/",
        json=user_payload(role=" manager ", branch_id=branch_id),
    )

    assert response.status_code == 201
    assert response.json()["role"] == "MANAGER"
    assert response.json()["branch_id"] == branch_id


@pytest.mark.parametrize(
    "overrides",
    [
        {"branch_id": 1},
        {"role": "MANAGER"},
    ],
)
def test_rejects_role_branch_mismatches(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    overrides: dict[str, object],
) -> None:
    client, db_factory, _ = api

    response = client.post("/api/users/", json=user_payload(**overrides))

    assert response.status_code == 422
    with db_factory() as db:
        assert db.query(User).count() == 0


def test_rejects_nonexistent_branch(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api

    response = client.post(
        "/api/users/",
        json=user_payload(role="MANAGER", branch_id=999),
    )

    assert response.status_code == 404
    with db_factory() as db:
        assert db.query(User).count() == 0


def test_rejects_duplicate_email_and_invalid_role_or_extra_fields(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    assert client.post("/api/users/", json=user_payload()).status_code == 201

    duplicate = client.post(
        "/api/users/",
        json=user_payload(email="test.user@EXAMPLE.com"),
    )
    invalid_role = client.post(
        "/api/users/",
        json=user_payload(role="OPERATOR", email="other@example.com"),
    )
    invalid_email = client.post(
        "/api/users/",
        json=user_payload(email="not-an-email"),
    )
    missing_role_payload = user_payload(email="other@example.com")
    del missing_role_payload["role"]
    missing_role = client.post("/api/users/", json=missing_role_payload)
    forbidden_field = client.post(
        "/api/users/",
        json=user_payload(
            email="other@example.com",
            password_hash="plaintext",
        ),
    )

    assert duplicate.status_code == 409
    assert invalid_role.status_code == 422
    assert invalid_email.status_code == 422
    assert missing_role.status_code == 422
    assert forbidden_field.status_code == 422
    with db_factory() as db:
        assert db.query(User).count() == 1


def test_failed_insert_rolls_back_without_partial_user(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, engine = api

    def fail_after_user_insert(
        connection: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        if statement.lstrip().lower().startswith("insert into users"):
            raise RuntimeError("simulated persistence failure")

    event.listen(engine, "after_cursor_execute", fail_after_user_insert)
    try:
        response = client.post("/api/users/", json=user_payload())
    finally:
        event.remove(engine, "after_cursor_execute", fail_after_user_insert)

    assert response.status_code == 500
    with db_factory() as db:
        assert db.query(User).count() == 0


def test_create_user_openapi_contract() -> None:
    operation = app.openapi()["paths"]["/api/users/"]["post"]
    assert operation["responses"]["201"]
    assert operation["requestBody"]


def test_list_users_orders_descending_and_excludes_password_hash(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    seed_user(db_factory, email="first@example.com", role="CEO")
    seed_user(db_factory, email="second@example.com", role="MANAGER")

    response = client.get("/api/users/")

    assert response.status_code == 200
    users = response.json()
    assert [user["email"] for user in users] == [
        "second@example.com",
        "first@example.com",
    ]
    assert set(users[0]) == {
        "user_id",
        "full_name",
        "email",
        "role",
        "is_active",
        "branch_id",
        "created_at",
    }
    assert all("password_hash" not in user for user in users)
    assert all("password" not in user for user in users)


@pytest.mark.parametrize(
    ("role", "expected_email"),
    [
        ("CEO", "ceo@example.com"),
        ("MANAGER", "manager@example.com"),
    ],
)
def test_list_users_filters_by_role(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    role: str,
    expected_email: str,
) -> None:
    client, db_factory, _ = api
    seed_user(db_factory, email="ceo@example.com", role="CEO")
    seed_user(db_factory, email="manager@example.com", role="MANAGER")

    response = client.get("/api/users/", params={"role": role})

    assert response.status_code == 200
    assert [user["email"] for user in response.json()] == [expected_email]


@pytest.mark.parametrize(
    ("is_active", "expected_email"),
    [
        (True, "active@example.com"),
        (False, "inactive@example.com"),
    ],
)
def test_list_users_filters_by_active_status(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    is_active: bool,
    expected_email: str,
) -> None:
    client, db_factory, _ = api
    seed_user(db_factory, email="active@example.com", role="CEO")
    seed_user(
        db_factory,
        email="inactive@example.com",
        role="CEO",
        is_active=False,
    )

    response = client.get(
        "/api/users/",
        params={"is_active": str(is_active).lower()},
    )

    assert response.status_code == 200
    assert [user["email"] for user in response.json()] == [expected_email]


def test_list_users_filters_by_branch(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    first_branch = create_branch(db_factory, "BR-FIRST")
    second_branch = create_branch(db_factory, "BR-SECOND")
    seed_user(
        db_factory,
        email="first-manager@example.com",
        role="MANAGER",
        branch_id=first_branch,
    )
    seed_user(
        db_factory,
        email="second-manager@example.com",
        role="MANAGER",
        branch_id=second_branch,
    )
    seed_user(db_factory, email="ceo@example.com", role="CEO")

    response = client.get(
        "/api/users/",
        params={"branch_id": first_branch},
    )

    assert response.status_code == 200
    assert [user["email"] for user in response.json()] == [
        "first-manager@example.com"
    ]


def test_list_users_paginates_and_returns_empty_when_offset_exceeds_results(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    for index in range(3):
        seed_user(
            db_factory,
            email=f"user-{index}@example.com",
            role="CEO",
        )

    page = client.get("/api/users/", params={"limit": 1, "offset": 1})
    empty_page = client.get("/api/users/", params={"offset": 3})

    assert page.status_code == 200
    assert [user["email"] for user in page.json()] == ["user-1@example.com"]
    assert empty_page.status_code == 200
    assert empty_page.json() == []


@pytest.mark.parametrize(
    "params",
    [
        {"role": "OPERATOR"},
        {"is_active": "sometimes"},
        {"branch_id": 0},
        {"limit": 101},
        {"limit": 0},
        {"offset": -1},
    ],
)
def test_list_users_rejects_invalid_filters_and_pagination(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    params: dict[str, object],
) -> None:
    client, _, _ = api

    response = client.get("/api/users/", params=params)

    assert response.status_code == 422


def test_get_user_returns_public_fields_only(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    user_id = seed_user(
        db_factory,
        email="lookup@example.com",
        role="CEO",
    )

    response = client.get(f"/api/users/{user_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == user_id
    assert body["email"] == "lookup@example.com"
    assert set(body) == {
        "user_id",
        "full_name",
        "email",
        "role",
        "is_active",
        "branch_id",
        "created_at",
    }
    assert "password" not in body
    assert "password_hash" not in body


def test_get_user_returns_404_for_missing_user(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, _, _ = api

    response = client.get("/api/users/999")

    assert response.status_code == 404


@pytest.mark.parametrize("user_id", ["0", "-1", "not-an-integer"])
def test_get_user_rejects_invalid_ids(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    user_id: str,
) -> None:
    client, _, _ = api

    response = client.get(f"/api/users/{user_id}")

    assert response.status_code == 422


def test_update_ceo_details_trims_name_and_preserves_public_response(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    user_id = seed_user(db_factory, email="ceo@example.com", role="CEO")

    response = client.put(
        f"/api/users/{user_id}",
        json=user_update_payload(full_name="  Updated CEO  ", is_active=False),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["full_name"] == "Updated CEO"
    assert body["is_active"] is False
    assert "password" not in body
    assert "password_hash" not in body
    with db_factory() as db:
        updated_user = db.query(User).filter(User.user_id == user_id).one()
        assert updated_user.full_name == "Updated CEO"
        assert updated_user.is_active is False


def test_update_email_normalizes_to_lowercase_and_allows_own_email(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    user_id = seed_user(db_factory, email="same@example.com", role="CEO")

    same_email = client.put(
        f"/api/users/{user_id}",
        json=user_update_payload(email=" SAME@EXAMPLE.COM "),
    )
    changed_email = client.put(
        f"/api/users/{user_id}",
        json=user_update_payload(email="  NEW@EXAMPLE.COM "),
    )

    assert same_email.status_code == 200
    assert changed_email.status_code == 200
    assert changed_email.json()["email"] == "new@example.com"


def test_update_manager_and_change_to_another_existing_branch(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    first_branch = create_branch(db_factory, "BR-MANAGER-1")
    second_branch = create_branch(db_factory, "BR-MANAGER-2")
    user_id = seed_user(
        db_factory,
        email="manager@example.com",
        role="MANAGER",
        branch_id=first_branch,
    )

    response = client.put(
        f"/api/users/{user_id}",
        json=user_update_payload(
            full_name="Updated Manager",
            email="manager@example.com",
            role="manager",
            branch_id=second_branch,
        ),
    )

    assert response.status_code == 200
    assert response.json()["full_name"] == "Updated Manager"
    assert response.json()["role"] == "MANAGER"
    assert response.json()["branch_id"] == second_branch


def test_update_manager_to_ceo_clears_branch(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory)
    user_id = seed_user(
        db_factory,
        email="manager@example.com",
        role="MANAGER",
        branch_id=branch_id,
    )

    response = client.put(
        f"/api/users/{user_id}",
        json=user_update_payload(role="CEO", branch_id=None),
    )

    assert response.status_code == 200
    assert response.json()["role"] == "CEO"
    assert response.json()["branch_id"] is None


@pytest.mark.parametrize(
    ("current_role", "branch_id"),
    [
        ("CEO", 1),
        ("MANAGER", None),
        ("MANAGER", 999),
    ],
)
def test_update_rejects_invalid_role_branch_assignments(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    current_role: str,
    branch_id: int | None,
) -> None:
    client, db_factory, _ = api
    existing_branch = create_branch(db_factory)
    if current_role == "MANAGER":
        user_branch_id = existing_branch
    else:
        user_branch_id = None
    user_id = seed_user(
        db_factory,
        email="role-check@example.com",
        role=current_role,
        branch_id=user_branch_id,
    )

    response = client.put(
        f"/api/users/{user_id}",
        json=user_update_payload(
            role=current_role,
            branch_id=branch_id,
        ),
    )

    assert response.status_code == 422
    with db_factory() as db:
        unchanged = db.query(User).filter(User.user_id == user_id).one()
        assert unchanged.branch_id == user_branch_id


def test_update_rejects_duplicate_email_from_another_user(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    user_id = seed_user(db_factory, email="first@example.com", role="CEO")
    seed_user(db_factory, email="second@example.com", role="CEO")

    response = client.put(
        f"/api/users/{user_id}",
        json=user_update_payload(email=" SECOND@EXAMPLE.COM "),
    )

    assert response.status_code == 409
    with db_factory() as db:
        unchanged = db.query(User).filter(User.user_id == user_id).one()
        assert unchanged.email == "first@example.com"


def test_update_returns_404_for_missing_user_and_422_for_invalid_id(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, _, _ = api

    missing = client.put(
        "/api/users/999",
        json=user_update_payload(),
    )
    invalid_id = client.put(
        "/api/users/0",
        json=user_update_payload(),
    )

    assert missing.status_code == 404
    assert invalid_id.status_code == 422


@pytest.mark.parametrize(
    "forbidden_field",
    ["password", "password_hash", "user_id", "created_at"],
)
def test_update_rejects_password_and_immutable_fields(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    forbidden_field: str,
) -> None:
    client, db_factory, _ = api
    user_id = seed_user(db_factory, email="immutable@example.com", role="CEO")

    response = client.put(
        f"/api/users/{user_id}",
        json=user_update_payload(**{forbidden_field: "must-not-be-accepted"}),
    )

    assert response.status_code == 422


def test_update_rolls_back_after_database_write_failure(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, engine = api
    user_id = seed_user(db_factory, email="rollback@example.com", role="CEO")

    def fail_after_update(
        connection: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        if statement.lstrip().lower().startswith("update users"):
            raise RuntimeError("simulated update failure")

    event.listen(engine, "after_cursor_execute", fail_after_update)
    try:
        response = client.put(
            f"/api/users/{user_id}",
            json=user_update_payload(full_name="Should Roll Back"),
        )
    finally:
        event.remove(engine, "after_cursor_execute", fail_after_update)

    assert response.status_code == 500
    with db_factory() as db:
        unchanged = db.query(User).filter(User.user_id == user_id).one()
        assert unchanged.full_name == "rollback"


def test_update_user_openapi_contract() -> None:
    operation = app.openapi()["paths"]["/api/users/{user_id}"]["put"]
    request_ref = operation["requestBody"]["content"]["application/json"][
        "schema"
    ]["$ref"].split("/")[-1]
    request_schema = app.openapi()["components"]["schemas"][request_ref]

    assert operation["responses"]["200"]
    assert operation["responses"]["404"]
    assert operation["parameters"][0]["schema"]["exclusiveMinimum"] == 0
    assert set(request_schema["required"]) == {
        "full_name",
        "email",
        "role",
        "branch_id",
        "is_active",
    }
    assert "password" not in request_schema["properties"]
    assert "password_hash" not in request_schema["properties"]


def test_delete_user_deactivates_without_deleting_or_changing_other_fields(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    user_id = seed_user(
        db_factory,
        email="soft-delete@example.com",
        role="CEO",
    )
    with db_factory() as db:
        original = db.query(User).filter(User.user_id == user_id).one()
        original_fields = {
            "full_name": original.full_name,
            "email": original.email,
            "password_hash": original.password_hash,
            "role": original.role,
            "created_at": original.created_at,
            "branch_id": original.branch_id,
        }

    response = client.delete(f"/api/users/{user_id}")

    assert response.status_code == 200
    assert response.json() == {
        "message": "User account deactivated successfully"
    }
    assert "password" not in response.json()
    assert "password_hash" not in response.json()
    with db_factory() as db:
        user = db.query(User).filter(User.user_id == user_id).one()
        assert db.query(User).count() == 1
        assert user.is_active is False
        assert {
            "full_name": user.full_name,
            "email": user.email,
            "password_hash": user.password_hash,
            "role": user.role,
            "created_at": user.created_at,
            "branch_id": user.branch_id,
        } == original_fields


def test_delete_already_inactive_user_returns_consistent_success(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    user_id = seed_user(
        db_factory,
        email="already-inactive@example.com",
        role="CEO",
        is_active=False,
    )

    response = client.delete(f"/api/users/{user_id}")

    assert response.status_code == 200
    assert response.json() == {
        "message": "User account deactivated successfully"
    }
    with db_factory() as db:
        assert db.query(User).filter(User.user_id == user_id).count() == 1
        assert db.query(User).filter(User.user_id == user_id).one().is_active is False


def test_delete_missing_user_returns_404(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, _, _ = api

    response = client.delete("/api/users/999")

    assert response.status_code == 404


@pytest.mark.parametrize("user_id", ["0", "-1", "not-an-integer"])
def test_delete_rejects_invalid_user_id(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    user_id: str,
) -> None:
    client, _, _ = api

    response = client.delete(f"/api/users/{user_id}")

    assert response.status_code == 422


def test_delete_user_openapi_contract() -> None:
    operation = app.openapi()["paths"]["/api/users/{user_id}"]["delete"]
    path_parameter = next(
        parameter
        for parameter in operation["parameters"]
        if parameter["name"] == "user_id"
    )
    response_ref = operation["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"].split("/")[-1]
    response_fields = set(
        app.openapi()["components"]["schemas"][response_ref]["properties"]
    )

    assert path_parameter["schema"]["exclusiveMinimum"] == 0
    assert "404" in operation["responses"]
    assert response_fields == {"message"}


def test_change_password_hashes_new_value_and_preserves_other_user_fields(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    current_password = "current-password-123"
    new_password = "new-password-456"
    user_id = seed_user_with_password(
        db_factory,
        email="password-change@example.com",
        role="CEO",
        password=current_password,
    )
    with db_factory() as db:
        user = db.query(User).filter(User.user_id == user_id).one()
        original_hash = user.password_hash
        original_fields = (
            user.user_id,
            user.full_name,
            user.email,
            user.role,
            user.is_active,
            user.created_at,
            user.branch_id,
        )

    response = client.put(
        f"/api/users/{user_id}/password",
        json={
            "current_password": current_password,
            "new_password": new_password,
        },
    )

    assert response.status_code == 200
    assert response.json() == {"message": "Password changed successfully"}
    assert current_password not in response.text
    assert new_password not in response.text
    assert "password_hash" not in response.text
    with db_factory() as db:
        user = db.query(User).filter(User.user_id == user_id).one()
        assert user.password_hash != original_hash
        assert PasswordHasher().verify(user.password_hash, new_password)
        with pytest.raises(VerifyMismatchError):
            PasswordHasher().verify(user.password_hash, current_password)
        assert (
            user.user_id,
            user.full_name,
            user.email,
            user.role,
            user.is_active,
            user.created_at,
            user.branch_id,
        ) == original_fields


def test_change_password_rejects_incorrect_current_password(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    user_id = seed_user_with_password(
        db_factory,
        email="wrong-current@example.com",
        role="CEO",
        password="correct-current-123",
    )
    with db_factory() as db:
        original_hash = db.query(User).filter(
            User.user_id == user_id
        ).one().password_hash

    response = client.put(
        f"/api/users/{user_id}/password",
        json={
            "current_password": "incorrect-current",
            "new_password": "new-password-456",
        },
    )

    assert response.status_code == 400
    assert "incorrect-current" not in response.text
    assert "new-password-456" not in response.text
    with db_factory() as db:
        user = db.query(User).filter(User.user_id == user_id).one()
        assert user.password_hash == original_hash


def test_change_password_rejects_short_new_password(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    user_id = seed_user_with_password(
        db_factory,
        email="short-password@example.com",
        role="CEO",
        password="current-password",
    )

    response = client.put(
        f"/api/users/{user_id}/password",
        json={
            "current_password": "current-password",
            "new_password": "short7",
        },
    )

    assert response.status_code == 422


def test_change_password_rejects_same_password(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    current_password = "current-password"
    user_id = seed_user_with_password(
        db_factory,
        email="same-password@example.com",
        role="CEO",
        password=current_password,
    )

    response = client.put(
        f"/api/users/{user_id}/password",
        json={
            "current_password": current_password,
            "new_password": current_password,
        },
    )

    assert response.status_code == 422
    assert current_password not in response.text
    with db_factory() as db:
        user = db.query(User).filter(User.user_id == user_id).one()
        assert PasswordHasher().verify(user.password_hash, current_password)


def test_change_password_not_found_and_invalid_id(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, _, _ = api
    payload = {
        "current_password": "current-password",
        "new_password": "new-password-456",
    }

    missing = client.put("/api/users/999/password", json=payload)
    invalid = client.put("/api/users/0/password", json=payload)

    assert missing.status_code == 404
    assert invalid.status_code == 422


def test_change_password_openapi_contract() -> None:
    operation = app.openapi()["paths"]["/api/users/{user_id}/password"]["put"]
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

    assert "400" in operation["responses"]
    assert "404" in operation["responses"]
    assert operation["parameters"][0]["schema"]["exclusiveMinimum"] == 0
    assert request_fields == {"current_password", "new_password"}
    assert response_fields == {"message"}
