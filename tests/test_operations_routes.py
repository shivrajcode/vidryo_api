import hashlib
from types import SimpleNamespace
from urllib import response
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.auth import User, get_current_user
from app.main import app


ENDPOINTS = [
    "/api/operations/transport",
    "/api/operations/reception",
    "/api/operations/library",
    "/api/operations/canteen",
]


def make_user(role, school_id=None):
    return User(
        id=uuid4(),
        school_id=school_id,
        role=role,
        full_name="Test User",
        preferred_language="en",
    )


class MockQuery:
    def __init__(self, school):
        self.school = school

    def select(self, *args, **kwargs):
        return self

    def eq(self, *args, **kwargs):
        return self

    def maybe_single(self):
        return self

    async def execute(self):
        return SimpleNamespace(data=self.school)

class MockSupabase:
    def __init__(self, school):
        self.school = school

    def table(self, name):
        assert name == "schools"
        return MockQuery(self.school)

class MockBoardingQuery:
    def __init__(self, data):
        self.data = data

    def select(self, *args, **kwargs):
        return self

    def eq(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def in_(self, *args, **kwargs):
        return self

    async def execute(self):
        return SimpleNamespace(data=self.data)

class MockBoardingSupabase:
    def __init__(self, school_id, route_id):
        self.tables = {
            "transport_routes": [
                {
                    "id": str(route_id),
                }
            ],
            "student_transport": [],
            "boarding_events": [],
        }

    def table(self, name):
        if name not in self.tables:
            raise AssertionError(f"Unexpected table: {name}")

        return MockBoardingQuery(self.tables[name])

@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_super_admin_access_with_valid_school(monkeypatch, endpoint):
    import app.modules.operations.school_context as context

    school_id = uuid4()
    user = make_user("super_admin")

    monkeypatch.setattr(
        context,
        "get_supabase",
        lambda: MockSupabase({
            "id": str(school_id),
            "is_active": True,
        }),
    )

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        with TestClient(app) as client:
            response = client.get(
                endpoint,
                headers={"X-School-ID": str(school_id)},
            )

        assert response.status_code == 200
        assert response.json()["school_id"] == str(school_id)
        assert response.json()["access"] == "granted"
        assert response.json()["read_only"] is True
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_super_admin_access_without_school_is_rejected(endpoint):
    user = make_user("super_admin")
    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.get(endpoint)

        assert response.status_code == 400
    finally:
        app.dependency_overrides.pop(get_current_user, None)

@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_school_admin_uses_assigned_school(endpoint):
    school_id = uuid4()
    user = make_user("school_admin", school_id)
    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.get(endpoint)

        assert response.status_code == 200
        assert response.json()["school_id"] == str(school_id)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_student_cannot_access_reception():
    user = make_user("student", uuid4())
    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.get("/api/operations/reception")

        assert response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)

class MockGPSDeviceQuery:
    def __init__(self):
        self.inserted_data = None

    def insert(self, data):
        self.inserted_data = data
        return self

    def select(self, *args, **kwargs):
        return self

    def single(self):
        return self

    async def execute(self):
        device = {
            "id": str(uuid4()),
            **{
                key: value
                for key, value in self.inserted_data.items()
                if key != "token_hash"
            },
            "is_active": True,
            "created_at": "2026-12-24T00:00:00+00:00",
        }
        return SimpleNamespace(data=device)

class MockGPSDeviceSupabase:
    def __init__(self):
        self.query = MockGPSDeviceQuery()
        self.staff_records = []
        self.school_records = []

    def table(self, name):
        if name == "bus_tracking_devices":
            return self.query

        if name == "staff_members":
            return MockStaffMemberQuery(self.staff_records)

        if name == "schools":
            return MockSchoolQuery(self.school_records)

        raise AssertionError(f"Unexpected table: {name}")

class MockSchoolQuery:
    def __init__(self, records):
        self.records = records

    def select(self, *args, **kwargs):
        return self

    def eq(self, *args, **kwargs):
        return self

    def maybe_single(self):
        return self

    async def execute(self):
        school = self.records[0] if self.records else None
        return SimpleNamespace(data=school)

