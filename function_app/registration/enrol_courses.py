"""Decide timetable conflicts, credits and the last places, and enrol.

These decisions depend on data that other requests can change. The student and
the sections are therefore locked first, and the locks are kept until the
decision, the enrolments and the capacity are stored together.
"""

import azure.functions as func

from core import rules, store
from core.step import PermanentServiceError, step

blueprint = func.Blueprint()


@step(blueprint, "EnrolCourses")
def enrol_courses(event):
    registration_id, student_id = event["registrationId"], event["studentId"]
    semester = event["semester"]

    with store.transaction() as cursor:
        request = store.lock_registration(cursor, registration_id)
        if request["runId"] != event["runId"]:
            raise PermanentServiceError("Another run has taken over this request")
        if request["status"] != "PROCESSING":
            # An earlier attempt was committed and only its response was lost.
            return _saved_result(cursor, request)

        student = store.fetch_one(
            cursor, "SELECT maxCredits FROM Students WITH (UPDLOCK) WHERE studentId = %s",
            student_id)
        sections = _lock_sections(cursor, semester, event["courses"])
        enrolments = _current_enrolments(cursor, student_id, semester)

        checks = {(c["courseId"], c["sectionId"]): c for c in event["courseChecks"]}
        candidates = [
            _candidate(cursor, semester, course,
                       checks[course["courseId"], course["sectionId"]],
                       sections[course["courseId"], course["sectionId"]])
            for course in event["courses"]]
        decisions = rules.resolve_schedule(candidates, enrolments, student["maxCredits"])

        status = rules.overall_status(decisions)
        store.save_result(cursor, registration_id, status, None, decisions)
        for decision in decisions:
            if decision["status"] == rules.APPROVED:
                _enrol(cursor, registration_id, student_id, semester, decision)
    return {"status": status, "decisions": decisions}


def _lock_sections(cursor, semester, courses):
    """Always lock in the same order, so two requests cannot block each other."""
    keys = sorted({(c["courseId"], c["sectionId"]) for c in courses})
    return {key: store.fetch_one(cursor, """
        SELECT maxCapacity, enrolledCount FROM CourseSections WITH (UPDLOCK)
        WHERE semester = %s AND courseId = %s AND sectionId = %s""",
        semester, *key) for key in keys}


def _current_enrolments(cursor, student_id, semester):
    rows = store.fetch_all(cursor, """
        SELECT e.courseId, e.sectionId, c.credits
        FROM Enrolments e JOIN Courses c ON c.courseId = e.courseId
        WHERE e.studentId = %s AND e.semester = %s""", student_id, semester)
    return [{**row, "timetable": store.timetable(
        cursor, semester, row["courseId"], row["sectionId"])} for row in rows]


def _candidate(cursor, semester, course, checks, section):
    verdict = checks["prerequisites"]
    if verdict["passed"]:
        verdict = rules.check_capacity(section)
    candidate = {**course, **verdict}
    if verdict["passed"]:
        candidate["credits"] = store.fetch_one(
            cursor, "SELECT credits FROM Courses WHERE courseId = %s",
            course["courseId"])["credits"]
        candidate["timetable"] = store.timetable(
            cursor, semester, course["courseId"], course["sectionId"])
    return candidate


def _enrol(cursor, registration_id, student_id, semester, decision):
    key = (semester, decision["courseId"], decision["sectionId"])
    cursor.execute("""
        UPDATE CourseSections SET enrolledCount = enrolledCount + 1
        WHERE semester = %s AND courseId = %s AND sectionId = %s""", key)
    cursor.execute("""
        INSERT INTO Enrolments (studentId, registrationId, semester, courseId, sectionId)
        VALUES (%s, %s, %s, %s, %s)""", (student_id, registration_id, *key))


def _saved_result(cursor, request):
    decisions = store.fetch_all(cursor, """
        SELECT courseId, sectionId, status, reasonCode, reason FROM RegistrationItems
        WHERE registrationId = %s ORDER BY position""", request["registrationId"])
    return {"status": request["status"], "decisions": decisions}
