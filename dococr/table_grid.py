import bisect
import re
from collections import defaultdict
from statistics import median

from pdfplumber.table import cells_to_tables, edges_to_intersections, intersections_to_cells, merge_edges
from PIL import Image, ImageDraw, ImageFilter


def align_scan(image):
    preview = image.convert("L")
    preview.thumbnail((1000,1000),Image.Resampling.LANCZOS)
    if min(preview.size)<180:
        return image
    preview = preview.point([255 if level<145 else 0 for level in range(256)])
    width,height = preview.size
    strokes = re.compile(rb"\xff{%d,}" % max(18,round(width*.06)))

    def score(angle):
        pixels = preview.rotate(angle,fillcolor=0).tobytes()
        return sum((m.end()-m.start())**2 for y in range(height)
                   for m in strokes.finditer(pixels,y*width,(y+1)*width))

    base = score(0)
    best = max((score(angle),angle) for angle in (-4,-3,-2,-1,-.5,.5,1,2,3,4))
    if best[0]<max(50000,base*1.35):
        return image
    return image.rotate(best[1],Image.Resampling.BICUBIC,fillcolor="white")


def raster_grid(image, faint=False):
    gray = image.convert("L")
    threshold = 224 if faint else 145
    mask = gray.point([255 if level < threshold else 0 for level in range(256)])
    if faint:
        mask = mask.filter(ImageFilter.MaxFilter(3))
    edges = []
    for axis, projection in (("h",mask), ("v",mask.transpose(Image.Transpose.TRANSPOSE))):
        width, height = projection.size
        pixels = projection.tobytes()
        min_length = max(28,round(width*.024))
        runs = re.compile(rb"\xff{4,}" if faint else rb"\xff{%d,}" % min_length)
        for y in range(height):
            pieces = []
            for match in runs.finditer(pixels,y*width,(y+1)*width):
                start,end = match.start()-y*width,match.end()-y*width-1
                if faint and pieces and start-pieces[-1][1]<=9:
                    pieces[-1][1] = end
                    pieces[-1][2] += end-start+1
                else:
                    pieces.append([start,end,end-start+1])
            for a,b,total in pieces:
                if b-a+1<min_length or total<(b-a+1)*.69:
                    continue
                x0,top,x1,bottom = (a,y,b,y) if axis=="h" else (y,a,y,b)
                edges.append(dict(orientation=axis,x0=x0,x1=x1,top=top,bottom=bottom,
                                  width=x1-x0,height=bottom-top,object_type="line"))
                if len(edges)>24000:
                    return []
    merged = merge_edges(edges,4,4,8,8)
    if len(merged)>1800:
        return []
    boxes = intersections_to_cells(edges_to_intersections(merged,5,5))
    return [table for table in cells_to_tables(boxes) if len(table)>=6]


def adaptive_grid(image):
    try:
        import cv2
        import numpy as np
    except ImportError:
        return []
    preview = image.convert("L")
    preview.thumbnail((2560,2560),Image.Resampling.LANCZOS)
    gray = np.asarray(preview)
    height,width = gray.shape
    background = cv2.GaussianBlur(gray,(31,31),0)
    mask = np.where((gray.astype(np.int16)<background.astype(np.int16)-5)|(gray<160),255,0).astype(np.uint8)
    edges = []
    for axis in ("h","v"):
        horizontal = axis=="h"
        length = max(1,round(width*.105 if horizontal else height*.17))
        close_shape = (27,1) if horizontal else (1,27)
        line_shape = (length,1) if horizontal else (1,length)
        close = cv2.morphologyEx(mask,cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_RECT,close_shape))
        lines = cv2.morphologyEx(close,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,line_shape))
        _,_,stats,_ = cv2.connectedComponentsWithStats(lines)
        for x,y,w,h,_ in stats[1:]:
            if horizontal and h<=12:
                center = float(y+(h-1)/2)
                edges.append(dict(orientation=axis,x0=float(x),x1=float(x+w-1),top=center,bottom=center,
                                  width=float(w-1),height=0))
            elif not horizontal and w<=12:
                center = float(x+(w-1)/2)
                edges.append(dict(orientation=axis,x0=center,x1=center,top=float(y),bottom=float(y+h-1),
                                  width=0,height=float(h-1)))
    edges = merge_edges(edges,7,7,22,22)
    if len(edges)>1000:
        return []
    vertical = [e for e in edges if e["orientation"]=="v" and e["height"]>height*.35]
    if 4<=len(vertical)<=14:
        columns = sorted(e["x0"] for e in vertical)
        tall = max(vertical,key=lambda e:e["height"])
        horizontal = []
        for edge in edges:
            if edge["orientation"]!="h" or not tall["top"]-30<=edge["top"]<=tall["bottom"]+30:
                continue
            a = min(columns,key=lambda x:abs(x-edge["x0"]))
            b = min(columns,key=lambda x:abs(x-edge["x1"]))
            if b>a and abs(a-edge["x0"])<26 and abs(b-edge["x1"])<26:
                horizontal.append(dict(edge,x0=a,x1=b,width=b-a))
        if horizontal:
            top = min(e["top"] for e in horizontal)
            bottom = max(e["top"] for e in horizontal)
            edges = horizontal+[dict(e,top=top,bottom=bottom,height=bottom-top) for e in vertical]
    tables = cells_to_tables(intersections_to_cells(edges_to_intersections(edges,15,15)))
    sx,sy = image.width/width,image.height/height
    return [[(a*sx,b*sy,c*sx,d*sy) for a,b,c,d in t] for t in tables
            if len(t)>=8 and grid_area(t)>=width*height*.035]


