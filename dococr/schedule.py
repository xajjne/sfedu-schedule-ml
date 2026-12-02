"""Timetable semantics. Coordinates are one-based and include merged cells."""
import re
from datetime import date, datetime
from .sfedu_catalog import course_info

DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
SHORT = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
GROUP = re.compile(r"(?:группа\s+.+|[А-ЯЁA-Z]{1,12}[-–]\d[\w./-]*|\d+[.\-]\d+[а-яё]?|\d+\s+группа)$", re.I)
DECORATED_GROUP = re.compile(r"([А-ЯЁA-Z]{1,12})\s*[-–]\s*(\d{1,4}[А-ЯЁA-Z]?)(?:\s*\(([^()]+)\))?",re.I)
NUMBERED_GROUP = re.compile(r"(?:(?P<course>[1-9])\s*курс\s+группа\s+(?P<after>\d+[а-яё]?)|"
                            r"курс\s*(?P<leading>[1-9])\s+группа\s+(?P<number>\d+[а-яё]?)|"
                            r"(?P<before>\d+[а-яё]?)\s+группа)"
                            r"(?:\s*(?P<program>\(\d{2}\.\d{2}\.\d{2}\)|[-–]\s*[а-яё]{2,15}|[а-яё]{2,8}))?",re.I)
COURSE_TRACK = re.compile(r"([1-9])\s+к\s+([а-яё][а-яё -]{1,36})",re.I)
DAY_DATE = r"\d{1,2}[./]\d{1,2}(?:[./](?:20\d{2}|\d{2}))?"
CAL_DATE = r"\d{1,2}\.\d{1,2}\.(?:20\d{2}|\d{2})"
DATE_RANGE = re.compile(rf"({CAL_DATE})\s*[-–—]\s*({CAL_DATE})")
CLOCK = r"([012]?\d)[:.]?([0-5]\d)"
RANGE = re.compile(rf"(?<!\d){CLOCK}(?:\s*[-–—])+\s*{CLOCK}(?!\d)")
TEACHER = re.compile(r"\b[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?\s+[А-ЯЁ]\.\s*[А-ЯЁ]\.?")
KIND = re.compile(r"\(\s*(?:\d+(?:/\d+)?\s+)?(лаб|лекц?|пз|пр|л|с|конс)\.?(?=\s*(?:[\)_]|(?:с|до|по)\s+\d))[^)]*\)", re.I)
FULL_TEACHER = re.compile(r"\b[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?\s+[А-ЯЁ][а-яё]+\s+[А-ЯЁ][а-яё]+(?:овна|евна|ична|ович|евич|ич)\b")
ROOM = re.compile(r"\b(?:ауд(?:итория)?|а)\.?\s*(\d+[\w/-]*)", re.I)
TYPE = {"л":"лекция","с":"семинар","пр":"практика","лаб":"лабораторная","лек":"лекция",
        "лекц":"лекция","пз":"практика","конс":"консультация"}
HEAD = {"группа":"group","день":"day","день недели":"day","дата":"date","время":"time",
        "дни":"day","часы":"time","час ы":"time",
        "дисциплина":"subject","предмет":"subject","наименование дисциплины":"subject",
        "тип занятия":"kind","вид занятия":"kind","преподаватель":"teacher","фио преподавателя":"teacher",
        "ауд":"room","аудитория":"room","неделя":"week","подгруппа":"subgroup",
        "начало":"start","окончание":"end","конец":"end","пара":"slot","№ пары":"slot",
        "номер пары":"slot","№ п/п пары":"slot","пары":"slot"}
HEAD.update({"дисциплина/преподаватель/аудитория":"combined","дисциплины":"combined",
             "место проведения":"location","форма обучения":"delivery",
             "day of the week":"day","time":"time","discipline/teacher/auditorium":"combined",
             "время, место":"time_location"})
FIELDS = ("subject","weekday","date","groups","start","end","intervals","kind","teachers","room",
          "delivery","week","subgroup","slot","module","valid_from","valid_to","source","raw","issues")
PROGRAM = re.compile(r"(?<!\d)(\d{2}\.\d{2}\.\d{2})(?!\d)\s*[-–—:]?\s*(.*)")
PROGRAM_LINE = re.compile(r"(?m)^\s*(?:(?:направление(?: подготовки)?|специальность)\s+)?"
                          r"(\d{2}\.\d{2}\.\d{2}|\d\.\d{1,2}(?:\.\d{1,2})?)\.?\s*[–—-]?\s+([^\n]+)",re.I)
PROGRAM_HEADERS = {"направление","направление подготовки","профиль","специальность","образовательная программа"}
SFEDU_GROUP = re.compile(r"(?<!\d)(\d{2}[А-ЯЁA-Z]{1,9})\s*[-–—.]?\s*(\d{2}\.\d{2}\.\d{2})(\.\d{1,3})?\s*[-–—]\s*([озo0])(\d+)",re.I)
SUBGROUP = re.compile(r"(?:подгруппа\s*(\d+)|(\d+)\s*(?:-я\s*)?подгр(?:уппа)?\.?)",re.I)
DATE_CONDITION = re.compile(rf"(?<![а-яё])(?P<bound>с|до|по)\s+(?P<day>{DAY_DATE})(?![\d./])",re.I)
WEEK_NUMBERS = re.compile(r"(?<![\d.])(\d{1,2}(?:\s*[,–-]\s*\d{1,2})*)\s*(?:учебн\w*\s+)?нед(?:\.|\b|ел\w*)",re.I)
LEADING_KIND = re.compile(r"(?im)^\s*(лекц?|лаб|пз|пр|конс)\s*(?:\.\s*|[ \t]+)(?=[А-ЯЁа-яё])")
PRINTED_HOURS_KIND = re.compile(r"(?<!\w)\d{1,3}\s+(?:ч\.?\s*)?(лекц|пр\.\s*зан|лаб)\.?(?!\w)",re.I)


def clean(text):
    return " ".join(text.split()).strip()


def weekday(text):
    text = re.sub(r"^\s*день(?: недели)?[ \t]*\n", "", text, flags=re.I)
    s = re.sub(r"[\s.]", "", re.sub(r"\b(?:online|онлайн)\b","",text,flags=re.I).lower())
    lines = [line.strip().casefold() for line in text.splitlines() if line.strip()]
    vertical = "".join(reversed(lines)) if len(lines)>=3 and all(len(line)<=2 for line in lines) else None
    for full, short in zip(DAYS, SHORT):
        if s in (full, short, full[::-1]) or vertical==full:
            return full
        if re.match(r"^\s*"+full+r"\b",text,re.I):
            return full
    english = ("monday","tuesday","wednesday","thursday","friday","saturday","sunday")
    match = re.fullmatch(r"([a-z]+)\s*/?\s*([а-яё\s]+)",text.strip().casefold())
    if match and match[1] in english:
        day = DAYS[english.index(match[1])]
        if "".join(match[2].split())==day:
            return day
    return None


def matrix_label(text):
    first, _, tail = text.partition("\n")
    label = HEAD.get(clean(text).lower())
    if label is None and "/" in text:
        for item in text.split("/"):
            alias = HEAD.get(clean(item).casefold().rstrip("."))
            if alias in ("day","time","combined"):
                return alias
    if label is None and tail and weekday(text) and clean(first).casefold() in ("день","день недели"):
        return "day"
    return label


def times(text):
    result = []
    for a,b,c,d in RANGE.findall(text):
        begin, end = f"{int(a):02}:{b}", f"{int(c):02}:{d}"
        if int(a) < 24 and int(c) < 24 and begin < end:
            result.append([begin, end])
    return result


