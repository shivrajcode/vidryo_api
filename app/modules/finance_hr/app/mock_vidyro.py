"""
Mock Vidyro school data for Week 2.

IMPORTANT FOR TEST LEAD / SENIOR:
- Live school https://rojesh.vidyro.com has Finance/HR pages, but almost no
  student/fee/staff rows yet (checked during Week 2 build).
- Until the group lead gives a real Vidyro API or shared Supabase tables with
  school data, tools read from this mock layer.
- Search for "TODO(REAL_VIDYRO)" to find every place to swap in the real server.
"""

from __future__ import annotations

from copy import deepcopy

from .money import TODAY, add_days, fee_bucket, months_overdue, month_bounds


# Sensitive figures — only returned for allowed roles by the tool layer.
PRINCIPAL_BASIC = 78500
BANK_BALANCE = 2406750


def _students():
    rows = [
        ("STU-104", "Aasha Karki", 8, (2083, 4, 10), 22000, False),
        ("STU-118", "Bikash Thapa", 8, (2083, 3, 15), 18500, False),
        ("STU-131", "Pratik Sharma", 8, (2083, 6, 20), 9600, False),
        ("STU-144", "Nabin Shrestha", 8, (2083, 6, 5), 7400, True),
        ("STU-150", "Anjali Rai", 8, (2083, 7, 12), 5000, False),
        ("STU-155", "Mina Tamang", 8, (2083, 8, 2), 3000, False),
        ("STU-090", "Kabir Lama", 7, (2083, 2, 1), 15000, False),
    ]
    out = []
    for sid, name, grade, due, balance, promise in rows:
        out.append({
            "id": sid,
            "name": name,
            "grade": grade,
            "due": due,
            "balance": balance,
            "promise": promise,
            "bucket": fee_bucket(due),
            "months": max(months_overdue(due), 0),
        })
    return out


def _staff():
    leave_days = [add_days(*TODAY, 7 + i) for i in range(3)]
    bina_away = [add_days(*TODAY, 1 + i) for i in range(4)]
    return [
        {"id": "STF-01", "name": "Ram Adhikari", "called": "Ram Sir", "job": "teacher",
         "subject": "Math", "salary": 45000, "casual_total": 6, "casual_used": 1,
         "marked": True, "unpaid_days": 0, "away": []},
        {"id": "STF-02", "name": "Kamala Shrestha", "called": "Kamala Madam", "job": "teacher",
         "subject": "English", "salary": 38000, "casual_total": 6, "casual_used": 0,
         "marked": False, "unpaid_days": 0, "away": []},
        {"id": "STF-03", "name": "Dipak Gurung", "called": "Dipak", "job": "office",
         "subject": "", "salary": None, "casual_total": 6, "casual_used": 0,
         "marked": True, "unpaid_days": 0, "away": []},
        {"id": "STF-04", "name": "Anita Rai", "called": "Anita Madam", "job": "teacher",
         "subject": "Science", "salary": 36000, "casual_total": 6, "casual_used": 2,
         "marked": True, "unpaid_days": 2, "away": []},
        {"id": "STF-05", "name": "Hari Poudel", "called": "Hari Sir", "job": "teacher",
         "subject": "Math", "salary": 40000, "casual_total": 6, "casual_used": 3,
         "marked": True, "unpaid_days": 0, "away": leave_days},
        {"id": "STF-06", "name": "Sita Koirala", "called": "Sita Madam", "job": "teacher",
         "subject": "Math", "salary": 37000, "casual_total": 6, "casual_used": 0,
         "marked": True, "unpaid_days": 0, "away": []},
        {"id": "STF-07", "name": "Bina Maharjan", "called": "Bina Madam", "job": "teacher",
         "subject": "Nepali", "salary": 35500, "casual_total": 6, "casual_used": 1,
         "marked": True, "unpaid_days": 0, "away": bina_away},
    ]


