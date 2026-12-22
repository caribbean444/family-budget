"""Read local bank exports."""

import csv
import re
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO, StringIO
from zipfile import ZipFile

from openpyxl import load_workbook


def read_rows(raw):
    if raw.startswith(b"PK"):
        with ZipFile(BytesIO(raw)) as z:
            if (
                len(z.infolist()) > 300
                or sum(i.file_size for i in z.infolist()) > 20000000
            ):
                raise ValueError
        wb = load_workbook(
            BytesIO(raw), read_only=True, data_only=True, keep_links=False
        )
        try:
            yield from wb.worksheets[0].iter_rows(
                max_row=1032, max_col=64, values_only=True
            )
        finally:
            wb.close()
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1251")
        sample = text.splitlines()[:31]
        sep = max(
            ";\t,",
            key=lambda ch: max(
                (
                    sum(
                        clean(x.strip('"'))
                        in aliases["day"]
                        + aliases["amount"]
                        + aliases["in"]
                        + aliases["out"]
                        for x in line.split(ch)
                    )
                    for line in sample
                ),
                default=0,
            ),
        )
        yield from csv.reader(StringIO(text), delimiter=sep)


aliases = {
    "day": [
        "дата операции",
        "дата совершения операции",
        "дата транзакции",
        "дата платежа",
        "дата проводки",
        "дата",
        "date",
    ],
    "amount": [
        "сумма платежа",
        "сумма в валюте счета",
        "сумма операции в валюте счета",
        "сумма в валюте карты",
        "сумма операции",
        "сумма",
        "amount",
    ],
    "out": ["списание", "расход", "дебет", "сумма списания", "расходы"],
    "in": [
        "поступление",
        "приход",
        "кредит",
        "зачисление",
        "сумма зачисления",
        "доходы",
    ],
    "category": ["категория", "категория операции", "category"],
    "note": [
        "описание",
        "описание операции",
        "назначение платежа",
        "детали операции",
        "контрагент",
        "название",
        "description",
    ],
    "currency": [
        "валюта платежа",
        "валюта счета",
        "валюта",
        "валюта операции",
        "currency",
    ],
    "status": ["статус", "статус операции"],
    "kind": ["тип операции", "вид операции", "тип"],
    "ref": [
        "идентификатор операции",
        "id операции",
        "номер операции",
        "transaction id",
    ],
}


def clean(x):
    return " ".join(str(x or "").lower().replace("ё", "е").split()).rstrip(" .")


def parse_day(x):
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(
                str(x).strip().split("T")[0].split()[0], fmt
            ).date()
        except ValueError:
            pass
    raise ValueError


def kopecks(x):
    v = (
        re.sub(r"\s|₽|руб\.?|rub", "", str(x).lower())
        .replace("−", "-")
        .replace(",", ".")
    )
    if not re.fullmatch(r"[+-]?\d{1,11}(\.\d{1,2})?", v):
        raise ValueError
    return int(Decimal(v) * 100)


def statement(raw):
    columns = {}
    skipped = 0
    batch = []
    for n, row in enumerate(read_rows(raw), 1):
        if not columns:
            if n > 31:
                raise ValueError
            headers = [re.sub(r"[, (]+(?:руб\.?|rub|₽)\)?$", "", clean(x)) for x in row]
            found = {
                k: next(headers.index(a) for a in names if a in headers)
                for k, names in aliases.items()
                if any(a in headers for a in names)
            }
            if "day" in found and ("amount" in found or {"out", "in"} <= found.keys()):
                columns = found
            continue

        def get(k):
            i = columns.get(k, len(row))
            return row[i] if i < len(row) and row[i] is not None else ""

        if not any(row) or clean(row[0]).startswith("итого"):
            continue
        if n > 1031 or len(batch) >= 1000:
            raise ValueError
        if clean(get("status")) not in (
            "",
            "ok",
            "success",
            "выполнена",
            "исполнено",
            "успешно",
            "проведена",
            "проведено",
            "обработано",
            "выполнено",
            "завершена",
        ) or clean(get("currency")) not in ("", "rub", "rur", "643", "руб", "₽"):
            skipped += 1
            continue
        try:
            if "out" in columns and "in" in columns:
                plus, minus = (
                    abs(kopecks(get("in") or 0)),
                    abs(kopecks(get("out") or 0)),
                )
                if plus and minus:
                    raise ValueError
                value = plus - minus
            else:
                value = kopecks(get("amount"))
                if clean(get("kind")) in (
                    "расход",
                    "списание",
                    "покупка",
                    "дебет",
                    "оплата",
                    "расходная",
                ):
                    value = -abs(value)
            if value == 0:
                skipped += 1
                continue
            batch.append(
                (
                    dict(
                        day=parse_day(get("day")),
                        amount=abs(value),
                        kind="income" if value > 0 else "expense",
                        category=str(get("category")).strip()[:48] or "Другое",
                        note=str(get("note")).strip()[:140],
                    ),
                    str(get("ref")).strip(),
                )
            )
        except (ValueError, IndexError) as err:
            raise ValueError(f"Проверьте дату и сумму в строке {n}") from err
    if not columns:
        raise ValueError
    return batch, skipped
