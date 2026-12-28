"""Вікна номенклатури і діалог рядка специфікації без дисплея."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from toolspec.services.exchange_rate import UsdRate  # noqa: E402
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


def test_spec_line_without_type(qapp, services, designer, part):
    """Тип рядка прибрано (18.12.2026): немає ні поля, ні колонки, а правка
    старого рядка не скидає записаний у базі тип."""
    from toolspec.ui.spec_tab import _HEADERS, SpecTab
    dialog = SpecLineDialog(Session(services, designer))
    labels = [dialog.form.itemAt(i, dialog.form.ItemRole.LabelRole).widget().text()
              for i in range(dialog.form.rowCount())]
    assert "Тип" not in labels and not hasattr(dialog, "type_combo")
    assert "Тип" not in _HEADERS

    item = services.catalog.create_item(designer, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    line_id = services.spec.add_line(designer, rev.id, part_id=part("Гвинт"),
                                     line_type="material")
    line = services.repos.spec.get_line(line_id)
    edit = SpecLineDialog(Session(services, designer), line)
    values = edit.values()
    assert "line_type" not in values
    services.spec.update_line(designer, line_id, **values)
    assert services.repos.spec.get_line(line_id).line_type == "material"

    tab = SpecTab(Session(services, designer))
    tab.show_revision(rev.id, True)
    headers = [tab.table.horizontalHeaderItem(c).text() for c in range(tab.table.columnCount())]
    assert "Тип" not in headers


def test_spec_line_dialog_lists_only_approved(qapp, services, admin, designer, no_boxes):
    services.parts.propose(admin, name="Гвинт М3х25", unit="шт", unit_price_cents=120,
                           url="https://example.com/m3")
    services.parts.propose(designer, name="Гайка М3")  # чекає схвалення
    # Ціна позиції гривнева (з міграції v11), підставляється лише за наявного курсу.
    services.rates.set(UsdRate(40.0, "18.12.2026"))
    dialog = SpecLineDialog(Session(services, designer))
    names = [dialog.name_combo.itemText(i) for i in range(dialog.name_combo.count())]
    assert names == ["Гвинт М3х25"]
    assert dialog.name_combo.currentText() == ""  # новий рядок: нічого не вибрано

    dialog.name_combo.setCurrentIndex(0)  # вибір підставляє ціну і посилання з позиції
    assert dialog.price_edit.text() == "1,20" and dialog.currency() == "UAH"
    assert dialog.url_edit.text() == "https://example.com/m3"
    values = dialog.values()
    assert values["part_id"] and "name" not in values and "designation" not in values
    assert values["price_uah_cents"] == 120

    dialog.name_combo.setEditText("гвинт м3х25")  # набрано руками, інший регістр
    assert dialog.values()["part_id"] == values["part_id"]
    dialog.name_combo.setEditText("Гайка М3")
    with pytest.raises(ValueError, match="немає в номенклатурі"):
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
    assert window.parts_action.text() == "Номенклатура (1)"
    window.close()
    window = MainWindow(Session(services, designer))
    assert window.parts_action.isVisible() and window.parts_action.text() == "Номенклатура"
    window.close()
    window = MainWindow(Session(services, viewer))
    assert not window.parts_action.isVisible()
    window.close()


def test_part_edit_dialog_has_only_name_group_and_photo(qapp, services, admin, photo_file,
                                                       no_boxes):
    # З v13 (18.12.2026) у формі ще й група, з v18 (21.12.2026) «КТ», а з
    # сесією ще й блок «Друк»; ціни й посилання, як і раніше, немає.
    dialog = PartEditDialog()
    labels = [dialog.form.itemAt(i, dialog.form.ItemRole.LabelRole).widget().text()
              for i in range(dialog.form.rowCount())]
    # З 28.12.2026 ще й одиниця виміру (прохання Oleksii), її бере рядок специфікації.
    assert labels == ["Назва", "КТ", "Одиниця виміру", "Група", "Фото"]
    assert dialog.values()["group_id"] is None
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
    assert headers == ["Назва", "Група", "Фото", "Стан", "Вніс", "КТ", "Виготовлення"]  # КТ і Друк з v18, з v20 «Виготовлення»
    assert [dialog.table.item(r, 2).text() for r in range(2)] == ["так", "-"]
    dialog.table.selectRow(0)
    assert not dialog.preview.pixmap().isNull()
    dialog.table.selectRow(1)
    assert dialog.preview.text() == "Фото немає"


def _png() -> bytes:
    """Справжня маленька картинка: PNG з фікстури photo_file Qt не розбирає."""
    from PySide6.QtGui import QImage
    from toolspec.ui.photos_tab import image_to_png
    image = QImage(8, 6, QImage.Format.Format_RGB32)
    image.fill(0x3366AA)
    return image_to_png(image)


def test_part_photo_box_rejects_wrong_format(qapp, no_boxes):
    """Невідомий формат відхиляється одразу, і форма вважає фото незмінним."""
    from toolspec.services.media_limits import MediaError
    dialog = PartEditDialog()
    with pytest.raises(MediaError):
        dialog.photo_box.set_photo(b"abc", ".txt")
    assert dialog.photo_box.change is None and dialog.photo_change() is None


def test_propose_part_with_photo_from_dialog(qapp, services, admin, monkeypatch, no_boxes):
    """Фото, вибране в формі нової позиції, записується після її створення."""
    png = _png()

    def fake_exec(dialog):
        dialog.name_edit.setText("Датчик струму")
        dialog.photo_box.set_photo(png, ".PNG")
        return True

    monkeypatch.setattr(PartEditDialog, "exec", fake_exec)
    dialog = SpecLineDialog(Session(services, admin))
    dialog.propose_btn.click()
    part = services.parts.list_all()[0]
    assert part.photo_file_id is not None
    assert services.parts.photo_bytes(part) == png

    parts = PartsDialog(Session(services, admin))
    assert parts.table.item(0, 2).text() == "так"
    parts.table.selectRow(0)
    assert not parts.preview.pixmap().isNull()


def test_admin_removes_part_photo(qapp, services, admin, monkeypatch, no_boxes):
    """«Прибрати фото» в формі правки знімає фото і прибирає запис файлу без посилань."""
    part = services.parts.propose(admin, name="Гвинт")
    services.parts.set_photo(admin, part.id, _png(), ".png")
    monkeypatch.setattr(PartEditDialog, "exec", lambda d: d.photo_box.clear() or True)
    dialog = PartsDialog(Session(services, admin))
    dialog.table.selectRow(0)
    dialog._edit()
    assert services.parts.get(part.id).photo_file_id is None
    assert services.repos.files.count() == 0


def test_spec_link_column_opens_browser(qapp, services, designer, part, monkeypatch):
    """Клік по підпису «Посилання» відкриває браузер, подвійний клік деінде правку."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    from toolspec.ui.spec_tab import _URL_COL, SpecTab
    item = services.catalog.create_item(designer, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    services.spec.add_line(designer, rev.id, part_id=part("Гвинт"),
                           url="https://example.com/m3")
    services.spec.add_line(designer, rev.id, part_id=part("Гайка"))
    opened, edited = [], []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url))
    tab = SpecTab(Session(services, designer))
    monkeypatch.setattr(tab, "_edit", lambda *a: edited.append(True))
    tab.show_revision(rev.id, True)
    assert tab.table.horizontalHeaderItem(_URL_COL).text() == "Посилання"
    cell = tab.table.item(0, _URL_COL)
    # Замість повної адреси підпис, адреса лишається в підказці.
    assert cell.text() == "Посилання" and cell.font().underline()
    assert cell.toolTip() == "https://example.com/m3"
    assert tab.url_at(0) == "https://example.com/m3"
    assert tab.table.item(1, _URL_COL).text() == "" and tab.url_at(1) == ""

    tab._on_click(0, _URL_COL)
    assert opened == [QUrl("https://example.com/m3")] and not edited
    tab._on_double_click(0, _URL_COL)  # браузер уже відкрито першим кліком
    tab._on_click(0, 2)  # клік по назві нічого не відкриває
    tab._on_click(1, _URL_COL)  # порожнє посилання теж
    assert len(opened) == 1 and not edited
    tab._on_double_click(0, 2)  # назва: правка рядка
    tab._on_double_click(1, _URL_COL)  # порожнє посилання: теж правка
    assert len(opened) == 1 and len(edited) == 2


