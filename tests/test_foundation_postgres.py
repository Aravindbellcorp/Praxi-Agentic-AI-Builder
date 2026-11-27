"""Phase 1 ownership checks against the existing isolated PostgreSQL fixture."""
from tests.test_postgres_backend import PostgresFixture
from tests import test_runtime as fixtures
from tests import test_foundation_execution as checks


class FoundationPostgresTests(PostgresFixture, fixtures.RetryTests):
    def test_concurrent_saves(self):
        self.configure()
        checks.assert_concurrent_save(self)

    def test_stale_state_event_rollback(self):
        self.configure()
        checks.test_stale_save_rejects_state_and_rolls_back_event(self)

    def test_duplicate_terminal_attempt(self):
        self.configure()
        checks.test_duplicate_terminal_attempt_is_rejected(self)
