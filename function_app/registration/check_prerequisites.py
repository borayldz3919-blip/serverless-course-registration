"""Compare one course's prerequisites with the student's academic history."""

import azure.functions as func

from core import rules, store
from core.step import step

blueprint = func.Blueprint()


@step(blueprint, "CheckPrerequisites")
def check_prerequisites(event):
    with store.transaction() as cursor:
        course = store.fetch_one(
            cursor, "SELECT courseId, credits FROM Courses WHERE courseId = %s",
            event["courseId"])
        required = store.fetch_all(cursor, """
            SELECT prerequisiteCourseId FROM CoursePrerequisites
            WHERE courseId = %s ORDER BY prerequisiteCourseId""", event["courseId"])
        history = store.fetch_all(cursor, """
            SELECT courseId, completionStatus FROM AcademicHistory
            WHERE studentId = %s""", event["studentId"])
    if course:
        course["prerequisites"] = [r["prerequisiteCourseId"] for r in required]
    return rules.check_prerequisites(
        course, {h["courseId"]: h["completionStatus"] for h in history})
