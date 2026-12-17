"""IP-80: fiecare resursa din seed (db/init/02_seed.sql) are program de functionare."""

import re
from pathlib import Path

SEED = Path(__file__).resolve().parents[2] / "db" / "init" / "02_seed.sql"


def _section(sql: str, table: str) -> str:
    start = sql.index(f"INSERT INTO {table}")
    return sql[start : sql.index(";", start)]


def test_every_seeded_resource_has_a_schedule():
    sql = SEED.read_text(encoding="utf-8")
    resources = _section(sql, "resources").splitlines()[1:]
    resource_ids = set(range(1, len([line for line in resources if line.startswith("(")]) + 1))

    schedules = _section(sql, "resource_schedules (resource_id")
    scheduled_ids = {int(match) for match in re.findall(r"\((\d+),\s*\d+,\s*'", schedules)}

    assert resource_ids, "seed-ul nu mai contine resurse"
    assert resource_ids <= scheduled_ids, f"resurse fara program: {resource_ids - scheduled_ids}"
