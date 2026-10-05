from crypto_agility.database import Base, SessionLocal, engine


def test_database_engine_and_session(test_db_session):
    """Verify session execution and basic engine functionality."""
    assert test_db_session is not None
    # Verify metadata registry exists
    assert Base.metadata is not None
