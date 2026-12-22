import base64
import calendar
import csv
import os
import secrets
from collections import Counter
from datetime import date
from hashlib import sha256
from pathlib import Path
from time import time
from typing import Annotated, Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .csv_io import parse_csv
from .db import Account, Budget, Entry, Family, Invite, Salary, Ticket, User, db
from .demo import seed
from .report import annual, following, summarize
from .uploads import statement


def client_header(
    req: Request,
    x_budget: Annotated[
        str, Header(description="Для изменения данных передайте 1")
    ] = "1",
):
    if (
        req.method not in ("GET", "HEAD", "OPTIONS")
        and req.headers.get("x-budget") != "1"
    ):
        raise HTTPException(403, "Нужен заголовок X-Budget: 1")


app = FastAPI(
    title="FamilyBudget", version="3.1", dependencies=[Depends(client_header)]
)
DB = Annotated[Session, Depends(db)]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=48)
]
Positive = Annotated[int, Field(strict=True, gt=0, le=10**12)]
Money = Annotated[int, Field(strict=True, ge=0, le=10**12)]
Month = Annotated[str, StringConstraints(pattern=r"^[1-9]\d{3}-(0[1-9]|1[0-2])$")]
hasher = PasswordHasher()


def digest(s):
    return sha256(s.encode()).hexdigest()


@app.middleware("http")
async def protect(req: Request, call_next):
    result = await call_next(req)
    result.headers["Cache-Control"] = "no-store"
    result.headers["X-Frame-Options"] = "DENY"
    if req.url.path == "/":
        result.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
        )
    return result


@app.exception_handler(IntegrityError)
async def conflict(req, exc):
    return JSONResponse(
        {"detail": "Логин или название счёта уже заняты. Проверьте данные."}, 409
    )


def current(s: DB, sid: Annotated[str, Cookie()] = ""):
    ticket = s.get(Ticket, digest(sid))
    if not ticket or ticket.expires <= time():
        raise HTTPException(401, "Войдите в аккаунт")
    return s.get(User, ticket.user)


def editor(u: Annotated[User, Depends(current)]):
    if u.role == "viewer":
        raise HTTPException(403, "Доступ только для чтения")
    return u


Reader = Annotated[User, Depends(current)]
Writer = Annotated[User, Depends(editor)]


def sign_in(s, u, response):
    key = secrets.token_urlsafe(32)
    ttl = 7 * 86400
    s.flush()
    s.add(Ticket(digest=digest(key), user=u.id, expires=int(time()) + ttl))
    s.commit()
    response.set_cookie(
        "sid",
        key,
        max_age=ttl,
        httponly=True,
        samesite="strict",
        secure=os.getenv("SECURE_COOKIE") == "1",
    )
    return {"ok": True}


class Login(BaseModel):
    login: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=80)
    ]
    password: str = Field(min_length=8, max_length=128)


class Signup(Login):
    name: Name
    family: Name = "Семейный бюджет"
    invite: str = ""


@app.post("/api/register")
def register(data: Signup, s: DB, response: Response):
    if data.invite:
        row = s.execute(
            delete(Invite)
            .where(
                Invite.digest == digest(data.invite.strip()), Invite.expires > time()
            )
            .returning(Invite.family, Invite.role)
        ).first()
        if not row:
            raise HTTPException(400, "Код истёк или уже использован")
        family, role = row
    else:
        f = Family(name=data.family)
        s.add(f)
        s.flush()
        family, role = f.id, "owner"
        s.add(Account(name="Основной", family=family, initial=0))
    u = User(
        name=data.name,
        family=family,
        role=role,
        login=data.login.casefold(),
        password=hasher.hash(data.password),
    )
    s.add(u)
    return sign_in(s, u, response)


@app.post("/api/login")
def login(data: Login, s: DB, response: Response):
    u = s.scalar(select(User).where(User.login == data.login.casefold()))
    if u and u.password:
        try:
            hasher.verify(u.password, data.password)
            return sign_in(s, u, response)
        except VerificationError:
            pass
    raise HTTPException(401, "Неверный логин или пароль")


@app.post("/api/logout")
def logout(s: DB, response: Response, sid: Annotated[str, Cookie()] = ""):
    s.execute(delete(Ticket).where(Ticket.digest == digest(sid)))
    s.commit()
    response.delete_cookie("sid")
    return {"ok": True}


@app.post("/api/invite")
def invite(role: Literal["member", "viewer"], s: DB, u: Writer):
    if u.role != "owner" or s.get(Family, u.family).demo:
        raise HTTPException(403, "Приглашать может владелец постоянного бюджета")
    code = secrets.token_urlsafe(16)
    s.add(
        Invite(
            digest=digest(code), family=u.family, role=role, expires=int(time()) + 86400
        )
    )
    s.commit()
    return {"code": code}


