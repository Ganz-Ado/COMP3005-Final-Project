"""The ORM builds every database object: tables, view, triggers and indexes."""
from sqlalchemy import inspect, text

EXPECTED_TABLES = {"admin_staff", "member", "trainer", "room", "health_metric",
                   "trainer_availability", "pt_session", "group_class", "enrollment"}


def test_all_tables_and_the_view_exist(session, engine):
    insp = inspect(engine)
    assert set(insp.get_table_names()) == EXPECTED_TABLES
    assert insp.get_view_names() == ["v_trainer_schedule"]


def test_triggers_exist(session):
    names = session.scalars(text(
        "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal ORDER BY tgname")).all()
    assert names == ["trg_availability_no_overlap", "trg_enrollment_capacity", "trg_group_class_fits"]


def test_weak_entity_has_composite_key(session, engine):
    pk = inspect(engine).get_pk_constraint("health_metric")
    assert pk["constrained_columns"] == ["member_id", "entry_no"]


def test_enrollment_class_index_is_used(session):
    """Prove the planner can use ix_enrollment_class_id for per-class counts.

    The sample tables are tiny, so sequential scans are disabled to show the
    plan PostgreSQL would choose on a realistically sized table.
    """
    session.execute(text("SET LOCAL enable_seqscan = off"))
    plan = "\n".join(session.scalars(text(
        "EXPLAIN SELECT count(*) FROM enrollment WHERE class_id = 2")).all())
    assert "ix_enrollment_class_id" in plan
    session.rollback()
