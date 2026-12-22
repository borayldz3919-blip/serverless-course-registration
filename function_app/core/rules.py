"""Business rules for course registration.

Everything here is a pure function: no cloud SDK, no database, no clock. The
serverless functions load the data, call one of these functions and store the
result, so each rule can be read and unit tested on its own.
"""

import re

MAX_COURSES_PER_REQUEST = 10

ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
SEMESTER_PATTERN = re.compile(r"^\d{4}-(FALL|SPRING|SUMMER)$")

APPROVED = "APPROVED"
PARTIALLY_APPROVED = "PARTIALLY_APPROVED"
REJECTED = "REJECTED"
FAILED = "FAILED"


def _passed():
    return {"passed": True, "reasonCode": None, "reason": None}


def _failed(code, reason):
    return {"passed": False, "reasonCode": code, "reason": reason}


# --- 1. Request validation -------------------------------------------------

def _is_id(value):
    return isinstance(value, str) and bool(ID_PATTERN.match(value))


def validate_request(body, open_semester):
    """Check the shape of an uploaded request. Returns a list of problems."""
    if not isinstance(body, dict):
        return ["The file must contain one JSON object"]

    errors = []
    for field in ("registrationId", "studentId"):
        if not _is_id(body.get(field)):
            errors.append(f"{field} is missing or malformed")

    semester = body.get("semester")
    if not isinstance(semester, str) or not SEMESTER_PATTERN.match(semester):
        errors.append("semester must look like 2026-FALL")
    elif semester != open_semester:
        errors.append(f"Registration is not open for {semester}")

    courses = body.get("courses")
    if not isinstance(courses, list) or not courses:
        errors.append("courses must be a non-empty list")
    elif len(courses) > MAX_COURSES_PER_REQUEST:
        errors.append(f"At most {MAX_COURSES_PER_REQUEST} courses per request")
    else:
        for position, course in enumerate(courses, start=1):
            if not (isinstance(course, dict)
                    and _is_id(course.get("courseId"))
                    and _is_id(course.get("sectionId"))):
                errors.append(f"Course {position} needs a courseId and a sectionId")
    return errors


# --- 2. Student checks (independent of each other) -------------------------

def check_eligibility(student):
    if student is None:
        return _failed("STUDENT_NOT_FOUND", "The student does not exist")
    if student["eligibilityStatus"] != "ACTIVE":
        return _failed("STUDENT_NOT_ELIGIBLE",
                       f"Student status is {student['eligibilityStatus']}")
    return _passed()


def check_tuition(student):
    if student is None:
        return _failed("STUDENT_NOT_FOUND", "The student does not exist")
    if student["tuitionStatus"] != "PAID":
        return _failed("TUITION_OUTSTANDING", "Tuition has not been paid")
    return _passed()


# --- 3. Course checks (independent of each other and of other courses) -----

def check_prerequisites(course, history):
    """history maps courseId to completionStatus for this student."""
    if course is None:
        return _failed("COURSE_NOT_FOUND", "The course does not exist")
    if history.get(course["courseId"]) == "COMPLETED":
        return _failed("ALREADY_COMPLETED", "The course was already completed")
    missing = [p for p in course["prerequisites"] if history.get(p) != "COMPLETED"]
    if missing:
        return _failed("PREREQUISITE_NOT_MET",
                       "Missing prerequisites: " + ", ".join(missing))
    return _passed()


def check_capacity(section):
    if section is None:
        return _failed("SECTION_NOT_FOUND",
                       "The section is not offered this semester")
    if section["enrolledCount"] >= section["maxCapacity"]:
        return _failed("SECTION_FULL", "The section has no available places")
    return _passed()


# --- 4. Schedule and credits (sequential: courses affect each other) -------

def meetings_overlap(first, second):
    """Meetings that only touch (10:50 end, 10:50 start) do not overlap.

    Times are zero-padded HH:MM strings, so they compare correctly as text.
    """
    return (first["day"] == second["day"]
            and first["start"] < second["end"]
            and second["start"] < first["end"])


def _find_clash(timetable, enrolments):
    for enrolment in enrolments:
        if any(meetings_overlap(a, b)
               for a in timetable for b in enrolment["timetable"]):
            return enrolment
    return None


def resolve_schedule(candidates, enrolments, max_credits):
    """Decide each course in the order in which the student listed it.

    candidates: one dict per requested course, with courseId, sectionId, and
        either a failed check (passed=False, reasonCode, reason) or
        passed=True with credits and timetable.
    enrolments: the courses that the student already holds this semester.
    Returns one decision per candidate. Every accepted course joins the
    schedule that later courses are compared with.
    """
    schedule = list(enrolments)
    credits = sum(item["credits"] for item in schedule)
    decisions = []

    for candidate in candidates:
        verdict = _decide(candidate, schedule, credits, max_credits)
        decisions.append({
            "courseId": candidate["courseId"],
            "sectionId": candidate["sectionId"],
            "status": APPROVED if verdict["passed"] else REJECTED,
            "reasonCode": verdict["reasonCode"],
            "reason": verdict["reason"],
        })
        if verdict["passed"]:
            schedule.append(candidate)
            credits += candidate["credits"]
    return decisions


def _decide(candidate, schedule, credits, max_credits):
    # Checked first: a repeated course would otherwise be reported as a clash
    # with itself, or as full because of the student's own place.
    if any(item["courseId"] == candidate["courseId"] for item in schedule):
        return _failed("ALREADY_ENROLLED",
                       "The student already holds a section of this course")
    if not candidate["passed"]:
        return _failed(candidate["reasonCode"], candidate["reason"])
    clash = _find_clash(candidate["timetable"], schedule)
    if clash:
        return _failed("TIMETABLE_CONFLICT",
                       f"Overlaps with {clash['courseId']}-{clash['sectionId']}")
    total = credits + candidate["credits"]
    if total > max_credits:
        return _failed("CREDIT_LIMIT_EXCEEDED",
                       f"Would reach {total} of {max_credits} allowed credits")
    return _passed()


def overall_status(decisions):
    approved = sum(d["status"] == APPROVED for d in decisions)
    if approved == 0:
        return REJECTED
    return APPROVED if approved == len(decisions) else PARTIALLY_APPROVED


# --- 5. Scheduled report ---------------------------------------------------

def count_statuses(statuses):
    counts = {s: 0 for s in (APPROVED, PARTIALLY_APPROVED, REJECTED, FAILED)}
    for status in statuses:
        counts[status] += 1
    return counts


def summarize_section(section):
    capacity, enrolled = section["maxCapacity"], section["enrolledCount"]
    return {
        "courseId": section["courseId"],
        "sectionId": section["sectionId"],
        "maxCapacity": capacity,
        "enrolledStudents": enrolled,
        "remainingCapacity": capacity - enrolled,
        "occupancyPercentage":
            round(100 * enrolled / capacity, 1) if capacity else 100.0,
    }


def build_report(semester, generated_at, counts, sections):
    """counts comes from count_statuses, sections from summarize_section."""
    processed = counts[APPROVED] + counts[PARTIALLY_APPROVED] + counts[REJECTED]
    return {
        "semester": semester,
        "generatedAt": generated_at,
        "registrations": {
            "totalProcessed": processed,
            "fullyApproved": counts[APPROVED],
            "partiallyApproved": counts[PARTIALLY_APPROVED],
            "rejected": counts[REJECTED],
            "technicalFailures": counts[FAILED],
        },
        "message": None if processed else "No registration requests were processed",
        "sections": sections,
        "fullSections": [f"{s['courseId']}-{s['sectionId']}"
                         for s in sections if s["remainingCapacity"] <= 0],
    }
