"""
Проверки модулей фильтров на ИСКУССТВЕННЫХ данных (не на реальных).
Запуск:  python test_filters.py
Если всё хорошо, в конце напишет "ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ".
"""
import copy
import random
from datetime import date, timedelta

import filters_airports as fa
import filters_elections as fe
import filters_retail as fr
import fit_basket as fb

passed = 0


def check(condition, message):
    global passed
    assert condition, "ОШИБКА: " + message
    passed += 1


# ----------------------------- АЭРОПОРТЫ -----------------------------
def rw(rid, length, surface="asphalt"):
    return {"id": rid, "length_ft": length, "surface": surface}


RAW_AIRPORTS = [
    {"icao": "EFHK", "latitude": "60.3172", "longitude": "24.9633", "status": "open", "type": "large_airport",
     "country": "Finland", "elevation_ft": "179", "timezone": "+3",
     "runways": [rw("04R/22L", "11285"), rw("15/33", "9744")]},
    {"icao": "efhk", "latitude": 60.3172, "longitude": 24.9633, "status": "open", "type": "large_airport",
     "country": "Finland", "elevation_ft": None, "timezone": None, "runways": []},          # дубликат, менее полный
    {"icao": "EETN", "latitude": 59.4133, "longitude": 24.8328, "status": "open", "type": "large_airport",
     "country": "Estonia", "elevation_ft": 131, "timezone": "+2", "runways": [rw("08/26", 10066)]},
    {"icao": "EEPU", "latitude": 58.4189, "longitude": 24.4728, "status": "closed", "type": "small_airport",
     "country": " Estonia ", "elevation_ft": "N/A", "timezone": "UTC+2", "runways": [rw("02/20", 3000, "grass")]},
    {"icao": "EVRA", "latitude": 56.9236, "longitude": 23.9711, "status": "open", "type": "large_airport",
     "country": "Latvia", "elevation_ft": 36, "timezone": "+2", "runways": [rw("18/36", 8858)]},
    {"icao": "ESSA", "latitude": 59.6519, "longitude": 17.9186, "status": "open", "type": "large_airport",
     "country": "Sweden", "elevation_ft": 137, "timezone": "+1", "runways": [rw("01L/19R", 10830)]},
    {"icao": "BAD1", "latitude": "abc", "longitude": "1", "status": "open", "type": "x", "country": "?"},
    {"icao": "BAD2", "latitude": "95", "longitude": "10", "status": "open", "type": "x", "country": "?"},
]


