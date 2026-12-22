"""Run the test scenarios against the deployed system and record the results.

Every test only uploads files to Blob Storage. The workflows must start by
themselves. The database is reset first. Results go to docs/test-results.md.

    python scripts/run_tests.py
"""

import json
import time
from collections import Counter
from datetime import datetime, timezone

import azure_env
import setup_database

RESULTS = azure_env.ROOT / "docs" / "test-results.md"
RUN_ID = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
WORKFLOW_TIMEOUT = 300
REPORT_TIMEOUT = 480
POLL_SECONDS = 3

# (test, description, request file, expected status, expected course results)
# A course result of None means approved, otherwise it is the rejection code.
SCENARIOS = [
    ("T1", "Valid registration request", "T01-valid", "APPROVED",
     {"SE4458-01": None, "SE3355-02": None, "SE4402-01": None}),
    ("T2a", "Unknown student", "T02a-unknown-student", "REJECTED",
     {"SE4458-01": "STUDENT_NOT_FOUND"}),
    ("T2b", "Ineligible (suspended) student", "T02b-ineligible-student", "REJECTED",
     {"SE4458-01": "STUDENT_NOT_ELIGIBLE"}),
    ("T2c", "Invalid registration information", "T02c-invalid-request", "REJECTED", {}),
    ("T3", "Outstanding tuition payments", "T03-outstanding-tuition", "REJECTED",
     {"SE4458-01": "TUITION_OUTSTANDING"}),
    ("T4", "Prerequisite not satisfied", "T04-missing-prerequisite",
     "PARTIALLY_APPROVED", {"SE4458-01": "PREREQUISITE_NOT_MET", "ENG1001-01": None}),
    ("T5", "Section with no available capacity", "T05-section-full", "REJECTED",
     {"SE3317-02": "SECTION_FULL"}),
    ("T6", "Multiple courses, all evaluated", "T06-multiple-courses",
     "PARTIALLY_APPROVED",
     {"SE4402-01": None, "SE4490-01": "PREREQUISITE_NOT_MET",
      "SE3317-02": "SECTION_FULL", "ENG1001-01": None}),
    ("T7a", "Timetable conflict inside one request", "T07a-conflict-in-request",
     "PARTIALLY_APPROVED", {"SE4458-01": None, "SE3355-01": "TIMETABLE_CONFLICT"}),
    ("T7b", "Timetable conflict with an existing enrolment",
     "T07b-conflict-with-enrolment", "REJECTED", {"SE3355-01": "TIMETABLE_CONFLICT"}),
    ("T8", "Maximum credit limit exceeded", "T08-credit-limit", "PARTIALLY_APPROVED",
     {"SE4458-01": None, "SE4402-01": None,
      "SE4470-01": "CREDIT_LIMIT_EXCEEDED", "ENG1001-01": None}),
    ("T9", "Temporary service failure (fails twice)", "T09-temporary-failure",
     "APPROVED", {"SE4458-02": None}),
    ("T10a", "Permanent service failure", "T10a-permanent-failure", "FAILED", {}),
    ("T10b", "Notification failure after a completed registration",
     "T10b-notification-failure", "APPROVED", {"SE4458-02": None}),
    ("T11a", "Same file uploaded again", "T01-valid", "DUPLICATE", {}),
    ("T11b", "Same courses under a new registration ID", "T11b-same-courses-new-id",
     "REJECTED", {"SE4458-02": "ALREADY_ENROLLED", "SE3355-02": "ALREADY_ENROLLED"}),
]


def read_request(request_file):
    path = azure_env.ROOT / "data" / "requests" / f"{request_file}.json"
    return path.read_text(encoding="utf-8")


def upload(request_file, test):
    # Every upload gets a new name, also when the same request is sent twice.
    name = f"{RUN_ID}/{test}-{request_file}-{time.time_ns()}.json"
    azure_env.container("registrations").upload_blob(name, read_request(request_file))
    return name


def registration(registration_id):
    rows = azure_env.query(
        "SELECT * FROM Registrations WHERE registrationId = %s", registration_id)
    return rows[0] if rows else None


