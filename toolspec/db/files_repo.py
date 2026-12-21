"""Опис файлів (таблиця files): де лежить вміст і як його впізнати.

З версії схеми 6 вміст лежить у спільній папці, а тут лише rel_path
(add_external). Старі рядки тримають вміст у content (add, content).

Файл записується один раз: якщо в базі вже є рядок з тим самим sha256 і
розміром, повертається його id. Так повторна вставка того самого знімка (у той самий чи інший виріб)
не подвоює розмір папки.

Вміст читається окремим запитом лише коли він справді потрібен (показ фото,
відкриття відео): списки фото і відео тягнуть тільки метадані, інакше
відкриття виробу з відео читало б з диска сотні мегабайт.
"""

from __future__ import annotations

import hashlib

from .database import Database
from .timeutil import now_iso


class FilesRepo:
    def __init__(self, db: Database):
        self.db = db

    def find(self, digest: str, size_bytes: int) -> int | None:
        """id наявного файлу з тим самим вмістом або None."""
        row = self.db.query_one(
            "SELECT id FROM files WHERE sha256 = ? AND size_bytes = ?", (digest, size_bytes)
        )
        return int(row["id"]) if row else None

    def add_external(self, file_name: str, suffix: str, size_bytes: int, digest: str,
                     rel_path: str) -> int:
        """Запис про файл, уже покладений у спільну папку за шляхом rel_path."""
        return self.db.insert(
            "INSERT INTO files (file_name, suffix, size_bytes, sha256, content, created_at,"
            " rel_path) VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id",
            (file_name, suffix, size_bytes, digest, b"", now_iso(), rel_path),
        )

    def add(self, file_name: str, suffix: str, data: bytes) -> int:
        """Вміст у самій базі. Лише для переносу фото версії 1 (legacy_files.py)."""
        digest = hashlib.sha256(data).hexdigest()
        existing = self.find(digest, len(data))
        if existing is not None:
            return existing
        return self.db.insert(
            "INSERT INTO files (file_name, suffix, size_bytes, sha256, content, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?) RETURNING id",
            (file_name, suffix, len(data), digest, data, now_iso()),
        )

    def content(self, file_id: int) -> bytes:
        """Вміст файлу. KeyError, якщо рядка немає."""
        row = self.db.query_one("SELECT content FROM files WHERE id = ?", (file_id,))
        if row is None:
            raise KeyError(file_id)
        # psycopg повертає memoryview для BYTEA, sqlite3 повертає bytes.
        return bytes(row["content"])

    def meta(self, file_id: int) -> dict | None:
        """id, file_name, suffix, size_bytes, rel_path (порожній: вміст у базі)."""
        return self.db.query_one(
            "SELECT id, file_name, suffix, size_bytes, rel_path FROM files WHERE id = ?",
            (file_id,),
        )

    def delete_orphans(self) -> int:
        """Видаляє файли, на які не посилається жодне фото, відео, позиція
        номенклатури (фото позиції v12, 3D-модель і мініатюра v18) чи рядок
        специфікації (3D-модель і мініатюра, v17). Повертає кількість."""
        orphan_where = (
            " WHERE id NOT IN (SELECT file_id FROM photos WHERE file_id IS NOT NULL)"
            " AND id NOT IN (SELECT file_id FROM videos)"
            " AND id NOT IN (SELECT photo_file_id FROM catalog_parts"
            " WHERE photo_file_id IS NOT NULL)"
            # v17: 3D-модель друкованої деталі і її мініатюра.
            " AND id NOT IN (SELECT model_file_id FROM spec_lines"
            " WHERE model_file_id IS NOT NULL)"
            " AND id NOT IN (SELECT model_thumb_file_id FROM spec_lines"
            " WHERE model_thumb_file_id IS NOT NULL)"
            # v18: те саме в позиції номенклатури.
            " AND id NOT IN (SELECT model_file_id FROM catalog_parts"
            " WHERE model_file_id IS NOT NULL)"
            " AND id NOT IN (SELECT model_thumb_file_id FROM catalog_parts"
            " WHERE model_thumb_file_id IS NOT NULL)"
        )
        count = int(self.db.query_one("SELECT COUNT(*) AS n FROM files" + orphan_where)["n"])
        if count:
            self.db.execute("DELETE FROM files" + orphan_where)
        return count

    # ---- розкладка за каталогами (services/media_layout.py) ----

    def item_files(self, item_id: int) -> list[dict]:
        """Файли в папці (rel_path не порожній), на які посилаються фото, відео
        чи 3D-моделі (v17) виробу.

        Беруться всі ревізії виробу, не лише робоча: старі ревізії лишились у
        базі, і їхні фото теж лежать у папці виробу. Рядки: id, rel_path.
        """
        return self.db.query_all(
            "SELECT DISTINCT f.id, f.rel_path FROM files f"
            " JOIN photos p ON p.file_id = f.id"
            " JOIN item_revisions r ON r.id = p.revision_id"
            " WHERE r.item_id = ? AND f.rel_path <> ''"
            " UNION"
            " SELECT DISTINCT f.id, f.rel_path FROM files f"
            " JOIN videos v ON v.file_id = f.id"
            " JOIN item_revisions r ON r.id = v.revision_id"
            " WHERE r.item_id = ? AND f.rel_path <> ''"
            # v17: 3D-моделі друкованих деталей і їхні мініатюри.
            " UNION"
            " SELECT DISTINCT f.id, f.rel_path FROM files f"
            " JOIN spec_lines s ON f.id = s.model_file_id OR f.id = s.model_thumb_file_id"
            " JOIN item_revisions r ON r.id = s.revision_id"
            " WHERE r.item_id = ? AND f.rel_path <> ''",
            (item_id, item_id, item_id),
        )

    def is_shared(self, file_id: int, item_id: int) -> bool:
        """Чи посилається на файл ще щось, крім виробу item_id: інший виріб (фото,
        відео, 3D-модель рядка) або позиція номенклатури (фото чи модель, v18). Такий файл з місця не рухаємо (дедуплікація sha256)."""
        row = self.db.query_one(
            "SELECT"
            " (SELECT COUNT(*) FROM photos p JOIN item_revisions r ON r.id = p.revision_id"
            "  WHERE p.file_id = ? AND r.item_id <> ?)"
            " + (SELECT COUNT(*) FROM videos v JOIN item_revisions r ON r.id = v.revision_id"
            "  WHERE v.file_id = ? AND r.item_id <> ?)"
            " + (SELECT COUNT(*) FROM catalog_parts WHERE photo_file_id = ?"
            "  OR model_file_id = ? OR model_thumb_file_id = ?)"
            " + (SELECT COUNT(*) FROM spec_lines s JOIN item_revisions r ON r.id = s.revision_id"
            "  WHERE (s.model_file_id = ? OR s.model_thumb_file_id = ?) AND r.item_id <> ?) AS n",
            (file_id, item_id, file_id, item_id, file_id, file_id, file_id, file_id, file_id,
             item_id),
        )
        return int(row["n"]) > 0

    def set_location(self, file_id: int, rel_path: str, file_name: str) -> None:
        """Новий шлях файлу після перенесення в іншу папку."""
        self.db.execute(
            "UPDATE files SET rel_path = ?, file_name = ? WHERE id = ?",
            (rel_path, file_name, file_id),
        )

    def count(self) -> int:
        return int(self.db.query_one("SELECT COUNT(*) AS n FROM files")["n"])
