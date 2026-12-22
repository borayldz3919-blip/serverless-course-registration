-- Azure SQL schema. scripts/setup_database.py runs this file, which deletes and
-- recreates all tables. Text columns are nvarchar because the driver sends nvarchar
-- values: with varchar, SQL Server would scan and lock whole tables.

DROP TABLE IF EXISTS StepErrors, RegistrationItems, Enrolments, Registrations,
    AcademicHistory, SectionMeetings, CourseSections, CoursePrerequisites,
    Courses, Students;

CREATE TABLE Students (
    studentId         nvarchar(64)   NOT NULL PRIMARY KEY,
    name              nvarchar(100) NOT NULL,
    eligibilityStatus nvarchar(20)   NOT NULL,  -- ACTIVE, SUSPENDED...
    tuitionStatus     nvarchar(20)   NOT NULL,  -- PAID, OUTSTANDING
    maxCredits        int           NOT NULL
);

CREATE TABLE Courses (
    courseId nvarchar(64)   NOT NULL PRIMARY KEY,
    name     nvarchar(100) NOT NULL,
    credits  int           NOT NULL
);

CREATE TABLE CoursePrerequisites (
    courseId             nvarchar(64) NOT NULL REFERENCES Courses,
    prerequisiteCourseId nvarchar(64) NOT NULL REFERENCES Courses,
    PRIMARY KEY (courseId, prerequisiteCourseId)
);

CREATE TABLE CourseSections (
    courseId      nvarchar(64) NOT NULL REFERENCES Courses,
    sectionId     nvarchar(64) NOT NULL,
    semester      nvarchar(20) NOT NULL,
    maxCapacity   int         NOT NULL,
    enrolledCount int         NOT NULL DEFAULT 0,
    PRIMARY KEY (semester, courseId, sectionId),
    -- Last line of defence: no code path can overbook a section
    CHECK (enrolledCount BETWEEN 0 AND maxCapacity)
);

CREATE TABLE SectionMeetings (
    semester  nvarchar(20) NOT NULL,
    courseId  nvarchar(64) NOT NULL,
    sectionId nvarchar(64) NOT NULL,
    day       nchar(3)     NOT NULL,  -- MON, TUE...
    startTime nchar(5)     NOT NULL,  -- 09:00
    endTime   nchar(5)     NOT NULL,
    PRIMARY KEY (semester, courseId, sectionId, day, startTime),
    FOREIGN KEY (semester, courseId, sectionId) REFERENCES CourseSections
);

CREATE TABLE AcademicHistory (
    studentId        nvarchar(64) NOT NULL REFERENCES Students,
    courseId         nvarchar(64) NOT NULL REFERENCES Courses,
    completionStatus nvarchar(20) NOT NULL,  -- COMPLETED, FAILED, IN_PROGRESS
    PRIMARY KEY (studentId, courseId)
);

CREATE TABLE Registrations (
    registrationId      nvarchar(100)  NOT NULL PRIMARY KEY,
    studentId           nvarchar(64)   NOT NULL,  -- no foreign key: may be unknown
    semester            nvarchar(20)   NOT NULL,
    status              nvarchar(20)   NOT NULL,  -- PROCESSING, APPROVED,
                                                 -- PARTIALLY_APPROVED, REJECTED, FAILED
    rejectionReason     nvarchar(1000) NULL,     -- only when the whole request is rejected
    runId               nvarchar(100)  NOT NULL,  -- workflow run that owns the request
    sourceFile          nvarchar(400) NULL,
    claimedAt           datetime2(3)  NOT NULL DEFAULT SYSUTCDATETIME(),
    processedAt         datetime2(3)  NULL,
    failedStep          nvarchar(50)   NULL,
    failureMessage      nvarchar(1000) NULL,
    notificationStatus  nvarchar(20)   NULL,      -- PENDING, SENT, FAILED
    notificationMessage nvarchar(2000) NULL,
    duplicateUploads    int           NOT NULL DEFAULT 0
);
CREATE INDEX IX_Registrations_Semester ON Registrations (semester, status);

CREATE TABLE RegistrationItems (
    registrationId nvarchar(100)  NOT NULL REFERENCES Registrations,
    position       int           NOT NULL,
    courseId       nvarchar(64)   NOT NULL,
    sectionId      nvarchar(64)   NOT NULL,
    status         nvarchar(20)   NOT NULL,
    reasonCode     nvarchar(50)   NULL,
    reason         nvarchar(400) NULL,
    PRIMARY KEY (registrationId, position)
);

CREATE TABLE Enrolments (
    studentId      nvarchar(64)  NOT NULL REFERENCES Students,
    semester       nvarchar(20)  NOT NULL,
    courseId       nvarchar(64)  NOT NULL,
    sectionId      nvarchar(64)  NOT NULL,
    registrationId nvarchar(100) NULL REFERENCES Registrations,
    -- One section per course: a second enrolment is impossible
    PRIMARY KEY (studentId, semester, courseId),
    FOREIGN KEY (semester, courseId, sectionId) REFERENCES CourseSections
);

-- Every failed attempt of every step, including attempts that were retried
CREATE TABLE StepErrors (
    errorId        int IDENTITY   NOT NULL PRIMARY KEY,
    runId          nvarchar(100)   NOT NULL,
    registrationId nvarchar(100)   NULL,
    step           nvarchar(50)    NOT NULL,
    kind           nvarchar(20)    NOT NULL,  -- TEMPORARY, PERMANENT
    message        nvarchar(1000) NOT NULL,
    occurredAt     datetime2(3)   NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE INDEX IX_StepErrors_Run ON StepErrors (runId, step);
