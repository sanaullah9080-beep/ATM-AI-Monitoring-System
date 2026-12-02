
from database import test_database_connection

try:
    test_database_connection()
    print("SUCCESS: MonitoringServer connected to MySQL!")
except Exception as error:
    print("DATABASE CONNECTION FAILED")
    print(type(error).__name__, str(error))
    raise SystemExit(1)