def grid_area(table):
    a,b,c,d = grid_bounds(table)
    return (c-a)*(d-b)


def grid_bounds(table):
    return (min(b[0] for b in table),min(b[1] for b in table),max(b[2] for b in table),max(b[3] for b in table))


def clean_grid(image, grids):
    bounds = {edge for table in grids for x0,y0,x1,y1 in table for edge in
              ((x0,y0,x1,y0),(x0,y1,x1,y1),(x0,y0,x0,y1),(x1,y0,x1,y1))}
    if not bounds:
        return image
    cleaned = image.copy()
    draw = ImageDraw.Draw(cleaned)
    for edge in bounds:
        draw.line(edge,fill="white",width=5)
    return cleaned


def tokens_from(lines):
    return [word for line in lines for word in line.get("words",[line])
            if word.get("box") and word["text"].strip()]


def cell_text(words):
    if not words:
        return ""
    line_height = median(w["box"][3]-w["box"][1] for w in words)
    rows = []
    for word in sorted(words,key=lambda w:sum(w["box"][1::2])/2):
        y = sum(word["box"][1::2])/2
        if not rows or y-rows[-1][0]>max(2,line_height*.55):
            rows.append((y,[]))
        rows[-1][1].append(word)
    return "\n".join(" ".join(w["text"] for w in sorted(row,key=lambda w:w["box"][0])) for _,row in rows)


def assemble_tables(grids, lines, image):
    tables = []
    words = tokens_from(lines)
    ink = image.convert("L").point([255 if level < 135 else 0 for level in range(256)])
    for boxes in grids:
        xs = sorted({x for b in boxes for x in b[::2]})
        ys = sorted({y for b in boxes for y in b[1::2]})
        by_row = defaultdict(list)
        for box in boxes:
            for row in range(bisect.bisect_left(ys,box[1]),bisect.bisect_left(ys,box[3])):
                by_row[row].append(box)
        assigned = defaultdict(list)
        outside = []
        for word in words:
            a,b,c,d = word["box"]
            x,y = (a+c)/2,(b+d)/2
            if x<xs[0] or x>=xs[-1] or y<ys[0] or y>=ys[-1]:
                if xs[0]<=x<=xs[-1] and ys[0]-160<=y<ys[0]:
                    outside.append(word)
                continue
            row = bisect.bisect_right(ys,y)-1
            box = next((box for box in by_row[row] if box[0]<=x<box[2]),None)
            if box:
                assigned[box].append(word)
        cells = []
        for a,b,c,d in sorted(boxes,key=lambda box:(box[1],box[0])):
            content = assigned[a,b,c,d]
            interior = (round(a)+6,round(b)+6,round(c)-6,round(d)-6)
            if not content and (interior[0]>=interior[2] or interior[1]>=interior[3] or
                                ink.crop(interior).histogram()[255]<24):
                continue
            col,row = bisect.bisect_left(xs,a),bisect.bisect_left(ys,b)
            text = cell_text(content)
            confidence = [w["confidence"] for w in content if "confidence" in w]
            issues = ["Низкая уверенность OCR в ячейке."] if confidence and min(confidence)<.82 else []
            if not content:
                issues.append("В ячейке видны символы, которые OCR не прочитал.")
            if any(w["box"][0]<a-8 and w["box"][2]>a+8 or w["box"][0]<c-8 and w["box"][2]>c+8 for w in content):
                issues.append("OCR-текст пересекает границу ячейки.")
            cells.append(dict(row=row+1,col=col+1,rowspan=bisect.bisect_left(ys,d)-row,
                              colspan=bisect.bisect_left(xs,c)-col,text=text,
                              box=[a,b,c,d],issues=issues))
        if cells:
            tables.append(dict(title=cell_text(outside),cells=cells))
    return tables
