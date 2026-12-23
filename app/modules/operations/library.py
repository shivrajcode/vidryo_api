# Book search and availability

"""Read-only Library Assistant business logic (owner: Anuj)."""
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

    try:
        sb = get_supabase()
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

        books = []

        for start in range(0, len(book_ids), 20):
            batch_ids = book_ids[start:start + 20]

            books_result = await (
                sb.table("library_books")
                .select("id, title, author")
                .eq("school_id", str(school_id))
                .in_("id", batch_ids)
                .execute()
            )

            books.extend(books_result.data or [])

        student_rows = []

        for start in range(0, len(loan_student_ids), 20):
            batch_ids = loan_student_ids[start:start + 20]

            students_result = await (
                sb.table("students")
                .select("id, full_name, student_code")
                .eq("school_id", str(school_id))
                .in_("id", batch_ids)
                .execute()
            )

            student_rows.extend(students_result.data or [])

        books = {
            str(row["id"]): row
            for row in books
        }

        students = {
            str(row["id"]): row
            for row in student_rows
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
    except Exception as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Unable to retrieve Library loans",
        ) from exc

async def create_library_borrow_request(
    school_id: UUID,
    user: User,
    book_id: UUID,
) -> dict:
    """Create a pending borrowing request for the authenticated student."""

    if user.role != "student":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only students can submit Library borrowing requests",
        )

    try:
        sb = get_supabase()

        students_result = await (
            sb.table("students")
            .select("id")
            .eq("profile_id", str(user.id))
            .eq("school_id", str(school_id))
            .eq("is_active", True)
            .limit(2)
            .execute()
        )

        students = students_result.data or []

        if not students:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "No active student record was found",
            )

        if len(students) > 1:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Your student record is ambiguous",
            )

        student_id = students[0]["id"]

        book_result = await (
            sb.table("library_books")
            .select("id, available_copies")
            .eq("id", str(book_id))
            .eq("school_id", str(school_id))
            .limit(1)
            .execute()
        )

        books = book_result.data or []

        if not books:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "Book not found in the selected school's Library",
            )

        if int(books[0].get("available_copies") or 0) < 1:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This book is currently unavailable",
            )

        result = await (
            sb.table("library_borrow_requests")
            .insert({
                "school_id": str(school_id),
                "book_id": str(book_id),
                "student_id": str(student_id),
                "status": "pending",
            })
            .select(
                "id, book_id, student_id, status, requested_at"
            )
            .single()
            .execute()
        )

        return result.data

    except HTTPException:
        raise
    except Exception as exc:
        error_message = str(exc).lower()

        if "library_borrow_requests_pending_unique" in error_message:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "You already have a pending request for this book",
            )

        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Unable to submit the Library borrowing request",
        )


async def get_pending_library_borrow_requests(
    school_id: UUID,
) -> list[dict]:
    """Return pending borrowing requests for the selected school."""

    try:
        sb = get_supabase()

        requests_result = await (
            sb.table("library_borrow_requests")
            .select("id, book_id, student_id, status, requested_at")
            .eq("school_id", str(school_id))
            .eq("status", "pending")
            .execute()
        )

        requests = requests_result.data or []

        if not requests:
            return []

        book_ids = list({row["book_id"] for row in requests})
        student_ids = list({row["student_id"] for row in requests})

        books = {}
        for i in range(0, len(book_ids), 20):
            batch_ids = book_ids[i:i + 20]
            books_result = await (
                sb.table("library_books")
                .select("id, title, author, available_copies")
                .eq("school_id", str(school_id))
                .in_("id", batch_ids)
                .execute()
            )
            for row in (books_result.data or []):
                books[row["id"]] = row

        students = {}
        for i in range(0, len(student_ids), 20):
            batch_ids = student_ids[i:i + 20]
            students_result = await (
                sb.table("students")
                .select("id, full_name, student_code")
                .eq("school_id", str(school_id))
                .in_("id", batch_ids)
                .execute()
            )
            for row in (students_result.data or []):
                students[row["id"]] = row

        result = []

        for request in requests:
            book = books.get(request["book_id"], {})
            student = students.get(request["student_id"], {})

            result.append({
                **request,
                "book_title": book.get("title"),
                "author": book.get("author"),
                "available_copies": book.get("available_copies"),
                "student_name": student.get("full_name"),
                "student_code": student.get("student_code"),
            })

        return result

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Unable to retrieve pending Library borrowing requests",
        ) from exc