def parse_date(value, calendar):
    s = value.strip(" .")
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        pass
    for fmt in ("%d.%m.%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(s.replace("/", "."), fmt).date().isoformat()
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})[./](\d{1,2})", s)
    if m and calendar:
        day, month = map(int, m.groups())
        for year in {int(k[:4]) for w in calendar for k in [w["start"], w["end"]]}:
            try:
                iso = date(year,month,day).isoformat()
            except ValueError:
                continue
            if any(w["start"] <= iso <= w["end"] for w in calendar):
                return iso
    return None


def span(entry, coordinate):
    return range(entry[coordinate], entry[coordinate]+entry[coordinate+"span"])


def pair_number(value):
    # Russian OCR can transcribe the numeral 3 as Cyrillic З in a pair-number column.
    if clean(str(value)).upper() == "З":
        return 3
    match = re.fullmatch(r"(?:пара\s*)?(1[0-2]|[1-9]|VIII|VII|VI|IV|IX|III|II|I|V|X)(?:\s*(?:-?я|пара))?\.?",
                         clean(str(value)).upper(), re.I)
    if match:
        token = match[1].upper()
        return int(token) if token.isdigit() else "I II III IV V VI VII VIII IX X".split().index(token) + 1


def pair_numbers(value):
    single = pair_number(value)
    if single:
        return [single]
    bounds = re.fullmatch(r"(\d{1,2})\s*[-–—]\s*(\d{1,2})",clean(str(value)))
    if bounds and 1 <= int(bounds[1]) <= int(bounds[2]) <= 12:
        return list(range(int(bounds[1]), int(bounds[2])+1))
    return []


def week_type(value):
    s = value.lower().strip()
    if re.search(r"\bверхн|\bв\.\s*н\.|числител",s):
        return "upper"
    if re.search(r"\bнижн|\bн\.\s*н\.|знаменател",s):
        return "lower"
    if s in {"еженедельно","каждая","обе"}:
        return "all"
    return None


def new_entry(source, raw, module):
    entry = dict.fromkeys(FIELDS)
    entry.update(source=source, raw=raw, groups=[], teachers=[], intervals=[], issues=[], **module)
    return entry


def finish(entry):
    ranges = entry["intervals"]
    if ranges:
        entry["start"], entry["end"] = ranges[0][0], ranges[-1][1]
    alternatives = entry.get("alternatives")
    fields = [("groups","группа")]
    if not alternatives or not all(item.get("subject") for item in alternatives):
        fields.insert(0,("subject","дисциплина"))
    for key, label in fields:
        if not entry[key]:
            entry["issues"].append("Не определено поле «" + label + "».")
    if not (entry["weekday"] or entry["date"]):
        entry["issues"].append("Не определён день.")
    if not (ranges or entry["start"] or entry["slot"] or entry.get("slot_numbers")):
        entry["issues"].append("Не определено время.")
    if entry["date"] and entry["weekday"] and DAYS[date.fromisoformat(entry["date"]).weekday()] != entry["weekday"]:
        entry["issues"].append("Дата и указанный день недели расходятся.")
    if entry.get("dates") and entry["weekday"] and any(
            DAYS[date.fromisoformat(value).weekday()]!=entry["weekday"] for value in entry["dates"]):
        entry["issues"].append("Одна из дат в списке расходится с днём недели.")
    return entry


def lesson_text(entry, calendar):
    text = clean(entry["raw"]).lstrip(". …")
    entry["week"] = week_type(text)
    text = re.sub(r"^(?:[ВН]\.\s*Н\.|(?:верхняя|нижняя)\s+неделя)\s*", "", text, flags=re.I)
    prefix = re.match(rf"^(?:(до|с)\s+)?({DAY_DATE})\.?\s+", text, re.I)
    if prefix:
        field = {"до":"valid_to","с":"valid_from"}.get((prefix[1] or "").lower(),"date")
        dt = parse_date(prefix[2], calendar)
        if dt:
            entry[field] = dt
        else:
            entry["issues"].append("Неясен год или дата в условии ячейки.")
        text = text[prefix.end():]
    override = re.match(r"^с\s+([012]?\d)[:.]?([0-5]\d)\s+", text, re.I)
    if override:
        start = f"{int(override[1]):02}:{override[2]}"
        intervals = [[max(start,a),b] for a,b in entry["intervals"] if b > start]
        if intervals and intervals[0][0] == start:
            entry["intervals"] = intervals
        else:
            entry["issues"].append("Особое время начала требует сверки.")
        text = text[override.end():]
    date_lines = [line.strip(" ,") for line in entry["raw"].splitlines()
                  if re.fullmatch(rf"(?:{CAL_DATE}[\s,;–—-]*)+",line.strip())]
    if date_lines:
        dated = [parse_date(s,calendar) for line in date_lines for s in re.findall(CAL_DATE,line)]
        if not all(dated):
            entry["issues"].append("Проверьте даты проведения занятия.")
        else:
            interval = DATE_RANGE.fullmatch(clean(" ".join(date_lines)))
            if interval and len(dated)==2 and dated[0]<=dated[1]:
                entry["valid_from"],entry["valid_to"] = dated
            else:
                entry["dates"] = sorted(set(dated))
            text = clean(" ".join(line for line in entry["raw"].splitlines() if line.strip(" ,") not in date_lines))
    address = re.search(r"(?im)^\s*(?:ул\.|проспект|пер\.)[^\n]+",entry["raw"])
    if address:
        entry["location_text"] = address[0].strip()
    leading = LEADING_KIND.match(text)
    if leading:
        text = text[leading.end():]
    kinds = list(KIND.finditer(text))
    if not kinds and not leading:
        kinds = list(PRINTED_HOURS_KIND.finditer(text))
    for marker in kinds:
        module = re.search(r"\bмодуль\s+(\d{1,2}|[IVX]+)\b",marker[0],re.I)
        if module:
            entry["module_label"] = clean(module[0])
        for condition in DATE_CONDITION.finditer(marker[0]):
            field = "valid_from" if condition["bound"].lower()=="с" else "valid_to"
            bound = parse_date(condition["day"],calendar)
            if bound:
                inherited = entry[field]
                entry[field] = (max if field=="valid_from" else min)(inherited,bound) if inherited else bound
            else:
                entry["issues"].append("Неясен год или дата в условии ячейки.")
    if entry["valid_from"] and entry["valid_to"] and entry["valid_from"]>entry["valid_to"]:
        entry["issues"].append("Даты действия занятия противоречат друг другу.")
    numbered_weeks = [m[1] for m in WEEK_NUMBERS.finditer(text)]
    if numbered_weeks:
        entry["week_numbers_text"] = numbered_weeks
        entry["issues"].append("Для номеров учебных недель нужен календарь семестра.")
    teachers = sorted([*TEACHER.finditer(text),*FULL_TEACHER.finditer(text)],key=lambda m:m.start())
    rooms = list(ROOM.finditer(text))
    if not rooms:
        rooms = list(re.finditer(r"(?:^|[\s,])(?:у|исир)\s*\.?\s*(\d+[\w/-]*)",text,re.I))
    online = re.search(r"(?<![а-яёa-z])(онлайн|online|moodle|teams|дистанционно|дистанц(?=\.))\b", text, re.I)
    mixed_kind = len(kinds)>1 and all(re.fullmatch(r"\s*[,/]?\s*",text[a.end():b.start()])
                                       for a,b in zip(kinds,kinds[1:]))
    if len(kinds)>1 and not mixed_kind or len(rooms)>1 or re.search("по выбору|подгрупп|муам", text, re.I):
        entry["issues"].append("В ячейке несколько вариантов или особое условие. Разберите по оригиналу.")
        return
    ends = [m.start() for m in kinds + teachers + rooms + ([online] if online else [])]
    kind_values = list(dict.fromkeys(TYPE["пр" if k[1].lower().startswith("пр.") else k[1].lower()]
                                    for k in ([leading] if leading else [])+kinds))
    subject = re.sub(r"\s+(?:доцент|профессор|старший преподаватель|преподаватель)$","",
                     text[:min(ends,default=len(text))].strip(" ,;–-"),flags=re.I)
    entry.update(subject=subject or None,
                 teachers=[m[0] for m in teachers], room=rooms[0][1] if rooms else None,
                 kind=" / ".join(kind_values) or None, delivery=online[0] if online else None)
    if mixed_kind:
        entry["kind_options"] = kind_values


