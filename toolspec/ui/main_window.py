"""Головне вікно: каталоги, таблиця виробів, картка виробу, панель дій.

Розкладка зліва направо: дерево каталогів | таблиця виробів | картка
виробу. Ревізій і складу (вкладення виробів) немає з 15.12.2026.

Вікно лише з'єднує панелі сигналами і викликає сервіси на кнопках панелі
інструментів. Окремі панелі лежать у своїх файлах.

Праворуч на панелі дій поточний курс долара НБУ (прохання Oleksii
18.12.2026), його оновлює ui/rate_updater.py; при оновленні картка
виробу перемальовується, бо ціни в гривнях рахуються за курсом.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication, QLabel, QMainWindow, QSizePolicy, QSplitter, QToolBar, QWidget,
)

from ..models import ROLE_LABELS, format_rate
from ..services.permissions import can_manage_users, can_moderate_parts
from .common import Session, confirm, guarded
from .media_layout_action import relocate_all_files
from .dialogs import ItemDialog
from .folders_panel import FolderPickDialog, FoldersPanel
from .icons import make_icon
from .items_panel import ItemsPanel
from .parts_dialog import PartsDialog
from .rate_updater import RateUpdater
from .resources import department_name
from ..version import version_label
from .item_card import ItemCard
from .theme import DARK, LIGHT, apply_theme, normalize
from .users_dialog import UsersDialog


class MainWindow(QMainWindow):
    """theme: поточна тема (light/dark); on_theme_changed(назва) викликається
    при перемиканні, щоб app.py зберіг вибір у toolspec.json. Вікно саме не
    знає, де лежить конфігурація.

    department: назва відділу для заголовка і напису праворуч на панелі дій.
    None означає взяти її з resources/organization.json (department_name);
    тести передають рядок явно.

    rate_updater: фонове оновлення курсу НБУ; вікно запускає його саме.
    None (тести): курс береться лише з session.services.rates.
    """

    def __init__(self, session: Session, theme: str = LIGHT,
                 on_theme_changed: Callable[[str], None] | None = None,
                 department: str | None = None,
                 rate_updater: RateUpdater | None = None):
        super().__init__()
        self.session = session
        self.theme = normalize(theme)
        self.on_theme_changed = on_theme_changed
        self.department = department_name() if department is None else department.strip()
        self.rate_updater = rate_updater
        user = session.user
        # Розділювач «·», а не тире: тире в текстах інтерфейсу не ставимо.
        prefix = f"ToolSpec {version_label()}"
        if self.department:
            prefix += f" · {self.department}"
        self.setWindowTitle(
            f"{prefix}: {user.full_name or user.login} ({ROLE_LABELS[user.role]})"
        )

        self.folders = FoldersPanel(session)
        self.items = ItemsPanel(session)
        self.card = ItemCard(session)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.folders)
        splitter.addWidget(self.items)
        splitter.addWidget(self.card)
        splitter.setSizes([260, 560, 640])
        self.setCentralWidget(splitter)
        self._build_toolbar()

        self.folders.folder_selected.connect(self.items.set_folder)
        self.items.item_selected.connect(self._on_item)
        # Оцінка могла змінитись у блоці відгуків на вкладці «Загальне»: оновити колонку в таблиці.
        self.card.changed.connect(self.items.refresh_ratings)

        self.status_label = QLabel()
        self.statusBar().addWidget(self.status_label)
        self.resize(1400, 820)
        self.items.reload()
        self._update_rate_label()
        if rate_updater is not None:
            rate_updater.setParent(self)
            rate_updater.updated.connect(self._on_rate_updated)
            rate_updater.start()

    def _build_toolbar(self) -> None:
        bar = QToolBar("Дії")
        bar.setMovable(False)
        self.addToolBar(bar)
        edit = self.session.can_edit

        # Текст лишається поруч з іконкою: панель знайома користувачам саме
        # за підписами, а іконки лише допомагають швидше знайти кнопку.
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        # Назва іконки для кожної дії; _apply_icons перемальовує їх за темою.
        self._action_icons: dict[QAction, str] = {}

        def add(text: str, slot, icon: str, visible: bool = True) -> QAction:
            action = QAction(text, self)
            action.triggered.connect(slot)
            action.setVisible(visible)
            bar.addAction(action)
            self._action_icons[action] = icon
            return action

        self.new_item_action = add("Новий виріб", self._new_item, "new", edit)
        self.edit_item_action = add("Змінити виріб", self._edit_item, "edit", edit)
        self.delete_item_action = add("Видалити виріб", self._delete_item, "delete", edit)
        self.move_item_action = add("Перемістити в каталог", self._move_item, "move", edit)
        bar.addSeparator()
        # Замок редагування ставить і знімає лише адміністратор.
        self.lock_action = add("Закрити редагування", self._toggle_lock, "lock",
                               can_manage_users(self.session.user))
        self.users_action = add("Користувачі", self._users, "users",
                                can_manage_users(self.session.user))
        # Номенклатура: адміністратор модерує, конструктор пропонує.
        # Перегляду він не потрібен, специфікацію той не править.
        self.parts_action = add("Номенклатура", self._parts, "parts", edit)
        self._update_parts_text()
        # Старі гривневі ціни в $ переводить лише адміністратор і лише за його
        # командою; кнопка видна, поки такі рядки є (схема v15).
        self.convert_prices_action = add("Перевести старі ціни в $", self._convert_prices,
                                         "dollar", False)
        self._update_convert_action()
        # Масове розкладання фото і відео на Диску за каталогами (18.12.2026),
        # лише адміністратор, бо це зміна даних у спільній папці.
        self.relocate_files_action = add(
            "Розкласти фото і відео", self._relocate_files, "move",
            can_manage_users(self.session.user))
        self.relocate_files_action.setToolTip(
            "Перенести файли на Диску в папки <каталог>/<назва виробу>")
        bar.addSeparator()
        self.dark_action = add("Темна тема", self._toggle_theme, "theme")
        self.dark_action.setCheckable(True)
        self.dark_action.setChecked(self.theme == DARK)
        # Розпірка з Expanding відсуває курс і назву відділу до правого краю.
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(spacer)
        self.rate_label = QLabel()
        self.rate_label.setObjectName("rateLabel")
        self.rate_label.setContentsMargins(8, 0, 8, 0)
        bar.addWidget(self.rate_label)
        self._add_department_label(bar)
        self._apply_icons()

    def _add_department_label(self, bar: QToolBar) -> None:
        """Назва відділу праворуч на панелі дій, щоб її було видно постійно.

        Напис стоїть після курсу долара, розпірку ставить _build_toolbar. Колір не
        задається: QLabel бере WindowText з палітри, тож напис читається і в
        світлій, і в темній темі. Змінюється лише шрифт (жирний, на 3 пункти
        більший), бо шрифт від теми не залежить.
        """
        self.department_label = QLabel(self.department)
        self.department_label.setObjectName("departmentLabel")
        if not self.department:
            return
        font = self.department_label.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() + 3)
        self.department_label.setFont(font)
        # Відступ справа, щоб напис не прилипав до краю вікна.
        self.department_label.setContentsMargins(8, 0, 12, 0)
        bar.addWidget(self.department_label)

    def _apply_icons(self) -> None:
        """Малює іконки панелі кольорами поточної палітри програми.

        Викликається при побудові вікна і після перемикання теми: QIcon
        зберігає готові пікселі, тож старі іконки лишились би кольору
        попередньої теми (темні на темному тлі).
        """
        palette = QApplication.instance().palette()
        for action, name in self._action_icons.items():
            action.setIcon(make_icon(name, palette))

    # ---- реакція на вибір ----

    def _on_item(self, item_id: int) -> None:
        self._show_in_card(item_id)
        editable = self.session.can_edit_item(item_id)
        for action in (self.edit_item_action, self.delete_item_action, self.move_item_action):
            action.setEnabled(editable)
        self.lock_action.setEnabled(bool(item_id))
        if item_id:
            locked = self.session.services.catalog.get_item(item_id).edit_locked
            self.lock_action.setText("Відкрити редагування" if locked else "Закрити редагування")
            # Іконка показує дію кнопки, як і текст: відкритий замок для «Відкрити».
            self._action_icons[self.lock_action] = "unlock" if locked else "lock"
            self.lock_action.setIcon(make_icon(self._action_icons[self.lock_action],
                                               QApplication.instance().palette()))

    def _show_in_card(self, item_id: int) -> None:
        """Картка показує виріб, вибраний у таблиці."""
        self.card.show_item(item_id)
        if item_id:
            item = self.session.services.catalog.get_item(item_id)
            self.status_label.setText(f"У картці: {item.code}  {item.name}")
        else:
            self.status_label.clear()

    # ---- дії з виробами ----

    def _new_item(self) -> None:
        """Новий виріб потрапляє в каталог, вибраний ліворуч («Усі вироби»: поза каталогами)."""
        folder_id = self.folders.current_folder_id()
        user = self.session.user
        dialog = ItemDialog(folder_text=self.session.services.folders.path(folder_id),
                            default_author=user.full_name or user.email or user.login,
                            parent=self)
        if dialog.exec():
            ok, item = guarded(self, lambda: self.session.services.catalog.create_item(
                self.session.user, folder_id=folder_id, **dialog.values()))
            if ok:
                self.items.reload(item.id)

    def _edit_item(self) -> None:
        item_id = self.items.current_item_id()
        if not item_id:
            return
        item = self.session.services.catalog.get_item(item_id)
        dialog = ItemDialog(item, parent=self)
        if dialog.exec():
            values = dialog.values()
            ok, _ = guarded(self, lambda: self.session.services.catalog.update_item(
                self.session.user, item_id, **values))
            if ok:
                self.items.reload(item_id)

    def _delete_item(self) -> None:
        item_id = self.items.current_item_id()
        if not item_id or not confirm(
            self, "Видалити виріб разом зі специфікацією, фото, відео і відгуками?"):
            return
        ok, _ = guarded(self, lambda: self.session.services.catalog.delete_item(
            self.session.user, item_id))
        if ok:
            self.items.reload()

    def _move_item(self) -> None:
        item_id = self.items.current_item_id()
        if not item_id:
            return
        item = self.session.services.catalog.get_item(item_id)
        dialog = FolderPickDialog(self.session, item.folder_id, self)
        if dialog.exec():
            ok, _ = guarded(self, lambda: self.session.services.folders.move_item(
                self.session.user, item_id, dialog.folder_id()))
            if ok:
                self.items.reload(item_id)

    # ---- вигляд ----

    def _toggle_theme(self, checked: bool) -> None:
        app = QApplication.instance()
        self.theme = apply_theme(app, DARK if checked else LIGHT)
        self._apply_icons()
        if self.on_theme_changed is not None:
            self.on_theme_changed(self.theme)

    def _toggle_lock(self) -> None:
        item_id = self.items.current_item_id()
        if not item_id:
            return
        locked = self.session.services.catalog.get_item(item_id).edit_locked
        ok, _ = guarded(self, lambda: self.session.services.catalog.set_edit_locked(
            self.session.user, item_id, not locked))
        if ok:
            self.items.reload(item_id)

    # ---- користувачі ----

    def _users(self) -> None:
        UsersDialog(self.session, self).exec()

    # ---- номенклатура ----

    def _update_parts_text(self) -> None:
        """Адміністратору в підписі кнопки число пропозицій, що чекають схвалення."""
        pending = (self.session.services.parts.pending_count()
                   if can_moderate_parts(self.session.user) else 0)
        self.parts_action.setText(f"Номенклатура ({pending})" if pending else "Номенклатура")

    def _parts(self) -> None:
        PartsDialog(self.session, self).exec()
        self._update_parts_text()
        # Нова назва позиції могла перейти в рядки специфікації відкритого виробу.
        self._show_in_card(self.items.current_item_id())

    # ---- курс долара ----

    def _update_rate_label(self) -> None:
        """Напис «1 $ = 45,2247 грн (НБУ, 21.12.2026)» або «курс недоступний»."""
        current = self.session.services.rates.current
        error = self.rate_updater.last_error if self.rate_updater else ""
        if current is None:
            self.rate_label.setText("Курс $: недоступний")
            self.rate_label.setToolTip(
                error or "Курсу НБУ ще немає. Ціни в $ не перераховуються в гривні,"
                " а ввести ціну в гривнях не можна.")
            return
        date = f", {current.date}" if current.date else ""
        self.rate_label.setText(f"1 $ = {format_rate(current.rate)} грн (НБУ{date})")
        tip = "Офіційний курс НБУ. Ціни зберігаються в $, у гривнях показуються за цим курсом."
        if error:
            tip += f"\nОстаннє оновлення не вдалось: {error}"
        self.rate_label.setToolTip(tip)

    def _on_rate_updated(self) -> None:
        self._update_rate_label()
        self._update_convert_action()
        # Ціни в картці рахуються за курсом: перемалювати відкритий виріб.
        self._show_in_card(self.items.current_item_id())

    def _relocate_files(self) -> None:
        if relocate_all_files(self, self.session):
            self._show_in_card(self.items.current_item_id())

    def _update_convert_action(self) -> None:
        """Кнопка переведення видна адміністратору, поки є гривневі рядки."""
        visible = (can_manage_users(self.session.user)
                   and self.session.services.spec.legacy_price_count() > 0)
        self.convert_prices_action.setVisible(visible)
        self.convert_prices_action.setEnabled(self.session.services.rates.current is not None)

    def _convert_prices(self) -> None:
        services = self.session.services
        current = services.rates.current
        count = services.spec.legacy_price_count()
        if current is None or not count:
            return
        if not confirm(self, (
                f"Перевести ціни {count} рядків специфікації з гривень у долари за курсом"
                f" НБУ {format_rate(current.rate)} грн за 1 $ ({current.date})?\n\n"
                "Гривневі суми лишаться в базі, повернути можна. Перед цим бажано"
                " зробити резервну гілку бази в Neon.")):
            return
        ok, done = guarded(self, lambda: services.spec.convert_legacy_prices(self.session.user))
        if ok:
            self._update_convert_action()
            self._show_in_card(self.items.current_item_id())
            # Після картки: _show_in_card переписує рядок стану.
            self.status_label.setText(f"Переведено в $ ціни {done} рядків")