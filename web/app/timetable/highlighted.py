"""Prepare the highlighted slots in a full VIT-style grid for the vision reader.

Keep the original day, time and course text together. If the layout does
not match, send the ordinary timetable image for review instead.
"""
from itertools import groupby

from PIL import Image, ImageChops


def bands(profile, fraction, minimum):
    """Contiguous spans with enough pixels of the target color."""
    peak = max(profile, default=0)
    if not peak:
        return []
    result = []
    for active, group in groupby(enumerate(profile), lambda item: item[1] >= fraction * peak):
        if active:
            indices = [i for i, value in group]
            if len(indices) >= minimum:
                result.append((indices[0], indices[-1] + 1))
    return result


def row_profile(mask):
    return list(mask.resize((1, mask.height), Image.Resampling.BOX).get_flattened_data())


def time_columns(mask):
    """Two sets of six periods separated by lunch. Allow faint grid lines."""
    profile = list(mask.resize((mask.width, 1), Image.Resampling.BOX).get_flattened_data())
    for percent in range(60, 89, 2):
        columns = bands(profile, percent / 100, 16)
        if len(columns) != 12:
            continue
        widths = [right - left for left, right in columns]
        gaps = [b[0] - a[1] for a, b in zip(columns, columns[1:])]
        if min(widths) * 3 > max(widths) and gaps[5] >= min(widths) / 3 and max(gaps[:5] + gaps[6:]) < min(widths) / 3:
            return columns
    return []


def highlighted_sheet(image):
    """Return a comparison sheet and each strip's type, or None for other layouts."""
    red, green, blue = image.split()
    yellow = ImageChops.subtract(green, blue).point(lambda v: 255 if v >= 30 else 0)
    columns = time_columns(yellow)
    if not columns:
        return None

    # Pale theory rows alternate with darker lab rows. Read the two
    # separate pairs of start/end headers directly from the picture.
    warm = ImageChops.subtract(red, blue).point(lambda v: 255 if v >= 24 else 0)
    pale = ImageChops.darker(warm, blue.point(lambda v: 255 if v > 197 else 0))
    theory = bands(row_profile(pale), 0.3, 7)
    if len(theory) != 7:
        return None
    blue_mask = ImageChops.subtract(blue, red).point(lambda v: 255 if v >= 25 else 0)
    header = bands(row_profile(blue_mask)[:theory[0][0]], 0.55, 4)
    if not header or len(header) > 4:
        return None
    top, bottom = header[0][0], header[-1][1]
    if bottom - top < 20 or theory[0][0] - bottom > 10:
        return None
    middle = (top + bottom) // 2
    body = row_profile(yellow)
    boundary = max(body) * 0.35
    end = next((i for i in range(theory[-1][1] + 5, len(body)) if body[i] < boundary), image.height)
    highlight = ImageChops.darker(yellow, ImageChops.subtract(green, red).point(lambda v: 255 if v >= 15 else 0))
    left = columns[0][0]
    label_left = max(0, left - 2 * (columns[0][1] - left))
    if left - label_left < 28:
        return None

    cells = []
    components = []
    for day, (start, split) in enumerate(theory):
        stop = theory[day + 1][0] if day + 1 < len(theory) else end
        if stop - split < 6 or stop - split > 4 * (split - start):
            return None
        label = (label_left, start, left, stop)
        for y1, y2, h1, h2 in ((start, split, top, middle), (split, stop, middle, bottom)):
            for x1, x2 in columns:
                cell = (x1, y1, x2, y2)
                density = highlight.crop(cell).resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
                if 25 < density < 100:
                    return None  # unsure whether this cell is occupied
                if density >= 100:
                    cells.append((label, (x1, h1, x2, h2), cell))
                    components.append("lab" if y1 == split else "theory")
    if not 1 <= len(cells) <= 48:
        return None

    # The number of crops is bounded. No generated course data, dates or
    # timings are added. A lab with two adjacent periods keeps both rows.
    height = min(100, 2400 // len(cells))
    sheet = Image.new("RGB", (780, height * len(cells)), "white")
    for i, parts in enumerate(cells):
        for box, x, width in zip(parts, (0, 260, 480), (250, 210, 300)):
            tile = image.crop(box).resize((width, height - 5), Image.Resampling.LANCZOS)
            sheet.paste(tile, (x, i * height))
    return sheet, components