def lesson_entries(entry, calendar):
    raw = entry["raw"]
    start,end = entry["valid_from"],entry["valid_to"]
    bounds = [*calendar,dict(start=start,end=end)] if start and end else calendar
    pieces = re.split(r"\s+/\s*|(?<=[.)])/(?=\s*[А-ЯЁ])|[;\n]\s*(?=[ВН]\.\s*Н\.)",raw)
    if len(pieces)==1 and re.match(r"^\s*1\.\s*[А-ЯЁ]",raw):
        pieces = re.split(r"(?<!\S)\d+\.\s*(?=[А-ЯЁ])",raw)[1:]
    marked = list(LEADING_KIND.finditer(raw))
    if len(pieces)==1 and len(marked)>1 and not raw[:marked[0].start()].strip():
        pieces = [raw[m.start():marked[i+1].start() if i+1<len(marked) else len(raw)]
                  for i,m in enumerate(marked)]
    if len(pieces)<2 or not all(KIND.search(piece) or LEADING_KIND.match(piece) for piece in pieces):
        lesson_text(entry,bounds)
        return [finish(entry)]
    variants = []
    for index,piece in enumerate(pieces,1):
        candidate = dict(entry,raw=piece.strip(),issues=list(entry["issues"]),source_cell_text=raw,
                         cell_variant=index)
        subgroup = SUBGROUP.search(piece)
        if subgroup:
            candidate["subgroup"] = next(v for v in subgroup.groups() if v)
            candidate["raw"] = (piece[:subgroup.start()]+" "+piece[subgroup.end():]).strip(" ,;:-")
        lesson_text(candidate,bounds)
        variants.append(finish(candidate))
    def separate(left,right):
        if left["subgroup"] and right["subgroup"] and left["subgroup"]!=right["subgroup"]:
            return True
        if {left["week"],right["week"]}=={"upper","lower"}:
            return True
        for a,b in ((left,right),(right,left)):
            if (a["date"] or a["valid_to"]) and (b["date"] or b["valid_from"]) and (
                    (a["date"] or a["valid_to"]) < (b["date"] or b["valid_from"])):
                return True
        return False
    if all(not variant["issues"] for variant in variants) and all(
            separate(left,right) for i,left in enumerate(variants) for right in variants[i+1:]):
        return variants
    entry["alternatives"] = [{k:variant.get(k) for k in ("subject","kind","teachers","room","delivery",
                            "subgroup","week","date","valid_from","valid_to","module_label","week_numbers_text",
                            "raw","issues")} for variant in variants]
    entry["issues"].append("Уточнить условия каждого варианта занятия по оригиналу.")
    return [finish(entry)]


def calendar_rows(table, location):
    cells = {(c["row"],c["col"]):c for c in table["cells"]}
    periods = []
    for (r,c), item in cells.items():
        dates = DATE_RANGE.fullmatch(clean(item["text"]))
        label = cells.get((r,c+item["colspan"]),{}).get("text","")
        week = week_type(label)
        if dates and week:
            start,end = [parse_date(v,[]) for v in dates.groups()]
            if start and end and start <= end:
                periods.append(dict(start=start,end=end,week=week,source=f"{location}/R{r}C{c}"))
    return periods


def update_module(title, calendar):
    m = re.search(r"(?im)^\s*([IVX]+|\d+)\s+модуль\b([^\n]*)",title)
    if not m:
        return None
    bounds = [parse_date(f"{d}.{MONTHS.index(mon.lower())+1}",calendar)
              for d, mon in re.findall(r"(\d{1,2})\s+("+"|".join(MONTHS)+")", m[2], re.I)]
    return dict(module=clean(m[0]), valid_from=bounds[0] if len(bounds)==2 else None,
                valid_to=bounds[1] if len(bounds)==2 else None)


