"""Check that the student exists and is allowed to register."""

import azure.functions as func

from core import rules, store
from core.step import step

blueprint = func.Blueprint()


@step(blueprint, "CheckEligibility")
def check_eligibility(event):
    with store.transaction() as cursor:
        student = store.fetch_one(
            cursor, "SELECT eligibilityStatus FROM Students WHERE studentId = %s",
            event["studentId"])
    return rules.check_eligibility(student)
