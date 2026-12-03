from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, get_db
from main import app
from models.atm import ATM
from models.branch import Branch
from models.component import Component
from models.incident import Incident
from models.incident_action import IncidentAction
from models.user import User

TEST_JWT_SECRET = "test-only-secret-key-for-incident-api-32-bytes"
TEST_JWT_ALGORITHM = "HS256"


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


def create_branch(db_factory: sessionmaker[Session], name: str) -> int:
    with db_factory() as db:
        branch = Branch(
            branch_code=f"BR-{name.upper()}",
            branch_name=f"{name} Branch",
            city="Test City",
        )
        db.add(branch)
        db.commit()
        return branch.branch_id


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


def create_incident(
    db_factory: sessionmaker[Session],
    *,
    atm_id: int,
    incident_type: str = "LOW_CASH",
    severity: str = "MEDIUM",
    status: str = "OPEN",
    detected_at: datetime | None = None,
    component_id: int | None = None,
) -> int:
    with db_factory() as db:
        incident = Incident(
            atm_id=atm_id,
            component_id=component_id,
            incident_type=incident_type,
            severity=severity,
            status=status,
            detected_at=detected_at or datetime(2026, 12, 3, 10, 0, 0),
        )
        db.add(incident)
        db.commit()
        return incident.incident_id


def create_component(db_factory: sessionmaker[Session], name: str) -> int:
    with db_factory() as db:
        component = Component(component_name=name)
        db.add(component)
        db.commit()
        return component.component_id


def create_user(
    db_factory: sessionmaker[Session],
    *,
    full_name: str,
    role: str,
    branch_id: int | None = None,
    is_active: bool = True,
) -> int:
    with db_factory() as db:
        user = User(
            full_name=full_name,
            email=f"{full_name.lower().replace(' ', '.')}@example.com",
            password_hash="test-hash",
            role=role,
            is_active=is_active,
            branch_id=branch_id,
        )
        db.add(user)
        db.commit()
        return user.user_id