def test_airports():
    original = copy.deepcopy(RAW_AIRPORTS)
    report = {}
    airports = fa.clean_airports(RAW_AIRPORTS, report)
    check(RAW_AIRPORTS == original, "очистка изменила исходные данные")
    check(report == {"input": 8, "invalid_records": 2, "duplicates_removed": 1, "output": 5}, f"отчёт очистки {report}")
    check(set(airports) == {"EFHK", "EETN", "EEPU", "EVRA", "ESSA"}, "состав после очистки")
    check(len(airports["EFHK"]["runways"]) == 2, "из дубликатов осталась наиболее полная запись")
    a = airports["EFHK"]
    check(isinstance(a["latitude"], float) and a["elevation_ft"] == 179 and a["timezone"] == 3, "типы EFHK")
    check(airports["EEPU"]["elevation_ft"] is None and airports["EEPU"]["status"] == "close", "мусор -> None, closed -> close")
    check(airports["EEPU"]["country"] == "Estonia" and airports["EEPU"]["timezone"] == 2, "пробелы и UTC+2")

    snapshot = copy.deepcopy(airports)
    check(set(fa.filter_by_region(airports, ["finland", "ESTONIA"])) == {"EFHK", "EETN", "EEPU"}, "filter_by_region")
    check(set(fa.filter_by_runway(airports, 8000, 10500)) == {"EFHK", "EETN", "EVRA"}, "filter_by_runway")
    check(set(fa.filter_by_runway(airports, 8000, 10500, require_all=True)) == {"EETN", "EVRA"}, "require_all")
    check(set(fa.filter_by_surface(airports, "grass")) == {"EEPU"}, "filter_by_surface")
    check(set(fa.filter_by_status(airports, "open")) == {"EFHK", "EETN", "EVRA", "ESSA"}, "filter_by_status")
    check(set(fa.filter_by_type(airports, "small_airport")) == {"EEPU"}, "filter_by_type")
    check(set(fa.filter_by_timezone(airports, 2)) == {"EETN", "EEPU", "EVRA"}, "filter_by_timezone")
    check(set(fa.filter_by_elevation(airports, 100, 200)) == {"EFHK", "EETN", "ESSA"}, "filter_by_elevation")
    check(set(fa.filter_by_runway_count(airports, 2)) == {"EFHK"}, "filter_by_runway_count")
    check(set(fa.filter_by_bbox(airports, 56, 61, 23, 26)) == {"EFHK", "EETN", "EEPU", "EVRA"}, "filter_by_bbox")
    check(set(fa.filter_by_distance(airports, (60.3172, 24.9633), 100)) == {"EFHK"}, "filter_by_distance 100 км")
    check(set(fa.filter_by_distance(airports, (60.3172, 24.9633), 110)) == {"EFHK", "EETN"}, "filter_by_distance 110 км")
    check(airports == snapshot, "фильтры изменили переданные данные")
    subset = fa.filter_by_region(airports, "Finland")
    subset["EFHK"]["runways"][0]["length_ft"] = 1
    check(airports["EFHK"]["runways"][0]["length_ft"] == 11285, "результат фильтра связан с оригиналом")

    start, end = (60.3172, 24.9633), (56.9236, 23.9711)
    route = fa.list_of_rezerv_aeroports(start, end, delta=100, data=airports)
    check(route == ["EFHK", "EETN", "EVRA"], f"маршрут: {route}")
    route_all = fa.list_of_rezerv_aeroports(start, end, 100, data=airports, only_open=False)
    check(route_all == ["EFHK", "EETN", "EEPU", "EVRA"], f"маршрут с закрытыми: {route_all}")
    check(fa.list_of_rezerv_aeroports(start, end, 100, data=airports, min_runway_ft=9000) == ["EFHK", "EETN"],
          "маршрут с длиной полосы")
    check("ESSA" not in route, "Стокгольм не в коридоре")
    check(fa.list_of_rezerv_aeroports(start, end, 5, data=airports) == ["EFHK", "EVRA"],
          "узкий коридор 5 км: только начало и конец маршрута")
    check(fa.list_of_rezerv_aeroports(start, end, 20, data=airports) == ["EFHK", "EETN", "EVRA"],
          "коридор 20 км: Таллин (8,6 км от линии)")
    check(fa.list_of_rezerv_aeroports(start, end, 100, data=airports, exclude=["efhk"]) == ["EETN", "EVRA"],
          "exclude")

    behind = {"icao": "EFHV", "latitude": 60.6544, "longitude": 24.8811, "status": "open",
              "type": "medium_airport", "country": "Finland", "elevation_ft": 430, "timezone": "+3",
              "runways": [rw("01/19", 3280)]}
    local = {"icao": "FI-0001", "latitude": 59.9, "longitude": 24.9, "status": "open",
             "type": "small_airport", "country": "Finland", "elevation_ft": 10, "timezone": "+3",
             "runways": [rw("09/27", 2000)]}
    more = fa.clean_airports(RAW_AIRPORTS + [behind, local])
    default = fa.list_of_rezerv_aeroports(start, end, 100, data=more)
    check("EFHV" in default and default.index("EFHV") < default.index("EFHK"), "аэропорт позади старта идёт первым")
    between = fa.list_of_rezerv_aeroports(start, end, 100, data=more, only_between=True)
    check("EFHV" not in between and "EFHK" in between and "EVRA" in between, "only_between убирает аэропорты позади старта")
    check("FI-0001" in default and "FI-0001" not in fa.list_of_rezerv_aeroports(start, end, 100, data=more, icao_only=True),
          "icao_only убирает внутренние коды")


