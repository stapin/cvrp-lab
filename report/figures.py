"""Vector figures generated from the archived experiment summary."""
from math import ceil, floor, log10

from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, String
from reportlab.lib import colors

INK = colors.HexColor("#24354A")
MUTED = colors.HexColor("#4C6074")
GRID = colors.HexColor("#DCE4EA")
TEAL = colors.HexColor("#006E68")
OCHRE = colors.HexColor("#A85515")


def label(d, x, y, value, *, size=8, anchor="start", color=MUTED, bold=False):
    d.add(String(x, y, str(value), fontName="ReportSans-Bold" if bold else "ReportSans",
                 fontSize=size, fillColor=color, textAnchor=anchor))


def line(d, x1, y1, x2, y2, color=GRID, width=0.6):
    d.add(Line(x1, y1, x2, y2, strokeColor=color, strokeWidth=width))


def tick_values(low, high, target=4):
    scale = 10 ** floor(log10((high - low) / max(1, target)))
    step = next(m * scale for m in (1, 2, 2.5, 5, 10)
                if m * scale >= (high - low) / target)
    return [step * i for i in range(ceil(low / step), floor(high / step) + 1)]


def nr(value):
    return f"{value:g}".replace(".", ",")


def mutation_figure(summary, design, width):
    d = Drawing(width, 247)
    series = summary["traces"]
    maximum = max(trace[-1][0] for trace in series.values())
    x0, x1 = 56, width - 18

    def x(evaluation):
        return x0 + (x1 - x0) * (evaluation - 1) / (maximum - 1)

    def panel(bottom, height, index, low, high, title, step=False):
        top = bottom + height
        label(d, x0, top + 8, title, size=9, bold=True, color=INK)
        for value in tick_values(low, high):
            y = bottom + height * (value - low) / (high - low)
            line(d, x0, y, x1, y)
            label(d, x0 - 6, y - 2.5, nr(value), anchor="end")
        for value in (5000, 10000, 15000, 20000, 25000):
            if value < maximum:
                line(d, x(value), bottom, x(value), top)
        for key, color in (("fixed", OCHRE), ("adaptive", TEAL)):
            points = []
            for item in series[key]:
                xx, yy = x(item[0]), bottom + height * (item[index] - low) / (high - low)
                if step and points:
                    points.extend((xx, points[-1]))
                points.extend((xx, yy))
            d.add(PolyLine(points, strokeColor=color, strokeWidth=1.5))
        line(d, x0, bottom, x1, bottom, INK, 0.7)

    line(d, x0, 236, x0 + 17, 236, TEAL, 1.9)
    label(d, x0 + 22, 233, "Адаптивный")
    line(d, x0 + 105, 236, x0 + 122, 236, OCHRE, 1.9)
    label(d, x0 + 127, 233, "Фиксированный")
    theta_max = max(item[1] for trace in series.values() for item in trace)
    costs = [item[3] for trace in series.values() for item in trace]
    panel(145, 62, 1, 0, theta_max * 1.08, "Параметр θ", step=True)
    panel(42, 75, 3, min(costs) * 0.94, max(costs) * 1.04, "Лучшая стоимость к оценке t", step=True)
    for value in [1, *range(5000, maximum, 5000), maximum]:
        label(d, x(value), 28, f"{value:,}".replace(",", " "), anchor="middle")
    label(d, (x0 + x1) / 2, 11, "Число вычислений функции приспособленности", anchor="middle")
    return d


def archive_figure(archives, width):
    d = Drawing(width, 112)
    slot = (width - 13) / len(archives)
    bottom, top = 25, 82
    for index, item in enumerate(archives):
        left = 37 + slot * index
        right = slot * (index + 1) - 5
        cells = [(int(m), cost) for m, cost in item["archive"].items()]
        best = min(cost for _, cost in cells)
        effects = [100 * (cost - best) / best for _, cost in cells]
        y_max = max(1, max(effects) * 1.08)
        m_min, m_max = cells[0][0], cells[-1][0]
        span = max(1, m_max - m_min)
        label(d, (left + right) / 2, 94, item["instance"], anchor="middle", bold=True, color=INK)
        for level in tick_values(0, y_max, 3):
            y = bottom + (top - bottom) * level / y_max
            line(d, left, y, right, y)
            label(d, left - 4, y - 2.3, nr(level), size=7, anchor="end")
        for m, value in zip((m for m, _ in cells), effects):
            x = left + (right - left) * (m - m_min) / span
            y = bottom + (top - bottom) * value / y_max
            d.add(Circle(x, y, 2.4 if value == 0 else 1.65,
                         fillColor=TEAL if value == 0 else OCHRE, strokeColor=None))
        line(d, left, bottom, right, bottom, INK, 0.7)
        label(d, left, 14, m_min, size=8, anchor="middle")
        if m_max != m_min:
            label(d, right, 14, m_max, size=8, anchor="middle")
    label(d, width / 2, 1, "Число выездов в оптимальном разбиении", anchor="middle")
    return d
