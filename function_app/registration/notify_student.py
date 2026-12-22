"""Generate the student's notification (simulated: stored, not e-mailed)."""

import azure.functions as func

from core import store
from core.step import step

blueprint = func.Blueprint()


@step(blueprint, "NotifyStudent")
def notify_student(event):
    with store.transaction() as cursor:
        request = store.fetch_one(
            cursor, "SELECT * FROM Registrations WHERE registrationId = %s",
            event["registrationId"])
        items = store.fetch_all(cursor, """
            SELECT * FROM RegistrationItems WHERE registrationId = %s
            ORDER BY position""", event["registrationId"])
        message = compose(request, items)
        cursor.execute("""
            UPDATE Registrations
            SET notificationStatus = 'SENT', notificationMessage = %s
            WHERE registrationId = %s""", (message[:2000], event["registrationId"]))
    return {"message": message}


def compose(request, items):
    lines = [f"Registration {request['registrationId']} for {request['semester']}: "
             f"{request['status']}"]
    if request["rejectionReason"]:
        lines.append(request["rejectionReason"])
    else:
        lines += [f"{i['courseId']}-{i['sectionId']}: {i['status']}"
                  + (f" ({i['reason']})" if i["reason"] else "") for i in items]
    return "\n".join(lines)
