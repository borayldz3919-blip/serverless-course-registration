"""Calculate the occupancy of every section in a semester."""

import azure.functions as func

from core import rules, store
from core.step import step

blueprint = func.Blueprint()


@step(blueprint, "SummarizeSections")
def summarize_sections(event):
    with store.transaction() as cursor:
        sections = store.fetch_all(cursor, """
            SELECT courseId, sectionId, maxCapacity, enrolledCount FROM CourseSections
            WHERE semester = %s ORDER BY courseId, sectionId""", event["semester"])
    return {"sections": [rules.summarize_section(s) for s in sections]}