class MockStaffMemberQuery:
    def __init__(self, records):
        self.records = records

    def select(self, *args, **kwargs):
        return self

    def eq(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    async def execute(self):
        return SimpleNamespace(data=self.records)

def test_school_admin_can_register_gps_device(monkeypatch):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    route_id = uuid4()
    user = make_user("school_admin", school_id)
    mock_supabase = MockGPSDeviceSupabase()

    mock_supabase.school_records = [
    {
        "id": str(school_id),
        "is_active": True,
    }
]

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/transport/gps/devices",
                json={
                    "device_type": "gps_tracker",
                    "device_name": "Bus GPS Test",
                    "route_id": str(route_id),
                    "staff_member_id": None,
                },
            )

        assert response.status_code == 201

        body = response.json()
        assert body["device"]["device_name"] == "Bus GPS Test"
        assert body["device"]["school_id"] == str(school_id)
        assert body["device"]["route_id"] == str(route_id)

        # Token must be returned once.
        token = body["device_token"]
        assert isinstance(token, str)
        assert len(token) > 30

        # Only the SHA-256 hash may be stored.
        stored_hash = mock_supabase.query.inserted_data["token_hash"]
        assert stored_hash == hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest()

        # The database hash must not be returned.
        assert "token_hash" not in body["device"]

        # Secret-bearing responses must not be cached.
        assert response.headers["cache-control"] == "no-store"

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_transport_staff_can_register_own_driver_phone(monkeypatch):
    import app.modules.operations.router as operations_router
    import app.modules.operations.permissions as operations_permissions

    school_id = uuid4()
    staff_member_id = uuid4()
    user = make_user("staff", school_id)

    mock_supabase = MockGPSDeviceSupabase()
    mock_supabase.staff_records = [
        {
            "id": str(staff_member_id),
            "department": " Transport ",
            "is_active": True,
        }
    ]

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    monkeypatch.setattr(
        operations_permissions,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/transport/gps/devices",
                json={
                    "device_type": "driver_phone",
                    "device_name": "Android Test Phone",
                    "route_id": None,
                    "staff_member_id": None,
                },
            )

        assert response.status_code == 201

        body = response.json()

        assert body["device"]["device_type"] == "driver_phone"
        assert body["device"]["device_name"] == "Android Test Phone"
        assert body["device"]["staff_member_id"] == str(staff_member_id)
        assert body["device"]["school_id"] == str(school_id)

        assert isinstance(body["device_token"], str)
        assert len(body["device_token"]) > 30

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_reception_staff_cannot_register_driver_phone(monkeypatch):
    import app.modules.operations.router as operations_router
    import app.modules.operations.permissions as operations_permissions

    school_id = uuid4()
    user = make_user("staff", school_id)

    mock_supabase = MockGPSDeviceSupabase()
    mock_supabase.staff_records = [
        {
            "id": str(uuid4()),
            "department": "reception",
            "is_active": True,
        }
    ]

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    monkeypatch.setattr(
        operations_permissions,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/transport/gps/devices",
                json={
                    "device_type": "driver_phone",
                    "device_name": "Unauthorized Reception Phone",
                    "route_id": None,
                    "staff_member_id": None,
                },
            )

        assert response.status_code == 403

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_transport_staff_without_staff_record_cannot_register_driver_phone(
    monkeypatch,
):
    import app.modules.operations.router as operations_router
    import app.modules.operations.permissions as operations_permissions

    school_id = uuid4()
    user = make_user("staff", school_id)

    mock_supabase = MockGPSDeviceSupabase()
    mock_supabase.staff_records = []

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    monkeypatch.setattr(
        operations_permissions,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/transport/gps/devices",
                json={
                    "device_type": "driver_phone",
                    "device_name": "Unassigned Android Phone",
                    "route_id": None,
                    "staff_member_id": None,
                },
            )

        assert response.status_code == 403

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_transport_staff_with_duplicate_records_cannot_register_driver_phone(
    monkeypatch,
):
    import app.modules.operations.router as operations_router
    import app.modules.operations.permissions as operations_permissions

    school_id = uuid4()
    user = make_user("staff", school_id)

    mock_supabase = MockGPSDeviceSupabase()
    mock_supabase.staff_records = [
        {
            "id": str(uuid4()),
            "department": "transport",
            "is_active": True,
        },
        {
            "id": str(uuid4()),
            "department": "transport",
            "is_active": True,
        },
    ]

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    monkeypatch.setattr(
        operations_permissions,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/transport/gps/devices",
                json={
                    "device_type": "driver_phone",
                    "device_name": "Duplicate Staff Test Phone",
                    "route_id": None,
                    "staff_member_id": None,
                },
            )

        assert response.status_code == 403

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_school_admin_cannot_register_driver_phone_without_staff_member(
    monkeypatch,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    user = make_user("school_admin", school_id)

    mock_supabase = MockGPSDeviceSupabase()

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/transport/gps/devices",
                json={
                    "device_type": "driver_phone",
                    "device_name": "Admin Test Phone",
                    "route_id": None,
                    "staff_member_id": None,
                },
            )

        assert response.status_code == 400

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_school_admin_can_register_driver_phone_for_transport_staff(
    monkeypatch,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    user = make_user("school_admin", school_id)
    staff_member_id = uuid4()

    mock_supabase = MockGPSDeviceSupabase()
    mock_supabase.staff_records = [
        {
            "id": str(staff_member_id),
            "department": "Transport",
            "is_active": True,
        }
    ]

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/transport/gps/devices",
                json={
                    "device_type": "driver_phone",
                    "device_name": "Admin Driver Phone",
                    "route_id": None,
                    "staff_member_id": str(staff_member_id),
                },
            )

        assert response.status_code == 201
        assert response.json()["device"]["staff_member_id"] == str(
            staff_member_id
        )

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_school_admin_cannot_register_driver_phone_for_reception_staff(
    monkeypatch,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    user = make_user("school_admin", school_id)
    staff_member_id = uuid4()

    mock_supabase = MockGPSDeviceSupabase()
    mock_supabase.staff_records = [
        {
            "id": str(staff_member_id),
            "department": "Reception",
            "is_active": True,
        }
    ]

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/transport/gps/devices",
                json={
                    "device_type": "driver_phone",
                    "device_name": "Reception Phone",
                    "route_id": None,
                    "staff_member_id": str(staff_member_id),
                },
            )

        assert response.status_code == 400

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_super_admin_can_register_driver_phone_for_transport_staff(
    monkeypatch,
):
    import app.modules.operations.router as operations_router
    import app.modules.operations.school_context as school_context

    school_id = uuid4()
    user = make_user("super_admin", None)
    staff_member_id = uuid4()

    mock_supabase = MockGPSDeviceSupabase()
    mock_supabase.staff_records = [
        {
            "id": str(staff_member_id),
            "department": "Transport",
            "is_active": True,
        }
    ]
    mock_supabase.school_records = [
    {
        "id": str(school_id),
        "is_active": True,
    }
]

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )
    monkeypatch.setattr(
        school_context,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/transport/gps/devices",
                headers={"X-School-ID": str(school_id)},
                json={
                    "device_type": "driver_phone",
                    "device_name": "Super Admin Driver Phone",
                    "route_id": None,
                    "staff_member_id": str(staff_member_id),
                },
            )

        assert response.status_code == 201, response.text
        assert response.json()["device"]["staff_member_id"] == str(
            staff_member_id
        )
        assert response.json()["device"]["school_id"] == str(school_id)

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_student_cannot_register_gps_device():
    user = make_user("student", uuid4())
    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/transport/gps/devices",
                json={
                    "device_type": "gps_tracker",
                    "device_name": "Unauthorized GPS",
                    "route_id": str(uuid4()),
                    "staff_member_id": None,
                },
            )

        assert response.status_code == 403

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_gps_location_rejects_missing_device_token():
    with TestClient(app) as client:
        response = client.post(
            "/api/operations/transport/gps/locations",
            json={
                "route_id": str(uuid4()),
                "lat": 27.7172,
                "lng": 85.3240,
                "speed_kmh": 20,
            },
        )

    assert response.status_code == 401