def matrix(cells, headers, source, module, calendar, group_periods, prior_header=()):
    header_row = headers[0]["row"]
    data = [c for c in cells if c["row"] > header_row]
    first_group = min(c["col"] for c in headers)
    periods_for_row = dict(group_periods)
    suspicious_periods = {}
    for h in headers:
        for t in reversed(prior_header):
            if h["col"] not in span(t,"col") or not course_info(t["text"])[0]:
                continue
            valid = re.search(rf"\bс\s+({CAL_DATE})\s+по\s+({CAL_DATE})\b",t["text"],re.I)
            if valid:
                start,end = (parse_date(value,[]) for value in valid.groups())
                group = group_name(h["text"])
                if start and end and 0 <= (date.fromisoformat(end)-date.fromisoformat(start)).days <= 230:
                    periods_for_row[group] = [start,end]
                else:
                    suspicious_periods[group] = t
                break
    all_header = list(prior_header)+[c for c in cells if c["row"]<=header_row]
    time_cols = {c["col"] for c in all_header if HEAD.get(clean(c["text"]).lower())=="time"}
    group_columns = {h["col"] for h in headers}
    day_cols = {c["col"] for c in all_header if matrix_label(c["text"])=="day"}
    day_cols = day_cols or {c["col"] for c in cells if c["col"]<first_group}
    days = []
    for c in cells:
        if c["col"] not in day_cols:
            continue
        if c["row"]<=header_row and matrix_label(c["text"])!="day" and (header_row+1 not in span(c,"row")):
            continue
        value = clean(c["text"])
        dm = re.search(rf"(?<!\d){DAY_DATE}$",value) if not times(value) else None
        dt = parse_date(dm[0], calendar) if dm else None
        wd = weekday(c["text"]) or (weekday(value[:dm.start()].strip(" ,")) if dm else None)
        if dt or wd:
            days.append((c, wd or DAYS[date.fromisoformat(dt).weekday()], dt))
    wide_days = [(c["row"],day) for c in data if first_group in span(c,"col") and
                 max(group_columns) in span(c,"col") and c["colspan"]>=2 and (day:=weekday(c["text"]))]
    wide_days.sort()
    wide_day_rows = {r for r,_ in wide_days}
    if not time_cols:
        time_cols = {c["col"] for c in data if c["col"] not in group_columns and times(c["text"])
                     and re.match(r"^(?:\d{1,2}\s*пара\s*)?\d{1,2}[:.\s]?\d{2}\s*[-–—]",clean(c["text"]),re.I)}
    clocks = [(c,times(c["text"])) for c in data if c["col"] in time_cols and times(c["text"])]
    slot_columns = {c["col"] for c in all_header if HEAD.get(clean(c["text"]).lower()) == "slot"}
    slot_columns.update(c["col"] for c,_ in clocks if re.match(r"^\s*\d{1,2}\s*пара\b",c["text"],re.I))
    def slot_values(value):
        match = re.match(r"^\s*(\d{1,2})\s*пара\b",value,re.I)
        return pair_numbers(match[1] if match else value)
    numbers = [(c, n) for c in data if c["col"] in slot_columns for n in slot_values(c["text"])]
    entries = []
    first_data = min([c["row"] for c,_,_ in days]+[c["row"] for c,_ in clocks],default=header_row+1)
    for c in data:
        raw = c["text"]
        if c["row"] in wide_day_rows and weekday(raw):
            continue
        if c["col"] < first_group or c["col"] in ((time_cols|day_cols|slot_columns)-group_columns) or not (
                re.search(r"\w",raw) or c.get("issues")):
            continue
        if re.fullmatch(r"\s*\d+\s+(?:чел\.?|человек[а-я]*)\s*",raw,re.I):
            continue
        if c["row"]<first_data and re.fullmatch(r"\s*(?:[А-ЯЁ]-?\d*[_/-]\d+.*|[^()]*язык\s*/\s*[^()]*язык)\s*",raw,re.I):
            continue
        col = span(c,"col")
        group_header = [h for h in headers if col.start < span(h,"col").stop and span(h,"col").start < col.stop]
        if not group_header:
            continue
        r = c["row"]
        dates = DATE_RANGE.fullmatch(clean(raw))
        groups = list(dict.fromkeys(group_name(h["text"]) for h in group_header))
        if dates:
            for group in groups:
                periods_for_row[group] = group_periods[group] = [parse_date(v,calendar) for v in dates.groups()]
            continue
        entry = new_entry(f"{source}/R{r}C{c['col']}", raw, module)
        entry["issues"].extend(c.get("issues",[]))
        entry["source_box"] = c.get("box")
        entry["groups"] = groups
        entry["group_courses"],entry["group_levels"] = {},{}
        for h in group_header:
            name = group_name(h["text"])
            numbered = NUMBERED_GROUP.fullmatch(clean(h["text"]))
            if numbered and (numbered["course"] or numbered["leading"]):
                entry["group_courses"][name] = int(numbered["course"] or numbered["leading"])
            track = COURSE_TRACK.fullmatch(clean(h["text"]))
            if track:
                entry["group_courses"][name] = int(track[1])
            for t in reversed(prior_header):
                if (h["col"] not in span(t,"col") or is_group(t["text"]) or
                        len(t["text"])>400 or "утверждаю" in t["text"].casefold()):
                    continue
                years,levels = course_info(t["text"])
                if len(years)==1 and name not in entry["group_courses"]:
                    entry["group_courses"][name] = years[0]
                if len(levels)==1 and name not in entry["group_levels"]:
                    entry["group_levels"][name] = levels[0]
        entry["program_labels"] = {}
        for h in group_header:
            value = clean(h["text"])
            official = SFEDU_GROUP.search(value)
            heading = DECORATED_GROUP.fullmatch(value)
            numbered = NUMBERED_GROUP.fullmatch(value)
            label = official[2] if official else heading[3] if heading else numbered["program"] if numbered else None
            if label and numbered:
                label = label.strip("()–- ")
            track = COURSE_TRACK.fullmatch(value)
            if track:
                label = track[2]
            if not label:
                label = " ".join(clean(t["text"]) for t in prior_header
                                 if t["col"]>=first_group and
                                 t["col"]<span(h,"col").stop and h["col"]<span(t,"col").stop
                                 and not is_group(t["text"]))
            entry["program_labels"][group_name(value)] = label
        subgroup_values = {next(v for v in match.groups() if v) if match else None
                           for h in group_header for match in [SUBGROUP.search(h["text"])]}
        entry["subgroup"] = next(iter(subgroup_values)) if len(subgroup_values)==1 else None
        subgroup_labels = {clean(s["text"]) for s in data if s["row"]<first_data and
                           s["col"]<col.stop and col.start<span(s,"col").stop and
                           re.match(r"^[А-ЯЁ]-?\d*[_/-]\d+|.*язык\s*/\s*.*язык",clean(s["text"]),re.I)}
        if not entry["subgroup"] and len(subgroup_labels)==1 and len(groups)==1:
            entry["subgroup"] = next(iter(subgroup_labels))
        periods = {tuple(periods_for_row.get(g, (module["valid_from"],module["valid_to"]))) for g in groups}
        entry["weekday"],entry["date"] = next(((d,dt) for dc,d,dt in days if r in span(dc,"row")), (None,None))
        if not entry["weekday"]:
            entry["weekday"] = next((day for start,day in reversed(wide_days) if start<r),None)
        matched = sorted({n for sc,n in numbers if n and span(c,"row").start < span(sc,"row").stop
                          and span(sc,"row").start < span(c,"row").stop})
        if matched:
            entry["slot"] = str(matched[0]) if len(matched) == 1 else None
            entry["slot_numbers"] = matched
        left_clocks = [col for col in time_cols if col<group_header[0]["col"]]
        clock_col = max(left_clocks) if left_clocks else min(time_cols,default=None)
        for tc, intervals in clocks:
            if (clock_col is None or tc["col"]==clock_col) and (
                span(c,"row").start < span(tc,"row").stop and span(tc,"row").start < span(c,"row").stop):
                entry["intervals"].extend(intervals)
        if not entry["intervals"] and clock_col is not None and len(time_cols)==2 and max(time_cols)>max(group_columns):
            for tc, intervals in clocks:
                if tc["col"]!=clock_col and r in span(tc,"row"):
                    entry["intervals"].extend(intervals)
        for context in cells:
            header = context in headers and col.start < span(context,"col").stop and span(context,"col").start < col.stop
            sidebar = context["row"] > header_row and context["col"] < first_group and r in span(context,"row")
            if header or sidebar:
                entry["issues"].extend(context.get("issues",[]))
        # A shared class can have different teaching periods for different programmes.
        for period in sorted(periods, key=str) if periods else [(None,None)]:
            e = dict(entry, issues=list(entry["issues"]))
            e["groups"] = [g for g in groups if tuple(periods_for_row.get(g, (module["valid_from"],module["valid_to"]))) == period]
            e["valid_from"],e["valid_to"] = period
            entries.extend(lesson_entries(e,calendar))
    for group,t in suspicious_periods.items():
        entries.append(dict(source=f"{source}/R{t['row']}C{t['col']}",raw=t["text"],groups=[group],
                            issues=["Период в заголовке курса содержит противоречивые даты."]))
    return entries


def program_scope(title, filename, groups):
    programs = {(m[1],clean(m[2])) for m in PROGRAM_LINE.finditer(title)}
    if not programs:
        programs = {(m[2],m[1]) for m in re.finditer(
            r"(?m)^\s*(?:\d+(?:\.\d+)?\s+)?([А-ЯЁа-яё][А-ЯЁа-яё -]{2,80})\s+(\d{2}\.\d{2}\.\d{2})\s*$",title)}
    years,_ = course_info(title)
    if not years:
        years,_ = course_info(filename)
    if len(groups)==1:
        return groups[0],None,None,False
    if len(programs)==1 and len(years)==1:
        code,name = next(iter(programs))
        return f"{code} · {years[0]} курс",f"{code} {name}",years[0],True
    return None,None,None,False


