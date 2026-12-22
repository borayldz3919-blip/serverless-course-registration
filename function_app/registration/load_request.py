"""Read the uploaded file from Blob Storage and validate its content."""

import hashlib
import json
import os

import azure.functions as func
from azure.storage.blob import BlobServiceClient

from core import rules
from core.step import step

MAX_FILE_SIZE = 64 * 1024

blueprint = func.Blueprint()


@step(blueprint, "LoadRequest")
def load_request(event):
    storage = BlobServiceClient.from_connection_string(os.environ["STORAGE_CONNECTION"])
    file = storage.get_blob_client("registrations", event["fileName"]).download_blob()
    open_semester = os.environ["OPEN_SEMESTER"]

    if file.size > MAX_FILE_SIZE:
        body, errors = {}, ["The file is too large"]
    else:
        try:
            body = json.loads(file.readall())
            errors = rules.validate_request(body, open_semester)
        except ValueError:
            body, errors = {}, ["The file is not valid JSON"]
    if not isinstance(body, dict):
        body = {}

    # An invalid request is stored too, so it always needs a usable ID.
    file_id = hashlib.sha256(
        (event["fileName"] + file.properties.etag).encode()).hexdigest()[:12]
    return {
        "registrationId": _text(body.get("registrationId"), rules.ID_PATTERN)
                          or f"INVALID-{file_id}",
        "studentId": _text(body.get("studentId"), rules.ID_PATTERN) or "UNKNOWN",
        "semester": _text(body.get("semester"), rules.SEMESTER_PATTERN) or open_semester,
        "courses": [] if errors else [
            {"courseId": c["courseId"], "sectionId": c["sectionId"]}
            for c in body["courses"]],
        "isValid": not errors,
        "problems": [{"passed": False, "reasonCode": "INVALID_REQUEST", "reason": e}
                     for e in errors],
        "simulateFailure": body.get("simulateFailure"),
    }


def _text(value, pattern):
    return value if isinstance(value, str) and pattern.match(value) else None
