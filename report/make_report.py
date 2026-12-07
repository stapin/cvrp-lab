"""Build the Russian PDF and two standalone vector figures from summary.json."""
from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path

from reportlab.graphics import renderSVG
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from experiments.analyze import LABELS, PRIMARY
from experiments.run import DESIGN, ROOT
from .figures import archive_figure, mutation_figure

HERE = Path(__file__).resolve().parent
W = A4[0] - 106
DARK = colors.HexColor("#142940")
BODY = colors.HexColor("#223044")
MUTED = colors.HexColor("#4C6074")
ACCENT = colors.HexColor("#006E68")
RULE = colors.HexColor("#CFDCE4")
PALE = colors.HexColor("#F2F6F8")
WHITE = colors.white


def register_fonts(directory):
    families = [
        ("ReportSerif", ("Times New Roman.ttf", "LiberationSerif-Regular.ttf", "times.ttf")),
        ("ReportSerif-Bold", ("Times New Roman Bold.ttf", "LiberationSerif-Bold.ttf", "timesbd.ttf")),
        ("ReportSerif-Italic", ("Times New Roman Italic.ttf", "LiberationSerif-Italic.ttf", "timesi.ttf")),
        ("ReportSerif-BoldItalic", ("Times New Roman Bold Italic.ttf", "LiberationSerif-BoldItalic.ttf", "timesbi.ttf")),
        ("ReportSans", ("Arial.ttf", "LiberationSans-Regular.ttf", "arial.ttf")),
        ("ReportSans-Bold", ("Arial Bold.ttf", "LiberationSans-Bold.ttf", "arialbd.ttf")),
        ("ReportMono", ("Courier New.ttf", "LiberationMono-Regular.ttf", "cour.ttf")),
    ]
    system = [
        Path("/System/Library/Fonts/Supplemental"), Path("C:/Windows/Fonts"),
        Path("/usr/share/fonts/truetype/liberation2"), Path("/usr/share/fonts/truetype/liberation"),
    ]
    paths = [directory] if directory else system
    for name, candidates in families:
        path = next((base / candidate for base in paths for candidate in candidates
                     if (base / candidate).is_file()), None)
        if path is None:
            raise SystemExit(f"Font for {name} not found. Use --fonts with a directory of supported TTFs.")
        pdfmetrics.registerFont(TTFont(name, str(path)))
    pdfmetrics.registerFontFamily("ReportSerif", normal="ReportSerif",
                                  bold="ReportSerif-Bold", italic="ReportSerif-Italic",
                                  boldItalic="ReportSerif-BoldItalic")


def styles():
    body = ParagraphStyle("Body", fontName="ReportSerif", fontSize=11.2, leading=14.5,
                          textColor=BODY, spaceAfter=7, allowWidows=0, allowOrphans=0)
    return {
        "body": body,
        "title": ParagraphStyle("Title", parent=body, fontName="ReportSans-Bold",
                                fontSize=23, leading=27, textColor=DARK, spaceAfter=12),
        "subtitle": ParagraphStyle("Subtitle", parent=body, fontName="ReportSans",
                                   fontSize=10.4, leading=14, textColor=ACCENT, spaceAfter=13),
        "author": ParagraphStyle("Author", parent=body, fontSize=12, leading=16, spaceAfter=12),
        "h1": ParagraphStyle("H1", parent=body, fontName="ReportSans-Bold",
                             fontSize=16, leading=19, textColor=DARK,
                             spaceBefore=7, spaceAfter=8, keepWithNext=True),
        "h2": ParagraphStyle("H2", parent=body, fontName="ReportSans-Bold",
                             fontSize=12, leading=15, textColor=DARK,
                             spaceBefore=7, spaceAfter=5, keepWithNext=True),
        "caption": ParagraphStyle("Caption", parent=body, fontName="ReportSerif",
                                 fontSize=9.6, leading=11.7, textColor=MUTED,
                                 spaceAfter=8, alignment=TA_CENTER),
        "tabletitle": ParagraphStyle("TableTitle", parent=body, fontName="ReportSerif-Bold",
                                    fontSize=10.6, leading=12.8, textColor=DARK,
                                    spaceBefore=5, spaceAfter=5, keepWithNext=True),
        "note": ParagraphStyle("Note", parent=body, fontSize=9.6, leading=12.1, textColor=MUTED),
        "math": ParagraphStyle("Math", parent=body, fontSize=11, leading=14, alignment=TA_CENTER),
        "pseudo": ParagraphStyle("Pseudo", parent=body, fontName="ReportMono",
                                 fontSize=8.6, leading=11.3, textColor=BODY, spaceAfter=0),
        "ref": ParagraphStyle("Ref", parent=body, fontSize=9.5, leading=11.6,
                             leftIndent=13, firstLineIndent=-13, spaceAfter=3.8),
    }