def flat(cells, header, title, source, calendar, scope=(None,None,None,False), year=None):
    cols = {key:c["col"] for c,key in header}
    start = header[0][0]["row"]
    group,program,course,course_scope = scope
    bycol = {}
    for c in cells:
        if c["row"] > start:
            bycol.setdefault(c["col"],[]).append(c)
    if "day" not in cols:
        sidebars = {c["col"] for c in cells if c["col"]<min(cols.values()) and weekday(c["text"])}
        if len(sidebars)==1:
            cols["day"] = next(iter(sidebars))
    subject_title = re.search(r"дисциплин[еы]\s+«([^»]+)»",title,re.I)
    entries = []
    for r in sorted({c["row"] for c in cells if c["row"]>start}):
        matched = {k:next((c for c in bycol.get(col,[]) if r in span(c,"row")), {})
                   for k,col in cols.items()}
        row = {k:clean(c.get("text","")) for k,c in matched.items()}
        subject_cells = (matched.get("subject",{}),matched.get("combined",{}))
        if ("subject" in cols or "combined" in cols) and not any(c.get("text") or c.get("issues") for c in subject_cells):
            continue
        if not any(row.values()) and not any(c.get("issues") for c in matched.values()):
            continue
        e = new_entry(f"{source}/R{r}", " | ".join(row.values()), {})
        e["issues"].extend(issue for c in matched.values() for issue in c.get("issues",[]))
        e["source_box"] = (matched.get("subject") or matched.get("combined",{})).get("box")
        e.update(subject=row.get("subject") or (subject_title[1] if subject_title else None),
                 groups=[group_name(row["group"])] if row.get("group") else [group] if group else [],
                 weekday=weekday(matched.get("day",{}).get("text","")),
                 date=parse_date(row.get("date",""),calendar), kind=row.get("kind") or None,
                 teachers=[row["teacher"]] if row.get("teacher") else [], room=row.get("room") or None,
                 subgroup=row.get("subgroup") or None, slot=row.get("slot") or None, week=week_type(row.get("week","")),
                 intervals=times(row.get("time") or row.get("time_location") or
                                 (row.get("start","")+"-"+row.get("end",""))))
        if len({weekday(line) for line in matched.get("day",{}).get("text","").splitlines() if weekday(line)})>1:
            e["issues"].append("В одной ячейке скана распознаны несколько дней.")
        if row.get("program") or program:
            e["program_labels"] = {g:row.get("program") or program for g in e["groups"]}
        if course and not row.get("group"):
            e["group_courses"] = {group:course}
        if course_scope and not row.get("group"):
            e["group_scope"] = "course_program"
        if row.get("delivery"):
            e["delivery"] = row["delivery"]
        location = row.get("location") or row.get("time_location")
        if location:
            e["location_text"] = location
            location_room = ROOM.search(location)
            if location_room:
                e["room"] = location_room[1]
        if row.get("combined"):
            e["raw"] = matched["combined"]["text"]
            lesson_text(e,calendar)
            apply_dates(e,e["raw"],calendar,year,allow_list=True)
        else:
            apply_dates(e," ".join((row.get("subject",""),row.get("day",""))),calendar,year)
        if row.get("date") and not e["date"]:
            e["issues"].append("Не удалось однозначно восстановить дату.")
        if row.get("week") and not e["week"]:
            e["issues"].append("Проверьте обозначение недели.")
        if e["slot"]:
            e["slot_numbers"] = pair_numbers(e["slot"])
            if not e["slot_numbers"]:
                e["issues"].append("Не удалось определить указанный номер пары.")
        entries.append(finish(e))
    return entries


def apply_dates(entry, text, calendar, year, allow_list=False):
    def resolve(value):
        parsed = parse_date(value,calendar)
        if not parsed and year and re.fullmatch(r"\d{1,2}[./]\d{1,2}",value):
            day,month = map(int,re.split(r"[./]",value))
            parsed = parse_date(f"{day}.{month}.{year[0 if month>=8 else 1]}",[])
        return parsed

    for condition in DATE_CONDITION.finditer(text):
        value = resolve(condition["day"])
        if value:
            field = "valid_from" if condition["bound"].lower()=="с" else "valid_to"
            entry[field] = value
        else:
            entry["issues"].append("Неясен год или дата в условии ячейки.")
    if allow_list and not entry.get("dates"):
        lists = [line.strip(" ,") for line in text.splitlines()
                 if re.fullmatch(rf"{DAY_DATE}(?:\s*[,;]\s*{DAY_DATE})+",line.strip(" ,"))]
        if lists:
            dates = [resolve(value) for line in lists for value in re.findall(DAY_DATE,line)]
            if all(dates):
                entry["dates"] = sorted(set(dates))
            else:
                entry["issues"].append("Проверьте даты проведения занятия.")
    if entry["valid_from"] and entry["valid_to"] and entry["valid_from"]>entry["valid_to"]:
        entry["issues"].append("Даты действия занятия противоречат друг другу.")


def headerless_flat(cells, source, title, calendar, scope, year):
    if not scope[0] or {c["col"] for c in cells} != {1,2,3}:
        return None
    days = {weekday(c["text"]) for c in cells if c["col"]==1 and weekday(c["text"])}
    clocks = [c for c in cells if c["col"]==2 and times(c["text"])]
    if len(days)<2 or len(clocks)<2:
        return None
    header = [(dict(row=0,col=i),key) for i,key in enumerate(("day","time","combined"),1)]
    return flat(cells,header,title,source,calendar,scope,year)


def program_grid(cells, source, title, calendar, year):
    marker = next((c for c in cells if c["col"]==1 and clean(c["text"]).casefold()=="подгруппы"),None)
    day = next((value for line in reversed(title.splitlines()) if (value:=weekday(line))),None)
    if marker and not day:
        day = next((value for c in cells if c["row"]<marker["row"] and c["col"]==1 and
                    (value:=weekday(c["text"]))),None)
    if not marker or not day:
        return None
    row = marker["row"]
    codes = [(c,match[1],clean(match[2])) for c in cells if c["row"]<row and
             (match:=PROGRAM.match(clean(c["text"])))]
    clocks = [(c,times(c["text"])) for c in cells if c["row"]>row and c["col"]==1 and times(c["text"])]
    if not codes or not clocks:
        return None
    subgroups = [c for c in cells if c["row"]==row and c["col"]>1 and
                 re.fullmatch(r"\d+(?:\.\d+)?",clean(c["text"]))]
    entries = []
    for c in cells:
        if c["row"]<=row or c["col"]<=1 or not re.search(r"[а-яёa-z]",c["text"],re.I):
            continue
        cols = set(span(c,"col"))
        intervals = [value for tc,periods in clocks if set(span(tc,"row")).intersection(span(c,"row")) for value in periods]
        if not intervals:
            continue
        matching = [(code,name) for h,code,name in codes if cols.intersection(span(h,"col"))]
        e = new_entry(f"{source}/R{c['row']}C{c['col']}",c["text"],{})
        e.update(weekday=day,intervals=intervals,source_box=c.get("box"),issues=list(c.get("issues",[])))
        if len(matching)==1:
            code,name = matching[0]
            labels = [clean(s["text"]) for s in subgroups if set(span(s,"col"))<=cols]
            if labels:
                e["groups"] = [f"{code} · {label}" for label in labels]
                e["group_scope"] = "printed_subgroup"
            elif not subgroups and len(codes)==1:
                e["groups"] = [f"{code} · весь курс"]
                e["group_scope"] = "course_program"
            e["program_labels"] = {g:f"{code} {name}".strip() for g in e["groups"]}
        lesson_text(e,calendar)
        apply_dates(e,c["text"],calendar,year,allow_list=True)
        if not re.search(r"\n[^\n]*(?:\bауд\.|\bлекц|\bпракт|\bлаб)",c["text"],re.I):
            e["issues"].append("Границы текста занятия в таблице с подгруппами требуют сверки.")
        if year and any(d and int(d[:4]) not in year for d in (e["valid_from"],e["valid_to"])):
            e["issues"].append("Дата в таблице не совпадает с учебным годом публикации.")
        entries.append(finish(e))
    return entries or None


def group_name(text):
    match = SFEDU_GROUP.search(text)
    if match:
        form = "о" if match[4].lower() in ("о","o","0") else "з"
        return f"{match[1].upper()}-{match[2]}{match[3] or ''}-{form}{match[5]}"
    value = clean(text)
    numbered = NUMBERED_GROUP.fullmatch(value)
    if numbered:
        n = numbered["after"] or numbered["number"] or numbered["before"]
        course = numbered["course"] or numbered["leading"]
        return f"{course} курс, группа {n.upper()}" if course else f"{n.upper()} группа"
    track = COURSE_TRACK.fullmatch(value)
    if track:
        return f"{track[1]} курс, {track[2]}"
    value = re.sub(r"^группа\s+", "", value, flags=re.I)
    match = DECORATED_GROUP.fullmatch(value)
    return f"{match[1]}-{match[2]}" if match else value


