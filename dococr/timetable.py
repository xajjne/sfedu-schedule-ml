"""A dated or weekly view of one published timetable. Lesson indices are zero-based."""
from collections import Counter, defaultdict
from datetime import date, timedelta
import re

from .schedule import DAYS, pair_number


def minutes(value):
    hour, minute = map(int, value.split(":"))
    return hour * 60 + minute


def slot_grid(entries, clock_evidence=()):
    printed = defaultdict(set)
    blocks = Counter()
    for e in entries:
        number = pair_number(e.get("slot"))
        if number and e.get("start") and e.get("end"):
            printed[number].add((e["start"], e["end"]))
    for intervals in list(clock_evidence)+[e.get("intervals",[]) for e in entries]:
        if len(intervals) == 2:
            (a,b), (c,d) = intervals
            if minutes(b)-minutes(a) == minutes(d)-minutes(c) == 45 and 0 <= minutes(c)-minutes(b) <= 10:
                blocks[a,d] += 1
        elif len(intervals)==1:
            a,b = intervals[0]
            if 85<=minutes(b)-minutes(a)<=100:
                blocks[a,b] += 1
    explicit = {n:(*next(iter(bounds)), "printed") for n,bounds in printed.items() if len(bounds)==1}
    # Only start an inferred sequence at an observed morning double period.
    # Stop at gaps or alternative/overlapping bell schedules.
    chain = {}
    pending = sorted(blocks)
    while pending:
        first_start = pending[0][0]
        nearby = [block for block in pending if minutes(block[0])-minutes(first_start)<=2]
        pending = pending[len(nearby):]
        ranked = sorted(nearby,key=lambda b:(blocks[b],b),reverse=True)
        if len(ranked)>1 and blocks[ranked[0]]==blocks[ranked[1]]:
            break
        start,end = ranked[0]
        if not chain and not "07:30" <= start <= "08:30":
            break
        if chain and not 0 <= minutes(start)-minutes(chain[len(chain)][1]) <= 60:
            break
        chain[len(chain)+1] = (start,end,"inferred")
    if printed:
        # An inferred continuation must agree with every numbered pair in the document.
        if len(explicit)==len(printed) and all(
                n in chain and all(abs(minutes(a)-minutes(b))<=2 for a,b in zip(bounds[:2],chain[n][:2]))
                for n,bounds in explicit.items()):
            return {**chain,**explicit}
        return explicit
    return chain if len(chain) >= 2 else {}


def assign_slots(e, grid):
    explicit = pair_number(e.get("slot"))
    if e.get("slot_numbers") or explicit:
        basis = "corrected_glyph" if str(e.get("slot")).upper() == "З" else "printed"
        return e.get("slot_numbers") or [explicit], basis
    if not e.get("start") or not e.get("end"):
        return [], None
    overlaps = [n for n,(start,end,_) in sorted(grid.items())
                if any(a < end and b > start for a,b in e.get("intervals", []))]
    if overlaps:
        first, last = grid[overlaps[0]], grid[overlaps[-1]]
        starts = {minutes(first[0])}
        ends = {minutes(last[1])}
        if first[2] == "inferred":
            starts.add(minutes(first[1]) - 45)
            ends.add(minutes(last[0]) + 45)
        if (min(abs(minutes(e["start"])-a) for a in starts)>2 or
                min(abs(minutes(e["end"])-b) for b in ends)>2):
            return [], None
        return overlaps, "time_match" if grid[overlaps[0]][2] == "printed" else "inferred"
    return [], None


def applicable(e, day, iso, week):
    if e.get("weekday") and e["weekday"] != day:
        return False
    if iso and (e.get("date") and e["date"] != iso or
                e.get("dates") and iso not in e["dates"] or
                e.get("valid_from") and e["valid_from"] > iso or e.get("valid_to") and e["valid_to"] < iso):
        return False
    if iso and not week and not e.get("date") and e.get("week") in ("upper","lower"):
        return False
    return not week or e.get("week") in (None, "all", week)


def has_period(entry):
    return bool(entry.get("valid_from") and entry.get("valid_to") and entry.get("week") in (None,"all"))


def in_view(entry, day, iso, week):
    if not applicable(entry,day,iso,week):
        return False
    dates = entry.get("dates") or ([entry["date"]] if entry.get("date") else [])
    if dates:
        return iso in dates
    if iso:
        return bool(week) or has_period(entry)
    return not has_period(entry)


