"""Azure SQL access shared by the functions."""

import os
from contextlib import contextmanager

import pymssql


@contextmanager
def transaction():
    """Commit everything at the end of the block, or nothing after an error."""
    connection = pymssql.connect(
        server=os.environ["SQL_SERVER"], port=os.environ.get("SQL_PORT", "1433"),
        user=os.environ["SQL_USER"], password=os.environ["SQL_PASSWORD"],
        database=os.environ["SQL_DATABASE"], login_timeout=15, timeout=30,
        encryption="require", as_dict=True)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET XACT_ABORT ON; SET LOCK_TIMEOUT 15000;")
            yield cursor
        connection.commit()
    finally:
        connection.close()  # rolls back whatever was not committed


def fetch_all(cursor, sql, *values):
    cursor.execute(sql, values)
    return cursor.fetchall()


def fetch_one(cursor, sql, *values):
    rows = fetch_all(cursor, sql, *values)
    return rows[0] if rows else None


def timetable(cursor, semester, course_id, section_id):
    return fetch_all(cursor, """
        SELECT day, startTime AS [start], endTime AS [end] FROM SectionMeetings
        WHERE semester = %s AND courseId = %s AND sectionId = %s""",
        semester, course_id, section_id)


def lock_registration(cursor, registration_id):
    """Read a request and keep it locked until the transaction ends."""
    return fetch_one(cursor, """
        SELECT * FROM Registrations WITH (UPDLOCK)
        WHERE registrationId = %s""", registration_id)


def save_result(cursor, registration_id, status, reason, decisions):
    """Store the final result of a request and of each of its courses."""
    cursor.execute("""
        UPDATE Registrations
        SET status = %s, rejectionReason = %s, processedAt = SYSUTCDATETIME(),
            notificationStatus = 'PENDING'
        WHERE registrationId = %s""", (status, reason, registration_id))
    for position, item in enumerate(decisions, start=1):
        cursor.execute("""
            INSERT INTO RegistrationItems
                (registrationId, position, courseId, sectionId, status, reasonCode, reason)
            VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (registration_id, position, item["courseId"], item["sectionId"],
             item["status"], item["reasonCode"], item["reason"]))