def is_group(text):
    value = clean(text)
    return bool(SFEDU_GROUP.search(text) or GROUP.fullmatch(value) or
                DECORATED_GROUP.fullmatch(value) or NUMBERED_GROUP.fullmatch(value) or COURSE_TRACK.fullmatch(value))


def program_key(text):
    return re.sub(r"\s*[-–—]\s*","-",clean(text).casefold())


def program_directory(parts, entries):
    directory = {}
    for p in parts:
        current = None
        for line in p["text"].splitlines():
            if re.match(r"^\s*(?:направление(?:\s+подготовки)?|специальность)\s",line,re.I):
                match = PROGRAM.search(line)
                if match and match[2].strip():
                    name = clean(match[2])
                    current = dict(code=match[1],name=name)
                    directory.setdefault(program_key(name),set()).add((match[1],name))
                continue
            profile = re.match(r"^\s*(?:направленность|профиль)\s*[-–—:]\s*(.+)",line,re.I)
            if profile and current:
                directory.setdefault(program_key(profile[1]),set()).add((current["code"],current["name"]))
    candidates = {}
    for entry in entries:
        for group,label in entry.get("program_labels",{}).items():
            if not label:
                continue
            explicit = PROGRAM.search(label)
            normalized = program_key(label)
            values = {(explicit[1],clean(explicit[2]) or None)} if explicit else directory.get(normalized,set())
            if explicit and not explicit[2]:
                named = {p for programs in directory.values() for p in programs if p[0]==explicit[1]}
                values = named or values
            if not values:
                prefixes = [(len(name),programs) for name,programs in directory.items() if normalized.startswith(name+" ")]
                if prefixes:
                    values = max(prefixes,key=lambda item:item[0])[1]
            if not values:
                values = {(None,label)}
            candidates.setdefault(group,set()).update(values)
    groups = sorted({g for e in entries for g in e.get("groups",[]) if not re.fullmatch(r"(?:весь|\d+)\s*курс",g,re.I)})
    for g in groups:
        code = SFEDU_GROUP.fullmatch(g)
        if code and not candidates.get(g):
            named = {p for programs in directory.values() for p in programs if p[0]==code[2]}
            candidates[g] = named or {(code[2],None)}
    return [dict(group=g,programs=[dict(code=code,name=name) for code,name in sorted(candidates.get(g,[]),key=str)])
            for g in groups]


def continue_weekday(entries, previous):
    first_day = next((i for i,e in enumerate(entries) if e.get("weekday")),None)
    if not previous or not first_day:
        return
    prev = next((e for e in reversed(previous) if e.get("weekday") and e.get("end")),None)
    if not prev or DAYS[(DAYS.index(prev["weekday"])+1)%7]!=entries[first_day]["weekday"]:
        return
    old_groups = {g for e in previous for g in e["groups"]}
    new_groups = {g for e in entries for g in e["groups"]}
    if old_groups!=new_groups:
        return
    last_end = max(e["end"] for e in previous if e.get("weekday")==prev["weekday"] and e.get("end"))
    for entry in entries[:first_day]:
        if "Не определён день." not in entry["issues"] or not entry.get("start"):
            continue
        start = datetime.strptime(entry["start"],"%H:%M")
        end = datetime.strptime(last_end,"%H:%M")
        if 0 <= (start-end).total_seconds() <= 3600:
            entry["weekday"] = prev["weekday"]
            entry["weekday_basis"] = "previous_page"
            entry["issues"].remove("Не определён день.")


OCR_GROUP = re.compile(r"(?<!\d)(\d{2}[А-ЯЁA-Z]{1,9})\s*[-–—.]?\s*([0-9ОOЗооз]{2}\.[0-9ОOЗооз]{2}\.[0-9ОOЗооз]{2})"
                       r"(\.[0-9ОOЗооз]{1,3})?\s*[-–—]\s*([оo0])(\d+)",re.I)
OCR_DIGITS = str.maketrans("ОOоoЗз","000033")


def scan_groups(text,program):
    return {f"{m[1].upper()}-{program}{(m[3] or '').translate(OCR_DIGITS)}-о{m[5]}"
            for m in OCR_GROUP.finditer(text) if m[2].translate(OCR_DIGITS)==program}


def stacked_weekday(text):
    parts = text.casefold().split()
    if len(parts)<3 or not all(re.fullmatch("[а-яё]",letter) for letter in parts):
        return None
    pattern = ".*".join(parts)
    candidates = [day for day in DAYS if re.search(pattern,day) and 2*len(parts)+1>=len(day)]
    return candidates[0] if len(candidates)==1 else None


def scan_clock(text):
    text = text.translate(OCR_DIGITS)
    text = re.sub(r"(?<=\d)[,.]\s*(?=\d{2}\b)",":",text)
    text = re.sub(r"(?<=\d)[ \t]+(?=\d{2}\b)",":",text)
    candidates = times(text)
    if not candidates and re.fullmatch(r"\s*\d{1,2}:\d{2}[.\s_]+\d{1,2}:\d{2}\s*",text):
        candidates = times("-".join(re.findall(r"\d{1,2}:\d{2}",text)))
    return [[a,b] for a,b in candidates if
            30<=(int(b[:2])-int(a[:2]))*60+int(b[3:])-int(a[3:])<=200]


def single_group_scan(table,group):
    cells = table["cells"]
    if any(c["col"]+c["colspan"]>4 for c in cells) or not any(
            c["col"]==2 and scan_clock(c["text"]) for c in cells):
        return cells
    body = []
    for c in cells:
        raw = c["text"]
        col = c["col"]
        if HEAD.get(clean(raw).casefold()) in ("day","time") or is_group(raw) or group in scan_groups(raw,group.split("-")[1][:8]):
            continue
        if col==1:
            day = weekday(raw) or (stacked_weekday(raw) if c["rowspan"]>=3 else None)
            if day:
                c = dict(c,text=day,ocr_raw=raw)
        elif col==2:
            pairs = scan_clock(raw)
            if pairs:
                c = dict(c,text=" ".join("-".join(pair) for pair in pairs),ocr_raw=raw)
            elif raw.strip():
                c = dict(c,text="",ocr_raw=raw,issues=[*c.get("issues",[]),"Нечёткое время в таблице скана."])
        body.append(dict(c,row=c["row"]+1))
    return [dict(row=1,col=i,rowspan=1,colspan=1,text=v) for i,v in enumerate(("Дни","Время",group),1)]+body


WEEK_CARD_HEADER = re.compile(rf"^({'|'.join(SHORT)})\s*({DAY_DATE})\.?$",re.I)
CARD_TIME = re.compile(rf"^\s*{CLOCK}\s*[-–—]\s*{CLOCK}")
CARD_STARTS = re.compile(rf"(?m)^[ \t]*{CLOCK}\s*[-–—]\s*{CLOCK}")


def academic_year(parts,filename):
    heading = "\n".join(p["text"][:1600] for p in parts)
    for text,pattern in ((heading,r"(?<!\d)(20\d{2})\s*[-–—/]\s*(20\d{2})(?!\d)"),
                         (filename,r"\bпол(?:угодие)?\s*[-–— ]+\s*(\d{2}|\d{4})[-–—](\d{2}|\d{4})(?!\d)")):
        for a,b in re.findall(pattern,text,re.I):
            first,last = int(a)+(2000 if len(a)==2 else 0),int(b)+(2000 if len(b)==2 else 0)
            if first+1==last:
                return first,last
    return None


