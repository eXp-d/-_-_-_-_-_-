"""
ВЫБОРЫ 2026: очистка данных, фильтры, проверка полноты, поиск аномалий.

Данные: список записей (Data), одна запись = один УИК. Колонки как в
output_elections/uik_protocols.csv: federal_district, region, oik, tik, uik_name,
uik_number, url, line_1 ... line_22, check_ok, inferred_lines.

Смысл строк протокола (по нему считаются показатели):
    line_1  - избирателей в списке            line_9  - недействительных бюллетеней
    line_10 - действительных бюллетеней       line_13 - «ЕДИНАЯ РОССИЯ»
    line_13 ... line_22 - голоса за партии
Явка = (line_9 + line_10) / line_1 - доля избирателей, чьи бюллетени оказались в ящиках.
Доля партии = голоса партии / line_10 (действительные бюллетени).

Исходный csv не меняется: функции возвращают новые списки.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

from filters_common import (as_list, clean_text, drop_duplicates, normalize_text, read_csv,
                            robust_z_scores, to_bool, to_int, write_csv)

Data = list[dict[str, Any]]
DEFAULT_PATH = "output_elections/uik_protocols.csv"
LINE_COLS = [f"line_{i}" for i in range(1, 23)]
PARTY_LINES = list(range(13, 23))
ER_LINE = 13                                   # «ЕДИНАЯ РОССИЯ»


# ============================ ОЧИСТКА ============================
def uik_id(record: dict) -> str:
    """Уникальный код УИК: 'регион|номер' (номера УИК уникальны только внутри региона)."""
    number = clean_text(record.get("uik_number")) or clean_text(record.get("uik_name"))
    return f"{clean_text(record.get('region'))}|{number}"


def _quality(record: dict) -> float:
    filled = sum(1 for c in LINE_COLS if record.get(c) is not None)
    return filled + (100 if record.get("check_ok") else 0)


def clean_elections(raw: Iterable[dict], report: dict | None = None) -> Data:
    """
    Приводит записи к единому виду:
      * строки line_1..line_22 - int (пусто -> None), check_ok - bool;
      * текстовые поля без лишних пробелов;
      * записи без региона или УИК отбрасываются;
      * дубликаты (регион + ТИК + УИК) удаляются: остаётся лучшая запись
        (с большим числом прочитанных строк и пройденными проверками).
    """
    cleaned, dropped, total = [], 0, 0
    for row in raw:
        total += 1
        region = clean_text(row.get("region"))
        name = clean_text(row.get("uik_name"))
        if not region or not name:
            dropped += 1
            continue
        record: dict[str, Any] = {
            "federal_district": clean_text(row.get("federal_district")),
            "region": region,
            "oik": clean_text(row.get("oik")),
            "tik": clean_text(row.get("tik")),
            "uik_name": name,
            "uik_number": clean_text(row.get("uik_number")),
            "url": clean_text(row.get("url")),
            "check_ok": to_bool(row.get("check_ok")),
            "inferred_lines": clean_text(row.get("inferred_lines")),
        }
        for col in LINE_COLS:
            record[col] = to_int(row.get(col))
        record["uik_id"] = uik_id(record)
        cleaned.append(record)
    unique, removed = drop_duplicates(
        cleaned, key=lambda r: (r["region"], r["tik"], r["uik_name"]), quality=_quality)
    if report is not None:
        report.update({"input": total, "dropped": dropped,
                       "duplicates_removed": removed, "output": len(unique)})
    return unique


def load_elections(path: str | Path = DEFAULT_PATH, report: dict | None = None) -> Data:
    """Читает csv и возвращает очищенные данные (файл не изменяется)."""
    return clean_elections(read_csv(path), report)


def save_cleaned(data: Data, name: str = "elections_clean.csv") -> Path:
    """Сохраняет очищенные данные в cleaned/ (исходники не трогает)."""
    return write_csv(data, name)


# ============================ ПОКАЗАТЕЛИ ============================
def metrics(record: dict, party_line: int = ER_LINE) -> dict[str, Any]:
    """Показатели одного УИК: явка, доля партии, лидер. Нет данных -> None."""
    voters = record.get("line_1")
    invalid, valid = record.get("line_9"), record.get("line_10")
    turnout = share = leader_line = leader_share = None
    if voters and invalid is not None and valid is not None:
        turnout = (invalid + valid) / voters
    votes = {i: record.get(f"line_{i}") for i in PARTY_LINES}
    if valid and all(v is not None for v in votes.values()):
        share = votes[party_line] / valid
        leader_line = max(votes, key=votes.get)
        leader_share = votes[leader_line] / valid
    return {"voters": voters, "turnout": turnout, "party_share": share,
            "leader_line": leader_line, "leader_share": leader_share}


# ============================ ФИЛЬТРЫ ============================
def filter_by_region(data: Data, region_name: str | list[str]) -> Data:
    """УИК нужных регионов (название как на сайте: 'город Москва')."""
    wanted = {normalize_text(n) for n in as_list(region_name)}
    return [dict(r) for r in data if normalize_text(r["region"]) in wanted]


def filter_by_federal_district(data: Data, districts: str | list[str]) -> Data:
    """По федеральному округу: ЦФО, СЗФО, ЮФО, СКФО, ПФО, УФО, СФО, ДФО."""
    wanted = {normalize_text(d) for d in as_list(districts)}
    return [dict(r) for r in data if normalize_text(r["federal_district"]) in wanted]


def filter_by_tik(data: Data, tik_names: str | list[str]) -> Data:
    """По территориальной комиссии (точное название, регистр не важен)."""
    wanted = {normalize_text(n) for n in as_list(tik_names)}
    return [dict(r) for r in data if normalize_text(r["tik"]) in wanted]


def filter_by_uik_numbers(data: Data, numbers: int | str | list[int | str]) -> Data:
    """По номерам УИК (3065, '3065' ...)."""
    wanted = {clean_text(n) for n in as_list(numbers)}
    return [dict(r) for r in data if r["uik_number"] in wanted]


def filter_by_turnout(data: Data, min_turnout: float | None = None,
                      max_turnout: float | None = None) -> Data:
    """По явке (доля 0..1). УИК, где явку посчитать нельзя, отбрасываются."""
    out = []
    for record in data:
        t = metrics(record)["turnout"]
        if t is not None and (min_turnout is None or t >= min_turnout) \
                and (max_turnout is None or t <= max_turnout):
            out.append(dict(record))
    return out


def filter_by_voters(data: Data, min_voters: int | None = None, max_voters: int | None = None) -> Data:
    """По числу избирателей в списке (размер участка)."""
    return [dict(r) for r in data if r["line_1"] is not None
            and (min_voters is None or r["line_1"] >= min_voters)
            and (max_voters is None or r["line_1"] <= max_voters)]


def filter_by_party_share(data: Data, party_line: int, min_share: float | None = None,
                          max_share: float | None = None) -> Data:
    """По доле голосов партии (party_line от 13 до 22; 13 - ЕДИНАЯ РОССИЯ), доля 0..1."""
    out = []
    for record in data:
        s = metrics(record, party_line)["party_share"]
        if s is not None and (min_share is None or s >= min_share) \
                and (max_share is None or s <= max_share):
            out.append(dict(record))
    return out


def filter_valid_protocols(data: Data) -> Data:
    """Только протоколы, прошедшие контрольные суммы (check_ok = True)."""
    return [dict(r) for r in data if r["check_ok"] is True]


def filter_complete(data: Data) -> Data:
    """Только УИК, у которых прочитаны все 22 строки протокола."""
    return [dict(r) for r in data if all(r[c] is not None for c in LINE_COLS)]


# ====================== ПОЛНОТА ДАННЫХ ======================
def _ref_key(item: Any) -> str:
    return "|".join(map(clean_text, item)) if isinstance(item, (tuple, list)) else clean_text(item)


def check_completeness(data: Data, reference_ids: set[Any]) -> dict[str, Any]:
    """
    Оценка полноты: все ли УИК из эталонного списка у нас есть.

    reference_ids - коды УИК: 'город Москва|3065' (или кортежи (регион, номер)).
    Если эталон состоит из одних номеров ('3065'), сравнение идёт по номерам.
    Эталон можно получить скрапером:  python scrape_elections.py --list-only
    и загрузить функцией load_reference().
    """
    reference = {_ref_key(x) for x in reference_ids}
    by_number = bool(reference) and all("|" not in x for x in reference)
    present = {(clean_text(r["uik_number"]) if by_number else r["uik_id"]) for r in data}
    matched = reference & present
    missing, extra = sorted(reference - present), sorted(present - reference)
    return {
        "reference_total": len(reference),
        "present_total": len(present),
        "matched": len(matched),
        "completeness_pct": round(100 * len(matched) / len(reference), 1) if reference else None,
        "missing": missing,
        "extra": extra,
        "failed_checks": sorted(r["uik_id"] for r in data if r["check_ok"] is not True),
        "incomplete_lines": sorted(r["uik_id"] for r in data
                                   if any(r[c] is None for c in LINE_COLS)),
    }


def load_reference(path: str | Path = "output_elections/reference_uik.csv") -> set[str]:
    """Читает эталонный список УИК (создаётся: python scrape_elections.py --list-only)."""
    return {uik_id(row) for row in read_csv(path)}


# ============== ТИПИЧНЫЕ ЗАДАЧИ: СУЛТАНАТЫ И НЕТИПИЧНЫЕ УИК ==============
def region_summary(data: Data, party_line: int = ER_LINE) -> dict[str, dict[str, Any]]:
    """Итоги по регионам: сумма по всем УИК региона (а не среднее долей участков)."""
    sums: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"uik_count": 0, "voters": 0, "ballots": 0, "valid": 0, "party": 0, "leaders": defaultdict(int)})
    for r in data:
        if None in (r["line_1"], r["line_9"], r["line_10"]) or any(r[f"line_{i}"] is None for i in PARTY_LINES):
            continue
        s = sums[r["region"]]
        s["uik_count"] += 1
        s["voters"] += r["line_1"]
        s["ballots"] += r["line_9"] + r["line_10"]
        s["valid"] += r["line_10"]
        s["party"] += r[f"line_{party_line}"]
        for i in PARTY_LINES:
            s["leaders"][i] += r[f"line_{i}"]
    out = {}
    for region, s in sums.items():
        leader = max(s["leaders"], key=s["leaders"].get) if s["leaders"] else None
        out[region] = {
            "region": region,
            "uik_count": s["uik_count"],
            "turnout": s["ballots"] / s["voters"] if s["voters"] else None,
            "party_share": s["party"] / s["valid"] if s["valid"] else None,
            "leader_line": leader,
        }
    return out


def find_electoral_sultanates(data: Data, turnout_min: float = 0.85, share_min: float = 0.85,
                              party_line: int = ER_LINE, min_uik: int = 5) -> list[dict[str, Any]]:
    """
    «Электоральные султанаты»: регионы, где ОДНОВРЕМЕННО аномально высокая явка
    и аномально высокая доля партии (по умолчанию ЕДИНАЯ РОССИЯ). Пороги настраиваются.
    Регионы, где собрано меньше min_uik участков, не оцениваются (мало данных).
    """
    result = []
    for info in region_summary(data, party_line).values():
        if info["uik_count"] < min_uik or info["turnout"] is None or info["party_share"] is None:
            continue
        if info["turnout"] >= turnout_min and info["party_share"] >= share_min:
            result.append({**info, "score": info["turnout"] * info["party_share"]})
    return sorted(result, key=lambda x: x["score"], reverse=True)


def find_atypical_uik(data: Data, region: str, z_threshold: float = 3.5,
                      min_uik: int = 8, party_line: int = ER_LINE) -> list[dict[str, Any]]:
    """
    УИК региона, данные которых нетипичны для региона в целом: явка или доля партии
    сильно отличаются от «нормы» региона (устойчивая z-оценка по медиане и MAD).
    Возвращает участки по убыванию отклонения, с указанием причины.
    """
    rows = filter_by_region(data, region)
    items = []
    for r in rows:
        m = metrics(r, party_line)
        if m["turnout"] is not None and m["party_share"] is not None:
            items.append((r, m))
    if len(items) < min_uik:
        return []
    z_turn = robust_z_scores([m["turnout"] for _, m in items])
    z_share = robust_z_scores([m["party_share"] for _, m in items])
    result = []
    for (r, m), zt, zs in zip(items, z_turn, z_share):
        reasons = []
        if abs(zt) >= z_threshold:
            reasons.append("явка " + ("выше" if zt > 0 else "ниже") + " обычной")
        if abs(zs) >= z_threshold:
            reasons.append("доля партии " + ("выше" if zs > 0 else "ниже") + " обычной")
        if reasons:
            result.append({"uik_id": r["uik_id"], "uik_name": r["uik_name"], "region": r["region"],
                           "tik": r["tik"], "turnout": m["turnout"], "party_share": m["party_share"],
                           "z_turnout": zt, "z_party_share": zs, "reasons": reasons})
    return sorted(result, key=lambda x: max(abs(x["z_turnout"]), abs(x["z_party_share"])), reverse=True)


def atypical_uik_in_non_sultanates(data: Data, **kwargs) -> dict[str, list[dict[str, Any]]]:
    """Нетипичные УИК во всех регионах, КОТОРЫЕ НЕ являются султанатами."""
    sultan_args = {k: v for k, v in kwargs.items() if k in ("turnout_min", "share_min", "min_uik")}
    sultans = {s["region"] for s in find_electoral_sultanates(data, **sultan_args)}
    atypical_args = {k: v for k, v in kwargs.items() if k in ("z_threshold", "min_uik", "party_line")}
    result = {}
    for region in sorted({r["region"] for r in data} - sultans):
        found = find_atypical_uik(data, region, **atypical_args)
        if found:
            result[region] = found
    return result


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PATH
    stats: dict = {}
    base = load_elections(path, stats)
    print("Очистка:", stats)
    print("Прошли проверки:", len(filter_valid_protocols(base)), "из", len(base))
    print("Регионы-султанаты:", [s["region"] for s in find_electoral_sultanates(base)])
