# Test Results

Run 20261222-193426 (UTC) against the deployed Azure resources: 20 of 20 passed.

Written by `scripts/run_tests.py`. T14 and T15 go beyond the assignment's list.

| Test | Scenario | Input (`data/requests`) | Expected result | Actual result | Details | |
|---|---|---|---|---|---|---|
| T1 | Valid registration request | T01-valid | APPROVED. SE4458-01 approved, SE3355-02 approved, SE4402-01 approved | APPROVED. SE4458-01 approved, SE3355-02 approved, SE4402-01 approved | places taken: {'SE3355-02': 1, 'SE4402-01': 1, 'SE4458-01': 1} | pass |
| T2a | Unknown student | T02a-unknown-student | REJECTED. SE4458-01 STUDENT_NOT_FOUND | REJECTED. SE4458-01 STUDENT_NOT_FOUND | places taken: none | pass |
| T2b | Ineligible (suspended) student | T02b-ineligible-student | REJECTED. SE4458-01 STUDENT_NOT_ELIGIBLE | REJECTED. SE4458-01 STUDENT_NOT_ELIGIBLE | places taken: none | pass |
| T2c | Invalid registration information | T02c-invalid-request | REJECTED.  | REJECTED.  | places taken: none | pass |
| T3 | Outstanding tuition payments | T03-outstanding-tuition | REJECTED. SE4458-01 TUITION_OUTSTANDING | REJECTED. SE4458-01 TUITION_OUTSTANDING | places taken: none | pass |
| T4 | Prerequisite not satisfied | T04-missing-prerequisite | PARTIALLY_APPROVED. SE4458-01 PREREQUISITE_NOT_MET, ENG1001-01 approved | PARTIALLY_APPROVED. SE4458-01 PREREQUISITE_NOT_MET, ENG1001-01 approved | places taken: {'ENG1001-01': 1} | pass |
| T5 | Section with no available capacity | T05-section-full | REJECTED. SE3317-02 SECTION_FULL | REJECTED. SE3317-02 SECTION_FULL | places taken: none | pass |
| T6 | Multiple courses, all evaluated | T06-multiple-courses | PARTIALLY_APPROVED. SE4402-01 approved, SE4490-01 PREREQUISITE_NOT_MET, SE3317-02 SECTION_FULL, ENG1001-01 approved | PARTIALLY_APPROVED. SE4402-01 approved, SE4490-01 PREREQUISITE_NOT_MET, SE3317-02 SECTION_FULL, ENG1001-01 approved | places taken: {'ENG1001-01': 1, 'SE4402-01': 1} | pass |
| T7a | Timetable conflict inside one request | T07a-conflict-in-request | PARTIALLY_APPROVED. SE4458-01 approved, SE3355-01 TIMETABLE_CONFLICT | PARTIALLY_APPROVED. SE4458-01 approved, SE3355-01 TIMETABLE_CONFLICT | places taken: {'SE4458-01': 1} | pass |
| T7b | Timetable conflict with an existing enrolment | T07b-conflict-with-enrolment | REJECTED. SE3355-01 TIMETABLE_CONFLICT | REJECTED. SE3355-01 TIMETABLE_CONFLICT | places taken: none | pass |
| T8 | Maximum credit limit exceeded | T08-credit-limit | PARTIALLY_APPROVED. SE4458-01 approved, SE4402-01 approved, SE4470-01 CREDIT_LIMIT_EXCEEDED, ENG1001-01 approved | PARTIALLY_APPROVED. SE4458-01 approved, SE4402-01 approved, SE4470-01 CREDIT_LIMIT_EXCEEDED, ENG1001-01 approved | places taken: {'ENG1001-01': 1, 'SE4402-01': 1, 'SE4458-01': 1} | pass |
| T9 | Temporary service failure (fails twice) | T09-temporary-failure | APPROVED. SE4458-02 approved | APPROVED. SE4458-02 approved | places taken: {'SE4458-02': 1}; failed attempts before success: 2 | pass |
| T10a | Permanent service failure | T10a-permanent-failure | FAILED.  | FAILED.  | places taken: none; failed step: CheckCapacity | pass |
| T10b | Notification failure after a completed registration | T10b-notification-failure | APPROVED. SE4458-02 approved | APPROVED. SE4458-02 approved | places taken: {'SE4458-02': 1}; notification status: FAILED | pass |
| T11a | Same file uploaded again | T01-valid | DUPLICATE.  | DUPLICATE.  | places taken: none | pass |
| T11b | Same courses under a new registration ID | T11b-same-courses-new-id | REJECTED. SE4458-02 ALREADY_ENROLLED, SE3355-02 ALREADY_ENROLLED | REJECTED. SE4458-02 ALREADY_ENROLLED, SE3355-02 ALREADY_ENROLLED | places taken: none | pass |
| T14 | Two students, one last place, uploaded together | T14a-last-place, T14b-last-place | APPROVED HIST1001-01 approved; REJECTED HIST1001-01 SECTION_FULL | APPROVED HIST1001-01 approved; REJECTED HIST1001-01 SECTION_FULL | places taken: {'HIST1001-01': 1} | pass |
| T15 | One student, two requests that together exceed the credit limit | T15a-credit-race, T15b-credit-race | 3 courses approved, 1 CREDIT_LIMIT_EXCEEDED, 9 of 9 credits | 3 courses approved, 1 CREDIT_LIMIT_EXCEEDED, 9 of 9 credits |  | pass |
| T12 | Enrolment and capacity after all tests | all files above | 17 enrolments | 17 enrolments | compared for every section | pass |
| T13 | Scheduled report, started by the recurrence trigger | none | totalProcessed 18, fullyApproved 5, partiallyApproved 5, rejected 8, technicalFailures 1 | totalProcessed 18, fullyApproved 5, partiallyApproved 5, rejected 8, technicalFailures 1 | file: 2026-FALL/2026-12-22T19-40-23.json; full sections: HIST1001-01, SE3317-02 | pass |
