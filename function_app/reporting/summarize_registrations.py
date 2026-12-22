"""Count the finished registration requests of a semester by status."""

import azure.functions as func

from core import rules, store
from core.step import step

blueprint = func.Blueprint()


@step(blueprint, "SummarizeRegistrations")
def summarize_registrations(event):
    with store.transaction() as cursor:
        rows = store.fetch_all(cursor, """
            SELECT status, COUNT(*) AS total FROM Registrations
            WHERE semester = %s AND status <> 'PROCESSING'
            GROUP BY status""", event["semester"])
    totals = {row["status"]: row["total"] for row in rows}
    return {status: totals.get(status, 0) for status in
            (rules.APPROVED, rules.PARTIALLY_APPROVED, rules.REJECTED, rules.FAILED)}
