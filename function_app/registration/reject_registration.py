"""Store the rejection of a whole request (invalid file or blocked student)."""

import azure.functions as func

from core import rules, store
from core.step import PermanentServiceError, step

blueprint = func.Blueprint()


@step(blueprint, "RejectRegistration")
def reject_registration(event):
    failed = [c for c in event["checks"] if not c["passed"]]
    reason = "; ".join(dict.fromkeys(c["reason"] for c in failed))
    decisions = [{**course, "status": rules.REJECTED,
                  "reasonCode": failed[0]["reasonCode"], "reason": failed[0]["reason"]}
                 for course in event["courses"]]

    with store.transaction() as cursor:
        request = store.lock_registration(cursor, event["registrationId"])
        if request["runId"] != event["runId"]:
            raise PermanentServiceError("Another run has taken over this request")
        if request["status"] == "PROCESSING":
            store.save_result(cursor, event["registrationId"], rules.REJECTED,
                              reason[:1000], decisions)
    return {"status": rules.REJECTED, "reason": reason}
