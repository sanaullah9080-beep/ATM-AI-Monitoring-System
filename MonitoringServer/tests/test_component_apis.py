from collections.abc import Generator
from datetime import datetime

import pytest
from auth_dependencies import get_authenticated_user
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, get_db
from main import app
from models.atm import ATM
from models.branch import Branch
from models.component import ATMComponentStatus, Component, StatusHistory
from models.user import User
from schemas.atm_schema import ATMCreateSchema
from services.atm_service import register_atm


@pytest.fixture
def api() -> Generator[tuple[TestClient, sessionmaker], None, None]:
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
            yield client, test_session
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        Base.metadata.drop_all(engine)
        engine.dispose()


def create_component(client: TestClient, component_name: str) -> dict:
    response = client.post(
        "/api/components/",
        json={"component_name": component_name},
    )
    assert response.status_code == 201
    return response.json()


def create_branch(db_factory: sessionmaker) -> int:
    with db_factory() as db:
        branch_count = db.query(Branch).count()
        branch = Branch(
            branch_code=f"BR-{branch_count + 1}",
            branch_name=f"Test Branch {branch_count + 1}",
            city="Test City",
        )
        db.add(branch)
        db.commit()
        return branch.branch_id


def create_atm_with_components(
    client: TestClient,
    db_factory: sessionmaker,
    component_names: list[str],
    atm_code: str = "ATM-STATUS",
) -> tuple[int, list[int]]:
    branch_id = create_branch(db_factory)
    component_ids = [
        create_component(client, name)["component_id"]
        for name in component_names
    ]
    response = client.post(
        "/api/atms/",
        json={
            "branch_id": branch_id,
            "atm_code": atm_code,
            "component_ids": component_ids,
        },
    )
    assert response.status_code == 201
    return response.json()["atm_id"], component_ids


def test_component_creation_normalizes_and_rejects_invalid_or_duplicate(
    api: tuple[TestClient, sessionmaker],
) -> None:
    client, _ = api

    created = client.post(
        "/api/components/",
        json={"component_name": "  card_reader  "},
    )
    assert created.status_code == 201
    assert created.json()["component_name"] == "CARD_READER"

    duplicate = client.post(
        "/api/components/",
        json={"component_name": "card_reader"},
    )
    assert duplicate.status_code == 409

    assert client.post(
        "/api/components/",
        json={"component_name": "   "},
    ).status_code == 422
    assert client.post(
        "/api/components/",
        json={"component_name": "x" * 51},
    ).status_code == 422


def test_component_listing_lookup_and_not_found(
    api: tuple[TestClient, sessionmaker],
) -> None:
    client, _ = api
    assert client.get("/api/components/").json() == []
    first = create_component(client, "NETWORK")
    second = create_component(client, "CASH")

    listing = client.get("/api/components/")
    assert listing.status_code == 200
    assert listing.json() == [first, second]
    assert client.get(f"/api/components/{first['component_id']}").json() == first
    assert client.get("/api/components/999").status_code == 404
    assert client.get("/api/components/0").status_code == 422


def test_atm_registration_assigns_selected_components_as_unknown(
    api: tuple[TestClient, sessionmaker],
) -> None:
    client, _ = api
    branch_id = create_branch(api[1])
    components = [
        create_component(client, "NETWORK"),
        create_component(client, "CASH"),
    ]

    response = client.post(
        "/api/atms/",
        json={
            "branch_id": branch_id,
            "atm_code": "ATM-101",
            "component_ids": [components[0]["component_id"], components[1]["component_id"]],
        },
    )
    assert response.status_code == 201
    assert "component_ids" not in response.json()

    atm_id = response.json()["atm_id"]
    assignments = client.get(f"/api/atms/{atm_id}/components").json()
    assert [item["status"] for item in assignments["components"]] == [
        "UNKNOWN",
        "UNKNOWN",
    ]
    assert [item["component_id"] for item in assignments["components"]] == [
        components[0]["component_id"],
        components[1]["component_id"],
    ]
    with api[1]() as db:
        assert db.query(StatusHistory).all() == []

    without_components = client.post(
        "/api/atms/",
        json={"branch_id": branch_id, "atm_code": "ATM-102"},
    )
    assert without_components.status_code == 201
    assert client.get(
        f"/api/atms/{without_components.json()['atm_id']}/components"
    ).json()["components"] == []


