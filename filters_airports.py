"""
АЭРОПОРТЫ: очистка данных и фильтры.

Данные хранятся как словарь  {ICAO: запись}, запись - словарь:
    icao, latitude, longitude, status ('open'/'close'), type, country,
    elevation_ft, timezone (целое, например 3), runways: [{id, length_ft, surface}], runways_count

Каждая функция решает одну задачу и возвращает НОВЫЙ словарь (копии записей).
Исходный файл и переданные данные не меняются.

Быстрый старт:
    from filters_airports import *
    airports = load_airports("output/airports.json")
    finland = filter_by_region(airports, "Finland")
    long_rw = filter_by_runway(finland, 6000, 15000)
    reserve = list_of_rezerv_aeroports((60.3, 24.9), (56.9, 24.0), delta=100, data=airports)
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

from filters_common import (as_list, clean_text, drop_duplicates, haversine_km, normalize_text,
                            read_csv, route_geometry, to_float, to_int, write_csv)

Airports = dict[str, dict[str, Any]]
DEFAULT_PATH = "output/airports.json"


# ============================ ОЧИСТКА ============================
def _pick(record: dict, *names: str) -> Any:
    """Первое непустое значение из нескольких возможных названий колонки."""
    for name in names:
        if name in record and record[name] not in (None, ""):
            return record[name]
    return None


def _parse_timezone(value: Any) -> int | None:
    """'+3' / 'UTC+3' / 3.0 -> 3 (целое число часов)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return to_int(value)
    match = re.search(r"([+-]?\d+(?:[.,]\d+)?)", str(value))
    return to_int(match.group(1)) if match else None


def _normalize_status(value: Any) -> str | None:
    text = normalize_text(value)
    if text in ("open", "opened", "открыт", "открыто"):
        return "open"
    if text in ("close", "closed", "закрыт", "закрыто"):
        return "close"
    return None


def _clean_runways(raw: Any) -> list[dict[str, Any]]:
    runways = []
    for runway in as_list(raw):
        if not isinstance(runway, dict):
            continue
        runways.append({
            "id": clean_text(_pick(runway, "id", "ID", "name")),
            "length_ft": to_int(_pick(runway, "length_ft", "length", "Length")),
            "surface": clean_text(_pick(runway, "surface", "Surface")).lower() or None,
        })
    return runways


def _quality(record: dict) -> float:
    """Чем больше заполнено, тем лучше (для выбора лучшего из дубликатов)."""
    score = sum(1 for r in record["runways"] if r["length_ft"] is not None)
    score += sum(1 for k in ("elevation_ft", "timezone", "country", "type") if record.get(k) not in (None, ""))
    return score


def clean_airports(raw: Iterable[dict], report: dict | None = None) -> Airports:
    """
    Приводит сырые записи к единому виду:
      * типы: широта/долгота - float, высота и часовой пояс - int, длина полосы - int;
      * статус - только 'open'/'close'; названия без лишних пробелов;
      * записи с неверными координатами отбрасываются;
      * дубликаты по ICAO удаляются (остаётся наиболее полная запись).
    Если передать словарь report, в нём будет статистика очистки.
    """
    cleaned, invalid, total = [], 0, 0
    for record in raw:
        total += 1
        icao = clean_text(_pick(record, "icao", "ICAO", "ident")).upper()
        lat = to_float(_pick(record, "latitude", "Latitude", "latitude_deg"))
        lon = to_float(_pick(record, "longitude", "Longitude", "longitude_deg"))
        if not icao or lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            invalid += 1
            continue
        runways = _clean_runways(record.get("runways"))
        cleaned.append({
            "icao": icao,
            "latitude": lat,
            "longitude": lon,
            "status": _normalize_status(_pick(record, "status", "Status")),
            "type": clean_text(_pick(record, "type", "Type")).lower(),
            "country": clean_text(_pick(record, "country", "Country")),
            "elevation_ft": to_int(_pick(record, "elevation_ft", "elevation", "Elevation")),
            "timezone": _parse_timezone(_pick(record, "timezone", "Timezone")),
            "runways": runways,
            "runways_count": len(runways),
        })
    unique, removed = drop_duplicates(cleaned, key=lambda r: r["icao"], quality=_quality)
    if report is not None:
        report.update({"input": total, "invalid_records": invalid,
                       "duplicates_removed": removed, "output": len(unique)})
    return {r["icao"]: r for r in unique}


