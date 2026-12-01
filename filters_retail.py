"""
РИТЕЙЛ: очистка, фильтры и расчёт инфляции.

Исходная таблица (output_prices/prices.csv) широкая: одна строка = одна неделя,
столбцы = группы товаров (цена за кг/л). Для анализа она превращается в «длинный»
вид (Data): одна запись = цена одной группы в одну дату:
    {date, n, group, category, price, qty}
category и qty (сколько кг/л в корзине) берутся из products.toml.

Исходные файлы не меняются: все функции возвращают новые списки.
"""
from __future__ import annotations

import tomllib
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from filters_common import (as_list, clean_text, drop_duplicates, explain_toml_error,
                            normalize_text, read_csv, to_date, to_float, to_int, write_csv)

Data = list[dict[str, Any]]
DEFAULT_PRICES = "output_prices/prices.csv"
DEFAULT_PRODUCTS = "products.toml"
SERVICE_COLUMNS = {"n", "date", "basket_total", "basket_ok"}


# ============================ ОЧИСТКА ============================
def read_products(path: str | Path = DEFAULT_PRODUCTS) -> tuple[dict[str, str], dict[str, float]]:
    """Из products.toml: {группа: категория} и {группа: сколько кг/л в корзине}."""
    categories: dict[str, str] = {}
    qty: dict[str, float] = {}
    if not Path(path).exists():
        return categories, qty
    try:
        with open(path, "rb") as f:
            config = tomllib.load(f)
    except tomllib.TOMLDecodeError as err:
        raise ValueError(explain_toml_error(path, err)) from None
    config.pop("settings", None)
    for category, groups in config.items():
        for group, info in groups.items():
            categories[group] = category
            qty[group] = float(info.get("qty", 1))
    return categories, qty


def clean_prices(rows: list[dict], categories: dict[str, str] | None = None,
                 qty: dict[str, float] | None = None, report: dict | None = None) -> Data:
    """
    Превращает широкую таблицу в длинный вид и приводит типы:
      * date - datetime.date, price - float (пусто/мусор -> None), n - int;
      * цена должна быть > 0, иначе считается пропуском;
      * дубликаты (дата + группа) удаляются: остаётся последняя запись с ценой.
    """
    categories, qty = categories or {}, qty or {}
    long_rows: Data = []
    skipped = 0
    for row in rows:
        day = to_date(row.get("date"))
        if day is None:
            skipped += 1
            continue
        for column, value in row.items():
            if column in SERVICE_COLUMNS or column is None:
                continue
            price = to_float(value)
            long_rows.append({
                "date": day, "n": to_int(row.get("n")), "group": clean_text(column),
                "category": categories.get(clean_text(column), "без категории"),
                "price": price if price is not None and price > 0 else None,
                "qty": qty.get(clean_text(column), 1.0),
            })
    # при дубликатах побеждает запись с ценой (а среди равных - более поздняя)
    unique, removed = drop_duplicates(
        reversed(long_rows), key=lambda r: (r["date"], r["group"]),
        quality=lambda r: 1.0 if r["price"] is not None else 0.0)
    unique.sort(key=lambda r: (r["date"], r["group"]))
    if report is not None:
        report.update({"rows_without_date": skipped, "duplicates_removed": removed,
                       "records": len(unique)})
    return unique


def load_prices(prices_path: str | Path = DEFAULT_PRICES, products_path: str | Path = DEFAULT_PRODUCTS,
                report: dict | None = None) -> Data:
    """Читает prices.csv и products.toml, возвращает очищенные данные."""
    categories, qty = read_products(products_path)
    return clean_prices(read_csv(prices_path), categories, qty, report)


def save_cleaned(data: Data, name: str = "prices_clean.csv") -> Path:
    """Сохраняет очищенные данные в cleaned/ (исходники не трогает)."""
    return write_csv(data, name)


