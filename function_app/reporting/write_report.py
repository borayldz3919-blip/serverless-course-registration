"""Combine both summaries and store the report in Blob Storage."""

import json
import os

import azure.functions as func
from azure.storage.blob import BlobServiceClient, ContentSettings

from core import rules
from core.step import step

blueprint = func.Blueprint()


@step(blueprint, "WriteReport")
def write_report(event):
    report = rules.build_report(event["semester"], event["generatedAt"],
                                event["registrations"], event["sections"])
    time = event["generatedAt"][:19].replace(":", "-")
    name = f"{event['semester']}/{time}.json"
    storage = BlobServiceClient.from_connection_string(os.environ["STORAGE_CONNECTION"])
    storage.get_blob_client("reports", name).upload_blob(
        json.dumps(report, indent=2), overwrite=True,
        content_settings=ContentSettings(content_type="application/json"))
    return {"report": name}
