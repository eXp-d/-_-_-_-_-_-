"""
ПОДБОР КОЛИЧЕСТВ (qty): корзина должна стоить 1/4 МРОТ плюс-минус 5%.

Берёт самые свежие цены из output_prices/prices.csv (цена за кг или литр), текущие
количества из products.toml и предлагает новые количества: пропорционально
увеличивает/уменьшает все товары, затем округляет до 0,5 и при необходимости
подправляет, чтобы итог точно попал в допустимый коридор.

Запуск:
  python fit_basket.py
Ничего не записывает: результат нужно перенести в products.toml вручную (строки qty = ...).
"""
from __future__ import annotations

import argparse
import tomllib
from pathlib import Path

from filters_common import read_csv, to_float

try:
    from filters_common import explain_toml_error
except ImportError:                      # у вас старая версия filters_common.py - не страшно
    def explain_toml_error(path, error):
        return f"Ошибка в файле {path}: {error}. Названия в [скобках] пишите латиницей."


def basket_total(prices: dict[str, float], qty: dict[str, float]) -> float:
    """Стоимость корзины: сумма (цена за кг/л x количество)."""
    return sum(prices[g] * qty[g] for g in qty)


def suggest_quantities(prices: dict[str, float], qty: dict[str, float], limit: float,
                       tolerance: float = 0.05, step: float = 0.5) -> dict[str, float]:
    """
    Новые количества для групп из qty так, чтобы стоимость корзины попала в
    [limit*(1-tolerance), limit*(1+tolerance)]. Количества кратны step (не меньше step).
    """
    lo, hi = limit * (1 - tolerance), limit * (1 + tolerance)
    total = basket_total(prices, qty)
    if total <= 0:
        raise ValueError("Стоимость корзины нулевая: нет цен или количеств")
    scale = limit / total
    new = {g: max(step, round(q * scale / step) * step) for g, q in qty.items()}

    # подправляем шагами по step: недобор - увеличиваем самый дешёвый товар, перебор - уменьшаем самый дорогой
    for _ in range(500):
        current = basket_total(prices, new)
        if lo <= current <= hi:
            break
        if current < lo:
            group = min(new, key=lambda g: prices[g])
            new[group] += step
        else:
            candidates = [g for g in new if new[g] - step >= step]
            if not candidates:
                break
            group = max(candidates, key=lambda g: prices[g])
            new[group] -= step
    return new


def load_latest_prices(csv_path: str | Path, groups: list[str]) -> tuple[str, dict[str, float]]:
    """Самая свежая строка prices.csv, где есть цены ВСЕХ групп."""
    for row in reversed(read_csv(csv_path)):
        prices = {g: to_float(row.get(g)) for g in groups}
        if all(p is not None and p > 0 for p in prices.values()):
            return row.get("date", "?"), prices
    raise ValueError("В prices.csv нет строки с ценами всех групп из products.toml. "
                     "Запустите сбор цен ещё раз (python scrape_prices.py --visible --browser yandex).")


def main() -> None:
    ap = argparse.ArgumentParser(description="Подбор qty под лимит корзины")
    ap.add_argument("--prices", default="output_prices/prices.csv")
    ap.add_argument("--products", default="products.toml")
    args = ap.parse_args()

    try:
        with open(args.products, "rb") as f:
            config = tomllib.load(f)
    except tomllib.TOMLDecodeError as err:
        raise SystemExit(explain_toml_error(args.products, err))
    settings = config.pop("settings", {})
    qty = {group: float(info.get("qty", 1)) for groups in config.values() for group, info in groups.items()}
    limit = settings.get("mrot_rub", 27093) * settings.get("basket_share", 0.25)
    tol = settings.get("tolerance", 0.05)

    try:
        date, prices = load_latest_prices(args.prices, list(qty))
    except (ValueError, FileNotFoundError) as err:
        raise SystemExit(str(err))

    before = basket_total(prices, qty)
    new = suggest_quantities(prices, qty, limit, tol)
    after = basket_total(prices, new)
    print(f"Цены на {date}. Лимит корзины {limit:.0f} ₽ (допустимо {limit*(1-tol):.0f}-{limit*(1+tol):.0f} ₽)")
    print(f"Сейчас: {before:.0f} ₽\n")
    print(f"{'группа':12} {'цена за кг/л':>13} {'qty сейчас':>11} {'qty новое':>10} {'стоимость':>10}")
    for group in qty:
        print(f"{group:12} {prices[group]:13.2f} {qty[group]:11.1f} {new[group]:10.1f} {prices[group]*new[group]:10.0f}")
    status = "в лимите" if limit * (1 - tol) <= after <= limit * (1 + tol) else "ВНЕ лимита"
    print(f"\nИтого с новыми количествами: {after:.0f} ₽ ({status})")
    print("\nПерепишите в products.toml строки qty:")
    for group in qty:
        print(f"  {group}: qty = {new[group]:g}")


if __name__ == "__main__":
    main()