def contexts(data):
    dates = {}
    for period in data["calendar"]:
        first, last = (date.fromisoformat(period[k]) for k in ("start","end"))
        if not 0 <= (last-first).days <= 31:
            continue
        for offset in range((last-first).days+1):
            dates[(first+timedelta(days=offset)).isoformat()] = period["week"]
    dated = {value for e in data["lessons"]+data["declared_windows"]
             for value in (e.get("dates") or [e.get("date")]) if value}
    for e in data["lessons"]+data["declared_windows"]:
        if has_period(e) and e.get("weekday") in DAYS:
            first,last = (date.fromisoformat(e[k]) for k in ("valid_from","valid_to"))
            if 0<=(last-first).days<=230:
                delta = (DAYS.index(e["weekday"])-first.weekday())%7
                dated.update((first+timedelta(days=offset)).isoformat()
                             for offset in range(delta,(last-first).days+1,7))
    result = [(DAYS[date.fromisoformat(d).weekday()],d,dates.get(d)) for d in sorted(dates.keys() | dated)]
    if not dates:
        weeks = ("upper","lower") if any(e.get("week") in ("upper","lower") for e in data["lessons"]+data["review"]) else (None,)
        result.extend((day,None,week) for day in DAYS for week in weeks)
    return result


def course_group(value):
    return bool(re.fullmatch(r"(?:весь\s+курс|\d+\s*курс)", value, re.I))


def group_applies(entry, group, subgroup):
    groups = entry.get("groups") or []
    return (not groups or group in groups or any(map(course_group,groups))) and (
        not entry.get("subgroup") or entry["subgroup"] == subgroup)


def day_slots(lessons, reviews, grid, group, subgroup, dated, week, declared):
    slots = defaultdict(list)
    certain = set()
    for i,e in lessons:
        if not group_applies(e, group, subgroup):
            continue
        numbers = e["slot_numbers"] or [None]
        for n in numbers:
            slots[n].append(i)
        conditional = not dated and any(e.get(k) for k in ("date","valid_from","valid_to"))
        if not conditional and (week or e.get("week") in (None,"all")):
            certain.update(n for n in numbers if n)
    occupied = set(slots)
    bounds = sorted(certain)
    unknown = [e for e in reviews if group_applies(e,group,subgroup)]
    # Untimed / unresolved entries can occupy any pair on that day.
    # Timed entries outside the numbered grid block only the intersecting pair.
    unknown += [e for _,e in lessons if not e["slot_numbers"] and group_applies(e,group,subgroup)]
    printed_windows = {n for e in declared if group_applies(e,group,subgroup) for n in e["slot_numbers"]
                       if dated or not any(e.get(k) for k in ("date","valid_from","valid_to"))}
    candidates = set(printed_windows)
    if len(bounds) >= 2:
        candidates.update(range(bounds[0]+1,bounds[-1]))
    for n in candidates - occupied:
        def may_occupy(e):
            if e.get("slot_numbers"):
                return n in e["slot_numbers"]
            if n in grid and e.get("start") and e.get("end"):
                return e["start"] < grid[n][1] and grid[n][0] < e["end"]
            return True
        if not any(map(may_occupy,unknown)):
            slots[n] = []
    return [dict(number=n, kind="lesson" if ids else "window", lesson_indices=ids,
                 window_basis=None if ids else ("printed" if n in printed_windows else "between_lessons"),
                 start=grid[n][0] if n in grid else None, end=grid[n][1] if n in grid else None)
            for n,ids in sorted(slots.items(),key=lambda x:x[0] or 100)]


def add_day_view(data):
    def is_window(e):
        return (e.get("subject") or "").strip(" .–—-").casefold() in {"окно","окна","пары нет","нет пары"}
    declared = [e for e in data["lessons"] if is_window(e)]
    entries = data["lessons"] + data["review"]
    grid = slot_grid(data["lessons"],data.get("clock_evidence",[]))
    data["declared_windows"] = declared
    data["lessons"] = [e for e in data["lessons"] if not is_window(e)]
    for e in entries:
        numbers, basis = assign_slots(e, grid)
        e.update(slot_numbers=numbers, slot_basis=basis)
    groups = sorted({g for e in entries for g in e.get("groups",[])})
    groups = [g for g in groups if not course_group(g)] or groups
    days = []
    for day,iso,week in contexts(data):
        lessons = [(i,e) for i,e in enumerate(data["lessons"]) if in_view(e,day,iso,week)]
        reviews = [e for e in data["review"] if applicable(e,day,iso,week)
                   or iso and not week and applicable(e,day,None,None) and not e.get("date")]
        window_rows = [e for e in declared if in_view(e,day,iso,week)]
        if not iso:
            reviews.extend(e for e in data["lessons"] if e["date"] and applicable(e,day,None,week))
        for group in groups:
            subs = sorted({e["subgroup"] for e in entries if e.get("subgroup") and group_applies(e,group,e["subgroup"])})
            for subgroup in subs or [None]:
                slots = day_slots(lessons,reviews,grid,group,subgroup,iso,week,window_rows)
                if slots:
                    days.append(dict(group=group,subgroup=subgroup,date=iso,weekday=day,week=week,slots=slots))
    data.update(days=days, slot_grid=[dict(number=n,start=a,end=b,basis=s) for n,(a,b,s) in sorted(grid.items())])
    return data