def test_gps_location_rejects_invalid_device_token(monkeypatch):
    import app.modules.operations.router as operations_router

    class InvalidTokenQuery:
        def select(self, *args, **kwargs):
            return self

        def eq(self, *args, **kwargs):
            return self

        def limit(self, *args, **kwargs):
            return self

        async def execute(self):
            return SimpleNamespace(data=[])

    class InvalidTokenSupabase:
        def table(self, name):
            assert name == "bus_tracking_devices"
            return InvalidTokenQuery()

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: InvalidTokenSupabase(),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/operations/transport/gps/locations",
            headers={"Authorization": "Bearer invalid-test-token"},
            json={
                "route_id": str(uuid4()),
                "lat": 27.7172,
                "lng": 85.3240,
                "speed_kmh": 20,
            },
        )

    assert response.status_code == 401

def test_authenticated_gps_device_can_submit_location(monkeypatch):
    import hashlib
    import app.modules.operations.router as operations_router

    device_token = "valid-test-gps-device-token"
    school_id = str(uuid4())
    device_id = str(uuid4())
    route_id = str(uuid4())

    token_hash = hashlib.sha256(
        device_token.encode("utf-8")
    ).hexdigest()

    class MockGPSQuery:
        def __init__(self, table):
            self.table_name = table
            self.inserted_data = None

        def select(self, *args, **kwargs):
            return self

        def eq(self, *args, **kwargs):
            return self

        def limit(self, *args, **kwargs):
            return self

        def insert(self, data):
            self.inserted_data = data
            return self

        def single(self):
            return self

        async def execute(self):
            if self.table_name == "bus_tracking_devices":
                return SimpleNamespace(
                    data=[{
                        "id": device_id,
                        "school_id": school_id,
                        "device_type": "gps_tracker",
                        "route_id": route_id,
                        "staff_member_id": None,
                        "is_active": True,
                    }]
                )

            return SimpleNamespace(
                data={
                    "id": 1,
                    **self.inserted_data,
                    "recorded_at": "2026-12-24T00:00:00+00:00",
                }
            )

    class MockGPSSupabase:
        def __init__(self):
            self.queries = {}

        def table(self, name):
            assert name in {
                "bus_tracking_devices",
                "bus_locations",
            }
            self.queries.setdefault(name, MockGPSQuery(name))
            return self.queries[name]

    mock_supabase = MockGPSSupabase()

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/operations/transport/gps/locations",
            headers={
                "Authorization": f"Bearer {device_token}",
            },
            json={
                "route_id": route_id,
                "lat": 27.7172,
                "lng": 85.3240,
                "speed_kmh": 20,
            },
        )

    assert response.status_code == 201

    body = response.json()
    assert body["location"]["school_id"] == school_id
    assert body["location"]["device_id"] == device_id
    assert body["location"]["route_id"] == route_id

    inserted = mock_supabase.queries["bus_locations"].inserted_data

    assert inserted["school_id"] == school_id
    assert inserted["device_id"] == device_id
    assert inserted["route_id"] == route_id
    assert inserted["lat"] == 27.7172
    assert inserted["lng"] == 85.3240
    assert inserted["speed_kmh"] == 20
    assert "token_hash" not in inserted


