"""Make sure that only one workflow run processes a registration ID."""

import azure.functions as func
import pymssql

from core import store
from core.step import step

# No run needs this long, so an older claim belongs to a run that was stopped.
ABANDONED_AFTER_MINUTES = 30

blueprint = func.Blueprint()


@step(blueprint, "ClaimRegistration")
def claim_registration(event):
    try:
        # The primary key allows one row per ID, so only one run can succeed here.
        with store.transaction() as cursor:
            cursor.execute("""
                INSERT INTO Registrations
                    (registrationId, studentId, semester, status, runId, sourceFile)
                VALUES (%s, %s, %s, 'PROCESSING', %s, %s)""",
                (event["registrationId"], event["studentId"], event["semester"],
                 event["runId"], event["fileName"]))
        return {"isDuplicate": False}
    except pymssql.IntegrityError:
        return {"isDuplicate": not _claim_again(event)}


def _claim_again(event):
    """The ID is known. Decide whether this run may still process it."""
    registration_id, run_id = event["registrationId"], event["runId"]
    with store.transaction() as cursor:
        if store.lock_registration(cursor, registration_id)["runId"] == run_id:
            return True  # an earlier attempt of this step succeeded

        # A technical failure or an abandoned run may be submitted again.
        cursor.execute("""
            UPDATE Registrations
            SET studentId = %s, semester = %s, status = 'PROCESSING', runId = %s,
                sourceFile = %s, claimedAt = SYSUTCDATETIME(), processedAt = NULL,
                failedStep = NULL, failureMessage = NULL
            WHERE registrationId = %s AND (status = 'FAILED' OR (status = 'PROCESSING'
                AND claimedAt < DATEADD(minute, %s, SYSUTCDATETIME())))""",
            (event["studentId"], event["semester"], run_id, event["fileName"],
             registration_id, -ABANDONED_AFTER_MINUTES))
        if cursor.rowcount:
            return True

        cursor.execute("""
            UPDATE Registrations SET duplicateUploads = duplicateUploads + 1
            WHERE registrationId = %s""", (registration_id,))
        return False