def pct(value, sign=False):
    return f"{value:{'+' if sign else ''}.2f}".replace(".", ",") + "%"


def number(value):
    return f"{value:,.1f}".replace(",", " ").replace(".", ",").removesuffix(",0")


def pv(value):
    if value < 0.0001:
        return f"{value:.2e}".replace(".", ",").replace("e-0", "e−").replace("e-", "e−")
    return f"{value:.4f}".replace(".", ",")


def footer(canvas, doc):
    page = canvas.getPageNumber()
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.55)
    canvas.line(53, 42, A4[0] - 53, 42)
    canvas.setFont("ReportSans", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(53, 28, "Университет ИТМО   /   Эволюционные алгоритмы")
    canvas.drawRightString(A4[0] - 53, 28, str(page))


def build(design, summary, args):
    s = styles()
    story = []
    effects = {(row["algorithm"], row["reference"]): row for row in summary["overall"]}
    per_instance = {(row["instance"], row["algorithm"]): row for row in summary["per_instance"]}
    medians = {(row["instance"], row["algorithm"]): row for row in summary["medians"]}
    demos = [summary["archives"][i] for i in (0, 3, 9)]
    adapt_chart = mutation_figure(summary, design, W)
    qd_chart = archive_figure(demos, W)
    adapt_chart.hAlign = qd_chart.hAlign = "CENTER"
    renderSVG.drawToFile(adapt_chart, str(args.results / "mutation_trace.svg"))
    renderSVG.drawToFile(qd_chart, str(args.results / "qd_archive.svg"))

    def p(value, kind="body"):
        story.append(Paragraph(value, s[kind]))

    def page():
        story.append(PageBreak())

    def h(value, level=2):
        p(value, f"h{level}")

    def pseudo(lines):
        content = "<br/>".join(escape(entry).replace(" ", "&#160;") for entry in lines)
        table = Table([[Paragraph(content, s["pseudo"])]], colWidths=[W])
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), PALE),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.extend([table, Spacer(1, 7)])

    def table(heading, headers, rows, widths, font_size=8.5):
        p(heading, "tabletitle")
        header_style = ParagraphStyle("TH", fontName="ReportSans-Bold",
                                      fontSize=font_size, leading=font_size + 1.7,
                                      textColor=WHITE, alignment=TA_CENTER)
        display_header = [Paragraph(cell, header_style) for cell in headers]
        tab = Table([display_header, *rows], colWidths=widths, repeatRows=1, hAlign="CENTER")
        tab.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), DARK),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, PALE]),
            ("FONTNAME", (0, 1), (-1, -1), "ReportSans"),
            ("FONTSIZE", (0, 1), (-1, -1), font_size),
            ("TEXTCOLOR", (0, 1), (-1, -1), BODY),
            ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, 0), 5),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
            ("TOPPADDING", (0, 1), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 1), (-1, -1), 3),
            ("LINEBELOW", (0, -1), (-1, -1), 0.55, RULE),
        ]))
        story.extend([tab, Spacer(1, 6)])

    def effect(label, ref):
        row = effects[label, ref]
        return f"{pct(row['effect_pct'], True)} (p<sub>Холм</sub> = {pv(row['p_holm'])})"

    def both(label):
        return f"{effect(label, 'baseline')} к (1+1)-EA и {effect(label, 'greedy-ea')} к жадному EA"

    black = effects[PRIMARY[0]]
    gray = effects[PRIMARY[1]]
    black_mult = sum(row["algorithm"] == "black" and row["p_holm"] < .05
                     for row in summary["per_instance"])
    gray_mult = sum(row["algorithm"] == "gray" and row["p_holm"] < .05
                    for row in summary["per_instance"])

    p("Лабораторная работа  /  2026/27 учебный год", "subtitle")
    p("Эволюционные алгоритмы<br/>для задачи маршрутизации<br/>с ограничением вместимости", "title")
    p(f"<b>{escape(args.name)}</b><br/>Группа {escape(args.group)}  ·  ИСУ {escape(args.isu)}<br/>"
      "Университет ИТМО, Санкт-Петербург, Россия", "author")
    p(f"<b>Аннотация.</b> В работе исследован эволюционный поиск на перестановках для CVRP "
      f"при бюджете 100<i>n</i> вычислений. Реализованы неэлитический ЭА, симуляция отжига, "
      f"ЭА с адаптацией мутации и фиксированный контроль, EDA, QD и два алгоритма для улучшения "
      f"прототипов. На десяти случайно выбранных экземплярах проведено по 20 запусков каждого "
      f"алгоритма. Для целевых сравнений медианное снижение <i>Q</i><sub>B</sub> по блокам "
      f"составило {pct(black['effect_pct'])} в black-box и {pct(gray['effect_pct'])} в gray-box "
      f"относительно соответствующих прототипов.")
    p("<b>Ключевые слова.</b> Эволюционные алгоритмы, CVRP, адаптация мутации, EDA, Quality-Diversity.", "note")
    h("1  Введение", 1)
    p("В CVRP требуется найти допустимые выезды из депо с минимальной суммарной длиной [1]. "
      "В этой работе порядок обслуживания кодируется перестановкой, а границы выездов вычисляются "
      "при оценке. Цель экспериментов — сравнить стратегии поиска при общем бюджете и проверить "
      "две гипотезы о превосходстве над прототипами в соответствующих режимах доступа к данным.")
    h("2  Описание задачи", 1)
    h("2.1  Перестановка, вместимость и стоимость")
    p("В полном взвешенном графе выделено депо 0. Каждый клиент обслуживается ровно один раз. "
      "В одном выезде автомобиль загружает не более <i>C</i>, посещает несколько клиентов "
      "и возвращается в депо. Число выездов не ограничено сверху. На рис. 1 проиллюстрировано "
      "разбиение порядка обслуживания на отдельные выезды.")
    figure = Image(str(HERE / "graph-example.png"))
    figure._restrictSize(215, 145)
    figure.hAlign = "CENTER"
    story.append(KeepTogether([figure, Spacer(1, 4), Paragraph(
        "Рис. 1. Пример выездов из депо и возврата в него. Иллюстрация из задания.", s["caption"])]))

    page()
    h("2.2  Функция приспособленности", 1)
    p("Пусть π = (π<sub>1</sub>, …, π<sub>n</sub>) — перестановка индексов клиентов. "
      "Последний выезд для префикса длины <i>i</i> может начинаться в позиции <i>j</i>, "
      "если суммарный спрос клиентов с позиции <i>j</i> по <i>i</i> не превышает <i>C</i>. "
      "При <i>D</i><sub>0</sub> = 0 минимальная стоимость префикса равна")
    p("<i>D</i><sub>i</sub> = min<sub>допустимых j</sub> "
      "{ <i>D</i><sub>j−1</sub> + ℓ(0, π<sub>j</sub>) + "
      "∑<sub>t=j</sub><super>i−1</super> ℓ(π<sub>t</sub>, π<sub>t+1</sub>) + ℓ(π<sub>i</sub>, 0) }.",
      "math")
    p("Итоговая стоимость <i>f</i>(π) равна <i>D</i><sub>n</sub>. При равной стоимости "
      "разбиений эталонный декодер выбирает самое позднее начало последнего выезда "
      "на каждом шаге динамики.")
    p("Для серии запусков использован C++-бэкенд <font name='ReportMono'>fast</font>. "
      "Если <i>P</i><sub>i</sub> — стоимость пути по перестановке от первого клиента до "
      "позиции <i>i</i>, то у кандидата <i>j</i> зависящая от начала часть равна "
      "<i>D</i><sub>j−1</sub> + ℓ(0, π<sub>j</sub>) − <i>P</i><sub>j</sub>. "
      "Допустимые начала образуют скользящий интервал. Монотонная очередь хранит минимум "
      "этого выражения и оставляет более позднее начало при равенстве. Вычисление "
      "занимает O(<i>n</i>) вместо O(<i>n</i>²) после подготовки матрицы расстояний [3]. "
      "Для входов вне области точной целочисленной арифметики используется эталонная динамика.")
    p("Совпадение стоимости и границ маршрутов проверено на 260 случайных перестановках "
      "из 13 экземпляров и на двух граничных примерах. Для всех десяти решателей "
      "истории оценок совпали с бэкендом Python в двух контрольных запусках.")
    h("2.3  Экземпляры и итоговая метрика")
    p("Использованы XML-экземпляры набора X Ушоа и соавторов [2]. В библиотеке 100 "
      "экземпляров с 100–1000 клиентами. Число в имени после <i>n</i> включает депо, "
      "а суффикс <i>k</i> не задаёт верхнюю границу числа выездов. Расстояния вычисляет "
      "предоставленный загрузчик по евклидовой метрике с округлением до целых.")
    p("Каждый запуск использует ровно <i>B</i> = 100<i>n</i> вызовов "
      "<font name='ReportMono'>BudgetedObjective.evaluate</font>, включая инициализацию, "
      "повторы, рестарты и калибровку отжига. <i>Q</i><sub>B</sub> — минимум "
      "<i>f</i> среди всех зарегистрированных оценок. В QD число выездов получают "
      "через <font name='ReportMono'>len(instance.routes(π))</font> после оценки π. "
      "Восстановление маршрутов уже оценённой перестановки не расходует бюджет.")
    h("2.4  Прототипы и режимы доступа")
    p("<b>OnePlusOneEA.</b> Случайный родитель, геометрическое число инверсий "
      "Pr(<i>K</i> = <i>k</i>) = 2<super>−k</super> при <i>k</i> ≥ 1 и принятие при "
      "стоимости потомка не выше текущей. После max(100, 5<i>n</i>) оценок без строгого "
      "улучшения выбирается новая случайная перестановка.")
    p("<b>GreedyInitializedEA.</b> Первая перестановка строится выбором ближайшего "
      "необслуженного клиента, чей спрос помещается в остаток вместимости. При отсутствии "
      "подходящего клиента автомобиль возвращается в депо. При равенстве расстояний "
      "выбирается меньший индекс. Далее действует логика OnePlusOneEA.")
    p("Оба прототипа запущены без изменений. Black-box использует <i>n</i> и результаты "
      "бюджетных оценок. QD дополнительно получает только число выездов. Доступ к данным "
      "экземпляра разрешён GrayBoxEA и жадному прототипу.")

    page()
    h("3  Эксперименты", 1)
    h("3.1  Неэлитический ЭА и симуляция отжига")
    p("<b>(1,8)-ЭА.</b> Из случайного родителя строятся восемь потомков. Для каждого "
      "обращается отрезок между двумя независимыми равномерными индексами. Лучший "
      "потомок заменяет родителя даже при ухудшении. При равенстве выбирается первый. "
      "Последнее поколение использует остаток бюджета.")
    p("<b>Отжиг.</b> Из начальной случайной перестановки оцениваются 24 пробных мутанта. "
      "Если медиана положительных приращений равна Δ<sub>мед</sub>, то <i>T</i><sub>0</sub> = "
      "−Δ<sub>мед</sub> / ln(0,65). При их отсутствии Δ<sub>мед</sub> = max(1, <i>f</i>(π)/<i>n</i>). "
      "Отжиг начинает с лучшей оценённой перестановки. При <i>H</i> оставшихся оценках температура "
      "<i>T</i><sub>t</sub> = <i>T</i><sub>0</sub> · 0,002<super>t / max(1,H−1)</super>, "
      "где <i>t</i> начинается с нуля. Ухудшение на Δ принимается с вероятностью "
      "exp(−Δ/<i>T</i><sub>t</sub>), равные и улучшающие ходы принимаются всегда [4].")
    p("<b>Смешанная мутация.</b> В отжиге и последующих алгоритмах с такой мутацией одно "
      "применение выбирает инверсию с вероятностью 0,40, перенос блока с вероятностью 0,45 "
      "или обмен двух позиций с вероятностью 0,15. Длина блока выбирается равномерно из списка "
      "(1, 1, 1, 2, 2, 3, 5) и ограничивается <i>n</i>. Начало и позиция вставки выбираются "
      "равномерно среди допустимых позиций.")
    p(f"По табл. 4 эффект (1,8)-ЭА составил {both('comma')}. У отжига — {both('anneal')}. "
      "Отжиг допускает ухудшения с убывающей вероятностью и оказался сильнее (1,8)-ЭА.")
    h("3.2  Адаптация шага мутации")
    p("Элитический (1+1)-ЭА из случайного старта выполняет 1 + Pois(θ) инверсий "
      "на потомка и принимает его при невозрастании стоимости. Обе версии начинают "
      "с θ = 1,25. В адаптивной версии после каждой серии из max(40, <i>n</i> // 2) "
      "оценок измеряется доля <i>s</i> строгих улучшений. Новое θ равно θ · exp(1,2 · "
      "(<i>s</i> − 0,12)) с ограничением на интервал [0,10; 4,00]. В контрольной версии θ постоянно.")
    adaptive_trace = summary["traces"]["adaptive"]
    theta_peak = number(max(item[1] for item in adaptive_trace))
    p(f"Адаптация улучшила результат к фиксированному шагу на {effect('adaptive', 'fixed')}. "
      f"К прототипам получено {both('adaptive')}. На рис. 2 шаг сначала растёт "
      f"до {theta_peak}, затем падает до 0,10. Конечная стоимость адаптивной версии "
      f"равна {number(adaptive_trace[-1][3])}, фиксированной — "
      f"{number(summary['traces']['fixed'][-1][3])}.")
    story.append(KeepTogether([adapt_chart, Paragraph(
        f"Рис. 2. Траектории шага мутации и лучшей стоимости на {design['trace_instance']}, "
        f"seed {design['trace_seed']}.", s["caption"])]))

    page()
    h("3.3  Алгоритм EDA", 1)
    p("Из 48 случайных перестановок отбираются восемь лучших. В каждом поколении "
      "частоты появления неориентированных пар соседних клиентов в элите задают "
      "вероятностную модель связей [5].")
    p("Сэмплирование начинается со случайного клиента. Следующий клиент выбирается "
      "среди соседей текущего с весом, равным квадрату частоты. Уже посещённые клиенты "
      "отклоняются, и после восьми неудачных выборок или при пустом списке используется "
      "равномерный выбор из оставшихся. Так строятся четыре потомка за поколение. "
      "Остальные 36 получаются смешанной мутацией случайного элитного родителя, "
      "с вероятностью 0,14 применяемой дважды. Элита переносится без переоценки.")
    p(f"EDA уступил обоим прототипам (табл. 4), эффекты составили {both('eda')}. "
      "Частотная модель может закреплять распространённые связи ранней элиты. "
      "Для оценки вклада модели потребовался бы контроль с той же схемой отбора и мутации.")
    h("3.4  Алгоритм Quality-Diversity", 1)
    p("В архиве MAP-Elites [6] ячейка соответствует числу выездов <i>m</i> "
      "при оптимальном разбиении. После бюджетной оценки потомок заполняет пустую "
      "ячейку или заменяет её перестановку и стоимость при строгом улучшении.")
    p("Первые 12 перестановок случайны. Далее случайный иммигрант выбирается "
      "с вероятностью 0,006. В остальных случаях родитель выбирается турниром двух "
      "равномерно взятых занятых ячеек с вероятностью 0,75, иначе равномерно. "
      "Число смешанных мутаций выбирается из (1, 1, 1, 2, 4). Алгоритм получает только "
      "длину списка маршрутов уже оценённой перестановки.")
    p(f"QD уступил по Q<sub>B</sub> обоим прототипам, {both('qd')} (табл. 4). "
      f"Табл. 1 и рис. 3 показывают архивы трёх запусков с seed {design['trace_seed']}. "
      "Кратчайшие решения используют больше выездов, чем минимум в архиве. "
      "Часть бюджета ушла на улучшение решений с другими значениями m.")
    qd_rows = [[item["instance"], str(item["demo_best_routes"]), number(item["demo_best_cost"]),
                f"{item['demo_min']}–{item['demo_max']}", str(item["demo_count"]),
                pct(item["bound_occupancy_pct"]), number(item["median_count"])]
               for item in demos]
    table("Таблица 1. Заполненность архивов QD",
          ["Экземпляр", "m лидера", "Q<sub>B</sub>", "Интервал m", "Ячеек",
           "Покрытие", "Медиана ячеек<br/>за 20 запусков"],
          qd_rows, [94, 58, 65, 66, 49, 68, W - 400])
    p("Покрытие рассчитано от диапазона между нижней границей по суммарному спросу "
      "и n. В наблюдавшихся интервалах заполнены все ячейки.", "note")
    story.append(KeepTogether([qd_chart, Paragraph(
        "Рис. 3. Архивы QD. По вертикали — превышение длины над лидером данного архива, %. "
        "Пустым ячейкам не соответствуют точки. Масштаб Y индивидуален.", s["caption"])]))

    page()
    h("3.5  Превосходство в режиме black-box", 1)
    p("BlackBoxEA использует случайный старт и один активный родитель. "
      "Оператор чередует инверсии, переносы блоков и обмены. Перенос короткой цепочки "
      "сохраняет её внутренние связи. После стагнации поиск продолжается от возмущённой "
      "копии лучшего решения за весь запуск. При перестановке блоков три случайные границы "
      "делят её на A, B, C, D, которые собираются в порядке A, D, C, B.")
    pseudo([
        "p ← случайная перестановка; оценить p; s ← 0",
        "пока есть бюджет",
        "  если s достиг max(40, 5n)",
        "    c ← копия глобального лидера",
        "    с вероятностью 0,22 переставить четыре блока c",
        "    применить к c шесть смешанных мутаций",
        "    оценить c; p ← c; s ← 0",
        "  иначе",
        "    c ← смешанная мутация p; с вероятностью 0,07 мутировать ещё раз",
        "    оценить c; обнулить s при строгом улучшении, иначе увеличить s",
        "    принять c при f(c) ≤ f(p)",
        "вернуть лучшую из всех оценённых перестановок",
    ])
    p(f"Медиана эффекта к OnePlusOneEA составила {effect('black', 'baseline')}. "
      f"Медианный парный эффект положителен на {black['positive_instances']} из "
      f"{len(design['test'])} экземпляров. После коррекции локальных тестов "
      f"превосходство обнаружено на {black_mult}. Сопоставление с жадным прототипом "
      f"дало {effect('black', 'greedy-ea')} (табл. 4–5).")
    h("3.6  Превосходство в режиме gray-box", 1)
    p("GrayBoxEA использует попарные расстояния, расстояния до депо, спрос и вместимость. "
      "Для каждого клиента берутся 16 ближайших соседей. Пары из объединения списков "
      "получают оценку экономии <i>d</i>(0, <i>a</i>) + <i>d</i>(0, <i>b</i>) − "
      "<i>d</i>(<i>a</i>, <i>b</i>). Пары с неотрицательной экономией проверяются в порядке "
      "убывания оценки. По правилу Кларка–Райта [7] объединяются разные "
      "маршруты, если оба клиента находятся на их концах и совместный спрос допустим. "
      "Для диверсификации экономия умножается на 1 + ε, где ε равномерно распределено "
      "на [−δ, δ]. Первая конструкция детерминирована (δ = 0), для ещё 11 δ берётся из "
      "U[0,04; 0,32]. Полученные маршруты разворачиваются в перестановки.")
    pseudo([
        "оценить жадный порядок и до 12 порядков, построенных по экономии",
        "p ← лучший из них; s ← 0",
        "пока есть бюджет",
        "  если s достиг max(40, 3n)",
        "    c ← копия глобального лидера",
        "    с вероятностью 0,30 переставить четыре блока c",
        "    применить три смешанные мутации; оценить c; p ← c; s ← 0",
        "  иначе",
        "    c ← мутация p с использованием ближайшего окружения",
        "    оценить c; обнулить s при строгом улучшении, иначе увеличить s",
        "    принять c при f(c) ≤ f(p)",
        "вернуть лучшую из всех оценённых перестановок",
    ])
    p("Для направленной мутации выбирается случайный клиент и сосед из его списка. "
      "С вероятностями 0,40 / 0,50 / 0,10 алгоритм обращает отрезок, чтобы сделать "
      "эту пару смежной, переносит блок длины из списка (1, 1, 1, 2, 3) к соседу "
      "или обменивает клиентов. С вероятностью 0,12 либо при неприменимости "
      "переноса используется обычная смешанная мутация.")
    p(f"К GreedyInitializedEA получен эффект {effect('gray', 'greedy-ea')}, "
      f"на {gray['positive_instances']} экземплярах медиана эффекта положительна, "
      f"на {gray_mult} превосходство подтверждено локальными тестами. "
      f"К OnePlusOneEA эффект составил {effect('gray', 'baseline')} (табл. 4–5).")

    page()
    h("3.7  Условия сравнения", 1)
    p("Из библиотеки заранее выбрано по два экземпляра без возвращения в каждой "
      "из пяти страт по числу клиентов. Границы страт — 100–199, 200–299, 300–449, "
      "450–649 и 650–1000. Генератор Python инициализирован seed 20261205, "
      "сортировка списка перед выборкой лексикографическая. Полный состав указан в табл. 3.")
    p(f"Для пилота из оставшихся экземпляров первых трёх страт выбраны "
      f"{', '.join(design['training'])}. Для каждого профиля и обоих прототипов "
      "использованы seed 202601, 202602, 202603. Целевой критерий настройки — "
      "медиана по тренировочным экземплярам от медиан парного процента снижения "
      "<i>Q</i><sub>B</sub>. Сравниваемые профили и оценки даны в табл. 2. "
      "Остальные параметры зафиксированы до итоговых запусков.")
    pilot_rows = []
    for label, params in design["training_profiles"].items():
        setting = (f"Порог {params['patience_factor']}n, мутаций {params['perturbation']}"
                   if "patience_factor" in params else f"{params['neighbor_width']} ближайших соседей")
        chosen = "да" if label in design["selected_profiles"].values() else ""
        pilot_rows.append([label, setting, pct(design["training_median_improvement_pct"][label]), chosen])
    table("Таблица 2. Настройка параметров на тренировочных экземплярах",
          ["Профиль", "Параметры профиля", "Парный эффект", "Выбран"],
          pilot_rows, [106, 197, 106, W - 409], 9)
    p("Пилот составил 72 полных запуска. В итоговой серии у каждого из десяти "
      "алгоритмов по 20 повторов на экземпляр (seed 202700–202719). "
      "Парное сравнение использует одинаковый seed у двух решателей. "
      "Десять экземпляров дают охват разных размеров, а 20 повторов позволяют "
      "оценить изменчивость случайного поиска и получить дискретные p-значения "
      "без нормального приближения.")
    h("Единица анализа и гипотезы")
    p("Для каждого экземпляра и seed рассчитывается относительный эффект "
      "<i>Δ</i> = 100 · (<i>Q</i><sub>ref</sub> − <i>Q</i><sub>alg</sub>) / "
      "<i>Q</i><sub>ref</sub>. Положительное значение соответствует уменьшению "
      "длины маршрутов. Для общего вывода блоком служит seed. Внутри блока "
      "берётся медиана десяти эффектов, затем сравниваются знаки 20 независимых блоков. "
      "Так анализ учитывает парность и возможную зависимость результатов между "
      "экземплярами внутри одного seed.")
    p("Нулевая гипотеза точного знакового теста задаёт вероятность 1/2 для "
      "положительного знака среди ненулевых эффектов. Тест использует биномиальное "
      "распределение и исключает ничьи. Для двух целевых сравнений альтернатива "
      "односторонняя, для 15 остальных сравнений — двусторонняя. Локальные "
      "односторонние тесты применены к парным эффектам 20 seed отдельно на каждом "
      "экземпляре в двух целевых сравнениях.")
    p("Уровень значимости 0,05. Коррекция Холма [8] применяется к каждой из "
      "трёх групп тестов отдельно, включая 20 локальных сравнений. Для величины "
      "общего эффекта приведены медиана по блокам и индивидуальный 95%-й интервал "
      "для медианы по порядковым статистикам. Результаты относятся к выбранной "
      "тестовой выборке и бюджету 100<i>n</i>.")
    p(f"<b>Проверка протокола.</b> Все {number(summary['runs'])} итоговых запусков "
      f"исчерпали собственный бюджет. Всего зарегистрировано "
      f"{number(summary['total_evaluations'])} вычислений приспособленности. "
      "Тренировка и тестирование проведены на непересекающихся экземплярах.")

    page()
    h("Результаты количественного сравнения", 1)
    p("Табл. 3 показывает медианные <i>Q</i><sub>B</sub> по 20 повторам. "
      "Табл. 4 показывает итоговые эффекты по блокам и результаты знаковых тестов. "
      "Сокращения в таблицах соответствуют названиям алгоритмов в разделах 2.4 и 3.1–3.6.")
    labels = list(LABELS)
    median_rows = []
    for name in design["test"]:
        median_rows.append([name, number(medians[name, "baseline"]["n"]),
                            *(number(medians[name, label]["q_median"]) for label in labels)])
    widths = [74, 26, *[(W - 100) / 10] * 10]
    table("Таблица 3. Медианы Q<sub>B</sub> на тестовых экземплярах",
          ["Экземпляр", "n", "(1+1)", "Жадн.", "(1,8)", "Отжиг", "Фикс.", "Адапт.",
           "EDA", "QD", "Black", "Gray"], median_rows, widths, 7.3)
    p("Жадн. — GreedyInitializedEA, Фикс. — FixedMutationEA, Адапт. — AdaptiveMutationEA. "
      "Режим gray-box используют Жадн. и Gray, режим black-box — остальные, QD с признаком m.", "note")
    overall_rows = []
    for row in summary["overall"]:
        ci = " … ".join(pct(value, True) for value in row["ci_pct"])
        signs = f"{row['positive_blocks']} / {row['negative_blocks']}"
        name = f"{LABELS[row['algorithm']]} / {LABELS[row['reference']]}"
        if row["primary"]:
            name += " †"
        overall_rows.append([name, pct(row["effect_pct"], True), ci, signs,
                             pv(row["p"]), pv(row["p_holm"])])
    table("Таблица 4. Парные эффекты и точные знаковые тесты",
          ["Алгоритм / прототип", "Эффект", "95%-й интервал", "+ / − блоков",
           "p", "p<sub>Холм</sub>"], overall_rows, [143, 57, 118, 62, 54, W - 434], 8.3)
    p("† Односторонняя целевая проверка. Столбец + / − показывает число блоков "
      "с положительным и отрицательным эффектом. Положительные проценты обозначают "
      "снижение стоимости относительно прототипа. Интервалы приведены без коррекции Холма.", "note")

    page()
    h("Детализация целевых сравнений", 1)
    p("В табл. 5 приведены медианы парных эффектов по 20 seed для каждого "
      "экземпляра. Число побед в отдельных запусках указывает, насколько "
      "устойчиво снижение стоимости. Статистически значимые значения "
      "<i>p</i><sub>Холм</sub> отмечены звёздочкой.")
    local_rows = []
    for name in design["test"]:
        row = [name]
        for label in ("black", "gray"):
            item = per_instance[name, label]
            row.extend([pct(item["effect_pct"], True),
                        f"{item['wins']}/{item['ties']}/{item['losses']}",
                        pv(item["p_holm"]) + ("*" if item["p_holm"] < .05 else "")])
        local_rows.append(row)
    table("Таблица 5. Black против OnePlusOneEA, Gray против GreedyInitializedEA",
          ["Экземпляр", "Black<br/>эффект", "Black<br/>В/Н/П", "Black<br/>p<sub>Холм</sub>",
           "Gray<br/>эффект", "Gray<br/>В/Н/П", "Gray<br/>p<sub>Холм</sub>"],
          local_rows, [96, 65, 57, 70, 65, 57, W - 410])
    p("В/Н/П — число побед, ничьих и поражений по парным запускам. "
      "Сумма по каждой тройке равна 20.", "note")
    h("4  Заключение", 1)
    p(f"BlackBoxEA снизил медианную стоимость относительно OnePlusOneEA на "
      f"{pct(black['effect_pct'])}, GrayBoxEA относительно GreedyInitializedEA — на "
      f"{pct(gray['effect_pct'])}. Нулевая гипотеза отвергнута в обоих целевых тестах "
      f"(<i>p</i><sub>Холм</sub> = {pv(black['p_holm'])} и {pv(gray['p_holm'])}). "
      f"Локальные сравнения подтвердили превосходство на {black_mult} экземплярах "
      f"в black-box и на {gray_mult} в gray-box.")
    p(f"Адаптация шага дала эффект {effect('adaptive', 'fixed')} к фиксированному шагу. "
      "Отжиг и EDA показали результаты, сопоставленные с прототипами в табл. 4. "
      "QD дополнительно вернул набор решений для разных размеров парка "
      "с сохранением минимальной найденной длины для каждого числа выездов. "
      "Сырые результаты, архивы, трассы, параметры и код воспроизведения "
      "позволяют проверить расчёты и повторить запуск.")
    h("Список литературы", 2)
    for reference in [
        "[1] Ralphs T. K., Kopman L., Pulleyblank W. R., Trotter L. E. On the capacitated "
        "vehicle routing problem. Mathematical Programming 94, 343–359 (2003).",
        "[2] Uchoa E. et al. New benchmark instances for the Capacitated Vehicle Routing Problem. "
        "EJOR 257(3), 845–858 (2017). DOI 10.1016/j.ejor.2016.08.012.",
        "[3] Vidal T. Technical Note: Split Algorithm in O(n) for the Capacitated Vehicle "
        "Routing Problem. arXiv:1508.02759 (2015).",
        "[4] Kirkpatrick S., Gelatt C. D., Vecchi M. P. Optimization by Simulated Annealing. "
        "Science 220(4598), 671–680 (1983). DOI 10.1126/science.220.4598.671.",
        "[5] Mühlenbein H., Paaß G. From recombination of genes to the estimation of "
        "distributions I. Binary parameters. PPSN IV, LNCS 1141, 178–187 (1996).",
        "[6] Mouret J.-B., Clune J. Illuminating search spaces by mapping elites. "
        "arXiv:1504.04909 (2015).",
        "[7] Clarke G., Wright J. W. Scheduling of Vehicles from a Central Depot to a "
        "Number of Delivery Points. Operations Research 12(4), 568–581 (1964).",
        "[8] Holm S. A Simple Sequentially Rejective Multiple Test Procedure. "
        "Scandinavian Journal of Statistics 6(2), 65–70 (1979).",
    ]:
        p(reference, "ref")

    args.output.parent.mkdir(exist_ok=True, parents=True)
    document = SimpleDocTemplate(str(args.output), pagesize=A4,
                                 leftMargin=47, rightMargin=47, topMargin=46, bottomMargin=52,
                                 title="Эволюционные алгоритмы для CVRP",
                                 author=args.name, pageCompression=True)
    document.build(story, onFirstPage=footer, onLaterPages=footer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--output", type=Path, default=ROOT / "cvrp-report.pdf")
    parser.add_argument("--name", default="[Фамилия Имя Отчество]")
    parser.add_argument("--group", default="[номер группы]")
    parser.add_argument("--isu", default="[номер ИСУ]")
    parser.add_argument("--fonts", type=Path)
    args = parser.parse_args()
    register_fonts(args.fonts)
    design = json.loads(DESIGN.read_text(encoding="utf-8"))
    data = json.loads((args.results / "summary.json").read_text(encoding="utf-8"))
    build(design, data, args)


if __name__ == "__main__":
    main()
