"""Mark a registration as FAILED after a technical error."""

import os

import azure.functions as func

from core import store
from core.step import step

blueprint = func.Blueprint()


@step(blueprint, "RecordFailure")
def record_failure(event):
    run_id = event["runId"]
    with store.transaction() as cursor:
        error = store.fetch_one(cursor, """
            SELECT TOP 1 step, message FROM StepErrors
            WHERE runId = %s ORDER BY errorId DESC""", run_id)
        error = error or {"step": None, "message": "See the workflow run history"}

        # Only a request that is still in progress can fail. A result that was
        # already committed stays as it is.
        cursor.execute("""
            UPDATE Registrations
            SET status = 'FAILED', processedAt = SYSUTCDATETIME(),
                failedStep = %s, failureMessage = %s
            WHERE runId = %s AND status = 'PROCESSING'""",
            (error["step"], error["message"], run_id))

        # Without a claimed request, the file itself could not be read.
        if not store.fetch_one(
                cursor, "SELECT 1 AS found FROM Registrations WHERE runId = %s", run_id):
            cursor.execute("""
                INSERT INTO Registrations
                    (registrationId, studentId, semester, status, runId, sourceFile,
                     processedAt, failedStep, failureMessage)
                VALUES (%s, 'UNKNOWN', %s, 'FAILED', %s, %s, SYSUTCDATETIME(), %s, %s)""",
                (f"UNREADABLE-{run_id}", os.environ["OPEN_SEMESTER"], run_id,
                 event["fileName"], error["step"], error["message"]))
    return {"failedStep": error["step"], "message": error["message"]}
