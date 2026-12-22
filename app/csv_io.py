import csv
import re
from datetime import date
from decimal import Decimal
from io import StringIO


def parse_csv(content, accounts):
    reader = csv.reader(StringIO(content.lstrip("\ufeff")), delimiter=";", strict=True)
    if next(reader, None) != [
        "Дата",
        "Тип",
        "Счёт",
        "Куда",
        "Категория",
        "Сумма (руб.)",
        "Комментарий",
    ]:
        raise ValueError("Заголовок не совпадает с форматом экспорта")
    result = []
    for row in reader:
        if not row:
            continue
        if len(result) >= 500:
            raise ValueError("Не более 500 операций за один импорт")
        try:
            day, kind, account, dest, category, amount, note = row
            if not re.fullmatch(r"\d{1,10}([.,]\d{1,2})?", amount):
                raise ValueError()
            result.append(
                dict(
                    day=date.fromisoformat(day),
                    kind=kind,
                    account=accounts[account],
                    destination=accounts[dest] if dest else None,
                    category=category,
                    amount=int(Decimal(amount.replace(",", ".")) * 100),
                    note=note,
                )
            )
        except (ValueError, KeyError) as err:
            raise ValueError(
                f"Строка {reader.line_num}: проверьте дату, сумму и названия счетов"
            ) from err
    if not result:
        raise ValueError("Файл пуст")
    return result
