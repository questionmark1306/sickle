from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Response
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, Field

from app.db import connect
from app.schemas import Source, Symbol


ThemeId = Annotated[int, Path(ge=1, le=9_223_372_036_854_775_807)]
ThemeSource = Literal["curated", "manual"]

MEMBERS_SQL = """
    SELECT tm.theme_id, stocks.symbol, stocks.name, stocks.sector, tm.source AS membership_source,
           latest.close AS last_close, latest.trade_date AS last_date, latest.source,
           ROUND(100 * (latest.close - previous.close) / previous.close, 2) AS change_pct,
           (watchlist.symbol IS NOT NULL) AS watched
      FROM theme_members tm
      JOIN stocks ON stocks.symbol = tm.symbol
      LEFT JOIN watchlist ON watchlist.symbol = tm.symbol
      LEFT JOIN LATERAL (
          SELECT close, trade_date, source
            FROM price_bars
           WHERE symbol = stocks.symbol
           ORDER BY trade_date DESC LIMIT 1
      ) latest ON true
      LEFT JOIN LATERAL (
          SELECT close
            FROM price_bars
           WHERE symbol = stocks.symbol AND trade_date < latest.trade_date AND source = latest.source
           ORDER BY trade_date DESC LIMIT 1
      ) previous ON true
"""


class ThemeInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=1000)


class MemberInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    symbol: Symbol
    name: str | None = Field(default=None, min_length=1, max_length=80)
    sector: str = Field(default="", max_length=80)


class ThemeMember(BaseModel):
    symbol: str
    name: str
    sector: str
    membership_source: ThemeSource
    last_close: float | None
    last_date: date | None
    change_pct: float | None
    source: Source | None
    watched: bool


class Theme(BaseModel):
    id: int
    name: str
    description: str
    source: ThemeSource
    members: list[ThemeMember]


class ThemeList(BaseModel):
    themes: list[Theme]


def ensure_theme(db, theme_id):
    row = db.execute("SELECT 1 FROM themes WHERE id = %s FOR UPDATE", (theme_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="题材不存在")


def get_members(db, theme_id):
    return db.execute(f"{MEMBERS_SQL} WHERE tm.theme_id = %s ORDER BY tm.symbol", (theme_id,)).fetchall()


def get_member(db, theme_id, symbol):
    return db.execute(f"{MEMBERS_SQL} WHERE tm.theme_id = %s AND tm.symbol = %s", (theme_id, symbol)).fetchone()


router = APIRouter(prefix="/themes", tags=["themes"])


@router.get("", response_model=ThemeList)
def list_themes():
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        rows = db.execute("SELECT id, name, description, source FROM themes ORDER BY id").fetchall()
        themes = {row["id"]: {**row, "members": []} for row in rows}
        for member in db.execute(f"{MEMBERS_SQL} ORDER BY tm.theme_id, tm.symbol"):
            themes[member["theme_id"]]["members"].append(member)
        return {"themes": list(themes.values())}


@router.post("", response_model=Theme, status_code=201)
def create_theme(item: ThemeInput):
    try:
        with connect() as db:
            row = db.execute(
                """
                INSERT INTO themes (name, description, source) VALUES (%s, %s, 'manual')
                RETURNING id, name, description, source
                """,
                (item.name, item.description),
            ).fetchone()
            return {**row, "members": []}
    except UniqueViolation as error:
        raise HTTPException(status_code=409, detail="已存在同名题材") from error


@router.put("/{theme_id}", response_model=Theme)
def update_theme(theme_id: ThemeId, item: ThemeInput):
    try:
        with connect() as db:
            row = db.execute(
                """
                UPDATE themes SET name = %s, description = %s WHERE id = %s
                RETURNING id, name, description, source
                """,
                (item.name, item.description, theme_id),
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="题材不存在")
            return {**row, "members": get_members(db, theme_id)}
    except UniqueViolation as error:
        raise HTTPException(status_code=409, detail="已存在同名题材") from error


@router.delete("/{theme_id}", status_code=204)
def delete_theme(theme_id: ThemeId):
    with connect() as db:
        db.execute("DELETE FROM themes WHERE id = %s", (theme_id,))
    return Response(status_code=204)


@router.post("/{theme_id}/members", response_model=ThemeMember)
def add_member(theme_id: ThemeId, item: MemberInput):
    with connect() as db:
        ensure_theme(db, theme_id)
        if item.name:
            db.execute(
                "INSERT INTO stocks (symbol, name, sector) VALUES (%s, %s, %s) ON CONFLICT (symbol) DO NOTHING",
                (item.symbol, item.name, item.sector),
            )
        elif db.execute("SELECT 1 FROM stocks WHERE symbol = %s", (item.symbol,)).fetchone() is None:
            raise HTTPException(status_code=422, detail="新增证券代码时请填写证券名称")

        db.execute(
            """
            INSERT INTO theme_members (theme_id, symbol, source) VALUES (%s, %s, 'manual')
            ON CONFLICT (theme_id, symbol) DO NOTHING
            """,
            (theme_id, item.symbol),
        )
        return get_member(db, theme_id, item.symbol)


@router.delete("/{theme_id}/members/{symbol}", status_code=204)
def remove_member(theme_id: ThemeId, symbol: Symbol):
    with connect() as db:
        ensure_theme(db, theme_id)
        db.execute("DELETE FROM theme_members WHERE theme_id = %s AND symbol = %s", (theme_id, symbol))
    return Response(status_code=204)


@router.post("/{theme_id}/members/{symbol}/watch", response_model=ThemeMember)
def watch_member(theme_id: ThemeId, symbol: Symbol):
    with connect() as db:
        ensure_theme(db, theme_id)
        member = db.execute("SELECT 1 FROM theme_members WHERE theme_id = %s AND symbol = %s", (theme_id, symbol)).fetchone()
        if member is None:
            raise HTTPException(status_code=404, detail="该证券不在此题材中")
        db.execute("INSERT INTO watchlist (symbol) VALUES (%s) ON CONFLICT (symbol) DO NOTHING", (symbol,))
        return get_member(db, theme_id, symbol)
