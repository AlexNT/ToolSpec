"""Схема бази даних.

Типи і синтаксис обрано так, щоб той самий DDL ішов у SQLite і PostgreSQL.
Відрізняються лише тип автоінкрементного ключа, двійкових даних і дробових
чисел, їх підставляє create_schema через {pk}, {blob} і {real}. REAL у
PostgreSQL це 4 байти (кількість 1.1 читалась би як 1.100000023841858),
а в SQLite 8 байт, тому для PostgreSQL береться DOUBLE PRECISION.

Будова даних:
- folders: каталоги довільної вкладеності (parent_id NULL у кореневих).
- items: виріб. Колонки kind (tool/module) і discipline лишились від перших
  версій, інтерфейс їх не показує. folder_id: каталог виробу, NULL
  означає «поза каталогами». created_by: автор; конструктор може правити
  лише свої вироби. edit_locked=1: адміністратор закрив редагування,
  правити може лише він. kt (v21): «КТ», внутрішній номер виробу, вільний
  текст, може бути порожнім і повторюватись, як у catalog_parts.
- item_revisions: з версії 8 ревізій в інтерфейсі немає, але таблиця
  лишилась контейнером даних виробу. Робоча ревізія виробу це рядок з
  найбільшим rev_number (RevisionsRepo.current_for_item): у неї пишуться
  специфікація, фото, відео і примітки. Новий виріб отримує одну
  таку ревізію. Старі ревізії, створені до версії 8, лежать як були
  (нічого не видалено), але інтерфейс їх не показує. Колонки status,
  assembly_price_cents, released_at більше не перевіряються: ціна завжди
  рахується наживо, а захист від правок дає items.edit_locked.
- revision_components: склад (які вироби входять в інший і скільки штук).
  З 15.12.2026 складу в програмі немає, таблиця лишилась з давніми
  записами; ціна і інтерфейс її не читають, видалення виробу прибирає
  записи, що на нього посилаються. Міграція v8 перевела посилання на
  робочі ревізії.
- spec_lines: рядки специфікації (деталі, покупні комплектуючі) з ціною
  за одиницю на момент збирання і посиланням на постачальника.
  to_accounting (v9): 1, якщо рядок переноситься у звіт по специфікації
  для бази бухгалтерії; 0, якщо ні (наприклад, власна деталь без закупівлі).
  part_id (v11): позиція номенклатури, з якої взято назву рядка.
  designation з v11 не вводиться, колонка лишилась зі старими значеннями.
  is_printed, print_weight_mg, print_material, model_file_id,
  model_thumb_file_id (v17): друкована деталь, її вага, пластик, файл
  3D-моделі і мініатюра (files.id або NULL).
- catalog_parts (v11): номенклатура, єдине джерело назв для рядків
  специфікації. status: pending (запропонував конструктор, чекає
  адміністратора) або approved. Назву рядка специфікації сервіс копіює з
  позиції, а при перейменуванні позиції оновлює і рядки з цим part_id.
  photo_file_id (v12): фото позиції, посилання на files.id або NULL.
  group_id (v13): група номенклатури (part_groups.id) або NULL, «без групи».
  name_key (v16): ключ унікальності назви (models.part_name_key), на ньому
  UNIQUE індекс ux_parts_name_key; пише лише PartsRepo.
  is_printed, print_weight_mg, print_material, model_file_id,
  model_thumb_file_id (v18): друкована деталь, як у spec_lines (v17).
  kt (v18): «КТ», внутрішній номер позиції, вільний текст, може бути порожнім.
  manufacture (v20, і в spec_lines): тип виготовлення, '' не виготовляється.
  print_price_g_cents (v19): ціна грама друку в копійках, 0 не задано; з неї
  і ваги SpecService рахує ціну рядка з друкованою позицією.
- part_groups (v13): групи і підгрупи номенклатури, дерево довільної
  вкладеності, як folders для виробів (parent_id NULL у груп верхнього
  рівня). Позиція належить одній групі будь-якого рівня.
- files: опис вкладених файлів (фото, відео). З v6 сам файл лежить у
  спільній папці (services/file_store.py), а rel_path тримає шлях відносно
  її кореня; content тоді порожній (нульової довжини, бо колонка NOT NULL
  з перших версій). Рядки до v6 мають вміст у content ({blob}: BLOB у
  SQLite, BYTEA у PostgreSQL) і порожній rel_path. sha256 дає змогу не
  зберігати той самий файл двічі: нова ревізія і повторна вставка
  посилаються на вже наявний рядок. Рядок без посилань видаляє
  FilesRepo.delete_orphans (файл у папці лишається, див. file_store.py).
- photos: фото виробу (spec_line_id IS NULL) або окремої деталі, file_id
  посилається на files. Колонка file_path лишилась від версії 1, коли фото
  лежали в папці data/files; після міграції вона порожня.
- videos: відео ревізії, file_id посилається на files.
- item_comments (v8): коментарі до виробу, автор user_id, час створення і
  останньої правки. Видаляються разом з виробом.
- item_ratings (v8): оцінка виробу від 1 до 5 зірок, одна від кожного
  користувача (первинний ключ item_id, user_id); повторна оцінка
  перезаписує попередню.

Гроші зберігаються цілими копійками (*_cents): і в SQLite, і в PostgreSQL
ціле число точне, а REAL дав би похибки округлення в сумах.

Етапи виготовлення (розробка, виготовлення, перевірка, видача, ремонт)
поки не затверджені. Коли будуть, додається окрема таблиця, наприклад
item_stages(item_id -> items.id, stage, started_at, finished_at, user_id),
а поточні таблиці міняти не доведеться.
"""

