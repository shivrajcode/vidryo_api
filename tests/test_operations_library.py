import asyncio
import pytest
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.auth import User, get_current_user
from app.main import app
import app.modules.operations.library as library


class MockLibraryQuery:
    def __init__(self, rows):
        self.rows = rows
        self.filters = []
        self.range_values = None
        self.search_filter = None

    def select(self, *args, **kwargs):
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def order(self, *args, **kwargs):
        return self

    def or_(self, expression):
        self.search_filter = expression
        return self

    def ilike(self, column, value):
        self.filters.append((column, value))
        return self

    def range(self, start, end):
        self.range_values = (start, end)
        return self

    async def execute(self):
        return SimpleNamespace(data=self.rows)


class MockLibrarySupabase:
    def __init__(self, rows):
        self.query = MockLibraryQuery(rows)

    def table(self, name):
        assert name == "library_books"
        return self.query


def make_user(school_id):
    return User(
        id=uuid4(),
        school_id=school_id,
        role="school_admin",
        full_name="Library Test User",
        preferred_language="en",
    )


def test_library_search_filters_selected_school(monkeypatch):
    school_id = uuid4()
    rows = [{"id": str(uuid4()), "title": "Python Basics"}]
    mock = MockLibrarySupabase(rows)

    monkeypatch.setattr(library, "get_supabase", lambda: mock)
    app.dependency_overrides[get_current_user] = lambda: make_user(school_id)

    try:
        with TestClient(app) as client:
            response = client.get("/api/operations/library/books")

        assert response.status_code == 200
        assert response.json() == rows
        assert ("school_id", str(school_id)) in mock.query.filters
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_library_search_applies_query_category_and_pagination(monkeypatch):
    school_id = uuid4()
    mock = MockLibrarySupabase([])

    monkeypatch.setattr(library, "get_supabase", lambda: mock)
    app.dependency_overrides[get_current_user] = lambda: make_user(school_id)

    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/operations/library/books",
                params={
                    "q": "Python",
                    "category": "Computer Science",
                    "page": 2,
                    "page_size": 10,
                },
            )

        assert response.status_code == 200
        assert "Python" in mock.query.search_filter
        assert (
            "category",
            "Computer Science",
        ) in mock.query.filters
        assert mock.query.range_values == (10, 19)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_library_search_rejects_invalid_page_size():
    school_id = uuid4()
    app.dependency_overrides[get_current_user] = lambda: make_user(school_id)

    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/operations/library/books",
                params={"page_size": 101},
            )

        assert response.status_code == 400
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.parametrize(
    "value",
    [
        "Python,Java",
        "Python%",
        "Python*",
        'Python"',
        "Python(test)",
        "x" * 101,
    ],
)
def test_search_term_rejects_unsupported_input(value):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        library.validate_search_term(value)

    assert exc.value.status_code == 400


def test_search_term_accepts_normal_text():
    assert library.validate_search_term("  Python Basics  ") == "Python Basics"


def test_search_term_returns_none_for_blank_text():
    assert library.validate_search_term("   ") is None


class FailingLibraryQuery(MockLibraryQuery):
    async def execute(self):
        raise RuntimeError("Simulated database failure")


class FailingLibrarySupabase:
    def table(self, name):
        assert name == "library_books"
        return FailingLibraryQuery([])


def test_library_search_returns_503_on_database_failure(monkeypatch):
    school_id = uuid4()

    monkeypatch.setattr(
        library,
        "get_supabase",
        lambda: FailingLibrarySupabase(),
    )
    app.dependency_overrides[get_current_user] = lambda: make_user(school_id)

    try:
        with TestClient(app) as client:
            response = client.get("/api/operations/library/books")

        assert response.status_code == 503
        assert response.json()["detail"] == (
            "Unable to search the Library catalogue"
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)