def _entries():
    return [
        {"date": "2083-08-05", "kind": "income", "amount": 320000, "note": "Fee collection"},
        {"date": "2083-08-18", "kind": "income", "amount": 165000, "note": "Fee collection"},
        {"date": "2083-08-12", "kind": "expense", "amount": 186000, "note": "Salaries"},
        {"date": "2083-08-20", "kind": "expense", "amount": 126000, "note": "Operations"},
        {"date": "2082-08-08", "kind": "income", "amount": 280000, "note": "Fee collection"},
        {"date": "2082-08-19", "kind": "income", "amount": 170000, "note": "Fee collection"},
        {"date": "2082-08-14", "kind": "expense", "amount": 175000, "note": "Salaries"},
        {"date": "2082-08-22", "kind": "expense", "amount": 123000, "note": "Operations"},
    ]


def _bank():
    gl = [
        {"id": "GL-1", "date": "2083-08-05", "direction": "in", "amount": 50000, "note": "Student fee deposit"},
        {"id": "GL-2", "date": "2083-08-12", "direction": "out", "amount": 8000, "note": "Lab supply"},
        {"id": "GL-3", "date": "2083-08-18", "direction": "out", "amount": 25000, "note": "Furniture cheque"},
    ]
    bank = [
        {"id": "BK-1", "date": "2083-08-05", "direction": "in", "amount": 50000, "note": "FEE COLLECTION SCH"},
        {"id": "BK-2", "date": "2083-08-12", "direction": "out", "amount": 8000, "note": "CHQ LAB"},
        {"id": "BK-3", "date": "2083-08-20", "direction": "out", "amount": 150, "note": "NABIL SMS CHARGE"},
        {"id": "BK-4", "date": "2083-08-22", "direction": "in", "amount": 12000, "note": "CASH DEP"},
    ]
    return gl, bank


class SchoolStore:
    """In-memory school snapshot used by tools."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.students = _students()
        self.staff = _staff()
        self.entries = _entries()
        self.gl, self.bank_lines = _bank()
        self.receipts = ["RCP-000001", "RCP-000014"]
        self.month_locked = False
        self.posted = []


STORE = SchoolStore()


def get_students(school_id: str):
    # TODO(REAL_VIDYRO): GET /api/schools/{school_id}/students/fee-balances
    # Replace mock with authenticated Vidyro/Supabase query filtered by school_id.
    _ = school_id
    return deepcopy(STORE.students)


def get_staff(school_id: str):
    # TODO(REAL_VIDYRO): GET /api/schools/{school_id}/staff?include=attendance,leave,salary
    _ = school_id
    return deepcopy(STORE.staff)


def get_ledger_entries(school_id: str):
    # TODO(REAL_VIDYRO): GET /dashboard accounts income/expense for BS period
    _ = school_id
    return deepcopy(STORE.entries)


def get_bank_and_gl(school_id: str):
    # TODO(REAL_VIDYRO): GET /dashboard/accounts/bank-reconciliation import + GL bank lines
    _ = school_id
    return deepcopy(STORE.gl), deepcopy(STORE.bank_lines)


def get_receipts(school_id: str):
    # TODO(REAL_VIDYRO): GET /dashboard/fees-payments
    _ = school_id
    return list(STORE.receipts)


def statement_for_month(school_id: str, year: int, month: int):
    entries = get_ledger_entries(school_id)
    start, end = month_bounds(year, month)
    income = sum(e["amount"] for e in entries if e["kind"] == "income" and start <= e["date"] <= end)
    expense = sum(e["amount"] for e in entries if e["kind"] == "expense" and start <= e["date"] <= end)
    return {
        "start": start,
        "end": end,
        "income": income,
        "expense": expense,
        "profit": income - expense,
    }


def payable(person):
    if person["salary"] is None:
        return None
    day_rate = person["salary"] // 30
    return person["salary"] - day_rate * person["unpaid_days"]
