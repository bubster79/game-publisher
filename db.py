"""Runtime-only Azure SQL connection. No passwords in the source repository."""
import os
from contextlib import contextmanager
import pyodbc

# Open a database connection using the App Service managed identity.
@contextmanager
def transaction():
    # Azure supplies a token for the identity named by AZURE_CLIENT_ID.
    # ODBC encrypts the SQL connection and checks the server certificate.
    connection_string = (
        'Driver={ODBC Driver 18 for SQL Server};'
        f'Server=tcp:{os.environ["SQL_SERVER"]},1433;'
        f'Database={os.environ["SQL_DATABASE"]};'
        'Encrypt=yes;TrustServerCertificate=no;'
        f'Authentication={os.getenv("SQL_AUTH_MODE", "ActiveDirectoryMsi")};'
        f'UID={os.environ["AZURE_CLIENT_ID"]};'
    )
    # A transaction groups database work into one unit.
    conn = pyodbc.connect(connection_string, timeout=15, autocommit=False)
    # Commit successful changes; undo changes if any operation fails.
    try:
        yield conn.cursor()
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    # Always close the connection when the request finishes.
    finally:
        conn.close()
