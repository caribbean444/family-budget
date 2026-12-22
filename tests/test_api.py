import os
from datetime import date, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import Base, db
from app.main import app

today = date.today()
month = today.strftime("%Y-%m")
headers = {"X-Budget": "1"}


@pytest.fixture
def client(tmp_path):
    url = os.getenv("TEST_DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    engine = create_engine(url)
    Base.metadata.create_all(engine)

    def session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[db] = session
    with TestClient(app, headers=headers) as c:
        yield c
    app.dependency_overrides.clear()
    engine.dispose()


def sign(c, code=""):
    creds = {"login": uuid4().hex, "password": "test_password"}
    result = c.post("/api/register", json=dict(creds, name="Anna", invite=code))
    assert result.status_code == 200, result.text
    return creds


def report(c):
    return c.get("/api/dashboard", params={"month": month}).json()


def entry(c, **kw):
    data = dict(
        account=report(c)["accounts"][0]["id"],
        kind="income",
        amount=10001,
        category="Food",
        day=today.isoformat(),
    )
    return c.post("/api/entries", json={**data, **kw})


def test_login_logout(client):
    creds = sign(client)
    client.post("/api/logout")
    assert client.get("/api/dashboard?month=" + month).status_code == 401
    assert (
        client.post(
            "/api/login", json=dict(creds, password="wrong_password")
        ).status_code
        == 401
    )
    assert client.post("/api/login", json=creds).is_success
    assert report(client)["role"] == "owner"


def test_goal_transfer(client):
    sign(client)
    entry(client)
    goal = client.post("/api/accounts", json=dict(name="Trip", target=50000)).json()[
        "id"
    ]
    key = entry(client, kind="transfer", amount=501, destination=goal).json()["id"]
    r = report(client)
    assert (r["expense"], r["income"], r["available"]) == (0, 10001, 9500)
    assert r["accounts"][1]["balance"] == 501
    client.delete(f"/api/entries/{key}")
    assert report(client)["available"] == 10001


def test_plan(client):
    sign(client)
    key = entry(client, planned=True).json()["id"]
    assert report(client)["forecast"] == 10001
    assert report(client)["available"] == 0
    url = f"/api/entries/{key}/confirm"
    assert client.post(url).is_success
    assert client.post(url).status_code == 409
    assert report(client)["available"] == 10001


def test_family_isolation(client):
    sign(client)
    account = report(client)["accounts"][0]["id"]
    key = entry(client).json()["id"]
    sign(client)
    assert entry(client, account=account).status_code == 404
    assert client.delete(f"/api/entries/{key}").status_code == 404
    assert not report(client)["entries"]


@pytest.mark.parametrize("role", ["viewer", "member"])
def test_invitation(client, role):
    sign(client)
    entry(client)
    code = client.post("/api/invite?role=" + role).json()["code"]
    sign(client, code)
    assert report(client)["available"] == 10001
    assert entry(client).status_code == (403 if role == "viewer" else 200)
    assert client.post("/api/invite?role=viewer").status_code == 403
    assert (
        client.post(
            "/api/register",
            json=dict(name="X", login="abc", password="test1234", invite=code),
        ).status_code
        == 400
    )


@pytest.mark.parametrize("value", [0, -10, 1.1, True, "3"])
def test_invalid_amount(client, value):
    sign(client)
    assert entry(client, amount=value).status_code == 422


def test_limits(client):
    sign(client)
    for value in (300, 500):
        assert client.put(
            "/api/limits", json=dict(month=month, category="Food", amount=value)
        ).is_success
    entry(client, kind="expense", amount=550)
    r = report(client)
    assert r["categories"] == [dict(name="Food", spent=550, limit=500)]
    assert sum(r["daily"]) == 550


def test_future_and_same_account(client):
    sign(client)
    assert entry(client, day=(today + timedelta(days=1)).isoformat()).status_code == 400
    assert (
        entry(
            client, kind="transfer", destination=report(client)["accounts"][0]["id"]
        ).status_code
        == 400
    )


def test_demo(client):
    assert client.post("/api/demo").is_success
    assert report(client)["available"] == 6002000
    assert report(client)["forecast"] == 5312000
    assert client.post("/api/invite?role=viewer").status_code == 403


def test_missing_header(client):
    assert client.post("/api/demo", headers={"X-Budget": "0"}).status_code == 403


def test_import_preview_commit_and_bad_row(client):
    sign(client)
    content = (
        "Дата;Тип;Счёт;Куда;Категория;Сумма (руб.);Комментарий\n"
        + today.isoformat()
        + ";expense;Основной;;Еда;19,99;Хлеб\n"
    )
    url = "/api/import"
    assert client.post(url, json={"content": content}).json()["count"] == 1
    assert (
        client.post(url, json={"content": content + "bad", "confirm": True}).status_code
        == 400
    )
    assert not report(client)["entries"]
    assert client.post(url, json={"content": content, "confirm": True}).is_success
    assert report(client)["expense"] == 1999


def test_edit_and_year(client):
    sign(client)
    key = entry(client).json()["id"]
    entry(client, planned=True)
    data = dict(
        day=today.isoformat(),
        amount=721,
        kind="expense",
        category="Книги",
        account=report(client)["accounts"][0]["id"],
    )
    assert client.put(f"/api/entries/{key}", json=data).is_success
    result = report(client)
    assert result["annual"]["months"][today.month - 1] == {"income": 0, "expense": 721}
    assert result["annual"]["categories"] == [["Книги", 721]]
    assert result["available"] == -721
    sign(client)
    data["account"] = report(client)["accounts"][0]["id"]
    assert client.put(f"/api/entries/{key}", json=data).status_code == 404


def test_payroll(client):
    sign(client)
    account = report(client)["accounts"][0]["id"]
    for person in ["Анна", "Миша"]:
        r = client.post(
            "/api/salaries",
            json=dict(person=person, account=account, payday=31, amount=31000),
        )
        assert r.is_success
    client.post("/api/salaries/extend")
    result = report(client)
    assert result["forecast"] == 62000 and result["available"] == 0
    assert len(result["entries"]) == 2
    from calendar import monthrange

    assert all(
        int(i["day"][-2:]) == monthrange(today.year, today.month)[1]
        for i in result["entries"]
    )
    row = result["entries"][0]
    assert client.post(f"/api/entries/{row['id']}/confirm").is_success
    assert client.delete(f"/api/salaries/{row['salary_id']}").is_success
    assert report(client)["available"] == 31000


def test_february(client):
    from unittest.mock import Mock

    from app.db import Salary
    from app.main import extend

    s = Mock()
    r = Salary(person="А", payday=31, next_month=date(2024, 2, 1))
    extend(s, r, date(2024, 2, 2))
    assert s.add.call_args_list[0].args[0].day == date(2024, 2, 29)


def test_bank(client):
    import base64

    sign(client)
    raw = "Дата операции;Сумма платежа;Статус;Описание\n01.01.2020;-5,01;OK;Кафе\n01.01.2020;-5,01;OK;Кафе\n02.01.2020;500;Отмена;Возврат"
    req = dict(
        account=report(client)["accounts"][0]["id"],
        content=base64.b64encode(raw.encode("cp1251")).decode(),
    )

    def preview():
        return client.post("/api/statement", json=req).json()

    data = preview()
    assert data["skipped"] == 1 and len(data["rows"]) == 2
    assert report(client)["available"] == 0
    assert client.post(
        "/api/statement", json=dict(req, selected=[x["key"] for x in data["rows"]])
    ).is_success
    assert report(client)["available"] == -1002
    assert preview()["duplicates"] == 2
    sign(client)
    assert client.post("/api/statement", json=req).status_code == 404


def test_xlsx():
    from io import BytesIO

    from openpyxl import Workbook

    from app.uploads import statement

    book = Workbook()
    book.active.append(["Отчёт"])
    book.active.append(["Дата", "Приход", "Расход"])
    book.active.append([today, None, 150.55])
    book.active.append([today, 1870, None])
    buf = BytesIO()
    book.save(buf)
    batch, _ = statement(buf.getvalue())
    assert [(r["kind"], r["amount"]) for r, _ in batch] == [
        ("expense", 15055),
        ("income", 187000),
    ]


def test_legacy_entry(client):
    from app.db import Entry

    sign(client)
    key = entry(client).json()["id"]
    session = app.dependency_overrides[db]()
    s = next(session)
    try:
        s.get(Entry, key).receipt = {"shop": "Старый магазин", "items": []}
        s.commit()
    finally:
        session.close()
    assert report(client)["entries"][0]["receipt"]["shop"] == "Старый магазин"
    assert not any(path.startswith("/api/receipt") for path in app.openapi()["paths"])
