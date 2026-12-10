
import sqlite3

conn = sqlite3.connect("monitor.db")
cursor = conn.cursor()

print("\n===== DATABASE VERIFICATION =====")

# Total monitoring records
cursor.execute("SELECT COUNT(*) FROM checks")
print("Total records:", cursor.fetchone()[0])

# Number of unique websites
cursor.execute("SELECT COUNT(DISTINCT url) FROM checks")
print("Unique websites:", cursor.fetchone()[0])

# Successful and failed checks
cursor.execute("""
    SELECT is_up, COUNT(*)
    FROM checks
    GROUP BY is_up
""")

print("\n===== CHECK RESULTS =====")
for row in cursor.fetchall():
    status = "UP" if row[0] == 1 else "DOWN"
    print(status, ":", row[1])

# Website-wise monitoring statistics
cursor.execute("""
    SELECT
        url,
        COUNT(*) AS total_checks,
        ROUND(AVG(response_time_ms), 2),
        SUM(CASE WHEN is_up = 0 THEN 1 ELSE 0 END)
    FROM checks
    GROUP BY url
    ORDER BY AVG(response_time_ms) DESC
""")

print("\n===== WEBSITE STATISTICS =====")
for row in cursor.fetchall():
    print(row)

# Recent failed checks
cursor.execute("""
    SELECT url, checked_at, status_code, error
    FROM checks
    WHERE is_up = 0
    ORDER BY id DESC
    LIMIT 10
""")

print("\n===== FAILED CHECK DETAILS =====")
for row in cursor.fetchall():
    print(row)

conn.close()
