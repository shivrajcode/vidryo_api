"""Family records scoped by authenticated profile and school."""

from fastapi import HTTPException


async def students_for(db, user):
    if user.role not in ("parent", "student") or not user.school_id:
        raise HTTPException(403, "Family access required")
    school = str(user.school_id)
    students = (
        db.table("students")
        .select("id,full_name,student_code,class_id,classes(name,section,academic_year,school_id)")
        .eq("school_id", school)
        .eq("is_active", True)
    )
    if user.role == "student":
        result = await students.eq("profile_id", str(user.id)).execute()
        return scoped_classes(result.data or [], school)
    links = (
        await db.table("parent_students")
        .select("student_id")
        .eq("school_id", school)
        .eq("parent_profile_id", str(user.id))
        .execute()
    )
    ids = [row["student_id"] for row in (links.data or [])]
    if not ids:
        return []
    result = await students.in_("id", ids).execute()
    return scoped_classes(result.data or [], school)


LABELS = {
    "attendance": ("Attendance", "हाजिरी", "Hajiri"),
    "fees": ("Fee balances", "बाँकी शुल्क", "Baki shulka"),
    "homework": ("Homework", "गृहकार्य", "Grihakarya"),
    "results": ("Exam results", "परीक्षाफल", "Parikshafal"),
    "exams": ("Exam schedule", "परीक्षा तालिका", "Pariksha talika"),
    "notices": ("Notices", "सूचना", "Suchana"),
}


def scoped_classes(students, school):
    for student in students:
        info = student.get("classes")
        if info and info.pop("school_id", None) != school:
            student["classes"] = None
            student["class_id"] = None
    return students