# ------------------------------- ВЫБОРЫ -------------------------------
def make_uik(region, tik, number, voters, turnout, er_share):
    participated = round(voters * turnout)
    invalid = round(participated * 0.01)
    valid = participated - invalid
    er = round(valid * er_share)
    rest = valid - er
    others = [rest // 9 + (1 if i < rest % 9 else 0) for i in range(9)]
    row = {"federal_district": "ЦФО", "region": region, "oik": "", "tik": tik, "uik_name": f"УИК №{number}",
           "uik_number": str(number), "url": "u", "line_1": voters, "line_2": voters, "line_3": 0,
           "line_4": participated, "line_5": 0, "line_6": voters - participated, "line_7": 0,
           "line_8": participated, "line_9": invalid, "line_10": valid, "line_11": 0, "line_12": 0}
    for i, votes in enumerate([er] + others):
        row[f"line_{13 + i}"] = votes
    row["check_ok"] = "True"
    row["inferred_lines"] = ""
    return {k: (str(v) if isinstance(v, int) else v) for k, v in row.items()}


def build_elections():
    rng = random.Random(7)
    rows = []
    for n in range(1, 21):
        rows.append(make_uik("Султания", "ТИК-С", n, rng.randint(1500, 3000), rng.uniform(0.94, 0.97), rng.uniform(0.90, 0.95)))
    for n in range(1, 31):
        rows.append(make_uik("Норма", "ТИК-Н", n, rng.randint(1500, 3000), rng.uniform(0.30, 0.40), rng.uniform(0.35, 0.45)))
    rows.append(make_uik("Норма", "ТИК-Н", 999, 2000, 0.97, 0.96))       # аномальный участок
    for n in range(1, 4):
        rows.append(make_uik("Малый", "ТИК-М", n, 2000, 0.96, 0.95))     # мало участков
    bad = dict(rows[0])
    bad.update(line_5="", check_ok="False")                              # плохой дубликат первого УИК
    rows.append(bad)
    value = int(rows[1]["line_1"])
    rows[1]["line_1"] = f"{value:,}".replace(",", " ")                   # то же число, записанное с пробелом
    build_elections.spaced = value
    return rows


def test_elections():
    raw = build_elections()
    original = copy.deepcopy(raw)
    report = {}
    data = fe.clean_elections(raw, report)
    check(raw == original, "очистка выборов изменила исходные данные")
    check(report["duplicates_removed"] == 1 and report["output"] == 54, f"отчёт очистки {report}")
    first = [r for r in data if r["region"] == "Султания" and r["uik_number"] == "1"]
    check(len(first) == 1 and first[0]["check_ok"] is True and first[0]["line_5"] == 0, "остался лучший дубликат")
    check(all(isinstance(r["line_1"], int) for r in data), "line_1 - int (даже '3 107')")
    spaced = [r for r in data if r["uik_number"] == "2" and r["region"] == "Султания"][0]
    check(spaced["line_1"] == build_elections.spaced, "число с пробелом ('2 345') -> 2345")

    snapshot = copy.deepcopy(data)
    check({r["region"] for r in fe.filter_by_region(data, "султания")} == {"Султания"}, "filter_by_region")
    check(len(fe.filter_by_region(data, ["Норма", "Малый"])) == 34, "несколько регионов")
    check(len(fe.filter_by_federal_district(data, "цфо")) == 54, "filter_by_federal_district")
    check(len(fe.filter_by_tik(data, "тик-н")) == 31, "filter_by_tik")
    check(len(fe.filter_by_uik_numbers(data, [999])) == 1, "filter_by_uik_numbers")
    check(len(fe.filter_by_turnout(data, min_turnout=0.9)) == 24, "filter_by_turnout")
    check(len(fe.filter_by_voters(data, max_voters=1600)) > 0, "filter_by_voters")
    check(len(fe.filter_by_party_share(data, 13, min_share=0.9)) == 24, "filter_by_party_share")
    check(len(fe.filter_valid_protocols(data)) == 54 and len(fe.filter_complete(data)) == 54, "valid/complete")
    check(data == snapshot, "фильтры выборов изменили данные")

    sultans = fe.find_electoral_sultanates(data)
    check([s["region"] for s in sultans] == ["Султания"], f"султанаты: {[s['region'] for s in sultans]}")
    check(0.94 <= sultans[0]["turnout"] <= 0.97, "явка султаната")
    atypical = fe.find_atypical_uik(data, "Норма")
    check(atypical and atypical[0]["uik_id"] == "Норма|999", f"нетипичные УИК: {atypical[:1]}")
    check(fe.find_atypical_uik(data, "Малый") == [], "в малом регионе оценка невозможна")
    non_sultan = fe.atypical_uik_in_non_sultanates(data)
    check(set(non_sultan) == {"Норма"}, f"только не-султанаты: {set(non_sultan)}")

    reference = {f"Норма|{n}" for n in range(1, 33)}                     # эталон: 1..32
    result = fe.check_completeness([r for r in data if r["region"] == "Норма"], reference)
    check(result["reference_total"] == 32 and result["matched"] == 30, f"полнота: {result}")
    check(result["missing"] == ["Норма|31", "Норма|32"] and result["extra"] == ["Норма|999"], "missing/extra")
    check(result["completeness_pct"] == 93.8, f"процент {result['completeness_pct']}")
    by_numbers = fe.check_completeness(data[:5], {"1", "2", "3", "77"})
    check(by_numbers["missing"] == ["77"], "эталон из одних номеров")


# ------------------------------- РИТЕЙЛ -------------------------------
def build_prices():
    rows = []
    start = date(2026, 10, 5)
    for week in range(5):
        day = start + timedelta(days=7 * week)
        rows.append({"n": str(week + 1), "date": day.isoformat(),
                     "milk": f"{100 * 1.01 ** week:.4f}", "rice": f"{200 * 0.995 ** week:.4f}",
                     "chicken": "500", "basket_total": "1", "basket_ok": "False"})
    rows.append({"n": "99", "date": start.isoformat(), "milk": "", "rice": "abc", "chicken": "-5",
                 "basket_total": "", "basket_ok": ""})                    # дубликат даты, мусор
    return rows


def test_retail():
    raw = build_prices()
    original = copy.deepcopy(raw)
    categories = {"milk": "dairy", "rice": "cereals", "chicken": "meat"}
    qty = {"milk": 6.0, "rice": 2.0, "chicken": 3.0}
    report = {}
    data = fr.clean_prices(raw, categories, qty, report)
    check(raw == original, "очистка цен изменила исходные данные")
    check(report["duplicates_removed"] == 3 and report["records"] == 15, f"отчёт очистки {report}")
    check(all(isinstance(r["date"], date) for r in data), "date - тип date")
    check(all(r["price"] is None or r["price"] > 0 for r in data), "цены положительные или None")

    snapshot = copy.deepcopy(data)
    check({r["group"] for r in fr.filter_by_group(data, "MILK")} == {"milk"}, "filter_by_group")
    check({r["category"] for r in fr.filter_by_category(data, ["dairy", "meat"])} == {"dairy", "meat"}, "по категории")
    period = fr.filter_by_period(data, date(2026, 10, 12), date(2026, 10, 19))
    check({r["date"] for r in period} == {date(2026, 10, 12), date(2026, 10, 19)}, "filter_by_period (границы включены)")
    check(len(fr.filter_by_price_range(data, 150, 600)) == 10, "filter_by_price_range")
    check(len(fr.filter_last_dates(data, 2)) == 6, "filter_last_dates")
    check(data == snapshot, "фильтры цен изменили данные")

    milk = fr.weekly_inflation(data, "milk")
    check(len(milk) == 4 and all(abs(m["inflation_pct"] - 1.0) < 0.01 for m in milk), f"недельная инфляция молока {milk}")
    basket = fr.weekly_inflation(data)
    check(len(basket) == 4 and basket[0]["inflation_pct"] != 0, "недельная инфляция корзины")
    by_group = fr.inflation_by_group(data)
    check(abs(by_group["milk"]["weekly_avg_pct"] - 1.0) < 0.01 and abs(by_group["rice"]["weekly_avg_pct"] + 0.5) < 0.01
          and abs(by_group["chicken"]["change_pct"]) < 1e-9, f"инфляция по группам {by_group}")
    ranking = fr.compare_category_growth(data)
    check([r["category"] for r in ranking] == ["dairy", "meat", "cereals"], f"ранжирование: {ranking}")
    check([r["direction"] for r in ranking] == ["рост", "без изменений", "падение"], "направления")
    check(fr.weekly_inflation(fr.filter_last_dates(data, 1)) == [], "одна дата - инфляции нет")

    # на последнюю дату цена молока не собрана: расчёт идёт по общим товарам (рис и курица)
    gap_rows = build_prices()[:5]
    gap_rows[4]["milk"] = ""
    gap_data = fr.clean_prices(gap_rows, categories, qty)
    gap_infl = fr.weekly_inflation(gap_data)
    check(len(gap_infl) == 4 and gap_infl[-1]["groups_used"] == 2 and gap_infl[0]["groups_used"] == 3,
          f"пропуск товара: {gap_infl}")
    expected = ((2 * 200 * 0.995 ** 4 + 1500) / (2 * 200 * 0.995 ** 3 + 1500) - 1) * 100
    check(abs(gap_infl[-1]["inflation_pct"] - expected) < 1e-3, "значение по общим товарам")
    check(fr.inflation_by_category(gap_data)["dairy"]["change_pct"] is not None, "категория с пропуском")


def test_fit_basket():
    import tempfile
    from pathlib import Path
    prices = {"milk": 108.0, "eggs": 217.0, "chicken": 550.0, "rice": 367.0,
              "bread": 257.0, "sugar": 83.0, "pelmeni": 470.0, "potato": 55.0}
    qty = {"milk": 13, "eggs": 2.5, "chicken": 6, "rice": 3, "bread": 6, "sugar": 3, "pelmeni": 3, "potato": 12}
    limit = 39730 * 0.25
    new = fb.suggest_quantities(prices, qty, limit)
    total = fb.basket_total(prices, new)
    check(limit * 0.95 <= total <= limit * 1.05, f"корзина вне лимита: {total}")
    check(all(v >= 0.5 and (v * 2) == int(v * 2) for v in new.values()), "количества кратны 0,5")
    cheap = {"a": 10.0, "b": 20.0}                                  # сильный недобор: нужно много увеличить
    fitted = fb.suggest_quantities(cheap, {"a": 1, "b": 1}, 1000)
    check(950 <= fb.basket_total(cheap, fitted) <= 1050, "недобор исправлен")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "prices.csv"
        path.write_text("n,date,milk,eggs,basket_total,basket_ok\n1,2026-10-05,100,200,,\n2,2026-10-12,105,,,\n",
                        encoding="utf-8")
        date_found, found = fb.load_latest_prices(path, ["milk", "eggs"])
        check(date_found == "2026-10-05" and found == {"milk": 100.0, "eggs": 200.0},
              "берётся последняя строка с ценами всех групп")


if __name__ == "__main__":
    test_airports()
    test_elections()
    test_retail()
    test_fit_basket()
    print(f"ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ ({passed})")
