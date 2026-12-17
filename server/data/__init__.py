"""Data layer: the only code that talks to the database.

Services use `Database.unit()` to get a unit of work holding the repositories. Nothing above
the service layer imports this package.
"""
from .db import Database, DuplicateError, normalize_db_url

__all__ = ["Database", "DuplicateError", "normalize_db_url"]
