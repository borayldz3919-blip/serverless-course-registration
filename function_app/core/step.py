"""What every function shares: the HTTP endpoint, logging and error handling.

The workflow reacts to the HTTP status:
    200  done, the body is the result
    503  TemporaryServiceError -> the workflow tries again
    422  PermanentServiceError -> no retry, the error branch runs
"""

import json
import logging
import os

import azure.functions as func
import pymssql
from azure.core.exceptions import (HttpResponseError, ServiceRequestError,
                                   ServiceResponseError)

from core import store

# SQL Server: deadlock, lock timeout, and "database is busy or moving" errors
TEMPORARY_SQL_ERRORS = {1205, 1222, 4060, 4221, 10928, 10929, 40143, 40197, 40501,
                        40540, 40613, 49918, 49919, 49920}


class TemporaryServiceError(Exception):
    """May succeed if the same operation is tried again."""


class PermanentServiceError(Exception):
    """Will fail again however often it is tried."""


def step(blueprint, name):
    """Publish a function as POST /api/<name>.

    The decorated function receives the JSON body and returns the JSON result.
    """
    def decorate(function):
        def endpoint(req: func.HttpRequest) -> func.HttpResponse:
            event = req.get_json()
            try:
                _simulate_failure(name, event)
                return _respond(200, function(event))
            except Exception as error:
                temporary = _is_temporary(error)
                _record_error(name, event, temporary, error)
                return _respond(503 if temporary else 422,
                                {"step": name, "error": str(error)})

        endpoint.__name__ = function.__name__
        endpoint = blueprint.route(route=name, methods=["POST"])(endpoint)
        blueprint.function_name(name)(endpoint)
        return function
    return decorate


def _respond(status, body):
    return func.HttpResponse(json.dumps(body, default=str), status_code=status,
                             mimetype="application/json")


def _is_temporary(error):
    if isinstance(error, TemporaryServiceError):
        return True
    if isinstance(error, pymssql.Error):
        number = error.args[0] if error.args else None
        if isinstance(number, tuple):
            number = number[0]
        # 20000 to 20099 come from the driver: timeouts and lost connections
        return number in TEMPORARY_SQL_ERRORS or (
            isinstance(number, int) and 20000 <= number < 20100)
    if isinstance(error, HttpResponseError):
        return error.status_code in (408, 429) or (error.status_code or 0) >= 500
    return isinstance(error, (ServiceRequestError, ServiceResponseError))


def _record_error(name, event, temporary, error):
    kind = "TEMPORARY" if temporary else "PERMANENT"
    logging.error("%s %s run=%s: %s", name, kind, event.get("runId"), error,
                  exc_info=error)
    try:
        with store.transaction() as cursor:
            cursor.execute("""
                INSERT INTO StepErrors (runId, registrationId, step, kind, message)
                VALUES (%s, %s, %s, %s, %s)""",
                (event.get("runId") or "", event.get("registrationId"), name, kind,
                 str(error)[:1000]))
    except Exception:  # the database itself may be the problem
        logging.exception("The error could not be stored")


def _simulate_failure(name, event):
    """Test aid: a request may name one step that should fail."""
    simulation = event.get("simulateFailure")
    if os.environ.get("ALLOW_FAILURE_SIMULATION") != "true" or not simulation:
        return
    if simulation["step"] != name:
        return
    if simulation["type"] == "PERMANENT":
        raise PermanentServiceError("Simulated permanent failure")
    with store.transaction() as cursor:
        earlier = store.fetch_one(cursor, """
            SELECT COUNT(*) AS failures FROM StepErrors
            WHERE runId = %s AND step = %s""", event["runId"], name)["failures"]
    if earlier < simulation["failures"]:
        raise TemporaryServiceError("Simulated temporary failure")