def wait_for(registration_id, is_done):
    deadline = time.time() + WORKFLOW_TIMEOUT
    while time.time() < deadline:
        record = registration(registration_id)
        if record and is_done(record):
            return record
        time.sleep(POLL_SECONDS)
    raise TimeoutError(f"{registration_id} was not finished in time")


def is_finished(record):
    return (record["status"] == "FAILED"
            or record["notificationStatus"] in ("SENT", "FAILED"))


def course_results(registration_id):
    rows = azure_env.query(
        "SELECT * FROM RegistrationItems WHERE registrationId = %s ORDER BY position",
        registration_id)
    return {f"{r['courseId']}-{r['sectionId']}": r["reasonCode"] for r in rows}


def enrolled():
    return {f"{s['courseId']}-{s['sectionId']}": s["enrolledCount"]
            for s in azure_env.query("SELECT * FROM CourseSections")}


def places_taken(before, after):
    return {k: after[k] - before[k] for k in after if after[k] != before[k]}


def show(items):
    return ", ".join(f"{course} {code or 'approved'}" for course, code in items.items())


def check(actual, expected):
    return "pass" if actual == expected else "FAIL"


def run_scenario(test, description, request_file, status, items):
    registration_id = json.loads(read_request(request_file))["registrationId"]
    before, earlier = enrolled(), registration(registration_id)
    uploads = earlier["duplicateUploads"] if earlier else 0
    upload(request_file, test)

    if status == "DUPLICATE":
        record = wait_for(registration_id, lambda r: r["duplicateUploads"] > uploads)
        same = {k: record[k] for k in ("status", "runId", "processedAt")} == \
               {k: earlier[k] for k in ("status", "runId", "processedAt")}
        actual_status, actual_items = "DUPLICATE" if same else "CHANGED", {}
    else:
        record = wait_for(registration_id, is_finished)
        actual_status, actual_items = record["status"], course_results(registration_id)

    taken = places_taken(before, enrolled())
    expected_places = {c: 1 for c, code in items.items() if code is None}
    ok = (actual_status, actual_items, taken) == (status, items, expected_places)
    notes = [f"places taken: {taken or 'none'}"]

    if test == "T9":
        errors = azure_env.query(
            "SELECT kind FROM StepErrors WHERE runId = %s", record["runId"])
        notes.append(f"failed attempts before success: {len(errors)}")
        ok = ok and len(errors) == 2
    if test == "T10a":
        notes.append(f"failed step: {record['failedStep']}")
        ok = ok and record["failedStep"] == "CheckCapacity"
    if test == "T10b":
        ok = ok and record["notificationStatus"] == "FAILED"
        notes.append(f"notification status: {record['notificationStatus']}")
    elif status in ("APPROVED", "PARTIALLY_APPROVED", "REJECTED"):
        ok = ok and record["notificationStatus"] == "SENT"
    return (test, description, request_file, f"{status}. {show(items)}",
            f"{actual_status}. {show(actual_items)}", "; ".join(notes),
            "pass" if ok else "FAIL")


def run_last_place():
    before = enrolled()
    for request_file in ("T14a-last-place", "T14b-last-place"):
        upload(request_file, "T14")
    ids = ("REG-1014A", "REG-1014B")
    outcome = sorted(f"{wait_for(i, is_finished)['status']} {show(course_results(i))}"
                     for i in ids)
    expected = ["APPROVED HIST1001-01 approved", "REJECTED HIST1001-01 SECTION_FULL"]
    taken = places_taken(before, enrolled())
    return ("T14", "Two students, one last place, uploaded together",
            "T14a-last-place, T14b-last-place", "; ".join(expected), "; ".join(outcome),
            f"places taken: {taken}",
            check((outcome, taken), (expected, {"HIST1001-01": 1})))


