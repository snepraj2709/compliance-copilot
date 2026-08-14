from app.api.health import health


class DatabaseStub:
    def execute(self, statement: object) -> None:
        assert str(statement) == "SELECT 1"


def test_health_returns_ok_when_database_is_available() -> None:
    response = health(DatabaseStub())  # type: ignore[arg-type]

    assert response.model_dump() == {"status": "ok"}
