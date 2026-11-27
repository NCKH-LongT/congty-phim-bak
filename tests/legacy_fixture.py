"""Build historical database records for migration/custom workflow regression tests."""
from unittest.mock import patch

from ai_neo.store import new_id, SIX_ROOM_STUDIO, FILM_STUDIO


def legacy_film_fixture(test_case, *, http=False):
    """Emulate the old runtime only inside an explicit historical regression test.

    Production permanently disables this integration. These scoped mocks let
    historical pipeline tests retain their ownership, quota and review checks;
    retirement and direct-film tests run without these mocks.
    """
    targets = [
        'ai_neo.film_mcp.config.legacy_film_enabled',
        'ai_neo.film_sync.worker.legacy_film_enabled',
    ]
    if http:
        targets.extend([
            'ai_neo.web.routes.studio.legacy_film_enabled',
            'ai_neo.studio_views.legacy_film_enabled',
        ])
    for target in targets:
        test_case.enterContext(patch(target, return_value=True))


def create_legacy_company(self, owner_id, name, template):
    if template not in ("film_studio_v1", "film_studio_v2", "empty"):
        raise ValueError("Mẫu tổ chức không hợp lệ")
    company_id = new_id()
    variant = "six_room" if template == "film_studio_v2" else "eight_room"
    stored_template = "film_studio_v1" if template == "film_studio_v2" else template
    with self.connect() as connection:
        connection.execute(
            "INSERT INTO companies (id, owner_id, name, template, organization_variant) VALUES (?, ?, ?, ?, ?)",
            (company_id, owner_id, name, stored_template, variant),
        )
        if template in ("film_studio_v1", "film_studio_v2"):
            structure = SIX_ROOM_STUDIO if variant == "six_room" else FILM_STUDIO
            for position, (dept_name, scope, roles) in enumerate(structure):
                department_id = new_id()
                connection.execute(
                    """INSERT INTO departments
                       (id, company_id, name, responsibilities, position)
                       VALUES (?, ?, ?, ?, ?)""",
                    (department_id, company_id, dept_name, scope, position),
                )
                connection.executemany(
                    "INSERT INTO roles (id,company_id,department_id,title,responsibilities,position) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        (new_id(), company_id, department_id, title, duties, role_index)
                        for role_index, (title, duties) in enumerate(roles)
                    ),
                )
    if template in ("film_studio_v1", "film_studio_v2"):
        self.seed_agents(owner_id, company_id)
        self.seed_demo_tasks(owner_id, company_id)
        self.ensure_management_agents(company_id)
    return company_id