def run_credit_race():
    for request_file in ("T15a-credit-race", "T15b-credit-race"):
        upload(request_file, "T15")
    codes = Counter()
    for registration_id in ("REG-1015A", "REG-1015B"):
        wait_for(registration_id, is_finished)
        codes.update(course_results(registration_id).values())
    credits = azure_env.query("""
        SELECT SUM(c.credits) AS total FROM Enrolments e
        JOIN Courses c ON c.courseId = e.courseId
        WHERE e.studentId = 'STU-114'""")[0]["total"]
    return ("T15", "One student, two requests that together exceed the credit limit",
            "T15a-credit-race, T15b-credit-race",
            "3 courses approved, 1 CREDIT_LIMIT_EXCEEDED, 9 of 9 credits",
            f"{codes[None]} courses approved, {codes['CREDIT_LIMIT_EXCEEDED']} "
            f"CREDIT_LIMIT_EXCEEDED, {credits} of 9 credits", "",
            check((codes, credits), ({None: 3, "CREDIT_LIMIT_EXCEEDED": 1}, 9)))


def run_capacity_totals():
    """T12: the counters must match the stored enrolments."""
    rows = azure_env.query("""
        SELECT courseId, sectionId, COUNT(*) AS total FROM Enrolments
        GROUP BY courseId, sectionId""")
    expected = {f"{r['courseId']}-{r['sectionId']}": r["total"] for r in rows}
    actual = {k: v for k, v in enrolled().items() if v}
    return ("T12", "Enrolment and capacity after all tests", "all files above",
            f"{sum(expected.values())} enrolments", f"{sum(actual.values())} enrolments",
            "compared for every section", check(actual, expected))


def wait_for_report(since):
    reports, deadline = azure_env.container("reports"), time.time() + REPORT_TIMEOUT
    while time.time() < deadline:
        for blob in reports.list_blobs():
            if blob.last_modified < since.replace(microsecond=0):
                continue
            report = json.loads(reports.download_blob(blob.name).readall())
            # A report started before the last test may be incomplete.
            if report["generatedAt"][:19] >= since.isoformat()[:19]:
                return blob.name, report
        time.sleep(POLL_SECONDS)
    raise TimeoutError("The scheduled workflow did not produce a report")


def run_report():
    counts = {r["status"]: r["total"] for r in azure_env.query(
        "SELECT status, COUNT(*) AS total FROM Registrations "
        "WHERE semester = '2026-FALL' GROUP BY status")}
    name, report = wait_for_report(datetime.now(timezone.utc))
    approved, partial, rejected, failed = (counts.get(s, 0) for s in (
        "APPROVED", "PARTIALLY_APPROVED", "REJECTED", "FAILED"))
    expected = {"totalProcessed": approved + partial + rejected,
                "fullyApproved": approved, "partiallyApproved": partial,
                "rejected": rejected, "technicalFailures": failed}
    actual = report["registrations"]
    seats = {f"{s['courseId']}-{s['sectionId']}": s["enrolledStudents"]
             for s in report["sections"]}
    ok = (actual, seats) == (expected, enrolled())
    text = [", ".join(f"{k} {v}" for k, v in d.items()) for d in (expected, actual)]
    return ("T13", "Scheduled report, started by the recurrence trigger", "none", *text,
            f"file: {name}; full sections: {', '.join(report['fullSections'])}",
            "pass" if ok else "FAIL")


def write_results(rows):
    passed = sum(row[-1] == "pass" for row in rows)
    lines = ["# Test Results", "",
             f"Run {RUN_ID} (UTC) against the deployed Azure resources: "
             f"{passed} of {len(rows)} passed.", "",
             "Written by `scripts/run_tests.py`. T14 and T15 go beyond the assignment's list.",
             "",
             "| Test | Scenario | Input (`data/requests`) | Expected result "
             "| Actual result | Details | |",
             "|---|---|---|---|---|---|---|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    print("Resetting the database")
    setup_database.main()
    steps = [lambda s=s: run_scenario(*s) for s in SCENARIOS]
    steps += [run_last_place, run_credit_race, run_capacity_totals, run_report]

    rows = []
    for run in steps:
        if run is run_report:
            print("Waiting for the schedule, this can take about 5 minutes")
        rows.append(run())
        print(f"{rows[-1][-1]:5} {rows[-1][0]:5} {rows[-1][1]}")
    write_results(rows)
    print(f"Results: {RESULTS}")
    return all(row[-1] == "pass" for row in rows)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
