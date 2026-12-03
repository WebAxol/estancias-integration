from datetime import date

import pytest

from src.domain.models.manager_summary import ManagerSummary
from src.infrastructure.repository.postgres_manager_query import PostgresManagerQuery


@pytest.fixture
def db(clean_pg):
    pool = clean_pg
    with pool.connection() as conn:
        roles = {name: id_ for id_, name in conn.execute("SELECT id, name FROM Role").fetchall()}

    def add_site(name):
        with pool.connection() as conn:
            return conn.execute(
                "INSERT INTO Subsidiary (name) VALUES (%s) RETURNING uniqueId", (name,)
            ).fetchone()[0]

    def add_employee(site, role, name, terminated=False):
        with pool.connection() as conn:
            emp_id = conn.execute(
                "INSERT INTO Employee (subsidiary_id, roleId, name, email, password_hash) "
                "VALUES (%s, %s, %s, %s, 'h') RETURNING id",
                (site, roles[role], name, f"{name.lower()}@x.com"),
            ).fetchone()[0]
            if terminated:
                conn.execute(
                    "UPDATE Employee SET terminated_at = %s, termination_reason = 'left' "
                    "WHERE id = %s", (date.today(), emp_id),
                )
        return emp_id

    return pool, add_site, add_employee


def test_non_manager_roles_are_ignored(db):
    pool, add_site, add_employee = db
    site = add_site("A")
    add_employee(site, "Coordinator", "Cora")
    add_employee(site, "Employee", "Emma")
    assert PostgresManagerQuery(pool).find_managers([site]) == {}


def test_terminated_manager_is_ignored(db):
    pool, add_site, add_employee = db
    site = add_site("A")
    add_employee(site, "Manager", "Old", terminated=True)
    assert PostgresManagerQuery(pool).find_managers([site]) == {}


def test_lowest_id_wins_among_several_managers(db):
    pool, add_site, add_employee = db
    site = add_site("A")
    add_employee(site, "Manager", "Gone", terminated=True)
    first = add_employee(site, "Manager", "First")
    add_employee(site, "Manager", "Second")
    result = PostgresManagerQuery(pool).find_managers([site])
    assert result == {site: ManagerSummary(id=first, name="First", email="first@x.com")}


def test_subsidiary_without_manager_is_absent(db):
    pool, add_site, add_employee = db
    with_mgr, without = add_site("A"), add_site("B")
    mgr = add_employee(with_mgr, "Manager", "Max")
    result = PostgresManagerQuery(pool).find_managers([with_mgr, without])
    assert set(result) == {with_mgr}
    assert result[with_mgr].id == mgr


def test_several_subsidiaries_in_one_call(db):
    pool, add_site, add_employee = db
    a, b, c = add_site("A"), add_site("B"), add_site("C")
    ma = add_employee(a, "Manager", "Ann")
    mb = add_employee(b, "Manager", "Bob")
    add_employee(c, "Manager", "Cid")
    result = PostgresManagerQuery(pool).find_managers([a, b])
    assert result == {
        a: ManagerSummary(id=ma, name="Ann", email="ann@x.com"),
        b: ManagerSummary(id=mb, name="Bob", email="bob@x.com"),
    }


def test_empty_list_returns_empty_dict(db):
    pool, _, _ = db
    assert PostgresManagerQuery(pool).find_managers([]) == {}
