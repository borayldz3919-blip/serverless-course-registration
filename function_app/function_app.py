"""Entry point: registers every function of the application."""

import azure.functions as func

from registration import (check_capacity, check_eligibility, check_prerequisites,
                          check_tuition, claim_registration, enrol_courses,
                          load_request, notify_student, record_failure,
                          record_notification_failure, reject_registration)
from reporting import summarize_registrations, summarize_sections, write_report

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

for module in (load_request, claim_registration, check_eligibility, check_tuition,
               check_prerequisites, check_capacity, enrol_courses, reject_registration,
               notify_student, record_notification_failure, record_failure,
               summarize_registrations, summarize_sections, write_report):
    app.register_functions(module.blueprint)
