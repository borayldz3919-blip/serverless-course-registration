"""Runs the sample requests through the business rules, using the seed data."""

import json
from pathlib import Path

import pytest

from core import rules

DATA = Path(__file__).resolve().parents[1] / "data"
SEMESTER = "2026-FALL"


def load(path):
    return json.loads((DATA / path).read_text(encoding="utf-8"))


class University:
    """The seed data plus just enough logic to apply approved courses."""

    def __init__(self):
        self.students = {s["studentId"]: s for s in load("seed/students.json")}
        self.courses = {c["courseId"]: c for c in load("seed/courses.json")}
        self.sections = {(s["courseId"], s["sectionId"]): {**s, "enrolledCount": 0}
                         for s in load("seed/sections.json")}
        self.history, self.enrolments = {}, {}
        for row in load("seed/academic_history.json"):
            self.history.setdefault(row["studentId"], {})[row["courseId"]] = \
                row["completionStatus"]
        for row in load("seed/enrolments.json"):
            self.enrol(row["studentId"], row)

    def enrol(self, student_id, course):
        key = (course["courseId"], course["sectionId"])
        self.sections[key]["enrolledCount"] += 1
        self.enrolments.setdefault(student_id, []).append(self.candidate(course))

    def candidate(self, course):
        info = self.courses.get(course["courseId"])
        section = self.sections.get((course["courseId"], course["sectionId"]))
        return {**course,
                "credits": info["credits"] if info else 0,
                "timetable": section["timetable"] if section else []}

    def process(self, request_file):
        request = load(f"requests/{request_file}.json")
        if rules.validate_request(request, SEMESTER):
            return rules.REJECTED, {}
        student_id = request["studentId"]
        student = self.students.get(student_id)
        for check in (rules.check_eligibility(student), rules.check_tuition(student)):
            if not check["passed"]:
                return rules.REJECTED, {}

        candidates = []
        for course in request["courses"]:
            checks = [
                rules.check_prerequisites(self.courses.get(course["courseId"]),
                                          self.history.get(student_id, {})),
                rules.check_capacity(
                    self.sections.get((course["courseId"], course["sectionId"]))),
            ]
            verdict = next((c for c in checks if not c["passed"]), checks[0])
            candidates.append({**self.candidate(course), **verdict})

        decisions = rules.resolve_schedule(
            candidates, self.enrolments.get(student_id, []), student["maxCredits"])
        for decision in decisions:
            if decision["status"] == rules.APPROVED:
                self.enrol(student_id, {k: decision[k] for k in ("courseId", "sectionId")})
        return rules.overall_status(decisions), {
            f"{d['courseId']}-{d['sectionId']}": d["reasonCode"] for d in decisions}


@pytest.fixture
def university():
    return University()


@pytest.mark.parametrize("request_file, status, reasons", [
    ("T01-valid", "APPROVED",
     {"SE4458-01": None, "SE3355-02": None, "SE4402-01": None}),
    ("T02a-unknown-student", "REJECTED", {}),
    ("T02b-ineligible-student", "REJECTED", {}),
    ("T02c-invalid-request", "REJECTED", {}),
    ("T03-outstanding-tuition", "REJECTED", {}),
    ("T04-missing-prerequisite", "PARTIALLY_APPROVED",
     {"SE4458-01": "PREREQUISITE_NOT_MET", "ENG1001-01": None}),
    ("T05-section-full", "REJECTED", {"SE3317-02": "SECTION_FULL"}),
    ("T06-multiple-courses", "PARTIALLY_APPROVED",
     {"SE4402-01": None, "SE4490-01": "PREREQUISITE_NOT_MET",
      "SE3317-02": "SECTION_FULL", "ENG1001-01": None}),
    ("T07a-conflict-in-request", "PARTIALLY_APPROVED",
     {"SE4458-01": None, "SE3355-01": "TIMETABLE_CONFLICT"}),
    ("T08-credit-limit", "PARTIALLY_APPROVED",
     {"SE4458-01": None, "SE4402-01": None,
      "SE4470-01": "CREDIT_LIMIT_EXCEEDED", "ENG1001-01": None}),
])
def test_sample_request(university, request_file, status, reasons):
    assert university.process(request_file) == (status, reasons)


