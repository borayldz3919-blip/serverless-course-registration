"""Remember that a notification failed. The registration itself stays valid."""

import azure.functions as func

from core import store
from core.step import step

blueprint = func.Blueprint()


@step(blueprint, "RecordNotificationFailure")
def record_notification_failure(event):
    with store.transaction() as cursor:
        cursor.execute("""
            UPDATE Registrations SET notificationStatus = 'FAILED'
            WHERE registrationId = %s""", (event["registrationId"],))
    return {"notificationStatus": "FAILED"}
