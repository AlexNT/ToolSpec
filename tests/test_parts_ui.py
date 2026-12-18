"""Вікна каталогу комплектації і діалог рядка специфікації без дисплея."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.main_window import MainWindow  # noqa: E402
from toolspec.ui.parts_dialog import PartEditDialog, PartsDialog  # noqa: E402
from toolspec.ui.spec_line_dialog import SpecLineDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def no_boxes(monkeypatch):
    """Модальні повідомлення без дисплея зависли б: записуємо їх замість показу."""
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    return shown


def test_spec_line_dialog_has_no_designation(qapp, services, designer):
    dialog = SpecLineDialog(Session(services, designer))
    assert not hasattr(dialog, "designation_edit")
    labels = [dialog.form.itemAt(i, dialog.form.ItemRole.LabelRole).widget().text()
              for i in range(dialog.form.rowCount())]
    assert "Позначення" not in labels and labels[0] == "Назва"


def test_spec_line_dialog_lists_only_approved(qapp, services, admin, designer, no_boxes):
    services.parts.propose(admin, name="Гвинт М3х25", unit="шт", unit_price_cents=120,
                           url="https://example.com/m3")
    services.parts.propose(designer, name="Гайка М3")  # чекає схвалення
    dialog = SpecLineDialog(Session(services, designer))
    names = [dialog.name_combo.itemText(i) for i in range(dialog.name_combo.count())]
    assert names == ["Гвинт М3х25"]
    assert dialog.name_combo.currentText() == ""  # новий рядок: нічого не вибрано

    dialog.name_combo.setCurrentIndex(0)  # вибір підставляє ціну і посилання з позиції
    assert dialog.price_edit.text() == "1,20"
    assert dialog.url_edit.text() == "https://example.com/m3"
    values = dialog.values()
    assert values["part_id"] and "name" not in values and "designation" not in values

    dialog.name_combo.setEditText("гвинт м3х25")  # набрано руками, інший регістр
    assert dialog.values()["part_id"] == values["part_id"]
    dialog.name_combo.setEditText("Гайка М3")
    with pytest.raises(ValueError, match="немає в каталозі"):
        dialog.values()
    dialog.accept()  # з помилкою діалог не закривається
    assert no_boxes and dialog.result() == 0


def test_old_line_keeps_name_outside_catalog(qapp, services, admin, designer):
    item = services.catalog.create_item(designer, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    line_id = services.repos.spec.add_line(rev.id, name="Старий резистор", designation="R1")
    line = services.repos.spec.get_line(line_id)
    dialog = SpecLineDialog(Session(services, designer), line)
    assert dialog.name_combo.currentText() == "Старий резистор (немає в каталозі)"
    values = dialog.values()
    assert "part_id" not in values
    services.spec.update_line(designer, line_id, **values)
    assert services.repos.spec.get_line(line_id).name == "Старий резистор"


def test_admin_adds_part_from_spec_line_dialog(qapp, services, admin, monkeypatch, no_boxes,
                                               photo_file):
    def fake_exec(dialog):
        dialog.name_edit.setText("Датчик струму")
        dialog.set_photo(photo_file.read_bytes(), ".png")
        return True

    monkeypatch.setattr(PartEditDialog, "exec", fake_exec)
    dialog = SpecLineDialog(Session(services, admin))
    dialog.price_edit.setText("250")  # уже введена ціна рядка не затирається
    dialog.propose_btn.click()
    assert dialog.name_combo.currentText() == "Датчик струму"
    assert dialog.price_edit.text() == "250"
    part = services.parts.get(dialog.name_combo.currentData())
    assert services.parts.photo_bytes(part) == photo_file.read_bytes()
    assert not no_boxes  # адміністратору нічого не треба чекати


def test_designer_proposal_waits(qapp, services, admin, designer, monkeypatch, no_boxes):
    monkeypatch.setattr(PartEditDialog, "exec",
                        lambda d: d.name_edit.setText("Датчик") or True)
    dialog = SpecLineDialog(Session(services, designer))
    dialog.propose_btn.click()
    assert dialog.name_combo.count() == 0  # у списку з'явиться лише після схвалення
    assert "на схвалення" in no_boxes[0]
    assert services.parts.pending_count() == 1


def test_parts_dialog_for_admin_and_designer(qapp, services, admin, designer, monkeypatch):
    pending = services.parts.propose(designer, name="Гайка М3")
    services.parts.propose(admin, name="Гвинт")

    dialog = PartsDialog(Session(services, admin))
    assert dialog.table.rowCount() == 2
    assert dialog.table.item(0, 0).text() == "Гайка М3"  # пропозиція вгорі
    assert dialog.approve_btn.isVisibleTo(dialog) and dialog.edit_btn.isVisibleTo(dialog)
    dialog.table.selectRow(0)
    dialog.approve_btn.click()
    assert not services.parts.get(pending.id).is_pending
    dialog.filter_edit.setText("гвин")
    assert [dialog.table.isRowHidden(r) for r in range(2)] == [True, False]

    view = PartsDialog(Session(services, designer))
    assert not view.approve_btn.isVisibleTo(view) and not view.edit_btn.isVisibleTo(view)
    assert view.add_btn.text() == "Запропонувати"


def test_main_window_parts_button(qapp, services, admin, designer, viewer):
    services.parts.propose(designer, name="Гайка М3")
    window = MainWindow(Session(services, admin))
    assert window.parts_action.text() == "Комплектація (1)"
    window.close()
    window = MainWindow(Session(services, designer))
    assert window.parts_action.isVisible() and window.parts_action.text() == "Комплектація"
    window.close()
    window = MainWindow(Session(services, viewer))
    assert not window.parts_action.isVisible()
    window.close()


def test_part_edit_dialog_has_only_name_and_photo(qapp, services, admin, photo_file, no_boxes):
    dialog = PartEditDialog()
    labels = [dialog.form.itemAt(i, dialog.form.ItemRole.LabelRole).widget().text()
              for i in range(dialog.form.rowCount())]
    assert labels == ["Назва", "Фото деталі"]
    assert dialog.photo_change() is None and not dialog.clear_btn.isEnabled()
    with pytest.raises(Exception, match="Непідтримуваний формат"):
        dialog.set_photo(b"abc", ".txt")
    dialog.set_photo(photo_file.read_bytes(), ".PNG")
    assert dialog.photo_change() == (photo_file.read_bytes(), ".png")
    dialog.clear_btn.click()
    assert dialog.photo_change() == (None, "")


def test_parts_dialog_shows_photo_column_and_preview(qapp, services, admin):
    # PNG з фікстури photo_file Qt не розбирає (libpng: incorrect data check),
    # для перегляду потрібна справжня картинка.
    from PySide6.QtGui import QImage
    from toolspec.ui.photos_tab import image_to_png
    image = QImage(8, 6, QImage.Format.Format_RGB32)
    image.fill(0x3366AA)
    with_photo = services.parts.propose(admin, name="Гвинт")
    services.parts.set_photo(admin, with_photo.id, image_to_png(image), ".png")
    services.parts.propose(admin, name="Шайба")
    dialog = PartsDialog(Session(services, admin))
    headers = [dialog.table.horizontalHeaderItem(c).text()
               for c in range(dialog.table.columnCount())]
    assert headers == ["Назва", "Фото", "Стан", "Вніс"]
    assert [dialog.table.item(r, 1).text() for r in range(2)] == ["так", "-"]
    dialog.table.selectRow(0)
    assert not dialog.preview.pixmap().isNull()
    dialog.table.selectRow(1)
    assert dialog.preview.text() == "Фото немає"
