"""Check that one section exists and still has an available place.

This is an early answer without locks. The place is only taken in
EnrolCourses, which checks the capacity again while it holds a lock.
"""

import azure.functions as func

from core import rules, store
from core.step import step

blueprint = func.Blueprint()


@step(blueprint, "CheckCapacity")
def check_capacity(event):
    with store.transaction() as cursor:
        section = store.fetch_one(cursor, """
            SELECT maxCapacity, enrolledCount FROM CourseSections
            WHERE semester = %s AND courseId = %s AND sectionId = %s""",
            event["semester"], event["courseId"], event["sectionId"])
    return rules.check_capacity(section)
