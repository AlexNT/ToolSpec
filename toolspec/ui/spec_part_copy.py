"""«Копіювати позицію...» у контекстному меню специфікації (18.12.2026).

Прохання Oleksii: копіювання позиції в специфікації відкриває вікно нової
позиції номенклатури, заповнене даними вибраної: назва «<назва> (копія)»
одразу виділена під заміну, та сама група і те саме фото. Так з «Гвинт
М3x10 DIN 912» швидко робиться «Гвинт М3x8 DIN 912». Форма і запис ті
самі, що в кнопки «Копіювати» вікна «Номенклатура» (parts_dialog.copy_part,
PartsService.copy): фото не дублюється файлом, права як у нової позиції.

Як зрозуміли прохання: після збереження нова позиція ще й додається
рядком у кінець цієї специфікації з кількістю і приміткою вихідного
рядка, бо копіювали саме рядок специфікації. Посилання не переноситься,
а ціна 0 (уточнення Oleksii того ж дня: у нової позиції інший товар,
стара адреса й ціна були б неправдою). Так само порожні посилання і
ціна в самій новій позиції номенклатури. Рядок додається лише там, де
специфікацію можна правити, і лише для схваленої позиції: позицію
конструктора спершу схвалює адміністратор, а до того її в рядок взяти
не можна (SpecService).
"""

from __future__ import annotations

from ..models import CatalogPart, SpecLine
from .common import USER_ERRORS, guarded
from .parts_dialog import copy_part


def source_part(tab, line: SpecLine) -> CatalogPart | None:
    """Позиція номенклатури рядка або None (старий рядок без пари в номенклатурі)."""
    if not line.part_id:
        return None
    return tab.session.services.repos.parts.get(line.part_id)


def _photo(tab, part: CatalogPart) -> bytes:
    """Фото позиції для форми або b"": недоступна папка Диска не заважає копіювати."""
    try:
        return tab.session.services.parts.photo_bytes(part)
    except USER_ERRORS:
        return b""


def copy_line_as_new_part(tab, line: SpecLine) -> CatalogPart | None:
    """Форма копії позиції рядка line; після збереження рядок з новою позицією.

    tab: SpecTab. Повертає нову позицію або None (скасовано, помилка, у
    рядка немає позиції). Повідомлення про помилки показує guarded.
    """
    part = source_part(tab, line)
    if part is None:
        guarded(tab, lambda: _raise_no_part(line))
        return None
    new = copy_part(tab.session, tab, part, _photo(tab, part), url="", unit_price_cents=0)
    if new is None:
        return None
    if tab.editable and tab.revision_id and not new.is_pending:
        fields = tab.session.services.spec.copy_fields(line)
        fields["part_id"] = new.id
        fields["url"] = ""
        if new.unit != part.unit:
            # Одиницю змінили у формі копії: рядок бере нову. Інакше лишається
            # одиниця вихідного рядка, бо кількість введена саме в ній.
            fields["unit"] = new.unit
        # Ціна 0 у доларах: рядок одразу новий (v15), а не старий гривневий.
        fields.pop("unit_price_cents", None)
        fields["price_usd_e4"] = 0
        ok, _ = guarded(tab, lambda: tab.session.services.spec.paste_lines(
            tab.session.user, tab.revision_id, [fields]))
        if ok:
            tab._fill()
            tab.changed.emit()
            tab.table.selectRow(tab.table.rowCount() - 1)
    return new


def _raise_no_part(line: SpecLine) -> None:
    from ..services.guards import CatalogError
    raise CatalogError(f"Рядок «{line.name}» не прив'язаний до номенклатури, копіювати нема чого")