# ============================ ФИЛЬТРЫ ============================
def filter_by_group(data: Data, groups: str | list[str]) -> Data:
    """Только указанные группы товаров."""
    wanted = {normalize_text(g) for g in as_list(groups)}
    return [dict(r) for r in data if normalize_text(r["group"]) in wanted]


def filter_by_category(data: Data, categories: str | list[str]) -> Data:
    """Только указанные категории (dairy, meat ...)."""
    wanted = {normalize_text(c) for c in as_list(categories)}
    return [dict(r) for r in data if normalize_text(r["category"]) in wanted]


def filter_by_period(data: Data, start: date, end: date) -> Data:
    """Записи с датой start <= дата <= end (границы включены)."""
    return [dict(r) for r in data if start <= r["date"] <= end]


def filter_by_price_range(data: Data, min_price: float | None = None,
                          max_price: float | None = None) -> Data:
    """По цене за кг/л. Записи без цены отбрасываются."""
    return [dict(r) for r in data if r["price"] is not None
            and (min_price is None or r["price"] >= min_price)
            and (max_price is None or r["price"] <= max_price)]


def drop_missing_prices(data: Data) -> Data:
    """Убирает записи, где цена не собрана."""
    return [dict(r) for r in data if r["price"] is not None]


def filter_last_dates(data: Data, count: int) -> Data:
    """Только последние count дат наблюдений (например, последние 4 недели)."""
    dates = sorted({r["date"] for r in data})[-max(count, 0):]
    return [dict(r) for r in data if r["date"] in set(dates)]


# ============================ ИНФЛЯЦИЯ ============================
def _by_date(data: Data, weighted: bool = True) -> dict[date, dict[str, float]]:
    """{дата: {группа: цена (x qty, если weighted)}}. Пропущенные цены не учитываются."""
    result: dict[date, dict[str, float]] = defaultdict(dict)
    for r in drop_missing_prices(data):
        result[r["date"]][r["group"]] = r["price"] * (r["qty"] if weighted else 1.0)
    return result


def _matched(by_date: dict[date, dict[str, float]], first: date, last: date):
    """
    Стоимость корзины на две даты по ОБЩИМ товарам (у которых есть цена на обе даты).
    Так один пропавший при сборе товар не ломает расчёт, а рост корзины не получается
    просто из-за того, что товар появился или исчез. Возвращает (было, стало, сколько групп) или None.
    """
    common = set(by_date[first]) & set(by_date[last])
    if not common:
        return None
    return (sum(by_date[first][g] for g in common), sum(by_date[last][g] for g in common), len(common))


def _change(first: float, last: float, days: int) -> dict[str, float | None]:
    """Изменение за период и в пересчёте на неделю (сложный процент)."""
    total = (last / first - 1) * 100
    weekly = ((last / first) ** (7 / days) - 1) * 100 if days > 0 else None
    return {"change_pct": total, "weekly_avg_pct": weekly}


def weekly_inflation(data: Data, groups: str | list[str] | None = None,
                     weighted: bool = True, normalize_to_week: bool = True) -> list[dict[str, Any]]:
    """
    Недельная инфляция корзины: изменение стоимости между соседними наблюдениями
    (по товарам, у которых есть цена на обе даты; groups_used - сколько их было).
    normalize_to_week=True пересчитывает на 7 дней, если наблюдения не ровно раз в неделю.
    groups - считать только по этим группам (по умолчанию по всем).
    """
    sample = filter_by_group(data, groups) if groups else data
    by_date = _by_date(sample, weighted)
    days = sorted(by_date)
    result = []
    for prev, cur in zip(days, days[1:]):
        matched = _matched(by_date, prev, cur)
        if matched is None:
            continue
        before, after, used = matched
        gap = (cur - prev).days
        ratio = after / before
        pct = (ratio ** (7 / gap) - 1) * 100 if normalize_to_week and gap > 0 else (ratio - 1) * 100
        result.append({"date": cur, "prev_date": prev, "days": gap, "basket_cost": after,
                       "groups_used": used, "inflation_pct": pct})
    return result


