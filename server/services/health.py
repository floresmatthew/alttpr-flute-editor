class HealthService:
    def __init__(self, db):
        self._db = db

    def check(self):
        """Raises if the database cannot be reached."""
        self._db.ping()
        return True
