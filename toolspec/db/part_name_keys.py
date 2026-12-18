"""Міграція v16: ключ унікальності назви номенклатури (catalog_parts.name_key).

Викликається з schema._MIGRATIONS як функція, бо ключ рахує Python
(models.part_name_key), а не SQL: LOWER у PostgreSQL залежить від локалі
бази. Після неї schema._INDEXES ставить UNIQUE індекс ux_parts_name_key.

До v16 унікальність перевіряв лише PartsService, тож дублі могли
з'явитись двома шляхами: міграція v11 групувала назви рядків специфікації
з урахуванням регістру («Гвинт» і «гвинт» стали двома позиціями), або двоє
одночасно додали ту саму назву. Нічого не видаляється і не зливається:
найстаріша позиція (менший id) лишає назву, наступні отримують приписку
« (дубль 2)», « (дубль 3)», і та сама назва пишеться в рядки специфікації
з їхнім part_id (назва рядка завжди копія назви позиції). Адміністратор
потім сам вирішує, що з ними робити. Перейменовані позиції пишуться в
журнал (logging) і повертаються з fill_part_name_keys для тестів.
"""

from __future__ import annotations

import logging

from ..models import normalize_part_name, part_name_key
from .database import Database

log = logging.getLogger(__name__)

# Шаблон назви для дубля. n починається з 2: перша позиція лишає назву як була.
DUPLICATE_SUFFIX = " (дубль {n})"


def fill_part_name_keys(db: Database) -> list[tuple[int, str, str]]:
    """Заповнює name_key усім позиціям і перейменовує дублі.

    Повертає список (id, стара назва, нова назва) перейменованих позицій.
    Викликається всередині транзакції міграції, тож при помилці база
    лишається у v15.
    """
    rows = db.query_all("SELECT id, name FROM catalog_parts ORDER BY id")
    taken = {part_name_key(r["name"]) for r in rows}
    used: set[str] = set()
    renamed: list[tuple[int, str, str]] = []
    for row in rows:
        name = row["name"]
        key = part_name_key(name)
        if key in used:
            base = normalize_part_name(name)
            n = 2
            while part_name_key(base + DUPLICATE_SUFFIX.format(n=n)) in taken | used:
                n += 1
            new_name = base + DUPLICATE_SUFFIX.format(n=n)
            key = part_name_key(new_name)
            db.execute("UPDATE catalog_parts SET name = ? WHERE id = ?", (new_name, row["id"]))
            db.execute("UPDATE spec_lines SET name = ? WHERE part_id = ?", (new_name, row["id"]))
            renamed.append((row["id"], name, new_name))
            log.warning("Номенклатура: дубль назви «%s» (id %s) перейменовано на «%s»",
                        name, row["id"], new_name)
        used.add(key)
        db.execute("UPDATE catalog_parts SET name_key = ? WHERE id = ?", (key, row["id"]))
    return renamed
