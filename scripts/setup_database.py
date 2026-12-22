"""Create the tables and load the fictional sample data.

Existing tables are deleted first, so the script can also be used to start
again from a clean state.

    python scripts/setup_database.py
"""

import json
from collections import Counter

import azure_env


def load(name):
    path = azure_env.ROOT / "data" / "seed" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def insert(cursor, table, columns, rows):
    placeholders = ", ".join(["%s"] * len(columns))
    cursor.executemany(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
        [tuple(row[c] for c in columns) for row in rows])
    print(f"{table}: {len(rows)} rows")


def main():
    from core import store
    azure_env.connect()

    courses, sections, enrolments = load("courses"), load("sections"), load("enrolments")
    taken = Counter((e["semester"], e["courseId"], e["sectionId"]) for e in enrolments)
    for section in sections:
        section["enrolledCount"] = taken[
            section["semester"], section["courseId"], section["sectionId"]]

    schema = (azure_env.ROOT / "database" / "schema.sql").read_text(encoding="utf-8")
    with store.transaction() as cursor:
        cursor.execute(schema)
        insert(cursor, "Students", ["studentId", "name", "eligibilityStatus",
                                    "tuitionStatus", "maxCredits"], load("students"))
        insert(cursor, "Courses", ["courseId", "name", "credits"], courses)
        insert(cursor, "CoursePrerequisites", ["courseId", "prerequisiteCourseId"],
               [{"courseId": c["courseId"], "prerequisiteCourseId": p}
                for c in courses for p in c["prerequisites"]])
        insert(cursor, "CourseSections", ["courseId", "sectionId", "semester",
                                          "maxCapacity", "enrolledCount"], sections)
        insert(cursor, "SectionMeetings",
               ["semester", "courseId", "sectionId", "day", "startTime", "endTime"],
               [{**s, "day": m["day"], "startTime": m["start"], "endTime": m["end"]}
                for s in sections for m in s["timetable"]])
        insert(cursor, "AcademicHistory", ["studentId", "courseId", "completionStatus"],
               load("academic_history"))
        insert(cursor, "Enrolments", ["studentId", "semester", "courseId", "sectionId"],
               enrolments)


if __name__ == "__main__":
    main()
