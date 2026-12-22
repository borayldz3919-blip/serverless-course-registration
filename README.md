# Serverless University Course Registration System

SE 4458 Assignment 3. An event-driven course registration system on Azure. A student's request is uploaded to Blob Storage as a JSON file, a Logic Apps workflow evaluates every requested course, and the result is stored in Azure SQL Database. A second workflow writes an occupancy report every five minutes.

All students, courses and records in this repository are fictional.

**Contents:** [Azure instead of AWS](#azure-instead-of-aws) · [Architecture](#system-architecture) · [Workflows](#workflows) · [Database](#database-design-and-selection) · [Assumptions and decisions](#business-assumptions-and-design-decisions) · [Deployment](#deployment-and-configuration) · [Testing](#testing) · [Monitoring](#monitoring) · [Cost analysis](#cost-analysis) · [Architecture questions](#architecture-and-scalability-questions) · [Limitations](#known-limitations)

## Azure instead of AWS

The instructor allowed Azure as an alternative. Each AWS service in the assignment has this counterpart:

| Assignment | This project |
|---|---|
| AWS Step Functions | Azure Logic Apps (Consumption) |
| Choice, Parallel, Map | `If` action, actions without a dependency on each other, `Foreach` action |
| Retry, Catch, Fail | `retryPolicy`, `runAfter` with `Failed`, `Terminate` action |
| AWS Lambda | Azure Functions (Python, Flex Consumption) |
| Amazon S3 | Azure Blob Storage |
| EventBridge rule | Event Grid subscription with a filter |
| EventBridge Scheduler | Recurrence trigger of the reporting workflow |
| Amazon RDS | Azure SQL Database |
| CloudWatch | Application Insights and the Logic Apps run history |

## Where to find each deliverable

| Deliverable | Location |
|---|---|
| Function source code (14 functions) | [`function_app/registration`](function_app/registration), [`function_app/reporting`](function_app/reporting) |
| Business rules and shared code | [`function_app/core`](function_app/core) |
| Workflow definitions (JSON) | [`workflows`](workflows) |
| Event rule | [`infra/workflows.bicep`](infra/workflows.bicep), resource `registrationUploaded` |
| Schedule | [`workflows/reporting.json`](workflows/reporting.json), trigger `On_schedule` |
| Database schema | [`database/schema.sql`](database/schema.sql) |
| Sample data and the script that loads it | [`data/seed`](data/seed), [`scripts/setup_database.py`](scripts/setup_database.py) |
| Sample registration files | [`data/requests`](data/requests) |
| Test scenarios and results | [`scripts/run_tests.py`](scripts/run_tests.py), [`docs/test-results.md`](docs/test-results.md) |

## System architecture

![System architecture](docs/architecture.png)

**Registration**

1. A JSON file is uploaded to the `registrations` container.
2. Blob Storage sends a *Blob Created* event to Event Grid.
3. The Event Grid subscription accepts only `.json` files in this container and starts the registration workflow. Events that cannot be delivered are kept in the `undelivered-events` container.
4. The workflow calls the functions over HTTPS, and the functions read and write Azure SQL.

**Reporting**

1. The recurrence trigger starts the reporting workflow every five minutes.
2. The workflow calls three functions, which read the database and write a JSON report to the `reports` container.

The event filter does not cover the `reports` container, so a report can never start a registration.

## Workflows

### Registration workflow

| Action | Type | What it does |
|---|---|---|
| `Acknowledge_event` | Response | Answers Event Grid at once |
| `Is_handshake` | If | Ends the run if Event Grid only verifies the address, which happens once during deployment |
| `Process_registration` | Scope | Contains all steps below, so that one place can react to errors |
| `Load_request` | Function | Reads the file and validates its content |
| `Claim_registration` | Function | Lets only one run process a registration ID |
| `Is_new_registration` | If | Stops duplicates |
| `Is_request_valid` | If | Sends invalid files to `Reject_invalid_request` |
| `Check_eligibility`, `Check_tuition` | Functions in parallel | Check the student |
| `Is_student_cleared` | If | Sends blocked students to `Reject_blocked_student` |
| `For_each_course` | Foreach | Runs `Check_prerequisites` and `Check_capacity` in parallel for each course |
| `Enrol_courses` | Function | Decides timetable conflicts, credits and last places, and stores everything in one transaction |
| `Notify_student` | Function | Generates the notification (simulated: stored on the registration) |

**Data between actions.** Every action can read the results of earlier ones, for example `body('Check_tuition')`. The functions keep no state of their own.

**Error handling**

| Error | HTTP status | Reaction |
|---|---|---|
| Temporary: lost connection, deadlock, busy database | 503 | `retryPolicy`: up to 4 more attempts with increasing delays |
| Permanent, or attempts used up | 422 or 503 | `Record_failure` marks the request `FAILED`, and `End_as_failed` ends the run as failed |
| Notification error | 422 or 503 | `Record_notification_failure`, the registration stays valid and the run succeeds |

Every failed attempt is also stored in the `StepErrors` table, including attempts that succeeded on retry.

### Reporting workflow

`Summarize_registrations` and `Summarize_sections` run in parallel. `Write_report` then stores the report as `<semester>/<timestamp>.json`. The same retry policy applies. If an action fails permanently, the run is shown as failed, and the next run starts five minutes later.

## Database design and selection

Azure SQL Database, Basic tier. The full schema is in [`database/schema.sql`](database/schema.sql).

| Table | Primary key | Content |
|---|---|---|
| `Students` | `studentId` | Name, eligibility status, tuition status, maximum credits |
| `Courses` | `courseId` | Name, credits |
| `CoursePrerequisites` | `courseId`, `prerequisiteCourseId` | One row per prerequisite |
| `CourseSections` | `semester`, `courseId`, `sectionId` | Maximum capacity, enrolled count |
| `SectionMeetings` | section, `day`, `startTime` | Timetable, one row per weekly meeting |
| `AcademicHistory` | `studentId`, `courseId` | Completion status |
| `Registrations` | `registrationId` | Student, semester, status, processing time, rejection or failure reason, notification |
| `RegistrationItems` | `registrationId`, `position` | Course, section, status, rejection reason |
| `Enrolments` | `studentId`, `semester`, `courseId` | Current enrolments |
| `StepErrors` | `errorId` | Every failed attempt of a workflow step |

The database protects the most important rules itself, even if the code had a mistake:

- The primary key of `Registrations` prevents a request from being processed twice.
- The primary key of `Enrolments` prevents a second enrolment in the same course.
- The `CHECK` constraint on `CourseSections` prevents overbooking.

The reasons for choosing Azure SQL are in [question 2](#2-database-selection).

## Business assumptions and design decisions

### Platform

#### 0. Which Azure services replace the AWS services?
- **Ambiguity:** The assignment is written for AWS. The instructor's announcement allows Azure Logic Apps and Azure Functions, but does not name replacements for the other services.
- **Decision:** The closest Azure service is used for each part, as listed in [Azure instead of AWS](#azure-instead-of-aws). For the database, Azure SQL Database replaces Amazon RDS.
- **Reason:** Amazon RDS and Azure SQL are both managed relational databases, so this stays closest to the options in the assignment.
- **Implementation:** `infra/main.bicep` and `infra/workflows.bicep`.
- **Limitation:** Some terms differ. Logic Apps has no `Map`, `Choice` or `Catch` state, but equivalent actions.

### Requests

#### 1. What is a valid registration request?
- **Decision:** One JSON object with a `registrationId`, a `studentId`, the open `semester` (such as `2026-FALL`) and 1 to 10 courses, each with a `courseId` and a `sectionId`.
- **Reason:** Malformed input should be rejected before any database work. The limit of 10 keeps the final transaction, and the time it holds locks, short.
- **Implementation:** `validate_request` in `core/rules.py`, called by `LoadRequest`. All problems are reported together and stored as rejection reasons.
- **Limitation:** One wrong field rejects the whole request, including its well-formed courses.

#### 2. Is a request one operation, or is each course decided separately?
- **Decision:** Partial approval is supported. Student-level problems reject the whole request. Course-level problems reject only that course. The status is `APPROVED`, `PARTIALLY_APPROVED` or `REJECTED`.
- **Reason:** Losing four good courses because a fifth is full would force the student to resubmit during the busiest period.
- **Implementation:** `resolve_schedule` returns one decision per course and `overall_status` summarises them.
- **Limitation:** A student who wants two courses only as a pair cannot say so.

#### 3. How is a duplicate request identified?
- **Decision:** By `registrationId`. An ID that already has a final result is ignored, even if the file content changed. An ID whose processing failed for technical reasons may be submitted again.
- **Reason:** File events can be delivered more than once, and students can upload twice.
- **Implementation:** `ClaimRegistration` inserts the ID, and the primary key allows it only once. A duplicate takes the empty branch of `Is_new_registration`, and `duplicateUploads` is increased.
- **Limitation:** A student who corrects a rejected request must use a new ID.

#### 4. What if the same courses are sent under a new ID?
- **Decision:** Courses the student already holds are rejected with `ALREADY_ENROLLED`.
- **Reason:** A new ID must not be a way around duplicate protection.
- **Implementation:** `EnrolCourses` compares each course with the current enrolments. The primary key of `Enrolments` also makes a second enrolment in the same course impossible.
- **Limitation:** The new request is shown as rejected, although the student does have the courses.

### Students and courses

#### 5. Who is eligible?
- **Decision:** A student who exists, has status `ACTIVE` and has tuition status `PAID`.
- **Reason:** The brief lists eligibility and tuition as separate checks. Neither needs the other's result, so they can run in parallel.
- **Implementation:** `CheckEligibility` and `CheckTuition`, two parallel actions.
- **Limitation:** Instalments and scholarships are not modelled. Any status other than `PAID` blocks registration.

#### 6. When is a prerequisite satisfied?
- **Decision:** Only when the academic history shows `COMPLETED`. `FAILED` and `IN_PROGRESS` do not count, and all listed prerequisites are needed.
- **Reason:** A course in progress may still be failed.
- **Implementation:** `CheckPrerequisites`, using the `CoursePrerequisites` and `AcademicHistory` tables.
- **Limitation:** Conditional registration and "one of these courses" prerequisites are not supported.

#### 7. Can a completed course be taken again?
- **Decision:** No, it is rejected with `ALREADY_COMPLETED`. A failed course can be taken again.
- **Reason:** Places should go to students who still need the course.
- **Implementation:** `CheckPrerequisites`.
- **Limitation:** Retaking a course to raise a grade is not possible.

#### 8. Can a student take several sections of one course?
- **Decision:** No. The first eligible section in the request is kept and later ones are rejected.
- **Reason:** Credits would be counted twice and another student would lose a place.
- **Implementation:** `resolve_schedule` in `core/rules.py`, called by `EnrolCourses`. If the first section is full, the next one listed is still considered, so a second section works as a fallback.
- **Limitation:** Labs or tutorials with their own section numbers would have to be modelled as separate courses.

#### 9. What if two requested courses clash?
- **Decision:** The course listed first wins. Meetings that only touch (one ends at 10:50, the next starts at 10:50) do not clash.
- **Reason:** List order is the only preference the student gives, and the result is predictable.
- **Implementation:** `resolve_schedule` in `core/rules.py`, called by `EnrolCourses` compares each course with existing enrolments and with courses already accepted from the request.
- **Limitation:** The system does not search for the combination that fits the most courses.

#### 10. What if the credit limit is exceeded?
- **Decision:** Courses are accepted in list order. One that would pass the limit is rejected, and a later, smaller one may still fit. Reaching the limit exactly is allowed.
- **Reason:** It respects the student's order without wasting available credits.
- **Implementation:** `resolve_schedule` in `core/rules.py`, called by `EnrolCourses`, using current enrolments plus courses accepted so far.
- **Limitation:** A lower-priority course can be accepted after a higher-priority one was rejected.

### Consistency and failures

#### 11. When is capacity updated?
- **Decision:** Once, at the end, together with the enrolment and the request result in a single transaction.
- **Reason:** A rejected or failed request then never consumes a place, and there is nothing to undo.
- **Implementation:** `EnrolCourses` stores the decisions, the enrolments and the new counts in one SQL transaction.
- **Limitation:** A place is not reserved while a request is being checked, so it can be lost in that short time.

#### 12. What if two students want the last place?
- **Decision:** The first request to lock the section gets the place. The other one waits a moment, then sees the full section and is rejected with `SECTION_FULL`.
- **Reason:** The capacity check at the start can be out of date by the time of the write, so the final decision must be made while nobody else can change the section.
- **Implementation:** `EnrolCourses` locks the section rows (`UPDLOCK`) and checks the capacity again. A `CHECK` constraint on `enrolledCount` is a second safeguard.
- **Limitation:** Order is decided by who reaches the lock first, not by upload time.

#### 13. What if one student sends two requests at the same time?
- **Decision:** They are decided one after the other. The second one sees the new credits and timetable.
- **Reason:** Each request could be within the credit limit alone but above it together.
- **Implementation:** `EnrolCourses` locks the row of the student before it reads the enrolments.
- **Limitation:** Several simultaneous requests from one student wait for each other.

#### 14. How are service failures handled?
- **Decision:** Temporary failures are retried with increasing delays. Permanent failures, or failures that outlast the retries, mark the request `FAILED`. This is different from `REJECTED`, which is a business result.
- **Reason:** A student must not be told "no" because a service was down.
- **Implementation:** Functions answer with HTTP 503 for temporary and 422 for permanent errors. The workflow retries 503 and sends everything else to `Record_failure`. For tests, a request may carry a `simulateFailure` field. The deployment parameter `allowFailureSimulation` disables it.
- **Limitation:** A `FAILED` request has to be submitted again.

#### 15. What if the notification fails?
- **Decision:** The registration stands. The notification is recorded as failed and the workflow still finishes.
- **Reason:** Notification happens after the transaction, and repeating the registration would be worse than a missing message.
- **Implementation:** `Record_notification_failure` runs only if `Notify_student` failed, and nothing leads back to the enrolment.
- **Limitation:** Failed notifications are recorded but not sent again automatically.

### Reporting

#### 16. Which period does the report cover?
- **Decision:** Everything from the start of the open semester up to the moment of the report.
- **Reason:** Occupancy is a running total, so the request counts next to it should be as well. A missed run loses no information.
- **Implementation:** The reporting workflow has a `semester` parameter. It must match the setting `OPEN_SEMESTER` of the function app.
- **Limitation:** Activity since the previous report has to be found by comparing two reports.

#### 17. What if there were no requests?
- **Decision:** A report is still written, with zero counts, a message and the current occupancy.
- **Reason:** A missing report would look like a broken scheduler.
- **Implementation:** `build_report` in `core/rules.py`.
- **Limitation:** Quiet periods produce many almost identical files.

#### 18. Are technical failures counted as processed?
- **Decision:** No. They are listed separately as `technicalFailures`.
- **Reason:** The totals then add up: processed = approved + partially approved + rejected.
- **Implementation:** `SummarizeRegistrations`, and `build_report` in `core/rules.py`.
- **Limitation:** The number of uploaded files can be higher than the number of processed requests.

#### 19. Is available capacity stored or calculated?
- **Decision:** The enrolled count is stored on each section, and remaining capacity is calculated from it. A student's credits are calculated from the enrolments.
- **Reason:** A stored count can be locked, checked and increased as one row. Credits come from a handful of courses, so calculating them is cheap and cannot drift.
- **Implementation:** `enrolledCount` in `CourseSections`, and the `Enrolments` table.
- **Limitation:** Editing enrolments by hand would make the stored count wrong.

## Deployment and configuration

Everything runs in **Azure Cloud Shell**, a terminal in the Azure portal that already contains Git, Python and the Azure CLI. Nothing has to be installed.

1. Open the [Azure portal](https://portal.azure.com) and start Cloud Shell with **Bash**.
2. Get the code and deploy it. This takes about 10 to 15 minutes:
   ```bash
   git clone https://github.com/borayldz3919-blip/serverless-course-registration.git course-registration-azure
   cd course-registration-azure
   bash scripts/deploy.sh
   ```
3. Submit a registration:
   ```bash
   source .venv/bin/activate
   python scripts/submit.py T01-valid
   ```
   Uploading a `.json` file to the `registrations` container in the portal has the same effect.

The script chooses a region that the subscription allows. To choose one yourself, run `LOCATION=<region> bash scripts/deploy.sh`.

| Setting | Where | Default |
|---|---|---|
| Semester that accepts registrations | `openSemester` in both files in `infra` | `2026-FALL` |
| Report interval | `workflows/reporting.json` | 5 minutes, 1 hour is enough in production |
| Failure simulation | `allowFailureSimulation` in `infra/main.bicep` | `true`, must be `false` in production |

Turn the scheduled report off or on with `bash scripts/schedule.sh disable` or `enable`.

**After the demonstration**, delete the resource group with everything in it:

```bash
bash scripts/cleanup.sh
```

**Secrets.** The database password is generated during deployment and only stored in the settings of the function app. The scripts read it from there with the Azure CLI. The repository contains no passwords or keys.

## Testing

`python scripts/run_tests.py` resets the database, uploads the test files and waits for the workflows that start by themselves. It compares the stored results, the places taken and the notification status with the expected values, then writes [`docs/test-results.md`](docs/test-results.md). It covers T1 to T13 and two additional concurrency tests: two students and one last place (T14), and one student with two simultaneous requests (T15).

The business rules can be tested without Azure:

```bash
pip install -r requirements-dev.txt
pytest
```

**Simulating failures.** T9 and T10 add a field to the request that names the failing step:

```json
"simulateFailure": {"step": "CheckTuition", "type": "TEMPORARY", "failures": 2}
```

## Monitoring

- **Run history:** in the portal, each Logic App lists all runs as succeeded or failed. A run shows its path, the result of every action, the retries and the failed action in red. The inputs of function calls are hidden, because they contain the access key.
- **Database:** `python scripts/query.py "SELECT * FROM StepErrors ORDER BY errorId"` shows which step failed, why, and whether the error was temporary. Failed requests also store `failedStep` and `failureMessage`.
- **Application Insights:** this query under *Logs* lists the errors of all functions:
  ```
  traces | where severityLevel >= 3 | project timestamp, operation_Name, message | order by timestamp desc
  ```

## Cost analysis

Prices are for Sweden Central in US dollars, from the [Azure Retail Prices API](https://learn.microsoft.com/rest/api/cost-management/retail-prices/azure-retail-prices) in December 2026. Other regions can differ slightly. The usage figures are estimates for a request with three courses: 23 billed workflow steps (trigger and actions) and 12 function calls, with functions of 512 MB.

| Service | Price | Assignment (100 requests, scheduler and database on for 3 days) | Registration peak (50,000 requests in one day) |
|---|---|---|---|
| Logic Apps | $0.025 per 1,000 actions, first 4,000 per month free | 5,756 actions: $0.04 | 1.15 million actions: $28.65 |
| Azure SQL, Basic | $0.161 per day, whether used or not | $0.48 | $0.16 |
| Azure Functions | $0.40 per million calls, $0.000026 per GB-second, 250,000 calls and 100,000 GB-seconds per month free | free | 600,000 calls: $0.14, plus up to $5.20 if every call took a full second |
| Event Grid | $0.60 per million events, first 100,000 per month free | free | free |
| Storage and logs | a few cents per GB | under $0.01 | under $1 |
| **Total** | | **about $0.55** | **about $30 to $35, or $0.0007 per request** |

- **During the assignment, the database is the main cost**, because it is billed by the day and not by use. One forgotten month costs about $4.90.
- **During a peak, workflow actions are the main cost.** Every extra action is paid for on each request. For this reason, timetable, credits and enrolment are one function call.
- **The scheduler** uses 4 steps per report. Every five minutes, that is about 35,000 steps or $0.76 per month. Hourly reports would stay within the free amount.
- **A serverless SQL database** can pause when idle, but the five-minute report would keep it awake. It would also need about a minute to wake up. The small fixed price of the Basic tier is easier to predict.
- **For a real registration peak**, the Basic tier would be too small ([question 4](#4-scalability)). A larger tier would only be needed for those days, and the tier can be changed at any time.

## Architecture and scalability questions

### 1. Workflow selection

The assignment asks for Standard or Express Workflows. In Logic Apps, the similar choice is between the **Consumption** and the **Standard** plan. This project uses **Consumption**.

- **Volume and cost:** Consumption charges per action and costs nothing between registration periods. The Standard plan reserves computing power and is billed by the hour, even without any registrations.
- **Duration:** A registration usually takes seconds, and retries can extend it to minutes. Consumption allows runs of up to 90 days.
- **Reliability:** Both plans store the state after every action, like Step Functions Standard Workflows. An action that is waiting for a retry survives a restart. Event Grid may deliver an event more than once, so the workflow can run twice for one file. `ClaimRegistration` makes the second run harmless.
- **Traceability:** The history of every run is kept for 90 days, which answers "which check rejected this, and why?" without searching logs.
- **When Standard would be better:** With constantly high volume, its fixed price would be lower than paying for every action.

### 2. Database selection

**Azure SQL Database**, the counterpart of Amazon RDS, because of the final step of a registration:

- **Transactions:** An enrolment changes the request, its items, several sections and the student's enrolments. They must all change or none. In a relational database, this is one normal transaction.
- **Locks:** The last place and the credit limit need a decision that nobody else can disturb. Row locks solve both cases without repeating any work.
- **Constraints:** Keys and `CHECK` rules protect the data even against mistakes in the code.
- **Reports:** The report is a simple `GROUP BY`.

Cosmos DB, the counterpart of DynamoDB, scales further, but its transactions only cover records in the same partition. A student and several sections would be in different partitions.

**More concurrent functions** are the weak point of this choice. Every running function opens a database connection, and the Basic tier handles [30 requests at the same time](https://learn.microsoft.com/en-us/azure/azure-sql/database/resource-limits-dtu-single-databases). When the limit is reached, the function answers 503 and the workflow tries again later. The first measures would be a larger tier (S3 allows 200), a lower maximum number of function instances, and a queue in front of the workflow.

### 3. Parallel processing

| Operations | Execution | Reason |
|---|---|---|
| Eligibility, tuition | Parallel | Both only need the student ID |
| Courses in one request | Parallel (Foreach, 5 at a time) | Prerequisites and capacity of one course do not depend on another course |
| Prerequisites, capacity of one course | Parallel | They read different tables |
| Load, claim | Sequential, first | The ID is needed to detect a duplicate before any other work |
| Student checks before course checks | Sequential | A blocked student needs no course checks |
| Timetable, credits, enrolment | Sequential, after the Foreach | Accepting one course changes the timetable and the credits for the next |
| Notification | Sequential, last | It must only report a stored result |

### 4. Scalability

50,000 requests in ten minutes are about 83 per second on average, and more in the first minute. For this implementation:

| Resource | Average need | Limit | Result |
|---|---|---|---|
| Workflow actions | about 550,000 in 5 minutes | [100,000 in 5 minutes](https://learn.microsoft.com/en-us/azure/logic-apps/logic-apps-limits-and-config), 300,000 in high throughput mode | **Too low**, actions are delayed |
| Database | about 1,000 function calls per second | 30 requests at the same time, 5 DTU | **Too low**, many calls get 503 |
| Functions | up to 40 instances as configured | can be raised | Enough, but more instances would overload the database |
| One popular section | many requests for the same row | one at a time | Requests wait for each other |

Without changes, many requests would use up their retries and end as `FAILED`. Nothing would be overbooked or stored halfway, but the students would have to submit again.

**How a queue would help:** The assignment names Amazon SQS. The Azure counterpart is a Service Bus queue. Event Grid would put the events into the queue instead of starting the workflow directly, and the workflow would take them out at a rate that the database can handle. The peak then becomes a waiting time instead of failures. Messages that fail repeatedly move to a dead-letter queue and can be sent again. Service Bus sessions with the student ID would also keep each student's requests in order.

Further steps would be a larger database tier for the registration days, and fewer actions per request.

### 5. Data consistency and reliability

**Two students, one last place.** Both can pass `CheckCapacity`, because it only reads. The decision is made in `EnrolCourses`. The first transaction locks the row of the section, enrols its student and increases `enrolledCount`. The second waits for the lock, then reads the new count and rejects the course with `SECTION_FULL`. Its other courses are not affected.

**One student, two requests above the credit limit.** Each request alone may be within the limit. `EnrolCourses` locks the row of the student before it adds up the credits. The second request therefore waits until the first is stored, counts its courses as well, and rejects the course that would exceed the limit.

**No deadlocks between requests.** Locks are always taken in the same order: request, student, then sections sorted by course ID. If a deadlock happens anyway, SQL Server cancels one transaction completely and the workflow repeats it.

**The same request twice.** `ClaimRegistration` accepts an ID only once. If the enrolment is stored but its response is lost, the retry finds the finished request and returns the stored result without enrolling again.

These cases are covered by T11, T14 and T15.

## Known limitations

- Students get no direct answer to an upload. The result is only stored in the database, and the notification is simulated.
- There is no login. Whoever can upload to the container can register any student.
- Dropping a course and waiting lists are not supported.
- The Basic database tier is too small for a real registration peak (see [question 4](#4-scalability)).
- If a run is cancelled by hand, its request stays in `PROCESSING`. It can be submitted again after 30 minutes.
- Requests in `FAILED` are not submitted again automatically, and their students are not notified.
- Requests for a semester that is not open are stored under that semester, so they do not appear in the report of the open semester.
- The functions use a database administrator login and the storage account key. Managed identities with limited rights would be safer in production.
- The database accepts connections from all Azure services, protected only by the password. A private network would be safer.