def inflation_by_group(data: Data) -> dict[str, dict[str, Any]]:
    """Инфляция каждой группы товаров: от первого до последнего наблюдения."""
    result = {}
    for group in sorted({r["group"] for r in data}):
        prices = sorted((r["date"], r["price"]) for r in data
                        if r["group"] == group and r["price"] is not None)
        if len(prices) < 2:
            result[group] = {"observations": len(prices), "change_pct": None, "weekly_avg_pct": None}
            continue
        (d0, p0), (d1, p1) = prices[0], prices[-1]
        result[group] = {"observations": len(prices), "first_date": d0, "last_date": d1,
                         "first_price": p0, "last_price": p1, **_change(p0, p1, (d1 - d0).days)}
    return result


def inflation_by_category(data: Data, weighted: bool = True) -> dict[str, dict[str, Any]]:
    """Инфляция каждой категории: корзина категории (с весами qty), от первой до последней даты."""
    result = {}
    for category in sorted({r["category"] for r in data}):
        by_date = _by_date(filter_by_category(data, category), weighted)
        days = sorted(by_date)
        matched = _matched(by_date, days[0], days[-1]) if len(days) >= 2 else None
        if matched is None:
            result[category] = {"observations": len(days), "change_pct": None, "weekly_avg_pct": None}
            continue
        before, after, used = matched
        d0, d1 = days[0], days[-1]
        result[category] = {"observations": len(days), "first_date": d0, "last_date": d1,
                            "first_cost": before, "last_cost": after, "groups_used": used,
                            **_change(before, after, (d1 - d0).days)}
    return result


def compare_category_growth(data: Data, weighted: bool = True) -> list[dict[str, Any]]:
    """
    Сравнение скорости роста/падения цен по категориям: категории по убыванию
    среднего недельного темпа (% в неделю). direction: 'рост' / 'падение' / 'без изменений'.
    """
    rows = []
    for category, info in inflation_by_category(data, weighted).items():
        weekly = info["weekly_avg_pct"]
        if weekly is None:
            continue
        direction = "рост" if weekly > 0.005 else "падение" if weekly < -0.005 else "без изменений"
        rows.append({"category": category, "weekly_avg_pct": weekly,
                     "change_pct": info["change_pct"], "direction": direction})
    return sorted(rows, key=lambda x: x["weekly_avg_pct"], reverse=True)


if __name__ == "__main__":
    stats: dict = {}
    try:
        base = load_prices(report=stats)
    except ValueError as err:
        raise SystemExit(str(err))
    dates = sorted({r["date"] for r in base})
    print(f"Очистка: {stats}")
    print(f"Наблюдений (дат): {len(dates)}" + (f", с {dates[0]} по {dates[-1]}" if dates else ""))

    print("\nНЕДЕЛЬНАЯ ИНФЛЯЦИЯ КОРЗИНЫ (в пересчёте на 7 дней):")
    weekly = weekly_inflation(base)
    if not weekly:
        print("  нужно хотя бы две даты с ценами одних и тех же товаров")
    for w in weekly:
        print(f"  {w['prev_date']} -> {w['date']} ({w['days']} дн.): "
              f"{w['inflation_pct']:+.2f}% | корзина {w['basket_cost']:.0f} ₽ | товаров в расчёте: {w['groups_used']}")

    print("\nПО КАТЕГОРИЯМ (скорость роста, % в неделю):")
    for row in compare_category_growth(base):
        print(f"  {row['category']:12} {row['weekly_avg_pct']:+.2f}%  за период {row['change_pct']:+.2f}%  ({row['direction']})")

    print("\nПО ГРУППАМ ТОВАРОВ:")
    for group, info in inflation_by_group(base).items():
        if info["change_pct"] is None:
            print(f"  {group:10} данных мало (наблюдений: {info['observations']})")
        else:
            print(f"  {group:10} {info['first_price']:.2f} -> {info['last_price']:.2f} ₽/кг,л: {info['change_pct']:+.2f}%")
