"""Check that the student has no outstanding tuition payment."""

import azure.functions as func

from core import rules, store
from core.step import step

blueprint = func.Blueprint()


@step(blueprint, "CheckTuition")
def check_tuition(event):
    with store.transaction() as cursor:
        student = store.fetch_one(
            cursor, "SELECT tuitionStatus FROM Students WHERE studentId = %s",
            event["studentId"])
    return rules.check_tuition(student)