def create_access_token(
    subject_user_id: int,
    *,
    secret: str = TEST_JWT_SECRET,
    expires_at: datetime | None = None,
    **claims: object,
) -> str:
    payload: dict[str, object] = {
        "sub": str(subject_user_id),
        "exp": expires_at or datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    payload.update(claims)
    return jwt.encode(payload, secret, algorithm=TEST_JWT_ALGORITHM)


def auth_headers(subject_user_id: int, **claims: object) -> dict[str, str]:
    return {
        "Authorization": (
            f"Bearer {create_access_token(subject_user_id, **claims)}"
        ),
    }


def test_ceo_lists_incidents_across_branches(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    first_branch = create_branch(db_factory, "one")
    second_branch = create_branch(db_factory, "two")
    first_atm = create_atm(db_factory, atm_code="ATM-ONE", branch_id=first_branch)
    second_atm = create_atm(db_factory, atm_code="ATM-TWO", branch_id=second_branch)
    create_incident(db_factory, atm_id=first_atm)
    create_incident(db_factory, atm_id=second_atm)
    ceo_id = create_user(
        db_factory,
        full_name="Chief Executive",
        role="CEO",
        branch_id=None,
    )

    response = client.get(
        "/api/incidents/",
        headers=auth_headers(ceo_id, role="MANAGER", branch_id=999),
    )

    assert response.status_code == 200
    assert {item["branch"]["branch_id"] for item in response.json()} == {
        first_branch,
        second_branch,
    }


def test_manager_list_is_branch_scoped_before_pagination(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    own_branch = create_branch(db_factory, "manager")
    other_branch = create_branch(db_factory, "other")
    own_atm = create_atm(db_factory, atm_code="ATM-OWN", branch_id=own_branch)
    other_atm = create_atm(db_factory, atm_code="ATM-OTHER", branch_id=other_branch)
    null_branch_atm = create_atm(
        db_factory,
        atm_code="ATM-NULL",
        branch_id=None,
    )
    create_incident(
        db_factory,
        atm_id=own_atm,
        detected_at=datetime(2026, 12, 3, 9, 0, 0),
    )
    create_incident(
        db_factory,
        atm_id=other_atm,
        detected_at=datetime(2026, 12, 3, 12, 0, 0),
    )
    create_incident(
        db_factory,
        atm_id=null_branch_atm,
        detected_at=datetime(2026, 12, 3, 13, 0, 0),
    )
    manager_id = create_user(
        db_factory,
        full_name="Branch Manager",
        role="MANAGER",
        branch_id=own_branch,
    )

    response = client.get(
        "/api/incidents/?limit=1&offset=0",
        headers=auth_headers(manager_id, branch_id=other_branch),
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["atm_id"] == own_atm
    assert response.json()[0]["branch"]["branch_id"] == own_branch


def test_manager_with_null_branch_sees_no_incidents(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory, "assigned")
    atm_id = create_atm(db_factory, atm_code="ATM-ASSIGNED", branch_id=branch_id)
    create_incident(db_factory, atm_id=atm_id)
    manager_id = create_user(
        db_factory,
        full_name="Unassigned Manager",
        role="MANAGER",
        branch_id=None,
    )

    response = client.get(
        "/api/incidents/",
        headers=auth_headers(manager_id),
    )

    assert response.status_code == 200
    assert response.json() == []


def test_incident_list_filters_and_orders_before_pagination(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory, "filters")
    atm_id = create_atm(db_factory, atm_code="ATM-FILTER", branch_id=branch_id)
    component_id = create_component(db_factory, "CASH-FILTER")
    older_id = create_incident(
        db_factory,
        atm_id=atm_id,
        incident_type="LOW_CASH",
        severity="MEDIUM",
        status="OPEN",
        detected_at=datetime(2026, 12, 3, 9, 0, 0),
        component_id=component_id,
    )
    newer_id = create_incident(
        db_factory,
        atm_id=atm_id,
        incident_type="NETWORK",
        severity="HIGH",
        status="CLOSED",
        detected_at=datetime(2026, 12, 3, 11, 0, 0),
        component_id=None,
    )
    same_time_newer_id = create_incident(
        db_factory,
        atm_id=atm_id,
        incident_type="LOW_CASH",
        severity="LOW",
        status="OPEN",
        detected_at=datetime(2026, 12, 3, 11, 0, 0),
    )
    ceo_id = create_user(db_factory, full_name="Filter CEO", role="CEO")

    response = client.get(
        "/api/incidents/?atm_id="
        f"{atm_id}&component_id={component_id}&severity=MEDIUM&status=OPEN"
        "&incident_type=LOW_CASH&branch_id="
        f"{branch_id}&limit=1&offset=0",
        headers=auth_headers(ceo_id),
    )

    assert response.status_code == 200
    assert [item["incident_id"] for item in response.json()] == [older_id]

    paged = client.get(
        "/api/incidents/?limit=1&offset=0",
        headers=auth_headers(ceo_id),
    )
    assert paged.status_code == 200
    assert paged.json()[0]["incident_id"] == same_time_newer_id
    assert same_time_newer_id > newer_id


def test_incident_list_returns_empty_for_no_matches(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    ceo_id = create_user(db_factory, full_name="Empty CEO", role="CEO")

    response = client.get(
        "/api/incidents/?status=OPEN",
        headers=auth_headers(ceo_id),
    )

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "query",
    [
        "limit=0",
        "limit=101",
        "offset=-1",
        "atm_id=0",
        "component_id=0",
        "branch_id=0",
        "status=" + ("S" * 21),
        "severity=" + ("S" * 21),
        "incident_type=" + ("T" * 101),
        "status=%20%20",
    ],
)
def test_incident_list_rejects_invalid_filters_and_pagination(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    query: str,
) -> None:
    client, db_factory, _ = api
    ceo_id = create_user(db_factory, full_name=f"Invalid CEO {len(query)}", role="CEO")

    response = client.get(
        f"/api/incidents/?{query}",
        headers=auth_headers(ceo_id),
    )

    assert response.status_code == 422


def test_ceo_reads_detail_across_branches_with_chronological_actions(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory, "detail")
    atm_id = create_atm(db_factory, atm_code="ATM-DETAIL", branch_id=branch_id)
    incident_id = create_incident(db_factory, atm_id=atm_id)
    with db_factory() as db:
        db.add_all(
            [
                IncidentAction(
                    incident_id=incident_id,
                    action_description="Later",
                    action_taken_by="Operator",
                    action_time=datetime(2026, 12, 3, 12, 0, 0),
                ),
                IncidentAction(
                    incident_id=incident_id,
                    action_description="Earlier",
                    action_taken_by="Operator",
                    action_time=datetime(2026, 12, 3, 10, 0, 0),
                ),
            ],
        )
        db.commit()
    ceo_id = create_user(db_factory, full_name="Detail CEO", role="CEO")

    response = client.get(
        f"/api/incidents/{incident_id}",
        headers=auth_headers(ceo_id),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["branch"]["branch_id"] == branch_id
    assert [action["action_description"] for action in body["actions"]] == [
        "Earlier",
        "Later",
    ]
    assert "password_hash" not in body


@pytest.mark.parametrize("branch_kind", ["other", "null"])
def test_manager_cannot_read_other_or_null_branch_incident(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    branch_kind: str,
) -> None:
    client, db_factory, _ = api
    own_branch = create_branch(db_factory, "manager-scope")
    incident_branch = (
        create_branch(db_factory, "other-scope")
        if branch_kind == "other"
        else None
    )
    atm_id = create_atm(
        db_factory,
        atm_code=f"ATM-{branch_kind.upper()}",
        branch_id=incident_branch,
    )
    incident_id = create_incident(db_factory, atm_id=atm_id)
    manager_id = create_user(
        db_factory,
        full_name=f"Manager {branch_kind}",
        role="MANAGER",
        branch_id=own_branch,
    )

    response = client.get(
        f"/api/incidents/{incident_id}",
        headers=auth_headers(manager_id),
    )

    assert response.status_code == 404


def test_missing_incident_detail_returns_404(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    ceo_id = create_user(db_factory, full_name="Missing CEO", role="CEO")

    response = client.get(
        "/api/incidents/999",
        headers=auth_headers(ceo_id),
    )

    assert response.status_code == 404


def test_manager_action_for_inaccessible_incident_returns_404(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    own_branch = create_branch(db_factory, "action-own")
    other_branch = create_branch(db_factory, "action-other")
    atm_id = create_atm(db_factory, atm_code="ATM-ACTION-OTHER", branch_id=other_branch)
    incident_id = create_incident(db_factory, atm_id=atm_id)
    manager_id = create_user(
        db_factory,
        full_name="Action Manager",
        role="MANAGER",
        branch_id=own_branch,
    )

    response = client.post(
        f"/api/incidents/{incident_id}/actions",
        json={"action_description": "Investigated"},
        headers=auth_headers(manager_id),
    )

    assert response.status_code == 404
    with db_factory() as db:
        assert db.query(IncidentAction).count() == 0


def test_missing_incident_action_returns_404(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    ceo_id = create_user(db_factory, full_name="Missing Action CEO", role="CEO")

    response = client.post(
        "/api/incidents/999/actions",
        json={"action_description": "Investigated"},
        headers=auth_headers(ceo_id),
    )

    assert response.status_code == 404


def test_action_uses_authenticated_database_name_and_preserves_incident(
    api: tuple[TestClient, sessionmaker[Session], Engine],
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory, "action-create")
    atm_id = create_atm(db_factory, atm_code="ATM-ACTION", branch_id=branch_id)
    incident_id = create_incident(db_factory, atm_id=atm_id)
    ceo_id = create_user(
        db_factory,
        full_name="Authenticated CEO",
        role="CEO",
    )

    response = client.post(
        f"/api/incidents/{incident_id}/actions",
        json={"action_description": "  Refilled cash  "},
        headers=auth_headers(ceo_id, full_name="Forged Name", user_id=999),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["action_description"] == "Refilled cash"
    assert body["action_taken_by"] == "Authenticated CEO"
    assert "password_hash" not in body
    with db_factory() as db:
        incident = db.query(Incident).filter(
            Incident.incident_id == incident_id,
        ).one()
        assert incident.status == "OPEN"
        assert incident.incident_type == "LOW_CASH"
        assert db.query(IncidentAction).filter(
            IncidentAction.incident_id == incident_id,
        ).count() == 1


@pytest.mark.parametrize(
    "payload",
    [
        {"action_description": "Valid", "action_taken_by": "Impersonator"},
        {"action_description": "Valid", "user_id": 999},
        {"action_description": "   "},
        {"action_description": "A" * 256},
    ],
)
def test_action_rejects_invalid_or_client_supplied_actor(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    payload: dict[str, str],
) -> None:
    client, db_factory, _ = api
    branch_id = create_branch(db_factory, "invalid-action")
    atm_id = create_atm(
        db_factory,
        atm_code=f"ATM-INVALID-{len(payload)}-{len(str(payload))}",
        branch_id=branch_id,
    )
    incident_id = create_incident(db_factory, atm_id=atm_id)
    ceo_id = create_user(
        db_factory,
        full_name=f"Invalid Actor {len(str(payload))}",
        role="CEO",
    )

    response = client.post(
        f"/api/incidents/{incident_id}/actions",
        json=payload,
        headers=auth_headers(ceo_id),
    )

    assert response.status_code == 422
    with db_factory() as db:
        assert db.query(IncidentAction).count() == 0


@pytest.mark.parametrize(
    ("role", "is_active", "expected_status"),
    [
        ("MANAGER", False, 403),
        ("OPERATOR", True, 403),
    ],
)
def test_inactive_and_unsupported_users_are_denied(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    role: str,
    is_active: bool,
    expected_status: int,
) -> None:
    client, db_factory, _ = api
    user_id = create_user(
        db_factory,
        full_name=f"Denied {role} {is_active}",
        role=role,
        is_active=is_active,
    )

    response = client.get(
        "/api/incidents/",
        headers=auth_headers(user_id),
    )

    assert response.status_code == expected_status


@pytest.mark.parametrize("token_kind", ["missing", "malformed", "invalid", "expired"])
def test_invalid_or_missing_tokens_are_rejected(
    api: tuple[TestClient, sessionmaker[Session], Engine],
    token_kind: str,
) -> None:
    client, db_factory, _ = api
    ceo_id = create_user(db_factory, full_name=f"Token CEO {token_kind}", role="CEO")
    if token_kind == "missing":
        headers = {}
    elif token_kind == "malformed":
        headers = {"Authorization": "Bearer not-a-jwt"}
    elif token_kind == "invalid":
        headers = {
            "Authorization": (
                "Bearer "
                + create_access_token(
                    ceo_id,
                    secret="wrong-test-secret-key-that-is-at-least-32-bytes",
                )
            ),
        }
    else:
        headers = {
            "Authorization": (
                "Bearer "
                + create_access_token(
                    ceo_id,
                    expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                )
            ),
        }

    response = client.get("/api/incidents/", headers=headers)

    assert response.status_code == 401


def test_only_approved_incident_paths_are_registered() -> None:
    paths = app.openapi()["paths"]

    assert "/api/incidents/" in paths
    assert "/api/incidents/{incident_id}" in paths
    assert "/api/incidents/{incident_id}/actions" in paths
    assert "patch" not in paths["/api/incidents/{incident_id}"]
    action_schema_ref = (
        paths["/api/incidents/{incident_id}/actions"]["post"]["requestBody"]
        ["content"]["application/json"]["schema"]["$ref"]
    )
    action_schema_name = action_schema_ref.rsplit("/", 1)[-1]
    assert set(
        app.openapi()["components"]["schemas"][action_schema_name]["properties"]
    ) == {"action_description"}
