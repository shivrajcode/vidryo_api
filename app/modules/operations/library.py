# Book search and availability

"""Read-only Library Assistant business logic (owner: Anuj)."""
import asyncio
import re
from uuid import UUID
from fastapi import HTTPException, status
from app.core.auth import User
from app.core.supabase import get_supabase
from datetime import date

def validate_search_term(value: str | None) -> str | None:
    if value is None:
        return None

    term = value.strip()

    if not term:
        return None

    if len(term) > 100:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Search text cannot exceed 100 characters",
        )

    if re.search(r'[(),."\\%_*]', term):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Search text contains unsupported characters",
        )

    if any(ord(char) < 32 for char in term):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Search text contains invalid control characters",
        )

    return term

async def search_books(
    school_id: UUID,
    query: str | None = None,
    category: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> list[dict]:
    """Search the selected school's book catalogue."""

    if page < 1:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Page must be at least 1",
        )

    if page_size < 1 or page_size > 100:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Page size must be between 1 and 100",
        )

    term = validate_search_term(query)
    sb = get_supabase()

    try:
        books_query = (
            sb.table("library_books")
            .select(
                "id, title, author, isbn, category, language, "
                "total_copies, available_copies, shelf"
            )
            .eq("school_id", str(school_id))
            .order("title")
        )

        if term:
            books_query = books_query.or_(
                f"title.ilike.%{term}%,"
                f"author.ilike.%{term}%,"
                f"category.ilike.%{term}%"
            )

        if category and category.strip():
            books_query = books_query.ilike(
                "category",
                category.strip(),
            )

        start = (page - 1) * page_size
        end = start + page_size - 1

        result = await books_query.range(start, end).execute()
    except Exception:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Unable to search the Library catalogue",
        )

    return result.data or []
async def get_library_loans(school_id: UUID, user: User) -> list[dict]:
    """Return only the Library loans the authenticated user may view."""

    personal_roles = {"parent", "student"}
    school_wide_roles = {"school_admin", "super_admin", "staff"}

    if user.role not in personal_roles | school_wide_roles:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Your role cannot view Library loans",
        )

    sb = get_supabase()

    try:
        student_ids: list[str] = []

        # Parents: find only their linked children in the selected school.
        if user.role == "parent":
            links = await (
                sb.table("parent_students")
                .select("student_id")
                .eq("parent_profile_id", str(user.id))
                .eq("school_id", str(school_id))
                .execute()
            )

            linked_ids = [
                str(row["student_id"])
                for row in (links.data or [])
                if row.get("student_id")
            ]

            if linked_ids:
                students_result = await (
                    sb.table("students")
                    .select("id")
                    .eq("school_id", str(school_id))
                    .eq("is_active", True)
                    .in_("id", linked_ids)
                    .execute()
                )
                student_ids = [
                    str(row["id"])
                    for row in (students_result.data or [])
                ]

        # Students: find only their own active student record.
        elif user.role == "student":
            students_result = await (
                sb.table("students")
                .select("id")
                .eq("profile_id", str(user.id))
                .eq("school_id", str(school_id))
                .eq("is_active", True)
                .limit(2)
                .execute()
            )

            records = students_result.data or []

            if len(records) > 1:
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN,
                    "Student record is ambiguous",
                )

            student_ids = [
                str(row["id"])
                for row in records
            ]

        if user.role in personal_roles and not student_ids:
            return []

        # All loan records are always scoped to the selected school.
        loans_query = (
            sb.table("library_loans")
            .select(
                "id, book_id, student_id, issued_on, due_on, returned_on"
            )
            .eq("school_id", str(school_id))
            .order("due_on")
        )

        if user.role in personal_roles:
            loans_query = loans_query.in_("student_id", student_ids)

        loans_result = await loans_query.execute()
        loans = loans_result.data or []

        if not loans:
            return []

        book_ids = list({
            str(row["book_id"])
            for row in loans
            if row.get("book_id")
        })

        loan_student_ids = list({
            str(row["student_id"])
            for row in loans
            if row.get("student_id")
        })

        books_result = await (
            sb.table("library_books")
            .select("id, title, author")
            .eq("school_id", str(school_id))
            .in_("id", book_ids)
            .execute()
        )

        students_result = await (
            sb.table("students")
            .select("id, full_name, student_code")
            .eq("school_id", str(school_id))
            .in_("id", loan_student_ids)
            .execute()
        )

        books = {
            str(row["id"]): row
            for row in (books_result.data or [])
        }

        students = {
            str(row["id"]): row
            for row in (students_result.data or [])
        }

        today = date.today()
        response = []

        for loan in loans:
            book = books.get(str(loan.get("book_id")), {})
            student = students.get(str(loan.get("student_id")), {})
            due_on = loan.get("due_on")
            returned_on = loan.get("returned_on")

            due_date = (
                date.fromisoformat(str(due_on)[:10])
                if due_on
                else None
            )

            response.append({
                "id": loan.get("id"),
                "book_id": loan.get("book_id"),
                "book_title": book.get("title"),
                "author": book.get("author"),
                "student_id": loan.get("student_id"),
                "student_name": student.get("full_name"),
                "student_code": student.get("student_code"),
                "issued_on": loan.get("issued_on"),
                "due_on": due_on,
                "returned_on": returned_on,
                "is_overdue": (
                    returned_on is None
                    and due_date is not None
                    and due_date < today
                ),
            })

        return response

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Unable to retrieve Library loans",
        )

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