"""
Общие помощники для модулей фильтров (аэропорты, выборы, ритейл).

Главное правило: ИСХОДНЫЕ ДАННЫЕ НЕ МЕНЯЕМ. Файлы мы только читаем, а все функции
возвращают НОВЫЕ структуры (копии), а не правят то, что им передали.
Очищенные данные при желании сохраняются отдельно (папка cleaned/).
"""
from __future__ import annotations

import csv
import math
import re
import statistics
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Iterable

EARTH_RADIUS_KM = 6371.0088
CLEANED_DIR = Path("cleaned")


# ----------------------- приведение типов -----------------------
def to_int(value: Any, default: int | None = None) -> int | None:
    """'1 299' -> 1299, '12,0' -> 12, '', None, 'nan' -> default."""
    if value is None or isinstance(value, bool):
        return default
    try:
        if isinstance(value, str):
            text = value.strip().replace("\u00a0", "").replace(" ", "")
            if text.lower() in ("", "-", "none", "nan", "null"):
                return default
            return int(round(float(text.replace(",", "."))))
        return int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def to_float(value: Any, default: float | None = None) -> float | None:
    """'55,97' -> 55.97, '', None, 'nan' -> default."""
    if value is None or isinstance(value, bool):
        return default
    try:
        if isinstance(value, str):
            text = value.strip().replace("\u00a0", "").replace(" ", "")
            if text.lower() in ("", "-", "none", "nan", "null"):
                return default
            result = float(text.replace(",", "."))
        else:
            result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


def to_bool(value: Any) -> bool | None:
    """'True'/'1'/'да' -> True, 'False'/'0'/'нет' -> False, пусто -> None."""
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("true", "1", "yes", "y", "да", "ok"):
        return True
    if text in ("false", "0", "no", "n", "нет"):
        return False
    return None


def to_date(value: Any) -> date | None:
    """Принимает date/datetime или строку ('2026-10-17', '17.10.2026')."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def clean_text(value: Any) -> str:
    """Строка без лишних пробелов; None -> ''."""
    return re.sub(r"\s+", " ", str(value)).strip() if value is not None else ""


def normalize_text(value: Any) -> str:
    """Для сравнения: без регистра, 'ё'='е', все тире одинаковые, пробелы схлопнуты."""
    text = clean_text(value).replace("ё", "е").replace("Ё", "Е")
    for dash in ("–", "—", "−"):
        text = text.replace(dash, "-")
    return text.casefold()


def as_list(value: Any) -> list[Any]:
    """'abc' -> ['abc'], 2 -> [2], ['a','b'] -> ['a','b'], None -> []."""
    if value is None:
        return []
    if isinstance(value, (str, bytes)):
        return [value]
    try:
        return list(value)
    except TypeError:                      # одиночное число, дата и т.п.
        return [value]


# -------------------- дубликаты и таблицы --------------------
def drop_duplicates(records: Iterable[dict], key: Callable[[dict], Any],
                    quality: Callable[[dict], float] | None = None) -> tuple[list[dict], int]:
    """
    Убирает дубликаты по ключу. Порядок — по первому появлению ключа.
    Если задан quality, из дубликатов остаётся запись с наибольшим quality
    (при равенстве — первая). Возвращает (новый список, сколько удалено).
    """
    best: dict[Any, dict] = {}
    total = 0
    for record in records:
        total += 1
        k = key(record)
        if k not in best or (quality is not None and quality(record) > quality(best[k])):
            best[k] = record
    return list(best.values()), total - len(best)


def read_csv(path: str | Path) -> list[dict[str, str]]:
    """Читает csv (utf-8, в том числе с BOM). Файл не изменяется."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(records: list[dict], path: str | Path, fieldnames: list[str] | None = None) -> Path:
    """Сохраняет очищенные данные. По умолчанию - в папку cleaned/, не поверх исходников."""
    path = Path(path)
    if not path.is_absolute() and path.parent == Path("."):
        path = CLEANED_DIR / path
    path.parent.mkdir(parents=True, exist_ok=True)
    names = fieldnames or (list(records[0].keys()) if records else [])
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=names, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)
    return path


# ------------------------- география -------------------------
def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Расстояние между точками (широта, долгота) в километрах."""
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))


def _bearing(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    dlon = math.radians(b[1] - a[1])
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return math.atan2(y, x)


def route_geometry(point: tuple[float, float], start: tuple[float, float],
                   end: tuple[float, float]) -> tuple[float, float, float]:
    """
    Положение точки относительно маршрута start -> end по дуге большого круга.
    Возвращает (расстояние до отрезка маршрута, км; путь вдоль маршрута от старта, км;
    длина всего маршрута, км). Если проекция точки выходит за концы отрезка,
    берётся расстояние до ближайшего конца.
    """
    r = EARTH_RADIUS_KM
    total = haversine_km(start, end)
    d13 = haversine_km(start, point) / r
    if total < 1e-6:                                   # старт совпадает с финишем
        return d13 * r, 0.0, 0.0
    theta = _bearing(start, point) - _bearing(start, end)
    cross = math.asin(max(-1.0, min(1.0, math.sin(d13) * math.sin(theta))))
    cos_cross = math.cos(cross)
    ratio = math.cos(d13) / cos_cross if abs(cos_cross) > 1e-12 else 1.0
    along = math.acos(max(-1.0, min(1.0, ratio))) * r
    if math.cos(theta) < 0:
        along = -along
    if 0 <= along <= total:
        dist = abs(cross) * r
    else:
        dist = min(haversine_km(point, start), haversine_km(point, end))
    return dist, along, total


# --------------------------- статистика ---------------------------
def robust_z_scores(values: list[float]) -> list[float]:
    """
    Устойчивые z-оценки (медиана и MAD): не раздуваются от самих выбросов.
    |z| > 3.5 обычно считают сильным отклонением.
    """
    if not values:
        return []
    med = statistics.median(values)
    mad = statistics.median(abs(v - med) for v in values)
    if mad > 0:
        return [(v - med) / (1.4826 * mad) for v in values]
    spread = statistics.pstdev(values)
    if spread > 0:
        return [(v - med) / spread for v in values]
    return [0.0 for _ in values]


# ----------------------------- toml -----------------------------
def explain_toml_error(path: str | Path, error: Exception) -> str:
    """Понятное сообщение, если toml-файл (например products.toml) написан с ошибкой."""
    text = str(error)
    match = re.search(r"line (\d+)", text)
    line_text = ""
    if match:
        try:
            line_text = Path(path).read_text(encoding="utf-8").splitlines()[int(match.group(1)) - 1]
        except Exception:
            pass
    message = f"Ошибка в файле {path}: {text}."
    if line_text:
        message += f"\nПроблемная строка: {line_text!r}"
    message += ("\nПодсказка: названия в [квадратных скобках] пишите латиницей (milk, chicken) "
                "или в кавычках: [\"мясо\".\"курица\"]. Проверьте также лишние символы и скобки.")
    return message