class MockDriverAssignmentQuery:
    def __init__(self):
        self.inserted_data = None
        self.updated_data = None
        self.filters = {}
        self.operation = None

    def insert(self, data):
        self.operation = "insert"
        self.inserted_data = data
        return self

    def update(self, data):
        self.operation = "update"
        self.updated_data = data
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def is_(self, key, value):
        self.filters[key] = value
        return self

    def select(self, *args, **kwargs):
        return self

    def single(self):
        return self

    async def execute(self):
        data = self.inserted_data or self.updated_data or {}

        assignment = {
            "id": str(uuid4()),
            **data,
            "ends_at": data.get("ends_at"),
            "created_at": "2026-12-28T00:00:00+05:45",
        }

        if self.operation == "insert":
            return SimpleNamespace(data=assignment)

        return SimpleNamespace(data=[assignment])


class MockDriverAssignmentSupabase:
    def __init__(self):
        self.query = MockDriverAssignmentQuery()

    def table(self, name):
        assert name == "bus_driver_assignments"
        return self.query


def test_school_admin_can_create_driver_assignment(monkeypatch):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    route_id = uuid4()
    staff_member_id = uuid4()
    device_id = uuid4()

    user = make_user("school_admin", school_id)
    mock_supabase = MockDriverAssignmentSupabase()

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/transport/gps/assignments",
                json={
                    "route_id": str(route_id),
                    "staff_member_id": str(staff_member_id),
                    "device_id": str(device_id),
                    "starts_at": "2026-12-28T08:00:00+05:45",
                },
            )

        assert response.status_code == 201

        body = response.json()
        assignment = body["assignment"]

        assert assignment["school_id"] == str(school_id)
        assert assignment["route_id"] == str(route_id)
        assert assignment["staff_member_id"] == str(staff_member_id)
        assert assignment["device_id"] == str(device_id)
        assert assignment["created_by"] == str(user.id)

        inserted = mock_supabase.query.inserted_data
        assert inserted["created_by"] == str(user.id)
        assert inserted["school_id"] == str(school_id)

    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_school_admin_can_close_driver_assignment(monkeypatch):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    assignment_id = uuid4()
    user = make_user("school_admin", school_id)
    mock_supabase = MockDriverAssignmentSupabase()

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.patch(
                f"/api/operations/transport/gps/assignments/{assignment_id}/close",
                json={
                    "ends_at": "2026-12-28T16:00:00+05:45",
                },
            )

        assert response.status_code == 200

        assignment = response.json()["assignment"]

        assert assignment["ended_by"] == str(user.id)
        assert assignment["ends_at"] == "2026-12-28T16:00:00+05:45"

        query = mock_supabase.query
        assert query.updated_data["ended_by"] == str(user.id)
        assert query.filters["id"] == str(assignment_id)
        assert query.filters["school_id"] == str(school_id)
        assert query.filters["ends_at"] == "null"

    finally:
        app.dependency_overrides.pop(get_current_user, None)