def test_atm_registration_rejects_unknown_and_duplicate_component_ids(
    api: tuple[TestClient, sessionmaker],
) -> None:
    client, db_factory = api
    branch_id = create_branch(db_factory)
    component = create_component(client, "NETWORK")

    duplicate = client.post(
        "/api/atms/",
        json={
            "branch_id": branch_id,
            "atm_code": "ATM-DUP",
            "component_ids": [component["component_id"], component["component_id"]],
        },
    )
    assert duplicate.status_code == 422

    missing = client.post(
        "/api/atms/",
        json={"branch_id": branch_id, "atm_code": "ATM-MISSING", "component_ids": [999]},
    )
    assert missing.status_code == 422

    invalid = client.post(
        "/api/atms/",
        json={"branch_id": branch_id, "atm_code": "ATM-INVALID", "component_ids": [0]},
    )
    assert invalid.status_code == 422


def test_atm_registration_rolls_back_if_component_assignment_fails(
    api: tuple[TestClient, sessionmaker],
) -> None:
    _, db_factory = api
    branch_id = create_branch(db_factory)
    with db_factory() as db:
        component = Component(component_name="NETWORK")
        db.add(component)
        db.commit()
        component_id = component.component_id

    class FailingSession(Session):
        def add(self, instance, _warn: bool = True) -> None:
            if isinstance(instance, ATMComponentStatus):
                raise RuntimeError("Injected assignment failure")
            super().add(instance, _warn=_warn)

    failing_factory = sessionmaker(
        bind=db_factory.kw["bind"],
        class_=FailingSession,
        expire_on_commit=False,
    )
    with failing_factory() as db:
        with pytest.raises(RuntimeError, match="Injected assignment failure"):
            register_atm(
                ATMCreateSchema(
                    branch_id=branch_id,
                    atm_code="ATM-ROLLBACK",
                    component_ids=[component_id],
                ),
                db,
            )

    with db_factory() as db:
        assert db.query(ATM).filter(ATM.atm_code == "ATM-ROLLBACK").first() is None


def test_assignment_replacement_preserves_status_and_history(
    api: tuple[TestClient, sessionmaker],
) -> None:
    client, db_factory = api
    branch_id = create_branch(db_factory)
    components = [
        create_component(client, "NETWORK"),
        create_component(client, "CASH"),
        create_component(client, "PRINTER"),
    ]
    atm = client.post(
        "/api/atms/",
        json={
            "branch_id": branch_id,
            "atm_code": "ATM-REPLACE",
            "component_ids": [components[0]["component_id"], components[1]["component_id"]],
        },
    ).json()
    atm_id = atm["atm_id"]

    with db_factory() as db:
        assignment = db.query(ATMComponentStatus).filter(
            ATMComponentStatus.atm_id == atm_id,
            ATMComponentStatus.component_id == components[0]["component_id"],
        ).one()
        assignment.status = "DEGRADED"
        db.add(
            StatusHistory(
                atm_id=atm_id,
                component_id=components[1]["component_id"],
                status="ALERT",
                recorded_at=datetime(2026, 12, 3, 10, 30),
            )
        )
        db.commit()

    response = client.put(
        f"/api/atms/{atm_id}/components",
        json={
            "component_ids": [
                components[0]["component_id"],
                components[2]["component_id"],
            ]
        },
    )
    assert response.status_code == 200
    assigned = response.json()["components"]
    assert [item["component_id"] for item in assigned] == [
        components[0]["component_id"],
        components[2]["component_id"],
    ]
    assert [item["status"] for item in assigned] == ["DEGRADED", "UNKNOWN"]
    assert client.put(
        f"/api/atms/{atm_id}/components",
        json={"component_ids": [components[0]["component_id"], 999]},
    ).status_code == 422
    assert client.put(
        f"/api/atms/{atm_id}/components",
        json={},
    ).status_code == 422
    assert client.put(
        f"/api/atms/{atm_id}/components",
        json={
            "component_ids": [
                components[0]["component_id"],
                components[0]["component_id"],
            ]
        },
    ).status_code == 422

    with db_factory() as db:
        history_count = db.query(StatusHistory).filter(
            StatusHistory.atm_id == atm_id
        ).all()
        assert len(history_count) == 1

    empty = client.put(
        f"/api/atms/{atm_id}/components",
        json={"component_ids": []},
    )
    assert empty.status_code == 200
    assert empty.json()["components"] == []
    assert client.get("/api/atms/999/components").status_code == 404