@app.get("/api/dashboard")
def dashboard(month: Month, s: DB, u: Reader):
    if month > "9999-11":
        raise HTTPException(400, "Недопустимый месяц")
    f = s.get(Family, u.family)

    def rows(model):
        return s.scalars(
            select(model).where(model.family == u.family).order_by(model.id)
        ).all()

    people = {p.id: p.name for p in rows(User)}
    entries = s.scalars(
        select(Entry)
        .where(Entry.family == u.family)
        .order_by(Entry.day.desc(), Entry.id.desc())
    ).all()
    limits = {
        b.category: b.amount
        for b in s.scalars(
            select(Budget).where(Budget.family == u.family, Budget.month == month)
        )
    }
    result = summarize(
        rows(Account), entries, limits, date.fromisoformat(month + "-01"), date.today()
    )
    return dict(
        result,
        name=u.name,
        role=u.role,
        family=f.name,
        demo=f.demo,
        people=people,
        annual=annual(entries, int(month[:4])),
        salaries=rows(Salary),
        today=date.today(),
    )


class NewAccount(BaseModel):
    name: Name
    initial: Money = 0
    target: Money = 0


@app.post("/api/accounts")
def account(data: NewAccount, s: DB, u: Writer):
    a = Account(**data.model_dump(), family=u.family)
    s.add(a)
    s.commit()
    return {"id": a.id}


class Operation(BaseModel):
    amount: Positive
    category: Name
    account: int
    destination: int | None = None
    kind: Literal["income", "expense", "transfer"]
    day: date
    note: str = Field(default="", max_length=140)
    planned: bool = False


def validate(data, s, u):
    if not data.planned and data.day > date.today():
        raise HTTPException(400, "Для будущей даты отметьте «Запланировано»")
    if (data.kind == "transfer") != (
        data.destination is not None
    ) or data.account == data.destination:
        raise HTTPException(400, "Для перевода выберите два разных счёта")
    for key in [data.account, data.destination]:
        if key is not None:
            a = s.get(Account, key)
            if not a or a.family != u.family:
                raise HTTPException(404, "Счёт не найден")


@app.post("/api/entries")
def add(data: Operation, s: DB, u: Writer):
    validate(data, s, u)
    e = Entry(**data.model_dump(), author=u.id, family=u.family)
    s.add(e)
    s.commit()
    return {"id": e.id}


@app.post("/api/entries/{key}/confirm")
def confirm(key: int, s: DB, u: Writer):
    changed = s.execute(
        update(Entry)
        .where(Entry.id == key, Entry.family == u.family, Entry.planned.is_(True))
        .values(planned=False, day=date.today())
    )
    if not changed.rowcount:
        raise HTTPException(409, "Запланированная операция не найдена")
    s.commit()
    return {"ok": True}


@app.delete("/api/entries/{key}")
def remove(key: int, s: DB, u: Writer):
    changed = s.execute(delete(Entry).where(Entry.id == key, Entry.family == u.family))
    if not changed.rowcount:
        raise HTTPException(404, "Операция не найдена")
    s.commit()
    return {"ok": True}


class Limit(BaseModel):
    month: Month
    category: Name
    amount: Money


@app.put("/api/limits")
def limit(data: Limit, s: DB, u: Writer):
    s.merge(Budget(**data.model_dump(), family=u.family))
    s.commit()
    return {"ok": True}


class ImportFile(BaseModel):
    content: str = Field(max_length=250000)
    confirm: bool = False


@app.post("/api/import")
def import_csv(data: ImportFile, s: DB, u: Writer):
    accounts = {
        a.name: a.id
        for a in s.scalars(select(Account).where(Account.family == u.family))
    }
    try:
        batch = [Operation(**row) for row in parse_csv(data.content, accounts)]
    except (ValueError, csv.Error) as err:
        raise HTTPException(400, str(err)[:160]) from err
    for op in batch:
        validate(op, s, u)
    if data.confirm:
        s.add_all(
            [Entry(**op.model_dump(), family=u.family, author=u.id) for op in batch]
        )
        s.commit()
    return {"count": len(batch), "sample": batch[:5], "saved": data.confirm}


@app.post("/api/demo")
def demo(s: DB, response: Response):
    u = seed(s)
    return sign_in(s, u, response)


@app.put("/api/entries/{key}")
def edit(key: int, data: Operation, s: DB, u: Writer):
    validate(data, s, u)
    result = s.execute(
        update(Entry)
        .where(Entry.id == key, Entry.family == u.family)
        .values(**data.model_dump())
    )
    if not result.rowcount:
        raise HTTPException(404, "Операция не найдена")
    s.commit()
    return {"id": key}


