"""Ширина стовпців, виставлена мишею, лишається після перезаповнення таблиці
і перезапуску (29.12.2026): ui/column_widths.py, ключ column_widths у toolspec.json."""

import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QTableWidget, QTableWidgetItem  # noqa: E402

from toolspec.config import load_config, save_column_width, save_theme  # noqa: E402
from toolspec.ui.column_widths import MIN_COLUMN_WIDTH, ColumnWidths  # noqa: E402
from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.main_window import MainWindow  # noqa: E402
from toolspec.ui.part_picker import PartPickerDialog  # noqa: E402
from toolspec.ui.parts_dialog import PartsDialog  # noqa: E402
from toolspec.ui.table_fit import fit_columns  # noqa: E402
from toolspec.ui.users_dialog import UsersDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _handle(header, col):
    """Точка на правій межі стовпця, за яку його тягнуть."""
    x = header.sectionViewportPosition(col) + header.sectionSize(col) - 2
    return QPoint(x, header.height() // 2)


def _drag(header, col, dx):
    """Тягне праву межу стовпця мишею на dx пікселів."""
    viewport, start = header.viewport(), _handle(header, col)
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mousePress(viewport, left, none, start)
    QTest.mouseMove(viewport, start + QPoint(dx, 0))
    QTest.mouseRelease(viewport, left, none, start + QPoint(dx, 0))


def _table(session, names=("А", "Б", "В"), width=700, key="t"):
    table = QTableWidget(1, len(names))
    table.setHorizontalHeaderLabels(list(names))
    for col in range(len(names)):
        table.setItem(0, col, QTableWidgetItem("вміст"))
    table.widths = ColumnWidths(table, key, session)
    table.resize(width, 200)
    table.show()
    QApplication.processEvents()
    _refill(table)
    return table


def _refill(table):
    """Те, що кожне вікно робить після заповнення таблиці."""
    fit_columns(table)
    table.widths.apply()


@pytest.fixture
def session(services, admin):
    return Session(services, admin)


def test_dragged_width_survives_refill(qapp, session):
    table = _table(session)
    auto = table.columnWidth(1)
    _drag(table.horizontalHeader(), 0, 70)
    dragged = table.columnWidth(0)
    _refill(table)
    assert table.columnWidth(0) == dragged
    assert table.columnWidth(1) == auto
    # Останній стовпець змінився лише тому, що займає решту місця.
    assert session.column_widths == {"t": {"А": dragged}}


def test_program_resize_is_not_remembered(qapp, session):
    table = _table(session)
    table.setColumnWidth(0, 333)
    table.resize(500, 200)
    qapp.processEvents()
    assert session.column_widths == {}


def test_last_column_can_be_widened(qapp, session):
    table = _table(session, width=120)  # місця мало, останній не розтягнуто
    bar = table.horizontalScrollBar()
    bar.setValue(bar.maximum())
    _drag(table.horizontalHeader(), 2, 60)
    dragged = table.columnWidth(2)
    _refill(table)
    assert session.column_widths == {"t": {"В": dragged}}
    assert table.columnWidth(2) == dragged


def test_double_click_returns_to_content(qapp, session):
    table = _table(session)
    auto = table.columnWidth(0)
    header = table.horizontalHeader()
    _drag(header, 0, 70)
    QTest.mouseDClick(header.viewport(), Qt.MouseButton.LeftButton,
                      Qt.KeyboardModifier.NoModifier, _handle(header, 0))
    _refill(table)
    assert session.column_widths == {"t": {}}
    assert table.columnWidth(0) == auto


def test_widths_follow_names_not_numbers(qapp, services, admin):
    """Нова версія: стовпець додано, порядок інший, один перейменовано."""
    session = Session(services, admin, column_widths={"t": {"А": 210, "Старий": 300}})
    table = _table(session, names=("Новий", "Б", "А", "В"))
    assert table.columnWidth(2) == 210
    assert table.columnWidth(0) < 210 and table.columnWidth(1) < 210


@pytest.mark.parametrize("saved", [1, 100_000])
def test_extreme_width_is_limited(qapp, services, admin, saved):
    table = _table(Session(services, admin, column_widths={"t": {"А": saved}}))
    screen = table.screen().availableGeometry().width()
    assert table.columnWidth(0) == (MIN_COLUMN_WIDTH if saved == 1 else screen)


@pytest.mark.parametrize("dialog_class, key", [
    (PartsDialog, "parts"), (PartPickerDialog, "part_picker"), (UsersDialog, "users"),
])
def test_dialogs_restore_after_reopen(qapp, services, admin, session, dialog_class, key):
    services.parts.propose(admin, name="Гайка М3")
    first = dialog_class(session)
    first.show()
    qapp.processEvents()
    _drag(first.table.horizontalHeader(), 1, 45)
    width = first.table.columnWidth(1)
    first.close()
    assert list(session.column_widths[key].values()) == [width]
    assert dialog_class(session).table.columnWidth(1) == width


def test_main_window_tables(qapp, services, admin, part):
    """Вироби, специфікація і відео: ширина та сама після вибору іншого виробу,
    а дуже широкі стовпці не роблять ширшим вікно."""
    items = [services.catalog.create_item(admin, f"ОС-{n}", f"Виріб {n}") for n in (1, 2)]
    for item in items:
        rev = services.catalog.current_revision(item.id)
        services.spec.add_line(admin, rev.id, part_id=part(f"Гвинт {item.id}"))
    plain = MainWindow(Session(services, admin))
    session = Session(services, admin, column_widths={
        "items": {"Назва": 250}, "spec": {"Назва": 260, "Примітка": 270},
        "videos": {"Файл": 280}})
    window = MainWindow(session)
    assert window.minimumSizeHint().width() == plain.minimumSizeHint().width()
    window.show()
    for item in items:
        window.items.reload(item.id)
        qapp.processEvents()
        spec = window.card.spec.table
        names = [spec.horizontalHeaderItem(c).text() for c in range(spec.columnCount())]
        assert window.items.list.columnWidth(1) == 250
        assert spec.columnWidth(names.index("Назва")) == 260
        assert spec.columnWidth(names.index("Примітка")) >= 270
        assert window.card.videos.table.columnWidth(1) == 280
    _drag(window.items.list.header(), 1, 40)
    assert session.column_widths["items"] == {"Назва": 290}
    window.close()


def test_save_failure_keeps_width_until_exit(qapp, services, admin):
    def broken(*_args):
        raise OSError("диск лише для читання")

    session = Session(services, admin, on_column_width=broken)
    table = _table(session)
    _drag(table.horizontalHeader(), 0, 70)
    dragged = table.columnWidth(0)
    _refill(table)
    assert table.columnWidth(0) == dragged


def test_config_round_trip(tmp_path):
    assert load_config(tmp_path).column_widths == {}
    save_column_width(tmp_path, "spec", "Назва", 300)
    save_column_width(tmp_path, "items", "Назва", 200)
    save_column_width(tmp_path, "spec", "КТ", 90)
    save_theme(tmp_path, "dark")  # інший ключ ширини не стирає
    save_column_width(tmp_path, "spec", "КТ", None)
    config = load_config(tmp_path)
    assert config.column_widths == {"spec": {"Назва": 300}, "items": {"Назва": 200}}
    assert config.theme == "dark"


@pytest.mark.parametrize("broken, expected", [
    ("щось", {}),
    ([1, 2], {}),
    ({"spec": 5, "items": {"Назва": 200}}, {"items": {"Назва": 200}}),
    ({"spec": {"а": 0, "б": -5, "в": "120", "г": True, "д": None, "е": 1.5, "є": 80}},
     {"spec": {"є": 80}}),
])
def test_broken_config_is_ignored(tmp_path, broken, expected):
    (tmp_path / "toolspec.json").write_text(
        json.dumps({"column_widths": broken}), encoding="utf-8")
    assert load_config(tmp_path).column_widths == expected
    save_column_width(tmp_path, "users", "Роль", 77)  # поверх зіпсованого теж пишеться
    assert load_config(tmp_path).column_widths == {**expected, "users": {"Роль": 77}}