def dated_cards(cells,source,groups,year):
    headers = {}
    for c in cells:
        match = WEEK_CARD_HEADER.fullmatch(clean(c["text"]))
        if not match:
            continue
        weekday_value = DAYS[SHORT.index(match[1].lower())]
        date_value = parse_date(match[2],[])
        if not date_value and year:
            d,m = map(int,re.split("[./]",match[2]))
            date_value = parse_date(f"{d}.{m}.{year[0 if m>=8 else 1]}",[])
        headers.setdefault(c["row"],{})[c["col"]] = weekday_value,date_value
    header_rows = {r for r,cols in headers.items() if len(cols)>=2}
    if not header_rows:
        return None
    entries = []
    for c in cells:
        if c["row"] in header_rows or not CARD_TIME.match(c["text"]):
            continue
        at = max((r for r in header_rows if r<c["row"]),default=None)
        if at is None or c["col"] not in headers[at]:
            continue
        day,date_value = headers[at][c["col"]]
        starts = [m.start() for m in CARD_STARTS.finditer(c["text"])]
        pieces = [c["text"][start:stop].strip() for start,stop in zip(starts,starts[1:]+[len(c["text"])])]
        for i,raw in enumerate(pieces,1):
            head,_,body = raw.partition("\n")
            entry = new_entry(f"{source}/R{c['row']}C{c['col']}",raw,{})
            entry.update(groups=groups,weekday=day,date=date_value,intervals=times(head),cell_variant=i)
            entry["issues"].extend(c.get("issues",[]))
            entry["source_box"] = c.get("box")
            entry["raw"] = body
            lesson_text(entry,[])
            entry["raw"] = raw
            if "·" in head:
                label = head.split("·",1)[1].strip()
                entry["kind"] = {"практ.":"практика","лаб.":"лабораторная"}.get(label.lower(),label)
            if not date_value:
                entry["issues"].append("Не найден учебный год для даты в заголовке.")
            entries.append(finish(entry))
    return entries


def exam_rows(cells,source,groups):
    rows = {}
    row_issues = {}
    for c in cells:
        rows.setdefault(c["row"],{})[c["col"]] = c["text"]
        if c.get("issues"):
            row_issues.setdefault(c["row"],[]).extend(c["issues"])
    if not rows or not any("дата"==clean(text).casefold() for text in rows[min(rows)].values()):
        return None
    labels = {"название дисциплины":"subject","преподаватель":"teachers",
              "форма проведения":"kind","место проведения":"location_text"}
    if not any(clean(row.get(3,"")).casefold()=="название дисциплины" for row in rows.values()):
        return None
    for row in rows.values():
        if clean(row.get(3,"")).casefold()=="группа":
            declared = [group_name(m[0]) for m in SFEDU_GROUP.finditer(row.get(4,""))]
            if declared:
                groups = declared
    entries = []
    entry = None
    for n,row in sorted(rows.items()):
        label = clean(row.get(3,"")).casefold()
        if label=="название дисциплины":
            if entry:
                entries.append(finish(entry))
            entry = new_entry(f"{source}/R{n}", "", {})
            day = parse_date(row.get(1,""),[])
            point = re.fullmatch(CLOCK,clean(row.get(2,"")))
            starts = f"{int(point[1]):02}:{point[2]}" if point and int(point[1])<24 else None
            entry.update(date=day,weekday=DAYS[date.fromisoformat(day).weekday()] if day else None,
                         start=starts,groups=groups,event_type="assessment")
        if not entry or label not in labels:
            continue
        entry["issues"].extend(row_issues.get(n,[]))
        value = clean(row.get(4,""))
        field = labels[label]
        entry[field] = ([value] if value else []) if field=="teachers" else value or None
        entry["raw"] += ("\n" if entry["raw"] else "")+f"{row[3]}: {value}"
        if field=="location_text":
            room = ROOM.search(value)
            entry["room"] = room[1] if room else None
            if "дистанцион" in value.casefold():
                entry["delivery"] = "дистанционно"
    if entry:
        entries.append(finish(entry))
    return entries


def weekday_columns(cells, source, context, module, calendar):
    header = {}
    for c in cells:
        day = weekday(c["text"])
        if day:
            header.setdefault(c["row"],{})[c["col"]] = day
    for row,days in sorted(header.items()):
        if len(days)<2 or len(set(days.values()))!=len(days):
            continue
        sidebar = [c for c in cells if c["row"]==row and c["col"]<min(days)]
        explicit = next((m for c in sidebar if (m:=re.fullmatch(
            r"(?i)([1-9])\s*к(?:урс)?\s+(\d+[а-яё]?)\s*гр(?:уппа)?\.?",clean(c["text"])))),None)
        programs = {m[0].strip() for line in context.splitlines()
                    if re.search(r"направлени|специальность|бакалавр|магистратур",line,re.I)
                    if (m:=PROGRAM.search(line))}
        program = next(iter(programs)) if len(programs)==1 else None
        years,_ = course_info(context)
        if explicit:
            course,group = int(explicit[1]),f"{explicit[2].upper()} группа"
            if program:
                group += f" ({PROGRAM.search(program)[1]})"
        elif program and len(years)==1 and any(matrix_label(c["text"])=="time" for c in sidebar):
            course = years[0]
            group = f"{course} курс"
        else:
            continue
        clocks = sorted(((c["row"],times(c["text"])) for c in cells
                         if c["row"]>row and c["col"]<min(days) and times(c["text"])),key=lambda entry:entry[0])
        if not clocks:
            continue
        entries = []
        for index,(start,period) in enumerate(clocks):
            stop = clocks[index+1][0] if index+1<len(clocks) else float("inf")
            for col,day in days.items():
                parts = [c for c in cells if start<=c["row"]<stop and col in span(c,"col") and c["text"].strip()]
                if not parts:
                    continue
                text = "\n".join(c["text"] for c in parts)
                if not re.search(r"[А-ЯЁа-яёA-Za-z]",text):
                    continue
                c = parts[0]
                e = new_entry(f"{source}/R{c['row']}C{c['col']}",text,module)
                e.update(groups=[group],weekday=day,intervals=period,group_courses={group:course},
                         program_labels={group:program} if program else {},source_box=c.get("box"),
                         issues=[issue for part in parts for issue in part.get("issues",[])])
                entries.extend(lesson_entries(e,calendar))
        if entries:
            return entries
    return None


