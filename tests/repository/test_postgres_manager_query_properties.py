"""Feature: subsidiary-manager-retrieval, Property 2: manager selection rule is deterministic.

Compares PostgresManagerQuery.find_managers against an in-memory model of the
rule, using the real test database.
"""
from datetime import date

from hypothesis import given, settings
from hypothesis import strategies as st

from src.domain.models.manager_summary import ManagerSummary
from src.infrastructure.repository.postgres_manager_query import PostgresManagerQuery

ROLES = ["Manager", "Coordinator", "Employee"]

# (site index, role, terminated). Insertion order fixes the serial Employee id,
# so list order varies which employee has the lowest id.
_employee = st.tuples(
    st.integers(min_value=0, max_value=3),
    st.sampled_from(ROLES),
    st.booleans(),
)


@st.composite
def _scenario(draw):
    employees = draw(st.lists(_employee, max_size=12))
    queried = draw(st.lists(st.integers(min_value=0, max_value=4), unique=True, max_size=5))
    return employees, queried


def _model(employees, ids_by_index, queried_sites):
    """In-memory rule: lowest id among non-terminated Managers per queried site."""
    expected = {}
    for index, (site_idx, role, terminated) in enumerate(employees, start=1):
        site = ids_by_index[site_idx]
        if site not in queried_sites or role != "Manager" or terminated:
            continue
        if site not in expected:  # employees are inserted in ascending id order
            expected[site] = ManagerSummary(
                id=index, name=f"emp{index}", email=f"emp{index}@x.com"
            )
    return expected


# Feature: subsidiary-manager-retrieval, Property 2
# Validates: Requirements 3.1, 3.2, 3.3, 3.4
@settings(max_examples=100, deadline=None)
@given(scenario=_scenario())
def test_manager_selection_rule_matches_model(pg_pool, scenario):
    employees, queried = scenario
    with pg_pool.connection() as conn:
        conn.execute("TRUNCATE Employee RESTART IDENTITY CASCADE")
        conn.execute("DELETE FROM Room WHERE uniqueId > 0")
        conn.execute("DELETE FROM Subsidiary WHERE uniqueId > 0")
        roles = {n: i for i, n in conn.execute("SELECT id, name FROM Role").fetchall()}
        # Five subsidiaries; index 4 never receives employees.
        site_ids = [
            conn.execute(
                "INSERT INTO Subsidiary (name) VALUES (%s) RETURNING uniqueId", (f"S{i}",)
            ).fetchone()[0]
            for i in range(5)
        ]
        for index, (site_idx, role, terminated) in enumerate(employees, start=1):
            emp_id = conn.execute(
                "INSERT INTO Employee (subsidiary_id, roleId, name, email, password_hash) "
                "VALUES (%s, %s, %s, %s, 'h') RETURNING id",
                (site_ids[site_idx], roles[role], f"emp{index}", f"emp{index}@x.com"),
            ).fetchone()[0]
            assert emp_id == index
            if terminated:
                conn.execute(
                    "UPDATE Employee SET terminated_at = %s, termination_reason = 'left' "
                    "WHERE id = %s", (date.today(), emp_id),
                )

    queried_sites = [site_ids[i] for i in queried]
    actual = PostgresManagerQuery(pg_pool).find_managers(queried_sites)
    assert actual == _model(employees, site_ids, set(queried_sites))
