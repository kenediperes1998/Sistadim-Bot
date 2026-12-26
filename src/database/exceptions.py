# /home/nitesane98/Documents/Sistadim-ERP/src/database/exceptions.py

class DatabaseError(Exception):
    """Base exception for database layer."""


class DatabaseConnectionError(DatabaseError):
    """Database connection failure."""


class WorksheetNotFoundError(DatabaseError):
    """Requested worksheet does not exist."""


class RecordNotFoundError(DatabaseError):
    """Requested record does not exist."""


class DuplicateRecordError(DatabaseError):
    """Record already exists."""


class DatabaseValidationError(DatabaseError):
    """Database operation validation failure."""


class DatabaseOperationError(DatabaseError):
    """Generic database operation failure."""