class MockReceptionQuery:
    def __init__(self, supabase, table_name):
        self.supabase = supabase
        self.table_name = table_name
        self.filters = {}
        self.inserted_data = None
        self.operation = "select"

    def select(self, *args, **kwargs):
        self.operation = "select"
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def limit(self, *args, **kwargs):
        return self

    def insert(self, data):
        self.operation = "insert"
        self.inserted_data = data
        return self

    async def execute(self):
        records = self.supabase.records[self.table_name]

        if self.operation == "insert":
            if self.table_name == "pickup_releases":
                existing_release = next(
                    (
                        item
                        for item in records
                        if item.get("pickup_event_id")
                        == self.inserted_data.get("pickup_event_id")
                    ),
                    None,
                )

                if existing_release:
                    raise Exception(
                        "Unique constraint violation: pickup event already released"
                    )

            record = {
                "id": str(uuid4()),
                **self.inserted_data,
            }
            records.append(record)
            return SimpleNamespace(data=[record])

        matching = [
            record
            for record in records
            if all(
                str(record.get(key)) == str(value)
                for key, value in self.filters.items()
            )
        ]

        return SimpleNamespace(data=matching[:1] if self.filters else matching)

class MockReceptionSupabase:
    def __init__(self, student_id, school_id, authorized_pickups=None):
        self.records = {
            "students": [
                {
                    "id": str(student_id),
                    "school_id": str(school_id),
                }
            ],
            "authorized_pickups": authorized_pickups or [],
            "pickup_events": [],
            "pickup_releases": [],
        }

    def table(self, name):
        if name not in self.records:
            raise AssertionError(f"Unexpected table: {name}")

        return MockReceptionQuery(self, name)

