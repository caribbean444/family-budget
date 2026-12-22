from collections import Counter
from datetime import timedelta


def following(month):
    return (month.replace(day=28) + timedelta(days=4)).replace(day=1)


def summarize(accounts, entries, limits, start, today):
    """Balances are current. The plan includes all open items through month end."""
    end = following(start)
    balances = {a.id: a.initial for a in accounts}
    spendable = {a.id for a in accounts if not a.target}
    daily = Counter()
    spent = Counter()
    income = expense = pending = 0
    history = []
    for e in entries:
        delta = e.amount if e.kind == "income" else -e.amount
        if not e.planned:
            balances[e.account] += delta
            if e.destination:
                balances[e.destination] += e.amount
        elif e.day < end:
            if e.account in spendable:
                pending += delta
            if e.destination in spendable:
                pending += e.amount
        if not start <= e.day < end:
            continue
        history.append(e)
        if e.planned:
            continue
        if e.kind == "income":
            income += e.amount
        if e.kind == "expense":
            expense += e.amount
            spent[e.category] += e.amount
            daily[e.day.day] += e.amount
    available = sum(balances[i] for i in spendable)
    return dict(
        available=available,
        income=income,
        expense=expense,
        forecast=available + pending if end > today else None,
        accounts=[
            dict(id=a.id, name=a.name, balance=balances[a.id], target=a.target)
            for a in accounts
        ],
        daily=[daily[i + 1] for i in range((end - start).days)],
        categories=[
            dict(name=k, spent=spent[k], limit=limits.get(k, 0))
            for k in sorted(set(spent) | set(limits), key=lambda k: (-spent[k], k))
        ],
        entries=history,
    )


def annual(entries, year):
    months = [dict(income=0, expense=0) for _ in range(12)]
    spent = Counter()
    for e in entries:
        if e.planned or e.day.year != year or e.kind == "transfer":
            continue
        months[e.day.month - 1][e.kind] += e.amount
        if e.kind == "expense":
            spent[e.category] += e.amount
    return dict(
        months=months,
        categories=spent.most_common(),
        income=sum(m["income"] for m in months),
        expense=sum(m["expense"] for m in months),
    )
