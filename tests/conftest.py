"""Point the default database at a throwaway directory before coach.db is imported, so a test that forgets to
monkeypatch db.DB_PATH (lesson lookups read imported repertoires) can never touch a real install's data."""

import os
import tempfile

os.environ["SECOND_DATA_DIR"] = tempfile.mkdtemp(prefix="second-tests-")
os.environ.pop("SECOND_DB", None)
os.environ.pop("COACH_DB", None)