from __future__ import annotations

import re

from .database import POSTGRES, Database, DatabaseError
from .part_name_keys import fill_part_name_keys

SCHEMA_VERSION = 21

# Міграції: номер версії -> команди, що переводять базу з попередньої версії
# на цю. ALTER TABLE ... ADD COLUMN з DEFAULT однаково працює в SQLite і
# PostgreSQL і не чіпає наявні рядки, тому міграція безпечна для даних.
# Крок може бути й функцією f(db), якщо SQL не вистачає (див. v16).
_MIGRATIONS = {
    # v2: прапорець «редагування закрито адміністратором» на виробі.
    2: ["ALTER TABLE items ADD COLUMN edit_locked INTEGER NOT NULL DEFAULT 0"],
    # v3: файли переїхали в базу. Таблиці files і videos створюються з
    # _TABLES (CREATE TABLE IF NOT EXISTS), тут лише нова колонка у photos.
    # Самі файли з data/files переносить services/legacy_files.py, бо шар
    # бази не знає, де лежала папка.
    3: ["ALTER TABLE photos ADD COLUMN file_id INTEGER REFERENCES files(id)"],
    # v4: каталоги. Таблиця folders створюється з _TABLES, наявні вироби
    # отримують folder_id NULL, тобто лежать поза каталогами.
    4: ["ALTER TABLE items ADD COLUMN folder_id INTEGER REFERENCES folders(id)"],
    # v5: назва ревізії, яку людина вводить сама. У старих ревізіях порожня,
    # тоді інтерфейс показує номер (Revision.label).
    5: ["ALTER TABLE item_revisions ADD COLUMN name VARCHAR(100) NOT NULL DEFAULT ''"],
    # v6: файли переїхали з бази в спільну папку (Google Диск), у базі лише
    # шлях відносно кореня папки. Старі рядки зі вмістом у content лишаються
    # читабельними, поки їх не перенесуть (rel_path порожній).
    6: ["ALTER TABLE files ADD COLUMN rel_path VARCHAR(500) NOT NULL DEFAULT ''"],
    # v7: вхід через Google. email: пошта Google-акаунта (нижній регістр),
    # порожня в тих, хто входить лише логіном і паролем. pending=1: людина
    # увійшла через Google вперше і чекає, поки адміністратор схвалить і
    # дасть роль.
    7: [
        "ALTER TABLE users ADD COLUMN email VARCHAR(254) NOT NULL DEFAULT ''",
        "ALTER TABLE users ADD COLUMN pending INTEGER NOT NULL DEFAULT 0",
    ],
    # v8: ревізій в інтерфейсі більше немає, виріб має одну робочу ревізію
    # (найбільший rev_number). Таблиці item_comments і item_ratings
    # створюються з _TABLES. Тут лише дані, жоден рядок не видаляється:
    # 1) склад, що посилався на стару ревізію вкладеного виробу, тепер
    #    посилається на його робочу ревізію, бо інших ревізій людина вже
    #    не побачить;
    # 2) виріб, робоча ревізія якого була зафіксована, отримує замок
    #    адміністратора (edit_locked=1): раніше його не міг правити ніхто,
    #    тепер може лише адміністратор, а він може й відкрити.
    8: [
        """
        UPDATE revision_components SET child_revision_id = (
            SELECT cur.id FROM item_revisions old
            JOIN item_revisions cur ON cur.item_id = old.item_id
            WHERE old.id = revision_components.child_revision_id
              AND cur.rev_number = (SELECT MAX(m.rev_number) FROM item_revisions m
                                    WHERE m.item_id = old.item_id)
        )
        """,
        """
        UPDATE items SET edit_locked = 1 WHERE EXISTS (
            SELECT 1 FROM item_revisions r
            WHERE r.item_id = items.id AND r.status = 'released'
              AND r.rev_number = (SELECT MAX(m.rev_number) FROM item_revisions m
                                  WHERE m.item_id = items.id)
        )
        """,
    ],
    # v9: прапорець «переносити рядок специфікації у звіт для бухгалтерії».
    # Наявні рядки отримують 1: усе, що вже записано, за замовчуванням іде у звіт.
    9: ["ALTER TABLE spec_lines ADD COLUMN to_accounting INTEGER NOT NULL DEFAULT 1"],
    # v10: час останнього успішного входу (ISO 8601 в UTC, як усі мітки часу).
    # Порожній рядок означає «після оновлення ще не входив»: коли саме люди
    # входили раніше, ніде не записано, тож вигадувати дату не будемо.
    10: ["ALTER TABLE users ADD COLUMN last_login_at VARCHAR(32) NOT NULL DEFAULT ''"],
    # v11: номенклатура. Таблиця catalog_parts створюється з _TABLES.
    # Щоб список не був порожнім у перший день, у нього переносяться всі
    # різні назви з наявних рядків специфікації (одразу схваленими, бо їх уже
    # вносили люди з правом правки), і рядки прив'язуються до своїх позицій.
    # Тип і одиницю беремо MIN, ціну і посилання MAX: якщо та сама назва
    # траплялась з різними значеннями, це лише типові значення позиції,
    # самі рядки специфікації не змінюються. created_at порожній: коли назву
    # внесли вперше, ніде не записано (так само, як last_login_at у v10).
    11: [
        "ALTER TABLE spec_lines ADD COLUMN part_id INTEGER REFERENCES catalog_parts(id)",
        """
        INSERT INTO catalog_parts (name, line_type, unit, unit_price_cents, url, status)
        SELECT name, MIN(line_type), MIN(unit), MAX(unit_price_cents), MAX(url), 'approved'
        FROM spec_lines WHERE name <> '' GROUP BY name
        """,
        """
        UPDATE spec_lines SET part_id = (
            SELECT p.id FROM catalog_parts p WHERE p.name = spec_lines.name
        ) WHERE part_id IS NULL
        """,
    ],
    # v12: фото позиції номенклатури (прохання Oleksii 18.12.2026:
    # у формі позиції лише назва і фото). photo_file_id посилається на
    # files.id; без REFERENCES, бо в _TABLES catalog_parts стоїть раніше за
    # files, і в PostgreSQL посилання на ще не створену таблицю впало б.
    # Файл не зникне з-під позиції: FilesRepo.delete_orphans його не чіпає.
    12: ["ALTER TABLE catalog_parts ADD COLUMN photo_file_id INTEGER"],
    # v13: групи і підгрупи номенклатури (прохання Oleksii 18.12.2026).
    # Таблицю part_groups створює _TABLES (вона там стоїть перед
    # catalog_parts, тож REFERENCES працює і в новій базі, і тут). Наявні
    # позиції лишаються без групи, розкладає їх адміністратор.
    13: ["ALTER TABLE catalog_parts ADD COLUMN group_id INTEGER REFERENCES part_groups(id)"],
    # v14: автор виробу окремо від того, хто його вніс (прохання Oleksii
    # 18.12.2026: це можуть бути різні люди). Довільний текст, бо автор не
    # обов'язково є користувачем програми. Наявні вироби лишаються з
    # порожнім автором: підставляти created_by означало б вгадувати.
    14: ["ALTER TABLE items ADD COLUMN author VARCHAR(200) NOT NULL DEFAULT ''"],
    # v15: ціна рядка специфікації в доларах (прохання Oleksii 18.12.2026:
    # вводити в грн або $, зберігати в $, показувати в грн за курсом НБУ).
    # Десятитисячні долара, NULL у всіх наявних рядках: їхня ціна лишається
    # гривневою в unit_price_cents, поки адміністратор не переведе її
    # кнопкою (SpecService.convert_legacy_prices). Міграція нічого не
    # перераховує і не стирає.
    15: ["ALTER TABLE spec_lines ADD COLUMN unit_price_usd_e4 INTEGER"],
    # v16: назва номенклатури унікальна і на рівні бази (прохання Oleksii
    # 18.12.2026). name_key = models.part_name_key(name), рахує Python, тому
    # другий крок функція, а не SQL (див. part_name_keys.py: там же обробка
    # наявних дублів без втрати даних). UNIQUE індекс ux_parts_name_key у
    # _INDEXES, він створюється після заповнення ключів.
    16: [
        "ALTER TABLE catalog_parts ADD COLUMN name_key VARCHAR(400) NOT NULL DEFAULT ''",
        fill_part_name_keys,
    ],
    # v17: друкована деталь у рядку специфікації (прохання Oleksii
    # 21.12.2026): прапорець, вага в міліграмах (ціле число, щоб не було
    # похибки float; інтерфейс показує грами), пластик і файл 3D-моделі
    # STL чи STEP з мініатюрою PNG. model_file_id і model_thumb_file_id
    # посилаються на files.id без REFERENCES, бо в _TABLES spec_lines стоїть
    # раніше за files (як photo_file_id у v12). Наявні рядки отримують 0 і
    # порожні значення, тобто «не друкована».
    17: [
        "ALTER TABLE spec_lines ADD COLUMN is_printed INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE spec_lines ADD COLUMN print_weight_mg INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE spec_lines ADD COLUMN print_material VARCHAR(100) NOT NULL DEFAULT ''",
        "ALTER TABLE spec_lines ADD COLUMN model_file_id INTEGER",
        "ALTER TABLE spec_lines ADD COLUMN model_thumb_file_id INTEGER",
    ],
    # v18: ті самі поля друкованої деталі в позиції номенклатури (прохання
    # Oleksii 21.12.2026). Рядок специфікації, де вибрали друковану
    # позицію, отримує з неї галочку, вагу, пластик і посилання на ті самі
    # файли моделі. Без REFERENCES з тієї ж причини, що photo_file_id (v12).
    18: [
        "ALTER TABLE catalog_parts ADD COLUMN is_printed INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE catalog_parts ADD COLUMN print_weight_mg INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE catalog_parts ADD COLUMN print_material VARCHAR(100) NOT NULL DEFAULT ''",
        "ALTER TABLE catalog_parts ADD COLUMN model_file_id INTEGER",
        "ALTER TABLE catalog_parts ADD COLUMN model_thumb_file_id INTEGER",
        # «КТ», внутрішній номер позиції (прохання Oleksii 21.12.2026).
        # Не унікальний: правило нумерації ще не відоме, наявні позиції порожні.
        "ALTER TABLE catalog_parts ADD COLUMN kt VARCHAR(60) NOT NULL DEFAULT ''",
    ],
    # v19: ціна грама друку в позиції номенклатури (прохання Oleksii
    # 22.12.2026). Наявні позиції отримують 0, тобто «не задано», і ціни
    # рядків специфікації не змінюються.
    19: [
        "ALTER TABLE catalog_parts ADD COLUMN print_price_g_cents INTEGER NOT NULL DEFAULT 0",
    ],
    # v20: тип виготовлення замість галочки «Друкована деталь» (прохання
    # Oleksii 24.12.2026): '' не виготовляється (покупна), print3d, milling,
    # turning, laser (models.MANUFACTURE_LABELS). Записи з галочкою стають
    # 3D друком. is_printed лишається і далі дорівнює manufacture = 'print3d'
    # (print_fields.py), бо на ньому тримаються вага, пластик і ціна грама.
    20: [
        "ALTER TABLE spec_lines ADD COLUMN manufacture VARCHAR(16) NOT NULL DEFAULT ''",
        "ALTER TABLE catalog_parts ADD COLUMN manufacture VARCHAR(16) NOT NULL DEFAULT ''",
        "UPDATE spec_lines SET manufacture = 'print3d' WHERE is_printed = 1",
        "UPDATE catalog_parts SET manufacture = 'print3d' WHERE is_printed = 1",
    ],
    # v21: «КТ» виробу (прохання Oleksii 28.12.2026), такий самий вільний
    # текст, як у позиції номенклатури (v18). Наявні вироби лишаються порожні.
    21: ["ALTER TABLE items ADD COLUMN kt VARCHAR(60) NOT NULL DEFAULT ''"],
}

