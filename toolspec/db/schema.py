"""Схема бази даних.

Типи і синтаксис обрано так, щоб той самий DDL ішов у SQLite і PostgreSQL.
Відрізняються лише тип автоінкрементного ключа і тип двійкових даних, їх
підставляє create_schema через {pk} і {blob}.

Будова даних:
- folders: каталоги довільної вкладеності (parent_id NULL у кореневих).
- items: виріб. Колонки kind (tool/module) і discipline лишились від перших
  версій; інтерфейс їх більше не показує і будь-який виріб може входити в
  склад іншого. folder_id: каталог виробу, NULL означає «поза каталогами».
  created_by: автор; конструктор може правити лише свої вироби.
  edit_locked=1: адміністратор закрив редагування, правити може лише він.
  Модуль не прив'язаний до однієї оснастки: він входить у склад через
  revision_components, тому один модуль може стояти в кількох оснастках.
- item_revisions: ревізії виробу. Склад, специфікація і фото належать
  ревізії, а не виробу, тому стара ревізія зберігає свій склад назавжди.
  Ревізія зі статусом 'released' зафіксована: її не можна правити, а ціна
  збирання (assembly_price_cents) записана на момент фіксації.
- revision_components: які ревізії модулів входять у ревізію виробу і
  скільки штук. Посилання саме на ревізію модуля, а не на модуль, бо
  оснастка ревізії А зібрана з конкретної ревізії модуля.
- spec_lines: рядки специфікації (деталі, покупні комплектуючі) з ціною
  за одиницю на момент збирання і посиланням на постачальника.
- files: вміст усіх вкладених файлів (фото, відео) у колонці content
  ({blob}: BLOB у SQLite, BYTEA у PostgreSQL). sha256 дає змогу не зберігати
  той самий файл двічі: нова ревізія і повторна вставка посилаються на
  вже наявний рядок. Рядок без посилань видаляє FilesRepo.delete_orphans.
- photos: фото виробу (spec_line_id IS NULL) або окремої деталі, file_id
  посилається на files. Колонка file_path лишилась від версії 1, коли фото
  лежали в папці data/files; після міграції вона порожня.
- videos: відео ревізії, file_id посилається на files.

Гроші зберігаються цілими копійками (*_cents): і в SQLite, і в PostgreSQL
ціле число точне, а REAL дав би похибки округлення в сумах.

Етапи виготовлення (розробка, виготовлення, перевірка, видача, ремонт)
поки не затверджені. Коли будуть, додається окрема таблиця, наприклад
revision_stages(revision_id -> item_revisions.id, stage, started_at,
finished_at, user_id), а поточні таблиці міняти не доведеться.
"""

from __future__ import annotations

from .database import POSTGRES, Database

SCHEMA_VERSION = 5

# Міграції: номер версії -> команди, що переводять базу з попередньої версії
# на цю. ALTER TABLE ... ADD COLUMN з DEFAULT однаково працює в SQLite і
# PostgreSQL і не чіпає наявні рядки, тому міграція безпечна для даних.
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
        created_at VARCHAR(32) NOT NULL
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
        folder_id INTEGER REFERENCES folders(id)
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
    CREATE TABLE IF NOT EXISTS spec_lines (
        id {pk},
        revision_id INTEGER NOT NULL REFERENCES item_revisions(id) ON DELETE CASCADE,
        position INTEGER NOT NULL DEFAULT 0,
        designation VARCHAR(120) NOT NULL DEFAULT '',
        name VARCHAR(300) NOT NULL,
        line_type VARCHAR(16) NOT NULL DEFAULT 'part'
            CHECK (line_type IN ('part', 'purchased', 'material')),
        quantity REAL NOT NULL DEFAULT 1 CHECK (quantity > 0),
        unit VARCHAR(16) NOT NULL DEFAULT 'шт',
        unit_price_cents INTEGER NOT NULL DEFAULT 0,
        url VARCHAR(1000) NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT ''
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
        created_at VARCHAR(32) NOT NULL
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
]


def _pk(dialect: str) -> str:
    if dialect == POSTGRES:
        return "INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY"
    # AUTOINCREMENT не дає SQLite повторно видати id видаленого рядка,
    # так поводиться і IDENTITY в PostgreSQL.
    return "INTEGER PRIMARY KEY AUTOINCREMENT"


def _blob(dialect: str) -> str:
    return "BYTEA" if dialect == POSTGRES else "BLOB"


def create_schema(db: Database) -> None:
    """Створює таблиці, яких ще немає, і записує версію схеми.

    Безпечно викликати при кожному запуску. Стара база доводиться до
    SCHEMA_VERSION міграціями з _MIGRATIONS в одній транзакції: якщо одна
    команда впаде, база лишиться в попередній версії.
    """
    pk, blob = _pk(db.dialect), _blob(db.dialect)
    with db.transaction():
        for ddl in _TABLES:
            db.execute(ddl.replace("{pk}", pk).replace("{blob}", blob))
        row = db.query_one("SELECT version FROM schema_info")
        if row is None:
            # Нова база: таблиці щойно створені вже в останній версії.
            db.execute("INSERT INTO schema_info (version) VALUES (?)", (SCHEMA_VERSION,))
        else:
            version = int(row["version"])
            for target in range(version + 1, SCHEMA_VERSION + 1):
                for sql in _MIGRATIONS.get(target, []):
                    db.execute(sql)
                db.execute("UPDATE schema_info SET version = ?", (target,))
        for ddl in _INDEXES:
            db.execute(ddl)
