"""Reasons a database connection can fail, in words that are safe to show."""

from app.core.errors import AppError

MESSAGES = {
    "host_not_found": "This host was not found. Check the spelling.",
    "host_not_allowed": "Connections to this host are not allowed.",
    "unreachable": "The server did not accept the connection. Check the host and port.",
    "timeout": "The server took too long to answer.",
    "login_failed": "The server refused this username or password.",
    "database_not_found": "This database does not exist on the server.",
    "tls_required": "The server does not support encrypted connections, which we require.",
    "too_many_connections": "The server has no free connections right now.",
    "role_too_powerful": (
        "This login has admin rights, so we will not use it. "
        "Create a role that can only read the tables you need."
    ),
    "credentials_unreadable": (
        "The saved password can no longer be read. Delete this connection and add it again."
    ),
    "connection_failed": "The connection failed.",
    "schema_unreadable": "We could not read the tables of this database.",
}

WARNINGS = {
    "can_write_tables": "This login can change data in some tables.",
    "can_create_objects": "This login can create new tables or schemas.",
    "can_create_databases": "This login can create databases.",
    "bypasses_row_security": "This login ignores row-level security rules.",
}


class ConnectionProblem(AppError):
    def __init__(self, code: str) -> None:
        super().__init__(code, MESSAGES[code], 422)