# ---- групи і підгрупи (v13) ----

def test_parts_dialog_filters_by_group(qapp, services, admin, designer):
    groups = services.part_groups
    fasteners = groups.create(admin, "Кріплення")
    screws = groups.create(admin, "Гвинти", fasteners)
    sensors = groups.create(admin, "Датчики")
    services.parts.propose(admin, name="Гвинт М3", group_id=screws)
    services.parts.propose(admin, name="Шайба 3", group_id=fasteners)
    services.parts.propose(admin, name="Датчик струму", group_id=sensors)
    services.parts.propose(admin, name="Клей")  # без групи

    dialog = PartsDialog(Session(services, admin))
    assert sorted(dialog.visible_names()) == ["Гвинт М3", "Датчик струму", "Клей", "Шайба 3"]
    row = dialog.visible_names().index("Гвинт М3")
    assert dialog.table.item(row, 1).text() == "Кріплення / Гвинти"
    dialog.groups_panel.select(fasteners)  # група показує й підгрупи
    assert sorted(dialog.visible_names()) == ["Гвинт М3", "Шайба 3"]
    dialog.groups_panel.select(screws)
    assert dialog.visible_names() == ["Гвинт М3"]
    from toolspec.ui.part_groups_panel import NO_GROUP
    dialog.groups_panel.select(NO_GROUP)
    assert dialog.visible_names() == ["Клей"]
    assert dialog.groups_panel.new_btn.isVisibleTo(dialog)

    view = PartsDialog(Session(services, designer))  # групи бачить, керувати не може
    assert view.groups_panel.tree.topLevelItemCount() == 2  # «Усі позиції» і «Без групи»
    assert not view.groups_panel.new_btn.isVisibleTo(view)


