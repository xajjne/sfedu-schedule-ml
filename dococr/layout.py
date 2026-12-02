"""Recover simple column tables from word/line boxes after local OCR."""
from statistics import median
from .schedule import GROUP, HEAD, clean, times, weekday, pair_number


def optical_table(lines):
    tokens = []
    for line in lines:
        tokens.extend(line.get("words", [line]) if "box" in line or "words" in line else [])
    tokens = [w for w in tokens if w.get("box") and w["text"].strip()]
    if not tokens:
        return []
    height = median(max(1,w["box"][3]-w["box"][1]) for w in tokens)
    rows, center = [], None
    for w in sorted(tokens, key=lambda w: (w["box"][1]+w["box"][3])/2):
        y = (w["box"][1]+w["box"][3])/2
        if center is None or y-center > height*.65:
            rows.append([])
            center = y
        rows[-1].append(w)
    for i,row in enumerate(rows):
        row.sort(key=lambda w:w["box"][0])
        headers = []
        j = 0
        while j < len(row):
            w = row[j]
            label = clean(w["text"]).strip(".:")
            if j+1 < len(row):
                combined = label+" "+clean(row[j+1]["text"]).strip(".:")
                if combined.lower() in HEAD or (label.lower()=="группа" and
                        any(ch.isdigit() for ch in row[j+1]["text"])):
                    label = combined
                    j += 1
            if label.lower() in HEAD or GROUP.fullmatch(label):
                headers.append((w["box"][0],label))
            j += 1
        keys = {HEAD.get(s.lower()) for _,s in headers}
        matrix = any(GROUP.fullmatch(s) for _,s in headers)
        if not (keys & {"time","start","slot"} and (matrix or keys & {"group","subject"})):
            continue
        cells = [dict(row=1,col=c,rowspan=1,colspan=1,text=s) for c,(_,s) in enumerate(headers,1)]
        for r, words in enumerate(rows[i+1:],2):
            values = {}
            for w in sorted(words,key=lambda w:w["box"][0]):
                x = w["box"][0]
                col = max((j for j,(hx,_) in enumerate(headers,1) if x >= hx-height*.9),default=1)
                values.setdefault(col,[]).append(w["text"])
            for col, texts in values.items():
                cells.append(dict(row=r,col=col,rowspan=1,colspan=1,text=" ".join(texts)))
        if matrix:
            # Join wrapped cell lines up to the next visible time or pair label.
            # A new weekday also starts a row, even if its clock was unreadable.
            clocks = {j for j,(_,s) in enumerate(headers,1) if HEAD.get(s.lower()) in ("time","slot")}
            days = {j for j,(_,s) in enumerate(headers,1) if HEAD.get(s.lower())=="day"}
            starts = sorted({c["row"] for c in cells if c["row"]>1 and
                             (c["col"] in clocks and (times(c["text"]) or pair_number(c["text"])) or
                              c["col"] in days and weekday(c["text"]))})
            if not starts:
                continue
            folded = {}
            for c in cells:
                target = next((r for r in reversed(starts) if r<=c["row"]), c["row"])
                key = target,c["col"]
                if key in folded:
                    folded[key]["text"] += "\n"+c["text"]
                else:
                    folded[key] = dict(c,row=target)
            cells = list(folded.values())
            day_cells = [c for c in cells if c["col"] in days and weekday(c["text"])]
            for idx,c in enumerate(day_cells):
                stop = day_cells[idx+1]["row"] if idx+1<len(day_cells) else max(starts)+1
                c["rowspan"] = stop-c["row"]
        return [dict(title="",cells=cells)]
    return []

