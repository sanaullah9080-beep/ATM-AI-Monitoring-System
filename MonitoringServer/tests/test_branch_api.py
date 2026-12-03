from collections.abc import Generator
from datetime import datetime

import pytest
from auth_dependencies import get_authenticated_user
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

    def override_authenticated_user() -> User:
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
    *,
    branch_code: str = "BR-TEST",
) -> tuple[int, datetime]:
    with db_factory() as db:
        branch = Branch(
            branch_code=branch_code,
            branch_name="Test Branch",
            city="Test City",
            address="Test Address",
        )
        db.add(branch)
        db.commit()
        return branch.branch_id, branch.created_at


def test_get_branch_by_id_returns_public_branch_fields(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id, _ = create_branch(db_factory)

    response = client.get(f"/api/branches/{branch_id}")

    assert response.status_code == 200
    assert response.json() == {
        "branch_id": branch_id,
        "branch_code": "BR-TEST",
        "branch_name": "Test Branch",
        "city": "Test City",
        "address": "Test Address",
    }


def test_get_branch_by_id_returns_404_for_missing_branch(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, _, _ = api

    response = client.get("/api/branches/999")

    assert response.status_code == 404


def test_update_branch_trims_fields_and_preserves_immutable_fields(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id, original_created_at = create_branch(db_factory)

    response = client.put(
        f"/api/branches/{branch_id}",
        json={
            "branch_code": "  BR-UPDATED  ",
            "branch_name": "  Updated Branch  ",
            "city": "  New City  ",
            "address": "  Updated Address  ",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "branch_id": branch_id,
        "branch_code": "BR-UPDATED",
        "branch_name": "Updated Branch",
        "city": "New City",
        "address": "Updated Address",
    }
    with db_factory() as db:
        updated_branch = db.query(Branch).one()
        assert updated_branch.branch_id == branch_id
        assert updated_branch.created_at == original_created_at


def test_update_branch_normalizes_whitespace_address_to_null(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id, _ = create_branch(db_factory)

    response = client.put(
        f"/api/branches/{branch_id}",
        json={
            "branch_code": "BR-TEST",
            "branch_name": "Test Branch",
            "city": "Test City",
            "address": " \t ",
        },
    )

    assert response.status_code == 200
    assert response.json()["address"] is None


def test_update_branch_returns_404_for_missing_branch(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, _, _ = api

    response = client.put(
        "/api/branches/999",
        json={
            "branch_code": "BR-NEW",
            "branch_name": "New Branch",
            "city": "New City",
            "address": None,
        },
    )

    assert response.status_code == 404


def test_update_branch_rejects_duplicate_code(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id, _ = create_branch(db_factory)
    create_branch(db_factory, branch_code="BR-OTHER")

    response = client.put(
        f"/api/branches/{branch_id}",
        json={
            "branch_code": "BR-OTHER",
            "branch_name": "Updated Branch",
            "city": "Updated City",
            "address": None,
        },
    )

    assert response.status_code == 409
    with db_factory() as db:
        branch = db.query(Branch).filter(Branch.branch_id == branch_id).one()
        assert branch.branch_code == "BR-TEST"


def test_update_branch_rejects_invalid_input(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, _, _ = api
    branch_id, _ = create_branch(api[1])

    response = client.put(
        f"/api/branches/{branch_id}",
        json={
            "branch_code": " ",
            "branch_name": "New Branch",
            "city": "New City",
            "address": None,
        },
    )

    assert response.status_code == 422


def test_update_branch_requires_every_editable_field(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id, _ = create_branch(db_factory)

    response = client.put(
        f"/api/branches/{branch_id}",
        json={
            "branch_code": "BR-NEW",
            "branch_name": "New Branch",
            "city": "New City",
        },
    )

    assert response.status_code == 422


def test_delete_branch_removes_unreferenced_branch(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id, _ = create_branch(db_factory)

    response = client.delete(f"/api/branches/{branch_id}")

    assert response.status_code == 204
    assert response.content == b""
    with db_factory() as db:
        assert db.query(Branch).filter(Branch.branch_id == branch_id).first() is None


def test_delete_branch_returns_404_for_missing_branch(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, _, _ = api

    response = client.delete("/api/branches/999")

    assert response.status_code == 404


def test_delete_branch_conflicts_when_referenced_by_atm(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id, _ = create_branch(db_factory)
    with db_factory() as db:
        atm = ATM(branch_id=branch_id, atm_code="ATM-TEST")
        db.add(atm)
        db.commit()
        atm_id = atm.atm_id

    response = client.delete(f"/api/branches/{branch_id}")

    assert response.status_code == 409
    with db_factory() as db:
        assert db.query(Branch).filter(Branch.branch_id == branch_id).first()
        assert db.query(ATM).filter(ATM.atm_id == atm_id).first()


def test_delete_branch_conflicts_when_referenced_by_user(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id, _ = create_branch(db_factory)
    with db_factory() as db:
        user = User(
            full_name="Test Manager",
            email="manager@example.com",
            password_hash="test-hash",
            role="MANAGER",
            is_active=True,
            branch_id=branch_id,
        )
        db.add(user)
        db.commit()
        user_id = user.user_id

    response = client.delete(f"/api/branches/{branch_id}")

    assert response.status_code == 409
    with db_factory() as db:
        assert db.query(Branch).filter(Branch.branch_id == branch_id).first()
        assert db.query(User).filter(User.user_id == user_id).first()
