import secrets
from datetime import date, timedelta

from .db import Account, Budget, Entry, Family, User


def seed(s):
    f = Family(name="Семья Орловых", demo=True)
    s.add(f)
    s.flush()
    u = User(
        name="Алексей",
        login=secrets.token_hex(18),
        password="",
        family=f.id,
        role="owner",
    )
    card = Account(name="Общая карта", family=f.id, initial=1850000)
    cash = Account(name="Наличные", family=f.id, initial=880000)
    goal = Account(name="Отпуск у моря", family=f.id, initial=5400000, target=12000000)
    s.add_all([u, card, cash, goal])
    s.flush()
    today = date.today()
    # Historical months balance out so today's demo balance stays reproducible.
    reserve = Account(name="Резерв", family=f.id, initial=0, target=50000000)
    s.add(reserve)
    s.flush()
    for m in range(1, today.month):
        income = 88000 + (m * 7551) % 18000
        food = 15000 + (m * 3567) % 12000
        travel = 4000 + (m * 1803) % 5000
        home = 37500 + (m * 789) % 2100
        for day, category, value, kind in [
            (1, "Зарплата", income, "income"),
            (4, "Жильё", home, "expense"),
            (12, "Продукты", food, "expense"),
            (17, "Транспорт", travel, "expense"),
            (27, "Перевод", income - food - travel - home, "transfer"),
        ]:
            s.add(
                Entry(
                    family=f.id,
                    author=u.id,
                    account=card.id,
                    day=date(today.year, m, day),
                    category=category,
                    note="",
                    amount=value * 100,
                    kind=kind,
                    planned=False,
                    destination=reserve.id if kind == "transfer" else None,
                )
            )
    for i, (category, amount, note) in enumerate(
        [
            ("Зарплата", 96000, "Аванс"),
            ("Жильё", 32000, "Аренда"),
            ("Продукты", 4370, "Супермаркет"),
            ("Транспорт", 1800, "Проездной"),
            ("Кафе", 2600, "Ужин"),
            ("Продукты", 3240, "Рынок"),
            ("Здоровье", 1580, "Аптека"),
            ("Продукты", 2420, "Супермаркет"),
            ("Перевод", 12000, "На отпуск"),
            ("Транспорт", 630, "Такси"),
            ("Кафе", 490, "Кофейня"),
            ("Продукты", 2150, "Продукты на неделю"),
            ("Связь", 1200, "Интернет"),
            ("Жильё", 5700, "Коммунальные платежи"),
        ]
    ):
        planned = i >= 12
        day = (
            today.replace(day=1 + int((today.day - 1) * i / 11))
            if not planned
            else min(
                today + timedelta(days=i - 10),
                today.replace(day=28) if today.day <= 28 else today,
            )
        )
        s.add(
            Entry(
                family=f.id,
                author=u.id,
                category=category,
                amount=amount * 100,
                note=note,
                day=day,
                account=cash.id if i in (5, 10) else card.id,
                destination=goal.id if i == 8 else None,
                planned=planned,
                kind="income" if i == 0 else "transfer" if i == 8 else "expense",
            )
        )
    for name, value in [
        ("Продукты", 22000),
        ("Транспорт", 6000),
        ("Кафе", 5000),
        ("Жильё", 40000),
        ("Здоровье", 5000),
    ]:
        s.add(
            Budget(
                category=name,
                amount=value * 100,
                family=f.id,
                month=today.strftime("%Y-%m"),
            )
        )
    return u