def test_status_update_normalizes_updates_current_status_and_records_changes(
    api: tuple[TestClient, sessionmaker],
) -> None:
    client, db_factory = api
    atm_id, component_ids = create_atm_with_components(
        client,
        db_factory,
        ["NETWORK", "CASH", "PRINTER"],
    )
    batch = [
        {"component_id": component_ids[0], "status": "  normal "},
        {"component_id": component_ids[1], "status": "low"},
        {"component_id": component_ids[2], "status": " ERROR "},
    ]

    updated = client.post(
        f"/api/atms/{atm_id}/component-status",
        json={"statuses": batch},
    )
    assert updated.status_code == 200
    assert updated.json()["processed_count"] == 3
    assert updated.json()["changed_count"] == 3
    assert updated.json()["unchanged_count"] == 0
    assert updated.json()["atm_id"] == atm_id

    current = client.get(
        f"/api/atms/{atm_id}/component-status"
    ).json()["components"]
    assert [item["status"] for item in current] == ["NORMAL", "LOW", "ERROR"]
    assert [item["component_name"] for item in current] == [
        "NETWORK",
        "CASH",
        "PRINTER",
    ]

    with db_factory() as db:
        assert db.query(StatusHistory).filter(
            StatusHistory.atm_id == atm_id
        ).count() == 3
        assignment = db.query(ATMComponentStatus).filter(
            ATMComponentStatus.atm_id == atm_id,
            ATMComponentStatus.component_id == component_ids[0],
        ).one()
        assignment.last_updated = datetime(2000, 1, 1)
        db.commit()

    unchanged = client.post(
        f"/api/atms/{atm_id}/component-status",
        json={"statuses": batch},
    )
    assert unchanged.status_code == 200
    assert unchanged.json()["processed_count"] == 3
    assert unchanged.json()["changed_count"] == 0
    assert unchanged.json()["unchanged_count"] == 3

    current = client.get(
        f"/api/atms/{atm_id}/component-status"
    ).json()["components"]
    assert datetime.fromisoformat(current[0]["last_updated"]).year > 2000
    with db_factory() as db:
        assert db.query(StatusHistory).filter(
            StatusHistory.atm_id == atm_id
        ).count() == 3


def test_status_update_validates_batch_atm_components_and_assignment(
    api: tuple[TestClient, sessionmaker],
) -> None:
    client, db_factory = api
    atm_id, component_ids = create_atm_with_components(
        client,
        db_factory,
        ["NETWORK", "CASH"],
    )
    unassigned_id = create_component(client, "JPR")["component_id"]

    assert client.post(
        f"/api/atms/{atm_id}/component-status",
        json={"statuses": []},
    ).status_code == 422
    assert client.post(
        f"/api/atms/{atm_id}/component-status",
        json={
            "statuses": [
                {"component_id": component_ids[0], "status": "NORMAL"},
                {"component_id": component_ids[0], "status": "LOW"},
            ]
        },
    ).status_code == 422
    assert client.post(
        f"/api/atms/{atm_id}/component-status",
        json={"statuses": [{"component_id": 0, "status": "NORMAL"}]},
    ).status_code == 422
    assert client.post(
        f"/api/atms/{atm_id}/component-status",
        json={"statuses": [{"component_id": component_ids[0], "status": "  "}]},
    ).status_code == 422
    assert client.post(
        f"/api/atms/{atm_id}/component-status",
        json={"statuses": [{"component_id": component_ids[0], "status": "X" * 31}]},
    ).status_code == 422
    assert client.post(
        f"/api/atms/{atm_id}/component-status",
        json={
            "statuses": [{"component_id": component_ids[0], "status": "NORMAL", "extra": 1}]
        },
    ).status_code == 422
    assert client.post(
        f"/api/atms/{atm_id}/component-status",
        json={"statuses": [{"component_id": 999, "status": "NORMAL"}]},
    ).status_code == 422
    assert client.post(
        f"/api/atms/{atm_id}/component-status",
        json={"statuses": [{"component_id": unassigned_id, "status": "NORMAL"}]},
    ).status_code == 422
    assert client.post(
        "/api/atms/999/component-status",
        json={"statuses": [{"component_id": component_ids[0], "status": "NORMAL"}]},
    ).status_code == 404

    current = client.get(
        f"/api/atms/{atm_id}/component-status"
    ).json()["components"]
    assert [item["status"] for item in current] == ["UNKNOWN", "UNKNOWN"]
    with db_factory() as db:
        assert db.query(StatusHistory).filter(
            StatusHistory.atm_id == atm_id
        ).count() == 0


def test_component_status_get_handles_empty_and_missing_atms(
    api: tuple[TestClient, sessionmaker],
) -> None:
    client, db_factory = api
    atm_id, _ = create_atm_with_components(client, db_factory, [], "ATM-EMPTY")

    response = client.get(f"/api/atms/{atm_id}/component-status")
    assert response.status_code == 200
    assert response.json() == {"atm_id": atm_id, "components": []}
    assert client.get("/api/atms/999/component-status").status_code == 404