def load_airports(path: str | Path = DEFAULT_PATH, runways_path: str | Path | None = None,
                  report: dict | None = None) -> Airports:
    """
    Читает .json (список аэропортов с вложенными полосами) или .csv
    (airports.csv + runways.csv рядом) и возвращает очищенный словарь.
    Исходные файлы не изменяются.
    """
    path = Path(path)
    if path.suffix.lower() == ".json":
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    else:
        raw = read_csv(path)
        rw_path = Path(runways_path) if runways_path else path.with_name("runways.csv")
        if rw_path.exists():
            by_icao: dict[str, list[dict]] = {}
            for row in read_csv(rw_path):
                by_icao.setdefault(clean_text(row.get("icao")).upper(), []).append(row)
            for record in raw:
                record["runways"] = by_icao.get(clean_text(record.get("icao")).upper(), [])
    return clean_airports(raw, report)


def save_cleaned(data: Airports, name: str = "airports_clean.csv") -> Path:
    """Сохраняет очищенные аэропорты отдельным файлом cleaned/ (исходники не трогает)."""
    rows = [{k: v for k, v in r.items() if k != "runways"} for r in data.values()]
    return write_csv(rows, name)


# ============================ ФИЛЬТРЫ ============================
def _copy(record: dict) -> dict:
    new = dict(record)
    new["runways"] = [dict(r) for r in record.get("runways", [])]
    return new


def _subset(data: Airports, predicate) -> Airports:
    return {key: _copy(rec) for key, rec in data.items() if predicate(rec)}


def filter_by_region(data: Airports, region_name: str | list[str]) -> Airports:
    """Аэропорты нужных регионов. В наших данных регион = страна (Finland, Russia ...)."""
    wanted = {normalize_text(n) for n in as_list(region_name)}
    return _subset(data, lambda r: normalize_text(r["country"]) in wanted)


def filter_by_runway(data: Airports, min_len: int, max_len: int | None = None, *,
                     require_all: bool = False) -> Airports:
    """
    Аэропорты, у которых есть полоса длиной min_len..max_len футов.
    require_all=True: подходить должны ВСЕ полосы аэропорта.
    """
    def fits(rw: dict) -> bool:
        length = rw["length_ft"]
        return length is not None and length >= min_len and (max_len is None or length <= max_len)

    def check(rec: dict) -> bool:
        runways = rec["runways"]
        if not runways:
            return False
        return all(map(fits, runways)) if require_all else any(map(fits, runways))
    return _subset(data, check)


def filter_by_status(data: Airports, status: str = "open") -> Airports:
    """Только открытые ('open') или закрытые ('close') аэропорты."""
    wanted = _normalize_status(status)
    return _subset(data, lambda r: r["status"] == wanted)


def filter_by_type(data: Airports, types: str | list[str]) -> Airports:
    """По типу: large_airport, medium_airport, small_airport, heliport ..."""
    wanted = {normalize_text(t) for t in as_list(types)}
    return _subset(data, lambda r: normalize_text(r["type"]) in wanted)


def filter_by_elevation(data: Airports, min_ft: int | None = None, max_ft: int | None = None) -> Airports:
    """Высота над уровнем моря в футах (записи без высоты отбрасываются)."""
    def check(rec: dict) -> bool:
        h = rec["elevation_ft"]
        return h is not None and (min_ft is None or h >= min_ft) and (max_ft is None or h <= max_ft)
    return _subset(data, check)