_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS schema_info (
        version INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS users (
        id {pk},
        login VARCHAR(64) NOT NULL UNIQUE,
        full_name VARCHAR(200) NOT NULL DEFAULT '',
        password_hash VARCHAR(400) NOT NULL,
        role VARCHAR(16) NOT NULL CHECK (role IN ('admin', 'designer', 'viewer')),
        is_active INTEGER NOT NULL DEFAULT 1,
        created_at VARCHAR(32) NOT NULL,
        email VARCHAR(254) NOT NULL DEFAULT '',
        pending INTEGER NOT NULL DEFAULT 0,
        last_login_at VARCHAR(32) NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS folders (
        id {pk},
        parent_id INTEGER REFERENCES folders(id),
        name VARCHAR(200) NOT NULL,
        created_at VARCHAR(32) NOT NULL,
        created_by INTEGER REFERENCES users(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS items (
        id {pk},
        kind VARCHAR(16) NOT NULL CHECK (kind IN ('tool', 'module')),
        code VARCHAR(64) NOT NULL UNIQUE,
        name VARCHAR(300) NOT NULL,
        discipline VARCHAR(16) NOT NULL
            CHECK (discipline IN ('mechanical', 'electronic', 'mixed')),
        description TEXT NOT NULL DEFAULT '',
        created_at VARCHAR(32) NOT NULL,
        created_by INTEGER REFERENCES users(id),
        edit_locked INTEGER NOT NULL DEFAULT 0,
        folder_id INTEGER REFERENCES folders(id),
        author VARCHAR(200) NOT NULL DEFAULT '',
        kt VARCHAR(60) NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS item_revisions (
        id {pk},
        item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
        rev_number INTEGER NOT NULL,
        name VARCHAR(100) NOT NULL DEFAULT '',
        status VARCHAR(16) NOT NULL DEFAULT 'draft'
            CHECK (status IN ('draft', 'released')),
        notes TEXT NOT NULL DEFAULT '',
        assembly_price_cents INTEGER,
        created_at VARCHAR(32) NOT NULL,
        created_by INTEGER REFERENCES users(id),
        released_at VARCHAR(32),
        released_by INTEGER REFERENCES users(id),
        UNIQUE (item_id, rev_number)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS revision_components (
        id {pk},
        revision_id INTEGER NOT NULL REFERENCES item_revisions(id) ON DELETE CASCADE,
        child_revision_id INTEGER NOT NULL REFERENCES item_revisions(id),
        quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
        note TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS part_groups (
        id {pk},
        parent_id INTEGER REFERENCES part_groups(id),
        name VARCHAR(200) NOT NULL,
        created_at VARCHAR(32) NOT NULL,
        created_by INTEGER REFERENCES users(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS catalog_parts (
        id {pk},
        name VARCHAR(300) NOT NULL,
        line_type VARCHAR(16) NOT NULL DEFAULT 'purchased'
            CHECK (line_type IN ('part', 'purchased', 'material')),
        unit VARCHAR(16) NOT NULL DEFAULT 'шт',
        unit_price_cents INTEGER NOT NULL DEFAULT 0,
        url VARCHAR(1000) NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        status VARCHAR(16) NOT NULL DEFAULT 'approved'
            CHECK (status IN ('pending', 'approved')),
        proposed_by INTEGER REFERENCES users(id),
        created_at VARCHAR(32) NOT NULL DEFAULT '',
        approved_by INTEGER REFERENCES users(id),
        approved_at VARCHAR(32) NOT NULL DEFAULT '',
        photo_file_id INTEGER,
        group_id INTEGER REFERENCES part_groups(id),
        name_key VARCHAR(400) NOT NULL DEFAULT '',
        is_printed INTEGER NOT NULL DEFAULT 0,
        print_weight_mg INTEGER NOT NULL DEFAULT 0,
        print_material VARCHAR(100) NOT NULL DEFAULT '',
        model_file_id INTEGER,
        model_thumb_file_id INTEGER,
        kt VARCHAR(60) NOT NULL DEFAULT '',
        print_price_g_cents INTEGER NOT NULL DEFAULT 0,
        manufacture VARCHAR(16) NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS spec_lines (
        id {pk},
        revision_id INTEGER NOT NULL REFERENCES item_revisions(id) ON DELETE CASCADE,
        position INTEGER NOT NULL DEFAULT 0,
        designation VARCHAR(120) NOT NULL DEFAULT '',
        name VARCHAR(300) NOT NULL,
        line_type VARCHAR(16) NOT NULL DEFAULT 'part'
            CHECK (line_type IN ('part', 'purchased', 'material')),
        quantity {real} NOT NULL DEFAULT 1 CHECK (quantity > 0),
        unit VARCHAR(16) NOT NULL DEFAULT 'шт',
        unit_price_cents INTEGER NOT NULL DEFAULT 0,
        url VARCHAR(1000) NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        to_accounting INTEGER NOT NULL DEFAULT 1,
        part_id INTEGER REFERENCES catalog_parts(id),
        unit_price_usd_e4 INTEGER,
        is_printed INTEGER NOT NULL DEFAULT 0,
        print_weight_mg INTEGER NOT NULL DEFAULT 0,
        print_material VARCHAR(100) NOT NULL DEFAULT '',
        model_file_id INTEGER,
        model_thumb_file_id INTEGER,
        manufacture VARCHAR(16) NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS files (
        id {pk},
        file_name VARCHAR(300) NOT NULL DEFAULT '',
        suffix VARCHAR(16) NOT NULL,
        size_bytes INTEGER NOT NULL,
        sha256 VARCHAR(64) NOT NULL,
        content {blob} NOT NULL,
        created_at VARCHAR(32) NOT NULL,
        rel_path VARCHAR(500) NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS photos (
        id {pk},
        revision_id INTEGER NOT NULL REFERENCES item_revisions(id) ON DELETE CASCADE,
        spec_line_id INTEGER REFERENCES spec_lines(id) ON DELETE CASCADE,
        file_path VARCHAR(500) NOT NULL DEFAULT '',
        caption VARCHAR(300) NOT NULL DEFAULT '',
        created_at VARCHAR(32) NOT NULL,
        file_id INTEGER REFERENCES files(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS videos (
        id {pk},
        revision_id INTEGER NOT NULL REFERENCES item_revisions(id) ON DELETE CASCADE,
        file_id INTEGER NOT NULL REFERENCES files(id),
        caption VARCHAR(300) NOT NULL DEFAULT '',
        created_at VARCHAR(32) NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS item_comments (
        id {pk},
        item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
        user_id INTEGER REFERENCES users(id),
        body TEXT NOT NULL,
        created_at VARCHAR(32) NOT NULL,
        updated_at VARCHAR(32)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS item_ratings (
        item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL REFERENCES users(id),
        stars INTEGER NOT NULL CHECK (stars BETWEEN 1 AND 5),
        updated_at VARCHAR(32) NOT NULL,
        PRIMARY KEY (item_id, user_id)
    )
    """,
]

# Індекси створюються після міграцій: частина з них стоїть на колонках,
# яких у старій базі до міграції ще немає.
_INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_revisions_item ON item_revisions(item_id)",
    "CREATE INDEX IF NOT EXISTS ix_components_rev ON revision_components(revision_id)",
    "CREATE INDEX IF NOT EXISTS ix_components_child ON revision_components(child_revision_id)",
    "CREATE INDEX IF NOT EXISTS ix_spec_rev ON spec_lines(revision_id)",
    "CREATE INDEX IF NOT EXISTS ix_photos_rev ON photos(revision_id)",
    "CREATE INDEX IF NOT EXISTS ix_photos_file ON photos(file_id)",
    "CREATE INDEX IF NOT EXISTS ix_videos_rev ON videos(revision_id)",
    "CREATE INDEX IF NOT EXISTS ix_videos_file ON videos(file_id)",
    "CREATE INDEX IF NOT EXISTS ix_files_sha ON files(sha256)",
    "CREATE INDEX IF NOT EXISTS ix_items_folder ON items(folder_id)",
    "CREATE INDEX IF NOT EXISTS ix_folders_parent ON folders(parent_id)",
    "CREATE INDEX IF NOT EXISTS ix_comments_item ON item_comments(item_id)",
    "CREATE INDEX IF NOT EXISTS ix_spec_part ON spec_lines(part_id)",
    "CREATE INDEX IF NOT EXISTS ix_parts_group ON catalog_parts(group_id)",
    "CREATE INDEX IF NOT EXISTS ix_part_groups_parent ON part_groups(parent_id)",
    # v16: одна назва номенклатури без урахування регістру і зайвих пробілів.
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_parts_name_key ON catalog_parts(name_key)",
    # Одна пошта не може належати двом користувачам. Частковий індекс
    # (WHERE) однаково працює в SQLite і PostgreSQL і пропускає порожні.
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_users_email ON users(email) WHERE email <> ''",
]


def _pk(dialect: str) -> str:
    if dialect == POSTGRES:
        return "INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY"
    # AUTOINCREMENT не дає SQLite повторно видати id видаленого рядка,
    # так поводиться і IDENTITY в PostgreSQL.
    return "INTEGER PRIMARY KEY AUTOINCREMENT"


def _blob(dialect: str) -> str:
    return "BYTEA" if dialect == POSTGRES else "BLOB"


def _real(dialect: str) -> str:
    return "DOUBLE PRECISION" if dialect == POSTGRES else "REAL"


# Довільне стале число, ключ advisory-блокування PostgreSQL на час створення
# схеми. Без нього два клієнти, запущені одночасно на порожній базі, обидва
# побачили б відсутність schema_info і вставили б по рядку версії.
_SCHEMA_LOCK_KEY = 7_405_311


_ADD_COLUMN = re.compile(r"ALTER TABLE (\w+) ADD COLUMN (\w+)", re.IGNORECASE)


def _column_already_added(db: Database, sql: str) -> bool:
    """Чи колонка з ALTER TABLE ... ADD COLUMN уже є.

    Так буває, коли таблиці в старій базі ще не було: _TABLES створює її
    одразу в останньому вигляді, і повторне додавання колонки впало б.
    """
    match = _ADD_COLUMN.search(sql)
    if not match:
        return False
    table, column = match.groups()
    return column.lower() in {c.lower() for c in db.column_names(table)}


def schema_version(db: Database) -> int | None:
    """Версія схеми в базі або None, якщо база порожня."""
    if not db.table_exists("schema_info"):
        return None
    row = db.query_one("SELECT version FROM schema_info")
    return int(row["version"]) if row else None


# Код помилки PostgreSQL «немає прав» (SQLSTATE 42501).
_INSUFFICIENT_PRIVILEGE = "42501"


def create_schema(db: Database) -> None:
    """Створює таблиці, яких ще немає, і записує версію схеми.

    Безпечно викликати при кожному запуску. Якщо база вже в SCHEMA_VERSION,
    жодного DDL не виконується: звичайні клієнти під'єднуються обмеженим
    користувачем бази (toolspec_app), якому CREATE заборонено навіть з
    IF NOT EXISTS. Тому новий індекс чи таблицю додавати лише разом з
    підняттям SCHEMA_VERSION, інакше вони не з'являться в наявній базі.

    Стара база доводиться до SCHEMA_VERSION міграціями з _MIGRATIONS в одній
    транзакції: якщо одна команда впаде, база лишиться в попередній версії.
    Створювати й оновлювати схему може лише власник бази (адміністратор
    запускає програму зі своїм підключенням).

    Помилки: DatabaseError, якщо база новіша за програму або в підключення
    немає прав змінити схему.
    """
    current = schema_version(db)
    if current == SCHEMA_VERSION:
        return
    if current is not None and current > SCHEMA_VERSION:
        raise DatabaseError(
            f"База вже оновлена до версії схеми {current}, а ця програма знає лише"
            f" {SCHEMA_VERSION}. Візьміть новішу версію ToolSpec."
        )
    try:
        _create_or_migrate(db)
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == _INSUFFICIENT_PRIVILEGE:
            raise DatabaseError(
                f"Базу треба створити або оновити до версії схеми {SCHEMA_VERSION}, а в"
                " цього підключення немає прав змінювати таблиці. Нехай адміністратор"
                " один раз запустить нову версію ToolSpec зі своїм підключенням."
            ) from exc
        raise


def _create_or_migrate(db: Database) -> None:
    pk, blob, real = _pk(db.dialect), _blob(db.dialect), _real(db.dialect)
    with db.transaction():
        if db.dialect == POSTGRES:
            # Блокування до кінця транзакції; SQLite і так пускає лише
            # одного писача, там це не потрібно.
            db.query_one("SELECT pg_advisory_xact_lock(?) AS locked", (_SCHEMA_LOCK_KEY,))
        for ddl in _TABLES:
            db.execute(ddl.replace("{pk}", pk).replace("{blob}", blob).replace("{real}", real))
        row = db.query_one("SELECT version FROM schema_info")
        if row is None:
            # Нова база: таблиці щойно створені вже в останній версії.
            db.execute("INSERT INTO schema_info (version) VALUES (?)", (SCHEMA_VERSION,))
        else:
            version = int(row["version"])
            for target in range(version + 1, SCHEMA_VERSION + 1):
                for step in _MIGRATIONS.get(target, []):
                    if callable(step):
                        # Крок, якому потрібен Python (v16: ключі назв).
                        step(db)
                    elif not _column_already_added(db, step):
                        db.execute(step)
                db.execute("UPDATE schema_info SET version = ?", (target,))
        for ddl in _INDEXES:
            db.execute(ddl)
