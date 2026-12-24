"""Перевірка полів друкованої деталі, спільна для рядка специфікації (v17)
і позиції номенклатури (v18).

Обидва місця мають однакові колонки: manufacture (тип виготовлення, v20), is_printed, print_weight_mg (вага в
міліграмах), print_material (пластик), model_file_id і model_thumb_file_id
(files.id моделі STL/STEP і її мініатюри). Тут лише приведення значень з
інтерфейсу до колонок бази; хто може правити, перевіряють spec_service.py
і parts_service.py.
"""

from __future__ import annotations

from ..models import (
    MANUFACTURE_LABELS, MANUFACTURE_PRINT, MAX_PRINT_MATERIAL, MAX_PRINT_WEIGHT_MG,
)
from .guards import CatalogError


def validate_print_fields(fields: dict) -> None:
    """Перевіряє і приводить поля виготовлення й друку на місці (fields змінюється).

    Тип виготовлення (v20, прохання Oleksii 24.12.2026) приходить у
    manufacture (код з MANUFACTURE_LABELS). is_printed з нього виводиться
    (1 лише для 3D друку), щоб решта коду і колонки бази лишились як були.
    Старий виклик лише з is_printed (тести v17-v19) дає 3D друк або «не
    виготовляється».
    Порожній тип очищає вагу, пластик і посилання на модель: деталь не
    виготовляється, і старі значення лише заплутували б. Інший тип, ніж
    3D друк, очищає лише вагу й пластик, модель лишається (її можна
    прикріпити до фрезерованої чи точеної деталі теж).
    Самі файли моделі в папці лишаються (спільну папку з клієнтів не
    чистимо), рядок files прибере delete_orphans.
    model_file_id і model_thumb_file_id з інтерфейсу напряму не
    приймаються: модель ставить окремий метод сервісу, бо їй потрібні файл
    і мініатюра.
    CatalogError: невідомий тип, від'ємна чи завелика вага, задовга назва пластику.
    """
    fields.pop("model_file_id", None)
    fields.pop("model_thumb_file_id", None)
    if "manufacture" in fields:
        code = str(fields["manufacture"] or "")
        if code not in MANUFACTURE_LABELS:
            raise CatalogError(f"Невідомий тип виготовлення: {code}")
        fields["manufacture"] = code
        fields["is_printed"] = code == MANUFACTURE_PRINT
    elif "is_printed" in fields:
        fields["manufacture"] = MANUFACTURE_PRINT if fields["is_printed"] else ""
    if "is_printed" in fields:
        # bool у 0/1: колонка INTEGER, а psycopg не перетворює bool на ціле.
        fields["is_printed"] = 1 if fields["is_printed"] else 0
        if not fields["manufacture"]:
            fields.update(print_weight_mg=0, print_material="",
                          model_file_id=None, model_thumb_file_id=None)
            return
        if not fields["is_printed"]:
            fields.update(print_weight_mg=0, print_material="")
            return
    if "print_weight_mg" in fields:
        weight = int(fields["print_weight_mg"])
        if weight < 0:
            raise CatalogError("Вага деталі не може бути від'ємною")
        if weight > MAX_PRINT_WEIGHT_MG:
            raise CatalogError("Вага деталі завелика: найбільше 100 кг")
        fields["print_weight_mg"] = weight
    if "print_material" in fields:
        material = " ".join(str(fields["print_material"]).split())
        if len(material) > MAX_PRINT_MATERIAL:
            raise CatalogError(f"Назва пластику довша за {MAX_PRINT_MATERIAL} символів")
        fields["print_material"] = material