def test_reception_records_authorized_pickup(monkeypatch):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    student_id = uuid4()
    pickup_id = uuid4()
    user = make_user("school_admin", school_id)

    mock_supabase = MockReceptionSupabase(
        student_id=student_id,
        school_id=school_id,
        authorized_pickups=[
            {
                "id": str(pickup_id),
                "school_id": str(school_id),
                "student_id": str(student_id),
                "person_name": "Sushila Adhikari",
                "phone": "9800000000",
                "is_active": True,
            }
        ],
    )

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    idempotency_key = uuid4()

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/reception/pickup-events",
                json={
                    "student_id": str(student_id),
                    "idempotency_key": str(idempotency_key),
                    "picked_by_name": "Sushila Adhikari",
                    "picked_by_phone": "9800000000",
                },
            )

        assert response.status_code == 200, response.text

        body = response.json()
        event = body["event"]

        assert body["release_authorized"] is False
        assert body["duplicate"] is False
        assert event["is_authorized"] is True
        assert event["is_unusual"] is False
        assert event["authorized_pickup_id"] == str(pickup_id)
        assert event["recorded_by"] == str(user.id)
        assert event["idempotency_key"] == str(idempotency_key)

        assert len(mock_supabase.records["pickup_events"]) == 1

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_reception_records_unauthorized_pickup_for_review(monkeypatch):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    student_id = uuid4()
    user = make_user("school_admin", school_id)

    mock_supabase = MockReceptionSupabase(
        student_id=student_id,
        school_id=school_id,
        authorized_pickups=[],
    )

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/reception/pickup-events",
                json={
                    "student_id": str(student_id),
                    "idempotency_key": str(uuid4()),
                    "picked_by_name": "Unknown Person",
                    "picked_by_phone": "9811111111",
                },
            )

        assert response.status_code == 200, response.text

        body = response.json()
        event = body["event"]

        assert body["release_authorized"] is False
        assert body["duplicate"] is False
        assert event["is_authorized"] is False
        assert event["is_unusual"] is True
        assert event["authorized_pickup_id"] is None
        assert event["flag_reason"] is not None

        assert len(mock_supabase.records["pickup_events"]) == 1

    finally:
        app.dependency_overrides.pop(get_current_user, None)

