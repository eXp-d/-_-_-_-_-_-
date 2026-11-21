"""
ДЕМОНСТРАЦИЯ фильтров по аэропортам на реальных данных.

Запуск:
  python demo_airports.py                          # output/airports.json, маршрут Москва -> Санкт-Петербург
  python demo_airports.py output_scraped/airports.json
  python demo_airports.py --start 60.3,24.9 --end 56.9,24.0 --delta 80

Исходный файл не изменяется: читаем и считаем, очищенные копии не пишем.
"""
import argparse
from collections import Counter
from pathlib import Path

import filters_airports as fa


def longest_runway(record: dict) -> int:
    return max((r["length_ft"] or 0 for r in record["runways"]), default=0)


def parse_point(text: str) -> tuple[float, float]:
    lat, lon = text.split(",")
    return float(lat), float(lon)


def main() -> None:
    ap = argparse.ArgumentParser(description="Демонстрация фильтров по аэропортам")
    ap.add_argument("path", nargs="?", default="output/airports.json")
    ap.add_argument("--start", default="55.9726,37.4146", help="широта,долгота (по умолчанию Шереметьево)")
    ap.add_argument("--end", default="59.8003,30.2625", help="широта,долгота (по умолчанию Пулково)")
    ap.add_argument("--delta", type=int, default=100, help="ширина коридора, км")
    ap.add_argument("--between", action="store_true", help="только аэропорты между точками маршрута")
    ap.add_argument("--icao-only", action="store_true", help="только коды ICAO из 4 букв")
    args = ap.parse_args()

    if not Path(args.path).exists():
        raise SystemExit(f"Файл {args.path} не найден. Укажите путь к airports.json или airports.csv.")

    # 1. очистка
    report: dict = {}
    airports = fa.load_airports(args.path, report=report)
    print("1. ОЧИСТКА:", report)
    print("   типы аэропортов:", dict(Counter(a["type"] for a in airports.values()).most_common(5)))

    # 2. фильтры
    open_airports = fa.filter_by_status(airports, "open")
    print(f"\n2. ФИЛЬТРЫ: открытых аэропортов {len(open_airports)} из {len(airports)}")
    for country in ("Russia", "Finland"):
        part = fa.filter_by_region(airports, country)
        long_rw = fa.filter_by_runway(part, 8000, 20000)
        print(f"   {country}: аэропортов {len(part)}, из них с полосой 8000-20000 футов: {len(long_rw)}")
    print("   с покрытием 'asphalt' и 3+ полосами:",
          len(fa.filter_by_runway_count(fa.filter_by_surface(airports, "asphalt"), 3)))

    # 3. типичная задача: запасные аэропорты вдоль маршрута
    start, end = parse_point(args.start), parse_point(args.end)
    reserve = fa.list_of_rezerv_aeroports(
        start, end, delta=args.delta, data=airports, min_runway_ft=6000,
        types=["large_airport", "medium_airport"], only_between=args.between, icao_only=args.icao_only)
    print(f"\n3. ЗАПАСНЫЕ АЭРОПОРТЫ вдоль маршрута {start} -> {end}, коридор {args.delta} км:")
    if not reserve:
        print("   подходящих аэропортов не найдено")
    for icao in reserve[:20]:
        a = airports[icao]
        print(f"   {icao:6} {a['country'][:24]:24} {a['type']:16} полоса до {longest_runway(a)} футов")
    if len(reserve) > 20:
        print(f"   ... и ещё {len(reserve) - 20}")


if __name__ == "__main__":
    main()