def test_new_part_goes_to_selected_group(qapp, services, admin, designer, monkeypatch,
                                         no_boxes):
    sensors = services.part_groups.create(admin, "Датчики")
    monkeypatch.setattr(PartEditDialog, "exec",
                        lambda d: d.name_edit.setText("Датчик струму") or True)
    dialog = PartsDialog(Session(services, designer))
    dialog.groups_panel.select(sensors)
    dialog.add_btn.click()
    part = services.parts.list_all()[0]
    assert part.group_id == sensors and part.is_pending
    assert dialog.visible_names() == ["Датчик струму"]


def test_admin_changes_part_group_in_form(qapp, services, admin):
    first = services.part_groups.create(admin, "Кріплення")
    second = services.part_groups.create(admin, "Гвинти", first)
    part = services.parts.propose(admin, name="Гвинт М3", group_id=first)
    dialog = PartEditDialog(part, groups=services.part_groups.choices())
    assert dialog.group_combo.currentData() == first
    assert dialog.group_combo.itemText(2) == "Кріплення / Гвинти"
    dialog.group_combo.setCurrentIndex(dialog.group_combo.findData(second))
    services.parts.update(admin, part.id, **dialog.values())
    assert services.parts.get(part.id).group_id == second


def test_group_buttons_create_and_delete(qapp, services, admin, monkeypatch, no_boxes):
    from PySide6.QtWidgets import QInputDialog
    from toolspec.ui import part_groups_panel
    names = iter(["Кріплення", "Гвинти"])
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (next(names), True))
    monkeypatch.setattr(part_groups_panel, "confirm", lambda *a: True)
    dialog = PartsDialog(Session(services, admin))
    panel = dialog.groups_panel
    assert not panel.sub_btn.isEnabled()  # на «Усі позиції» підгрупу не створити
    panel.new_btn.click()
    top = panel.current_group_id()
    panel.sub_btn.click()
    sub = panel.current_group_id()
    assert services.part_groups.get(sub).parent_id == top
    services.parts.propose(admin, name="Гвинт М3", group_id=sub)
    panel.delete_btn.click()  # непорожню не видалить, пояснення у вікні
    assert "позицій" in no_boxes[-1]
    assert services.part_groups.get(sub)


def test_copy_part_from_parts_dialog(qapp, services, admin, designer, monkeypatch, no_boxes):
    """«Копіювати» відкриває форму з назвою «(копія)», групою і фото джерела."""
    services.part_groups.create(admin, "Кріплення")
    group_id = services.part_groups.choices()[0][0]
    source = services.parts.propose(admin, name="Гвинт", group_id=group_id)
    services.parts.set_photo(admin, source.id, _png(), ".png")
    seen = {}

    def fake_exec(dialog):
        seen["name"] = dialog.name_edit.text()
        seen["group"] = dialog.values()["group_id"]
        seen["photo"] = not dialog.photo_label.pixmap().isNull()
        dialog.name_edit.setText("Гвинт М4")
        return True

    monkeypatch.setattr(PartEditDialog, "exec", fake_exec)
    dialog = PartsDialog(Session(services, admin))
    assert dialog.copy_btn.isVisibleTo(dialog)
    dialog.table.selectRow(0)
    assert [a.text() for a in dialog.build_context_menu().actions()] == ["Копіювати", "Змінити"]
    dialog.copy_btn.click()
    assert seen == {"name": "Гвинт (копія)", "group": group_id, "photo": True}
    copy = next(p for p in services.parts.list_all() if p.name == "Гвинт М4")
    assert copy.photo_file_id == services.parts.get(source.id).photo_file_id
    assert dialog._current().id == copy.id  # копію виділено в таблиці

    # Конструктор: копія йде на схвалення, у меню лише «Копіювати».
    view = PartsDialog(Session(services, designer))
    view.table.selectRow(0)
    assert [a.text() for a in view.build_context_menu().actions()] == ["Копіювати"]
    monkeypatch.setattr(PartEditDialog, "exec", lambda d: True)
    view.copy_btn.click()
    assert "на схвалення" in no_boxes[-1]


def test_viewer_has_no_copy(qapp, services, admin, viewer):
    services.parts.propose(admin, name="Гвинт")
    dialog = PartsDialog(Session(services, viewer))
    assert not dialog.copy_btn.isVisibleTo(dialog)