class LoanMockQuery:
    def __init__(self, table_name, database):
        self.table_name = table_name
        self.database = database
        self.filters = {}
        self.in_filters = {}
        self.limit_value = None

    def select(self, *args, **kwargs):
        return self

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def in_(self, column, values):
        self.in_filters[column] = list(values)
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def order(self, *args, **kwargs):
        return self

    async def execute(self):
        rows = self.database.get(self.table_name, [])

        for column, value in self.filters.items():
            rows = [
                row for row in rows
                if str(row.get(column)) == str(value)
            ]

        for column, values in self.in_filters.items():
            rows = [
                row for row in rows
                if str(row.get(column)) in {str(v) for v in values}
            ]

        return SimpleNamespace(data=rows[:self.limit_value] if self.limit_value else rows)


class LoanMockSupabase:
    def __init__(self, database):
        self.database = database
        self.queries = []

    def table(self, name):
        query = LoanMockQuery(name, self.database)
        self.queries.append(query)
        return query


def test_parent_sees_only_linked_children_loans(monkeypatch):
    school_id = uuid4()
    parent_id = uuid4()
    child_id = uuid4()
    unrelated_student_id = uuid4()
    book_id = uuid4()

    database = {
        "parent_students": [
            {
                "parent_profile_id": str(parent_id),
                "student_id": str(child_id),
                "school_id": str(school_id),
            },
        ],
        "students": [
            {
                "id": str(child_id),
                "school_id": str(school_id),
                "is_active": True,
                "full_name": "Linked Child",
                "student_code": "CHILD001",
            },
            {
                "id": str(unrelated_student_id),
                "school_id": str(school_id),
                "is_active": True,
                "full_name": "Unrelated Student",
                "student_code": "OTHER001",
            },
        ],
        "library_loans": [
            {
                "id": "loan-linked",
                "school_id": str(school_id),
                "book_id": str(book_id),
                "student_id": str(child_id),
                "issued_on": "2026-12-01",
                "due_on": "2026-12-30",
                "returned_on": None,
            },
            {
                "id": "loan-unrelated",
                "school_id": str(school_id),
                "book_id": str(book_id),
                "student_id": str(unrelated_student_id),
                "issued_on": "2026-12-01",
                "due_on": "2026-12-30",
                "returned_on": None,
            },
        ],
        "library_books": [
            {
                "id": str(book_id),
                "school_id": str(school_id),
                "title": "Python Basics",
                "author": "Test Author",
            },
        ],
    }

    mock = LoanMockSupabase(database)
    monkeypatch.setattr(library, "get_supabase", lambda: mock)

    parent = User(
        id=parent_id,
        school_id=school_id,
        role="parent",
        full_name="Test Parent",
        preferred_language="en",
    )

    loans = asyncio.run(
        library.get_library_loans(school_id, parent)
    )

    assert len(loans) == 1
    assert loans[0]["id"] == "loan-linked"
    assert loans[0]["student_name"] == "Linked Child"

    loan_query = next(
        query for query in mock.queries
        if query.table_name == "library_loans"
    )

    assert loan_query.in_filters["student_id"] == [str(child_id)]
    assert loan_query.filters["school_id"] == str(school_id)

