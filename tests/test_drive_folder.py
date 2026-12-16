"""Тести пошуку папки фото і відео в Google Диску (services/drive_folder.py).

Диски комп'ютера імітуються папками в tmp_path: корінь «диска» з папкою
дзеркалювання GoogleDrive, віртуальний диск потокової передачі з «Мій диск»
і .shortcut-targets-by-id. Справжні диски тести не перебирають.
"""

from pathlib import Path

from toolspec.services.drive_folder import (
    candidate_bases, find_toolspec_roots, locate_files_root, pick_root,
)
from toolspec.services.shared_connection import SHARED_DIR, SHARED_FILE

TEXT = '{"database_url": "postgresql://u:p@h/db"}'


def _toolspec(folder: Path, text: str = TEXT) -> Path:
    """Папка ToolSpec з файлом налаштувань, як її синхронізує Диск."""
    (folder / SHARED_DIR).mkdir(parents=True)
    (folder / SHARED_DIR / SHARED_FILE).write_text(text, encoding="utf-8")
    return folder


def test_mirror_folder_found(tmp_path):
    """Дзеркалювання: D:\\GoogleDrive\\ToolSpec, як на ZephyrEU00P."""
    drive = tmp_path / "D"
    root = _toolspec(drive / "GoogleDrive" / "ToolSpec")
    (drive / "Projects").mkdir()
    bases = candidate_bases([str(drive)], home=tmp_path / "home")
    assert locate_files_root(None, TEXT, bases) == root


def test_mirror_folder_with_account_in_name(tmp_path):
    """Дзеркалювання з поштою в назві, як у Oleksii: GoogleDisk(ganymede@...)."""
    drive = tmp_path / "D"
    root = _toolspec(drive / "GoogleDisk(ganymede@taf-ua.com)" / "ToolSpec")
    assert locate_files_root(None, TEXT, candidate_bases([str(drive)], home=tmp_path)) == root


def test_stream_drive_my_drive_and_shortcut(tmp_path):
    """Потокова передача: папка в «Мій диск» або в цілі ярлика, на рівень глибше."""
    drive = tmp_path / "G"
    in_my_drive = _toolspec(drive / "Мій диск" / "Робота" / "ToolSpec")
    bases = candidate_bases([str(drive)], home=tmp_path / "home")
    assert find_toolspec_roots(bases) == [in_my_drive]

    other = tmp_path / "H"
    shortcut = _toolspec(other / ".shortcut-targets-by-id" / "1AbC" / "ToolSpec")
    bases = candidate_bases([str(other)], home=tmp_path / "home")
    assert locate_files_root(None, TEXT, bases) == shortcut


def test_renamed_folder_found_by_settings_file(tmp_path):
    """Шукаємо за файлом налаштувань, а не за назвою ToolSpec."""
    drive = tmp_path / "D"
    root = _toolspec(drive / "GoogleDrive" / "Оснастки TAF")
    assert locate_files_root(None, TEXT, candidate_bases([str(drive)], home=tmp_path)) == root


def test_content_decides_between_copies(tmp_path):
    """Дві папки з файлом налаштувань: береться та, де вміст як на Диску."""
    drive = tmp_path / "D"
    _toolspec(drive / "GoogleDrive" / "ToolSpec старий", '{"database_url": "postgresql://old"}')
    right = _toolspec(drive / "GoogleDrive" / "ToolSpec")
    bases = candidate_bases([str(drive)], home=tmp_path)
    assert locate_files_root(None, TEXT, bases) == right
    # Без завантаженого вмісту (адміністратор) з двох не вгадуємо.
    assert locate_files_root(None, None, bases) is None


def test_single_folder_with_stale_copy_still_used(tmp_path):
    """Єдина папка, хоч локальна копія файлу ще не оновилась після зміни на Диску."""
    root = _toolspec(tmp_path / "GoogleDrive" / "ToolSpec", '{"format": "старий"}')
    assert pick_root([root], TEXT) == root


def test_not_found(tmp_path):
    """Немає Диска або ярлика на чужу папку: None, і FileStore пояснить людині."""
    drive = tmp_path / "D"
    (drive / "GoogleDrive" / "Інше").mkdir(parents=True)
    # Папка ToolSpec глибше за MAX_DEPTH теж не шукається, щоб старт не перебирав диск.
    _toolspec(drive / "GoogleDrive" / "a" / "b" / "c" / "ToolSpec")
    assert locate_files_root(None, TEXT, candidate_bases([str(drive)], home=tmp_path)) is None
    assert locate_files_root(None, TEXT, []) is None


def test_ordinary_folders_on_drive_root_not_searched(tmp_path):
    """У корені диска дивимось лише папки Google, не все підряд."""
    drive = tmp_path / "D"
    _toolspec(drive / "Projects" / "ToolSpec")
    assert candidate_bases([str(drive)], home=tmp_path / "home") == []


def test_configured_folder_wins_if_it_exists(tmp_path):
    drive = tmp_path / "D"
    _toolspec(drive / "GoogleDrive" / "ToolSpec")
    manual = tmp_path / "вручну"
    manual.mkdir()
    bases = candidate_bases([str(drive)], home=tmp_path)
    assert locate_files_root(manual, TEXT, bases) == manual
    # Вказана папка зникла (toolspec.json з іншого комп'ютера): шукаємо самі.
    assert locate_files_root(tmp_path / "нема", TEXT, bases) == drive / "GoogleDrive" / "ToolSpec"


def test_dialog_uses_found_folder(tmp_path):
    """Вікно «База даних» з порожнім полем бере знайдену папку для перевірки з'єднання."""
    import pytest
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from toolspec.ui.db_settings_dialog import DbSettingsDialog

    QApplication.instance() or QApplication([])
    root = _toolspec(tmp_path / "ToolSpec")
    dialog = DbSettingsDialog("", find_root=lambda: root)
    assert str(root) in dialog.root_edit.placeholderText()
    assert dialog._effective_url(ask_passphrase=False) == "postgresql://u:p@h/db"
    dialog._save()
    # Знайдене не записується в toolspec.json: на іншому запуску шукається знову.
    assert dialog.files_root is None

    missing = DbSettingsDialog("", find_root=lambda: None)
    assert "вкажіть вручну" in missing.root_edit.placeholderText()


def test_broken_volume_ignored(tmp_path, monkeypatch):
    """Диск без файлової системи кидає OSError навіть на is_dir; пошук іде далі."""
    drive = tmp_path / "D"
    root = _toolspec(drive / "GoogleDrive" / "ToolSpec")
    real_is_dir = Path.is_dir

    def is_dir(self, *args, **kwargs):
        if self.parts[-2:] == ("E", "Мій диск"):
            raise OSError(1005, "The volume does not contain a recognized file system")
        return real_is_dir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "is_dir", is_dir)
    bases = candidate_bases([str(tmp_path / "E"), str(drive)], home=tmp_path / "home")
    assert locate_files_root(None, TEXT, bases) == root