def parse_schedule(parts, source_program=None, source_filename=""):
    lessons, review, calendar, pages = [], [], [], []
    notes = []
    module = dict(module=None,valid_from=None,valid_to=None)
    group_periods = {}
    previous_matrix = (None,None)
    clock_evidence = []
    word_tables = set()
    observed_groups = set().union(*(scan_groups(p["text"],source_program) for p in parts)) if source_program else set()
    scan_group = next(iter(observed_groups)) if len(observed_groups)==1 else None
    year = academic_year(parts,source_filename)
    document_groups = sorted({group_name(m[0]) for p in parts for m in SFEDU_GROUP.finditer(p["text"])})
    for part_index,p in enumerate(parts):
        compact = clean(p["text"]).casefold()
        if ("/image:" in p["location"] or p["location"].startswith("word/media/")) and (
                "документ подписан" in compact and "электронной подписью" in compact and
                not times(p["text"])):
            pages.append(dict(source=p["location"],method=p["method"],role=["signature"],
                              warnings=p["warnings"],table_geometry=p.get("table_geometry")))
            continue
        role = set()
        for n, t in enumerate(p["tables"],1):
            source = f"{p['location']}/table:{n}"
            cells = t["cells"]
            page_groups = sorted({group_name(m[0]) for m in SFEDU_GROUP.finditer(p["text"])})
            groups = page_groups if len(page_groups)==1 else document_groups if len(document_groups)==1 else []
            scope = program_scope(t.get("context") or t["title"] or p["text"],source_filename,groups)
            if not scope[0] and t["title"] and p["location"].startswith("docx:"):
                scope = program_scope(p["text"],source_filename,groups)
            if p["location"]=="docx:body":
                fingerprint = (scope,t["title"],tuple((c["row"],c["col"],c["rowspan"],c["colspan"],c["text"]) for c in cells))
                if fingerprint in word_tables:
                    continue
                word_tables.add(fingerprint)
            if scan_group and p.get("table_geometry") in ("adaptive_grid","image_grid"):
                cells = single_group_scan(t,scan_group)
            if p["method"]=="native":
                recognized = exam_rows(cells,source,groups)
                if recognized is None:
                    recognized = dated_cards(cells,source,groups,year)
                if recognized is None:
                    recognized = weekday_columns(cells,source,p["text"],module,calendar)
                if recognized is None:
                    recognized = headerless_flat(cells,source,t["title"],calendar,scope,year)
                if recognized is None:
                    recognized = program_grid(cells,source,t["title"],calendar,year)
                if recognized:
                    for entry in recognized:
                        (review if entry["issues"] else lessons).append(entry)
                    role.add("schedule")
                    continue
            cal = calendar_rows(t,source)
            if cal:
                calendar.extend(cal)
                role.add("calendar")
                continue
            rows = {}
            for c in cells:
                rows.setdefault(c["row"],[]).append(c)
            found = False
            flat_headers = {}
            for r,row in rows.items():
                header = []
                for c in row:
                    label = clean(c["text"]).lower().rstrip(".")
                    header.append((c,"program" if label in PROGRAM_HEADERS else HEAD.get(label) or matrix_label(c["text"])))
                keys = {k for _,k in header}
                if keys & {"time","time_location","start","slot"} and keys & {"subject","group","combined"}:
                    flat_headers[r] = [(c,k) for c,k in header if k]
            matrix_headers = set()
            for r,row in rows.items():
                groups = [c for c in row if is_group(c["text"])]
                if not groups or any(times(c["text"]) or (weekday(c["text"]) and matrix_label(c["text"])!="day" and
                              not (c["col"]<groups[0]["col"] and c["rowspan"]>=2)) for c in row):
                    continue
                titles = any(matrix_label(c["text"]) in ("time","day","slot")
                             for c in cells if c["col"]<groups[0]["col"] and r in span(c,"row"))
                if not titles and not flat_headers and all(NUMBERED_GROUP.fullmatch(clean(c["text"])) for c in groups):
                    titles = any(weekday(c["text"]) and r in span(c,"row") and r+1 in span(c,"row")
                                 for c in cells if c["col"]<groups[0]["col"])
                if titles or (not flat_headers and any("группа" in c["text"].lower() or
                                                       SFEDU_GROUP.search(c["text"]) for c in groups)):
                    matrix_headers.add(r)
            header_rows = sorted(flat_headers.keys() | matrix_headers)
            for idx,r in enumerate(header_rows):
                row = rows[r]
                stop = header_rows[idx+1] if idx+1 < len(header_rows) else float("inf")
                segment = [c for c in cells if r <= c["row"] < stop]
                groups = [c for c in row if is_group(c["text"])]
                groups = [c for c in groups if not re.search(
                    r"(?:\bЗФ\b|заочн|[-–—]\s*з\d+)",c["text"],re.I)]
                if r not in flat_headers and groups and any(c["col"] < groups[0]["col"] and
                                  (times(c["text"]) or HEAD.get(clean(c["text"]).lower()) == "slot") for c in cells):
                    changed = update_module(t["title"], calendar)
                    if changed:
                        module, group_periods = changed, {}
                    # Column titles can be merged vertically above the group labels.
                    leading = [c for c in cells if c["row"] < r and r in span(c,"row")]
                    start = header_rows[idx-1]+1 if idx else 0
                    prior = [c for c in cells if start<=c["row"]<r]
                    entries = matrix(leading+segment,groups,source,module,calendar,group_periods,prior)
                    clock_cols = {c["col"] for c in leading+prior+row
                                  if HEAD.get(clean(c["text"]).lower())=="time"}
                    clock_evidence.extend(times(c["text"]) for c in segment if c["col"] in clock_cols and times(c["text"]))
                    years,levels = course_info(p["location"].split(":",1)[-1] if p["location"].startswith("sheet:") else "")
                    for e in entries:
                        if len(years)==1:
                            for group in e["groups"]:
                                e.setdefault("group_courses",{}).setdefault(group,years[0])
                        if len(levels)==1:
                            for group in e["groups"]:
                                e.setdefault("group_levels",{}).setdefault(group,levels[0])
                    if not changed and previous_matrix[0]==part_index-1 and p["location"].startswith("page:"):
                        continue_weekday(entries,previous_matrix[1])
                    previous_matrix = part_index,entries
                else:
                    if r not in flat_headers:
                        continue
                    entries = flat(segment,flat_headers[r],t["title"],source,calendar,scope,year)
                for e in entries:
                    if p["method"] != "native" and p["warnings"]:
                        e["issues"].extend(p["warnings"])
                    (review if e["issues"] else lessons).append(e)
                found = True
                role.add("schedule")
            if not found and any(re.search(r"форм[аы]\s+отч[её]тности|наименование дисциплин.*зач[её]т",
                                           clean(c["text"]),re.I) for c in cells):
                role.add("curriculum")
            elif not found and any(times(c["text"]) or weekday(c["text"]) for c in cells):
                role.add("unparsed")
                review.append(dict(source=source,raw="\n".join(c["text"] for c in cells),
                                   issues=["Таблица содержит дни или время, но её структура не распознана."]))
            elif not found and p.get("table_geometry") and cells:
                role.add("unparsed")
                review.extend(dict(source=f"{source}/R{c['row']}C{c['col']}",raw=c["text"],
                                   source_box=c.get("box"),issues=["Проверьте группу, день и время по ячейке скана."])
                              for c in cells if c["text"] or c.get("issues"))
        if (not role and p["method"]=="native" and
                re.search(r"(?m)^\s*ПРИМЕЧАНИЯ\s*$",p["text"]) and not CARD_STARTS.search(p["text"])):
            role.add("notes")
            notes.append(dict(source=p["location"],text=p["text"]))
        if not role and p["text"].strip():
            role.add("unparsed")
            review.append({"source":p["location"],"raw":p["text"],"issues":["Структура расписания не распознана."]})
        elif not role and p["method"]!="native" and not p.get("is_blank"):
            role.add("unparsed")
            review.append(dict(source=p["location"],raw=p["text"],issues=["OCR не вернул текст страницы."]))
        pages.append({"source":p["location"],"method":p["method"],"role":sorted(role) or ["blank"],
                      "warnings":p["warnings"],"table_geometry":p.get("table_geometry"),
                      **({"source_rotation":p["source_rotation"]} if p.get("source_rotation") else {})})
    # PDF word wraps sometimes split a word with no hyphen. Rejoin only
    # when the same spelling occurs elsewhere in this document.
    vocabulary = {w.casefold() for p in parts for w in re.findall(r"[А-Яа-яЁё]{5,}", p["text"])}
    for e in lessons:
        words = e["subject"].split()
        for i in range(len(words)-1,0,-1):
            joined = words[i-1]+words[i]
            if joined.casefold() in vocabulary and min(len(words[i-1]),len(words[i])) <= 3:
                words[i-1:i+1] = [joined]
        e["subject"] = " ".join(words)
    headings = []
    for p in parts:
        for line in p["text"].splitlines()[:10]:
            if re.search(r"расписание|год[а-я]* обучения",line,re.I) and clean(line) not in headings:
                headings.append(clean(line))
    return dict(lessons=lessons, review=review, calendar=sorted(calendar,key=lambda x:x["start"]),
                pages=pages, timetable_headings=headings, groups=program_directory(parts,lessons+review),
                clock_evidence=clock_evidence,notes=notes)