def test_student_sees_only_own_loans(monkeypatch):
    school_id = uuid4()
    student_profile_id = uuid4()
    own_student_id = uuid4()
    other_student_id = uuid4()
    book_id = uuid4()

    database = {
        "students": [
            {
                "id": str(own_student_id),
                "profile_id": str(student_profile_id),
                "school_id": str(school_id),
                "is_active": True,
                "full_name": "My Student",
                "student_code": "STU001",
            },
            {
                "id": str(other_student_id),
                "profile_id": str(uuid4()),
                "school_id": str(school_id),
                "is_active": True,
                "full_name": "Other Student",
                "student_code": "STU002",
            },
        ],
        "library_loans": [
            {
                "id": "own-loan",
                "school_id": str(school_id),
                "book_id": str(book_id),
                "student_id": str(own_student_id),
                "issued_on": "2026-12-01",
                "due_on": "2026-12-30",
                "returned_on": None,
            },
            {
                "id": "other-loan",
                "school_id": str(school_id),
                "book_id": str(book_id),
                "student_id": str(other_student_id),
                "issued_on": "2026-12-01",
                "due_on": "2026-12-30",
                "returned_on": None,
            },
        ],
        "library_books": [
            {
                "id": str(book_id),
                "school_id": str(school_id),
                "title": "Python Basics",
                "author": "Test Author",
            },
        ],
    }

    mock = LoanMockSupabase(database)
    monkeypatch.setattr(library, "get_supabase", lambda: mock)

    student = User(
        id=student_profile_id,
        school_id=school_id,
        role="student",
        full_name="My Student",
        preferred_language="en",
    )

    loans = asyncio.run(
        library.get_library_loans(school_id, student)
    )

    assert len(loans) == 1
    assert loans[0]["id"] == "own-loan"
    assert loans[0]["student_name"] == "My Student"

    loan_query = next(
        query for query in mock.queries
        if query.table_name == "library_loans"
    )

    assert loan_query.in_filters["student_id"] == [
        str(own_student_id)
    ]

def test_school_admin_sees_all_loans_in_selected_school(monkeypatch):
    school_id = uuid4()
    other_school_id = uuid4()
    student_one = uuid4()
    student_two = uuid4()
    book_id = uuid4()

    database = {
        "library_loans": [
            {
                "id": "loan-one",
                "school_id": str(school_id),
                "book_id": str(book_id),
                "student_id": str(student_one),
                "issued_on": "2026-12-01",
                "due_on": "2026-12-30",
                "returned_on": None,
            },
            {
                "id": "loan-two",
                "school_id": str(school_id),
                "book_id": str(book_id),
                "student_id": str(student_two),
                "issued_on": "2026-12-02",
                "due_on": "2026-12-31",
                "returned_on": None,
            },
            {
                "id": "other-school-loan",
                "school_id": str(other_school_id),
                "book_id": str(book_id),
                "student_id": uuid4().__str__(),
                "issued_on": "2026-12-01",
                "due_on": "2026-12-30",
                "returned_on": None,
            },
        ],
        "library_books": [
            {
                "id": str(book_id),
                "school_id": str(school_id),
                "title": "Python Basics",
                "author": "Test Author",
            },
        ],
        "students": [
            {
                "id": str(student_one),
                "school_id": str(school_id),
                "full_name": "Student One",
                "student_code": "STU001",
            },
            {
                "id": str(student_two),
                "school_id": str(school_id),
                "full_name": "Student Two",
                "student_code": "STU002",
            },
        ],
    }

    mock = LoanMockSupabase(database)
    monkeypatch.setattr(library, "get_supabase", lambda: mock)

    admin = User(
        id=uuid4(),
        school_id=school_id,
        role="school_admin",
        full_name="School Admin",
        preferred_language="en",
    )

    loans = asyncio.run(
        library.get_library_loans(school_id, admin)
    )

    assert len(loans) == 2
    assert {loan["id"] for loan in loans} == {
        "loan-one",
        "loan-two",
    }

    loan_query = next(
        query for query in mock.queries
        if query.table_name == "library_loans"
    )

    assert loan_query.filters["school_id"] == str(school_id)

@pytest.mark.parametrize(
    "role",
    ["teacher", "accountant"],
)
def test_unauthorized_roles_cannot_view_library_loans(monkeypatch, role):
    from uuid import uuid4
    from fastapi import HTTPException
    from app.modules.operations.library import get_library_loans

    user = User(
        id=uuid4(),
        school_id=uuid4(),
        role=role,
        full_name="Test User",
        preferred_language="en",
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            get_library_loans(
                school_id=user.school_id,
                user=user,
            )
        )

    assert exc.value.status_code == 403