def filter_by_timezone(data: Airports, timezone: int | list[int]) -> Airports:
    """Часовой пояс (целое число часов от UTC, например 3)."""
    wanted = {to_int(t) for t in as_list(timezone)}
    return _subset(data, lambda r: r["timezone"] in wanted)


def filter_by_surface(data: Airports, surfaces: str | list[str]) -> Airports:
    """Аэропорты, у которых есть полоса с таким покрытием (asphalt, concrete, grass ...)."""
    wanted = [normalize_text(s) for s in as_list(surfaces)]
    return _subset(data, lambda r: any(
        r_["surface"] and any(w in normalize_text(r_["surface"]) for w in wanted)
        for r_ in r["runways"]))


def filter_by_runway_count(data: Airports, min_count: int = 1, max_count: int | None = None) -> Airports:
    """По числу взлётных полос."""
    return _subset(data, lambda r: r["runways_count"] >= min_count
                   and (max_count is None or r["runways_count"] <= max_count))


def filter_by_bbox(data: Airports, lat_min: float, lat_max: float,
                   lon_min: float, lon_max: float) -> Airports:
    """Аэропорты внутри прямоугольника координат."""
    return _subset(data, lambda r: lat_min <= r["latitude"] <= lat_max
                   and lon_min <= r["longitude"] <= lon_max)


def filter_by_distance(data: Airports, point: tuple[float, float], radius_km: float) -> Airports:
    """Аэропорты в радиусе radius_km километров от точки (широта, долгота)."""
    return _subset(data, lambda r: haversine_km(point, (r["latitude"], r["longitude"])) <= radius_km)


# ====================== ТИПИЧНАЯ ЗАДАЧА: ПО МАРШРУТУ ======================
def list_of_rezerv_aeroports(start_point: tuple[float, float], end_point: tuple[float, float],
                             delta: int = 100, *, data: Airports | None = None,
                             min_runway_ft: int | None = None, only_open: bool = True,
                             types: str | list[str] | None = None,
                             surfaces: str | list[str] | None = None,
                             exclude: Iterable[str] = (), limit: int | None = None,
                             only_between: bool = False, icao_only: bool = False) -> list[str]:
    """
    Запасные аэропорты вдоль маршрута start_point -> end_point (дуга большого круга):
    все аэропорты не дальше delta км от линии маршрута, в порядке следования.

    Параметры отбора: min_runway_ft (самая длинная полоса не короче), only_open,
    types, surfaces, exclude (коды ICAO, которые не нужны), limit (сколько вернуть).
    only_between=True: только аэропорты МЕЖДУ точками (без тех, что лежат позади старта
    или за финишем, хотя и в пределах delta км от них).
    icao_only=True: только настоящие коды ICAO из 4 букв (без внутренних вроде RU-0015).
    Если data не передан, данные читаются из output/airports.json.
    """
    airports = data if data is not None else load_airports()
    if only_open:
        airports = filter_by_status(airports, "open")
    if types:
        airports = filter_by_type(airports, types)
    if surfaces:
        airports = filter_by_surface(airports, surfaces)
    if min_runway_ft:
        airports = filter_by_runway(airports, min_runway_ft)
    skip = {clean_text(x).upper() for x in exclude}

    found = []
    for icao, rec in airports.items():
        if icao in skip or (icao_only and not re.fullmatch(r"[A-Z]{4}", icao)):
            continue
        dist, along, total = route_geometry((rec["latitude"], rec["longitude"]), start_point, end_point)
        if dist > delta:
            continue
        if only_between and not (-0.5 <= along <= total + 0.5):
            continue
        found.append((along, icao))
    found.sort()
    result = [icao for _, icao in found]
    return result[:limit] if limit else result


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PATH
    stats: dict = {}
    base = load_airports(path, report=stats)
    print("Очистка:", stats)
    print("Открытых:", len(filter_by_status(base, "open")))
    print("С полосой от 8000 футов:", len(filter_by_runway(base, 8000)))