class Payment(BaseModel):
    person: Name
    payday: int = Field(ge=1, le=31)
    amount: Positive
    account: int


def extend(s, r, today):
    cursor = r.next_month
    end = today.replace(year=today.year + 1, day=1)
    if cursor >= end:
        return
    claim = s.execute(
        update(Salary)
        .where(Salary.id == r.id, Salary.next_month == cursor)
        .values(next_month=end)
    )
    if not claim.rowcount:
        return
    while cursor < end:
        day = cursor.replace(
            day=min(r.payday, calendar.monthrange(cursor.year, cursor.month)[1])
        )
        s.add(
            Entry(
                account=r.account,
                family=r.family,
                author=r.author,
                day=day,
                kind="income",
                amount=r.amount,
                note="Зарплата · " + r.person,
                category="Зарплата",
                planned=True,
                salary_id=r.id,
            )
        )
        cursor = following(cursor)


@app.post("/api/salaries")
def schedule(data: Payment, s: DB, u: Writer):
    a = s.get(Account, data.account)
    if not a or a.family != u.family:
        raise HTTPException(404, "Счёт не найден")
    today = date.today()
    start = today.replace(day=1)
    if data.payday < today.day:
        start = following(start)
    r = Salary(**data.model_dump(), family=u.family, author=u.id, next_month=start)
    s.add(r)
    try:
        s.flush()
    except IntegrityError as err:
        raise HTTPException(409, "Выплата на эту дату уже настроена") from err
    extend(s, r, today)
    s.commit()
    return {"id": r.id}


@app.post("/api/salaries/extend")
def renew(s: DB, u: Writer):
    for r in s.scalars(
        select(Salary).where(Salary.family == u.family).order_by(Salary.id)
    ).all():
        extend(s, r, date.today())
    s.commit()
    return {"ok": True}


@app.delete("/api/salaries/{key}")
def cancel(key: int, s: DB, u: Writer):
    changed = s.execute(
        delete(Salary).where(Salary.family == u.family, Salary.id == key)
    )
    if not changed.rowcount:
        raise HTTPException(404, "Расписание не найдено")
    f = (Entry.family == u.family, Entry.salary_id == key)
    s.execute(delete(Entry).where(*f, Entry.planned.is_(True)))
    s.execute(update(Entry).where(*f).values(salary_id=None))
    s.commit()
    return {"ok": True}


class FileData(BaseModel):
    content: str = Field(max_length=11200000)

    def decode(self):
        try:
            return base64.b64decode(self.content, validate=True)
        except ValueError as err:
            raise HTTPException(400, "Некорректный файл") from err


class Statement(FileData):
    account: int
    selected: list[str] | None = Field(default=None, max_length=1000)


@app.post("/api/statement")
def bank(data: Statement, s: DB, u: Writer):
    account = s.get(Account, data.account)
    if not account or account.family != u.family:
        raise HTTPException(404, "Счёт не найден")
    raw = data.decode()
    try:
        batch, skipped = statement(raw)
    except Exception as err:
        msg = (
            str(err)
            if str(err).startswith("Проверьте дату")
            else "Проверьте заголовки, формат и размер выписки (до 1000 строк)"
        )
        raise HTTPException(400, msg) from err
    known = set(
        s.scalars(
            select(Entry.source_key).where(
                Entry.family == u.family, Entry.source_key.is_not(None)
            )
        )
    )
    counts = Counter()
    pending = {}
    duplicates = 0
    for row, ref in batch:
        op = Operation(**row, account=data.account)
        validate(op, s, u)
        identity = (
            ("id", ref)
            if ref
            else (op.day.isoformat(), op.kind, op.amount, op.note.casefold())
        )
        counts[identity] += 1
        key = digest(
            repr((u.family, data.account, identity, 1 if ref else counts[identity]))
        )
        if key in known or key in pending:
            duplicates += 1
            continue
        pending[key] = op
    if data.selected is None:
        return dict(
            rows=[dict(key=k, **v.model_dump()) for k, v in pending.items()],
            skipped=skipped,
            duplicates=duplicates,
        )
    keys = set(data.selected)
    if not keys <= pending.keys():
        raise HTTPException(409, "Данные изменились. Откройте выписку заново.")
    for key in keys:
        s.add(
            Entry(
                **pending[key].model_dump(),
                family=u.family,
                author=u.id,
                source_key=key,
            )
        )
    s.commit()
    return dict(saved=len(keys))


app.mount(
    "/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="web"
)