def test_conflict_with_an_existing_enrolment(university):
    university.process("T07a-conflict-in-request")
    assert university.process("T07b-conflict-with-enrolment") == (
        "REJECTED", {"SE3355-01": "TIMETABLE_CONFLICT"})


def test_same_courses_under_a_new_id_are_not_enrolled_twice(university):
    university.process("T01-valid")
    before = {k: s["enrolledCount"] for k, s in university.sections.items()}
    assert university.process("T11b-same-courses-new-id") == (
        "REJECTED", {"SE4458-02": "ALREADY_ENROLLED", "SE3355-02": "ALREADY_ENROLLED"})
    assert before == {k: s["enrolledCount"] for k, s in university.sections.items()}


def test_only_one_student_gets_the_last_place(university):
    assert university.process("T14a-last-place")[0] == "APPROVED"
    assert university.process("T14b-last-place") == (
        "REJECTED", {"HIST1001-01": "SECTION_FULL"})


def test_two_requests_cannot_exceed_the_credit_limit_together(university):
    assert university.process("T15a-credit-race")[0] == "APPROVED"
    assert university.process("T15b-credit-race") == (
        "PARTIALLY_APPROVED",
        {"SE3355-02": None, "SE3317-01": "CREDIT_LIMIT_EXCEEDED"})


def test_same_course_twice_in_one_request():
    meeting = {"day": "MON", "start": "09:00", "end": "10:00"}
    other = {"day": "TUE", "start": "09:00", "end": "10:00"}
    first = {"courseId": "A", "sectionId": "01", "passed": True, "credits": 3,
             "timetable": [meeting]}
    second = {**first, "sectionId": "02", "timetable": [other]}
    decisions = rules.resolve_schedule([first, second], [], 18)
    assert [d["reasonCode"] for d in decisions] == [None, "ALREADY_ENROLLED"]


def test_back_to_back_meetings_do_not_overlap():
    first = {"day": "MON", "start": "09:00", "end": "10:50"}
    assert not rules.meetings_overlap(first, {"day": "MON", "start": "10:50", "end": "12:00"})
    assert not rules.meetings_overlap(first, {"day": "TUE", "start": "09:00", "end": "10:50"})
    assert rules.meetings_overlap(first, {"day": "MON", "start": "10:49", "end": "12:00"})


@pytest.mark.parametrize("change, problem", [
    ({"registrationId": None}, "registrationId"),
    ({"studentId": "../x"}, "studentId"),
    ({"semester": "2025-FALL"}, "not open"),
    ({"courses": []}, "non-empty"),
    ({"courses": [{"courseId": "SE4458"}]}, "sectionId"),
    ({"courses": [{"courseId": "A", "sectionId": "1"}] * 11}, "At most"),
])
def test_invalid_requests(change, problem):
    errors = rules.validate_request({**load("requests/T01-valid.json"), **change}, SEMESTER)
    assert len(errors) == 1 and problem in errors[0]


def test_non_object_request():
    assert rules.validate_request([1], SEMESTER)


def test_report():
    sections = [
        {"courseId": "B", "sectionId": "01", "maxCapacity": 1, "enrolledCount": 1},
        {"courseId": "A", "sectionId": "01", "maxCapacity": 3, "enrolledCount": 1},
    ]
    report = rules.build_report(
        SEMESTER, "2026-12-22T18:00:00Z",
        rules.count_statuses(
            ["APPROVED", "APPROVED", "REJECTED", "PARTIALLY_APPROVED", "FAILED"]),
        [rules.summarize_section(s) for s in sections])
    assert report["registrations"] == {
        "totalProcessed": 4, "fullyApproved": 2, "partiallyApproved": 1,
        "rejected": 1, "technicalFailures": 1}
    assert report["sections"][1]["occupancyPercentage"] == 33.3
    assert report["sections"][1]["remainingCapacity"] == 2
    assert report["fullSections"] == ["B-01"]


def test_report_without_registrations():
    report = rules.build_report(
        SEMESTER, "2026-12-22T18:00:00Z", rules.count_statuses([]), [])
    assert report["registrations"]["totalProcessed"] == 0
    assert report["message"]