@pytest.mark.parametrize(
    "submitted_phone",
    [None, "9811111111"],
    ids=["missing-phone", "mismatched-phone"],
)
def test_reception_rejects_pickup_with_missing_or_mismatched_guardian_phone(
    monkeypatch,
    submitted_phone,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    student_id = uuid4()
    pickup_id = uuid4()
    user = make_user("school_admin", school_id)

    mock_supabase = MockReceptionSupabase(
        student_id=student_id,
        school_id=school_id,
        authorized_pickups=[
            {
                "id": str(pickup_id),
                "school_id": str(school_id),
                "student_id": str(student_id),
                "person_name": "Sushila Adhikari",
                "phone": "9800000000",
                "is_active": True,
            }
        ],
    )

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/reception/pickup-events",
                json={
                    "student_id": str(student_id),
                    "idempotency_key": str(uuid4()),
                    "picked_by_name": "Sushila Adhikari",
                    "picked_by_phone": submitted_phone,
                },
            )

        assert response.status_code == 200, response.text

        body = response.json()
        event = body["event"]

        assert body["release_authorized"] is False
        assert body["duplicate"] is False
        assert event["is_authorized"] is False
        assert event["is_unusual"] is True
        assert event["authorized_pickup_id"] is None
        assert event["flag_reason"] is not None

        assert len(mock_supabase.records["pickup_events"]) == 1
        assert len(mock_supabase.records["pickup_releases"]) == 0

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_reception_duplicate_pickup_submission_is_not_recorded_twice(
    monkeypatch,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    student_id = uuid4()
    user = make_user("school_admin", school_id)
    idempotency_key = uuid4()

    mock_supabase = MockReceptionSupabase(
        student_id=student_id,
        school_id=school_id,
    )

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    payload = {
        "student_id": str(student_id),
        "idempotency_key": str(idempotency_key),
        "picked_by_name": "Unknown Person",
        "picked_by_phone": "9811111111",
    }

    try:
        with TestClient(app) as client:
            first_response = client.post(
                "/api/operations/reception/pickup-events",
                json=payload,
            )
            second_response = client.post(
                "/api/operations/reception/pickup-events",
                json=payload,
            )

        assert first_response.status_code == 200, first_response.text
        assert second_response.status_code == 200, second_response.text

        assert first_response.json()["duplicate"] is False
        assert second_response.json()["duplicate"] is True

        assert (
            first_response.json()["event"]["id"]
            == second_response.json()["event"]["id"]
        )

        assert len(mock_supabase.records["pickup_events"]) == 1

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_reception_rejects_reused_idempotency_key_for_different_pickup(
    monkeypatch,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    student_id = uuid4()
    user = make_user("school_admin", school_id)
    idempotency_key = uuid4()

    mock_supabase = MockReceptionSupabase(
        student_id=student_id,
        school_id=school_id,
        authorized_pickups=[],
    )

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            first_response = client.post(
                "/api/operations/reception/pickup-events",
                json={
                    "student_id": str(student_id),
                    "idempotency_key": str(idempotency_key),
                    "picked_by_name": "Unknown Person",
                    "picked_by_phone": "9811111111",
                },
            )

            second_response = client.post(
                "/api/operations/reception/pickup-events",
                json={
                    "student_id": str(student_id),
                    "idempotency_key": str(idempotency_key),
                    "picked_by_name": "Different Person",
                    "picked_by_phone": "9811111111",
                },
            )

        assert first_response.status_code == 200, first_response.text
        assert second_response.status_code == 409, second_response.text
        assert "different pickup request" in second_response.json()["detail"]
        assert len(mock_supabase.records["pickup_events"]) == 1

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_reception_releases_student_to_authorized_pickup(
    monkeypatch,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    student_id = uuid4()
    pickup_id = uuid4()
    event_id = uuid4()

    user = make_user("school_admin", school_id)

    mock_supabase = MockReceptionSupabase(
        student_id=student_id,
        school_id=school_id,
        authorized_pickups=[
            {
                "id": str(pickup_id),
                "school_id": str(school_id),
                "student_id": str(student_id),
                "person_name": "Sushila Adhikari",
                "phone": "9800000000",
                "is_active": True,
            }
        ],
    )

    mock_supabase.records["pickup_events"].append(
        {
            "id": str(event_id),
            "school_id": str(school_id),
            "student_id": str(student_id),
            "picked_by_name": "Sushila Adhikari",
            "picked_by_phone": "9800000000",
            "authorized_pickup_id": str(pickup_id),
            "is_authorized": True,
            "is_unusual": False,
        }
    )

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    payload = {
        "pickup_event_id": str(event_id),
        "idempotency_key": str(uuid4()),
        "verification_method": "in_person_identity_check",
        "verification_notes": "Identity checked in person",
    }

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/reception/pickup-releases",
                json=payload,
            )

        assert response.status_code == 200, response.text

        result = response.json()

        assert result["duplicate"] is False
        assert result["release"]["pickup_event_id"] == str(event_id)
        assert result["release"]["student_id"] == str(student_id)
        assert result["release"]["authorized_pickup_id"] == str(pickup_id)
        assert result["release"]["released_by"] == str(user.id)

        assert len(mock_supabase.records["pickup_releases"]) == 1

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_reception_refuses_unauthorized_pickup_release(
    monkeypatch,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    student_id = uuid4()
    pickup_id = uuid4()
    event_id = uuid4()

    user = make_user("school_admin", school_id)

    mock_supabase = MockReceptionSupabase(
        student_id=student_id,
        school_id=school_id,
        authorized_pickups=[
            {
                "id": str(pickup_id),
                "school_id": str(school_id),
                "student_id": str(student_id),
                "person_name": "Sushila Adhikari",
                "phone": "9800000000",
                "is_active": True,
            }
        ],
    )

    mock_supabase.records["pickup_events"].append(
        {
            "id": str(event_id),
            "school_id": str(school_id),
            "student_id": str(student_id),
            "picked_by_name": "Unknown Person",
            "picked_by_phone": "9811111111",
            "authorized_pickup_id": None,
            "is_authorized": False,
            "is_unusual": True,
            "flag_reason": "Pickup person is not an authorized guardian",
        }
    )

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    payload = {
        "pickup_event_id": str(event_id),
        "idempotency_key": str(uuid4()),
        "verification_method": "in_person_identity_check",
        "verification_notes": "Identity checked in person",
    }

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/reception/pickup-releases",
                json=payload,
            )

        assert response.status_code == 403, response.text

        assert len(mock_supabase.records["pickup_releases"]) == 0

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_reception_refuses_second_release_for_same_pickup_event(
    monkeypatch,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    student_id = uuid4()
    pickup_id = uuid4()
    event_id = uuid4()

    user = make_user("school_admin", school_id)

    mock_supabase = MockReceptionSupabase(
        student_id=student_id,
        school_id=school_id,
        authorized_pickups=[
            {
                "id": str(pickup_id),
                "school_id": str(school_id),
                "student_id": str(student_id),
                "person_name": "Sushila Adhikari",
                "phone": "9800000000",
                "is_active": True,
            }
        ],
    )

    mock_supabase.records["pickup_events"].append(
        {
            "id": str(event_id),
            "school_id": str(school_id),
            "student_id": str(student_id),
            "picked_by_name": "Sushila Adhikari",
            "picked_by_phone": "9800000000",
            "authorized_pickup_id": str(pickup_id),
            "is_authorized": True,
            "is_unusual": False,
        }
    )

    mock_supabase.records["pickup_releases"].append(
        {
            "id": str(uuid4()),
            "school_id": str(school_id),
            "pickup_event_id": str(event_id),
            "student_id": str(student_id),
            "authorized_pickup_id": str(pickup_id),
            "released_by": str(user.id),
            "idempotency_key": str(uuid4()),
        }
    )

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    payload = {
        "pickup_event_id": str(event_id),
        "idempotency_key": str(uuid4()),
        "verification_method": "in_person_identity_check",
        "verification_notes": "Second release attempt",
    }

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/reception/pickup-releases",
                json=payload,
            )

        assert response.status_code == 409, response.text
        assert len(mock_supabase.records["pickup_releases"]) == 1

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_reception_same_release_idempotency_key_returns_existing_release(
    monkeypatch,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    student_id = uuid4()
    event_id = uuid4()
    pickup_id = uuid4()
    release_id = uuid4()
    idempotency_key = uuid4()

    user = make_user("school_admin", school_id)

    mock_supabase = MockReceptionSupabase(
        student_id=student_id,
        school_id=school_id,
    )

    existing_release = {
        "id": str(release_id),
        "school_id": str(school_id),
        "pickup_event_id": str(event_id),
        "student_id": str(student_id),
        "authorized_pickup_id": str(pickup_id),
        "released_by": str(user.id),
        "idempotency_key": str(idempotency_key),
    }

    mock_supabase.records["pickup_releases"].append(existing_release)

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/reception/pickup-releases",
                json={
                    "pickup_event_id": str(event_id),
                    "idempotency_key": str(idempotency_key),
                    "verification_method": "in_person_identity_check",
                },
            )

        assert response.status_code == 200, response.text

        result = response.json()

        assert result["duplicate"] is True
        assert result["release"]["id"] == str(release_id)
        assert result["release"]["pickup_event_id"] == str(event_id)

        assert len(mock_supabase.records["pickup_releases"]) == 1

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_reception_rejects_release_idempotency_key_for_different_event(
    monkeypatch,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    student_id = uuid4()
    first_event_id = uuid4()
    second_event_id = uuid4()
    pickup_id = uuid4()
    idempotency_key = uuid4()

    user = make_user("school_admin", school_id)

    mock_supabase = MockReceptionSupabase(
        student_id=student_id,
        school_id=school_id,
    )

    mock_supabase.records["pickup_releases"].append(
        {
            "id": str(uuid4()),
            "school_id": str(school_id),
            "pickup_event_id": str(first_event_id),
            "student_id": str(student_id),
            "authorized_pickup_id": str(pickup_id),
            "released_by": str(user.id),
            "idempotency_key": str(idempotency_key),
        }
    )

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/operations/reception/pickup-releases",
                json={
                    "pickup_event_id": str(second_event_id),
                    "idempotency_key": str(idempotency_key),
                    "verification_method": "in_person_identity_check",
                },
            )

        assert response.status_code == 409, response.text
        assert "another release" in response.json()["detail"]
        assert len(mock_supabase.records["pickup_releases"]) == 1

    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_boarding_evaluation_returns_empty_list_for_route_without_students(
    monkeypatch,
):
    import app.modules.operations.router as operations_router

    school_id = uuid4()
    route_id = uuid4()
    user = make_user("school_admin", school_id)

    mock_supabase = MockBoardingSupabase(
        school_id=school_id,
        route_id=route_id,
    )

    monkeypatch.setattr(
        operations_router,
        "get_supabase",
        lambda: mock_supabase,
    )

    app.dependency_overrides[get_current_user] = lambda: user

    try:
        with TestClient(app) as client:
            response = client.get(
                f"/api/operations/transport/routes/{route_id}/boarding-evaluation",
                params={
                    "trip_date": "2026-12-29",
                    "direction": "to_school",
                },
            )

        assert response.status_code == 200, response.text
        assert response.json() == []

    finally:
        app.dependency_overrides.pop(get_current_user, None)