def test_status_history_filter_order_pagination_and_validation(
    api: tuple[TestClient, sessionmaker],
) -> None:
    client, db_factory = api
    atm_id, component_ids = create_atm_with_components(
        client,
        db_factory,
        ["NETWORK", "CASH"],
        "ATM-HISTORY",
    )
    reports = [
        (component_ids[0], "NORMAL"),
        (component_ids[1], "LOW"),
        (component_ids[0], "ERROR"),
        (component_ids[1], "NORMAL"),
    ]
    for component_id, status_value in reports:
        response = client.post(
            f"/api/atms/{atm_id}/component-status",
            json={
                "statuses": [
                    {"component_id": component_id, "status": status_value}
                ]
            },
        )
        assert response.status_code == 200

    history_response = client.get(
        f"/api/atms/{atm_id}/component-status/history",
        params={"limit": 100},
    )
    assert history_response.status_code == 200
    history = history_response.json()
    assert [item["component_id"] for item in history] == [
        component_ids[1],
        component_ids[0],
        component_ids[1],
        component_ids[0],
    ]
    assert [item["status"] for item in history] == [
        "NORMAL",
        "ERROR",
        "LOW",
        "NORMAL",
    ]
    assert [item["history_id"] for item in history] == sorted(
        [item["history_id"] for item in history],
        reverse=True,
    )
    assert all(item["component_name"] in {"NETWORK", "CASH"} for item in history)

    filtered = client.get(
        f"/api/atms/{atm_id}/component-status/history",
        params={"component_id": component_ids[0]},
    ).json()
    assert [item["status"] for item in filtered] == ["ERROR", "NORMAL"]
    paged = client.get(
        f"/api/atms/{atm_id}/component-status/history",
        params={"limit": 2, "offset": 1},
    ).json()
    assert [item["status"] for item in paged] == ["ERROR", "LOW"]

    assert client.get(
        f"/api/atms/{atm_id}/component-status/history",
        params={"limit": 0},
    ).status_code == 422
    assert client.get(
        f"/api/atms/{atm_id}/component-status/history",
        params={"limit": 101},
    ).status_code == 422
    assert client.get(
        f"/api/atms/{atm_id}/component-status/history",
        params={"offset": -1},
    ).status_code == 422
    assert client.get(
        f"/api/atms/{atm_id}/component-status/history",
        params={"component_id": 0},
    ).status_code == 422
    assert client.get("/api/atms/999/component-status/history").status_code == 404

    empty_atm_id, _ = create_atm_with_components(
        client,
        db_factory,
        [],
        "ATM-NO-HISTORY",
    )
    assert client.get(
        f"/api/atms/{empty_atm_id}/component-status/history"
    ).json() == []


def test_status_batch_rolls_back_all_updates_when_a_write_fails(
    api: tuple[TestClient, sessionmaker],
) -> None:
    client, db_factory = api
    atm_id, component_ids = create_atm_with_components(
        client,
        db_factory,
        ["NETWORK", "CASH"],
        "ATM-STATUS-ROLLBACK",
    )

    class FailingSession(Session):
        history_add_count = 0

        def add(self, instance, _warn: bool = True) -> None:
            if isinstance(instance, StatusHistory):
                self.history_add_count += 1
                if self.history_add_count == 2:
                    raise RuntimeError("Injected history failure")
            super().add(instance, _warn=_warn)

    failing_factory = sessionmaker(
        bind=db_factory.kw["bind"],
        class_=FailingSession,
        expire_on_commit=False,
    )

    def failing_get_db() -> Generator[Session, None, None]:
        db = failing_factory()
        try:
            yield db
        finally:
            db.close()

    original_override = app.dependency_overrides[get_db]
    app.dependency_overrides[get_db] = failing_get_db
    try:
        response = client.post(
            f"/api/atms/{atm_id}/component-status",
            json={
                "statuses": [
                    {"component_id": component_ids[0], "status": "NORMAL"},
                    {"component_id": component_ids[1], "status": "LOW"},
                ]
            },
        )
    finally:
        app.dependency_overrides[get_db] = original_override

    assert response.status_code == 500
    current = client.get(
        f"/api/atms/{atm_id}/component-status"
    ).json()["components"]
    assert [item["status"] for item in current] == ["UNKNOWN", "UNKNOWN"]
    with db_factory() as db:
        assert db.query(StatusHistory).filter(
            StatusHistory.atm_id == atm_id
        ).count() == 0
