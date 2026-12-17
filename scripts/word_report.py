"""生成上海建工企业报告或公文式报告正文稿。"""
import argparse
import json
from copy import deepcopy
from decimal import Decimal
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


def required(data, key):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("缺少" + key)
    return value


def add_chart(run, chart):
    image = run.add_picture(str(chart), width=Cm(14.4))
    if image.height > Cm(8):
        image.width = round(image.width * Cm(8) / image.height)
        image.height = Cm(8)


def fill_table(table, data):
    rows = data["数据"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("缺少指标对比数据")
    for _ in rows[1:]:
        table._tbl.append(deepcopy(table.rows[1]._tr))
    for row, values in zip(table.rows, [data["列名"], *rows]):
        if not isinstance(values, list) or len(values) != 4:
            raise ValueError("表头和每行数据应为四列")
        for cell, value in zip(row.cells, values):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("表格用含单位的展示文本，缺项请写明原因")
            p = cell.paragraphs[0]
            run = p.runs[0] if p.runs else p.add_run()
            run.text = value
        props = row._tr.get_or_add_trPr()
        if props.find(qn("w:cantSplit")) is None:
            props.append(OxmlElement("w:cantSplit"))


def official_report(data, chart):
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin, section.bottom_margin = Cm(3.7), Cm(3.5)
    section.left_margin, section.right_margin = Cm(2.8), Cm(2.6)
    section.footer_distance = Cm(2.3)
    doc.settings.odd_and_even_pages_header_footer = True

    def font(item, name, size):
        item.font.name = name
        item.font.size = Pt(size)
        item._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)

    normal = doc.styles["Normal"]
    font(normal, "仿宋", 16)
    fmt = normal.paragraph_format
    fmt.space_after = Pt(0)
    fmt.line_spacing = Pt(28.9)
    for footer, align in [(section.footer, Align.RIGHT), (section.even_page_footer, Align.LEFT)]:
        p = footer.paragraphs[0]
        p.alignment = align
        p.paragraph_format.left_indent = p.paragraph_format.right_indent = Pt(14)
        p.paragraph_format.line_spacing = 1.0
        font(p.add_run("— "), "宋体", 14)
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), "PAGE")
        p._p.append(field)
        number = p.add_run("1")
        font(number, "宋体", 14)
        field.append(number._r)
        font(p.add_run(" —"), "宋体", 14)

    def paragraph(text, heading=False):
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(32)
        p.paragraph_format.keep_with_next = heading
        run = p.add_run(text)
        if heading:
            font(run, "黑体", 16)

    title = doc.add_paragraph()
    title.alignment = Align.CENTER
    title.paragraph_format.keep_with_next = True
    title.paragraph_format.space_after = Pt(28.9)
    font(title.add_run(required(data, "报告名称")), "方正小标宋简体", 22)
    if data.get("主送机关"):
        doc.add_paragraph(required(data, "主送机关").rstrip("：:") + "：").paragraph_format.keep_with_next = True
    paragraph(required(data, "核心结论"))
    paragraph("一、指标对比", True)
    table = doc.add_table(rows=2, cols=4, style="Table Grid")
    fill_table(table, data)
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for i, row in enumerate(table.rows):
        for cell in row.cells:
            p = cell.paragraphs[0]
            p.paragraph_format.line_spacing = 1.25
            p.alignment = Align.CENTER
            font(p.runs[0], "黑体" if i == 0 else "仿宋", 12)
    paragraph("二、" + required(data, "图表主题"), True)
    if chart:
        p = doc.add_paragraph()
        p.alignment = Align.CENTER
        p.paragraph_format.line_spacing = 1.0
        add_chart(p.add_run(), chart)
    paragraph(required(data, "分析说明"))
    paragraph("三、统计口径与来源", True)
    paragraph(required(data, "统计口径"))
    paragraph("数据来源：" + required(data, "数据来源"))
    if data.get("发文单位") or data.get("成文日期"):
        for key in ("发文单位", "成文日期"):
            p = doc.add_paragraph(required(data, key))
            p.alignment = Align.RIGHT
            p.paragraph_format.right_indent = Pt(64)
            p.paragraph_format.keep_with_next = key == "发文单位"
    return doc


def enterprise_report(template, data, chart):
    doc = Document(template)
    fill_table(doc.tables[1], data)

    for p in doc.paragraphs:
        for run in p.runs:
            text = run.text
            if "【" not in text:
                continue
            key = text.split("【", 1)[1].split("】")[0]
            if key == "图表":
                run.text = ""
                if chart:
                    add_chart(run, chart)
                else:
                    p._p.getparent().remove(p._p)
                continue
            run.text = text.replace("【" + key + "】", required(data, key))
    return doc


def verify_trend(data, analysis):
    check = data["趋势核验"]
    if (analysis["mode"] != "trend" or not analysis.get("scope_hash")
            or any(check[k] != analysis[k] for k in ("scope_hash", "request_id", "measure", "unit"))):
        raise ValueError("报告来源、范围、指标或单位不符")
    scale = Decimal(1)
    if check["展示单位"] != analysis["unit"]:
        if (analysis["unit"], check["展示单位"]) != ("元", "万元"):
            raise ValueError("不支持的展示换算")
        scale = Decimal(10000)
    rows = {r["label"]: r for r in analysis["rows"]}
    base, current = check["月份"]
    a, b = (datetime.strptime(label, "%Y-%m") for label in (base, current))
    if (b.year - a.year) * 12 + b.month - a.month != 1 or check["行号"] < 1:
        raise ValueError("核验须指定相邻月份与有效行号")
    line = data["数据"][check["行号"] - 1]
    if current not in rows or base not in rows or rows[current].get("mom_pct") is None:
        raise ValueError("缺少可核验的月度基期或环比")
    if not line[0].endswith("（" + check["展示单位"] + "）") or any(
            Decimal(line[i]) * scale != Decimal(str(rows[label]["value"]))
            for i, label in enumerate((base, current), 1)):
        raise ValueError("报告数值与分析结果不符")
    if Decimal(line[1]) * scale + Decimal(str(rows[current]["mom_delta"])) != Decimal(line[2]) * scale:
        raise ValueError("报告基期与环比基期不符")
    if not line[3].endswith("%") or Decimal(line[3][:-1]) != Decimal(str(rows[current]["mom_pct"])):
        raise ValueError("报告环比与分析结果不符")


def generate(source, target, chart=None, style="enterprise", analysis=None):
    data = json.loads(source.read_text(encoding="utf-8-sig"))
    if "趋势核验" in data or analysis is not None:
        if "趋势核验" not in data or analysis is None:
            raise ValueError("趋势核验需同时指定核验项与 --analysis")
        verify_trend(data, json.loads(analysis.read_text(encoding="utf-8-sig")))
    template = Path(__file__).resolve().parents[1] / "assets" / "业务分析报告模板.docx"
    if target.suffix.lower() != ".docx" or target.resolve() == template.resolve():
        raise ValueError("请另存为新的 .docx 文件")
    if style == "official":
        doc = official_report(data, chart)
    else:
        doc = enterprise_report(template, data, chart)
    doc.core_properties.title = data["报告名称"]
    doc.save(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--chart", type=Path)
    parser.add_argument("--analysis", type=Path)
    parser.add_argument("--style", choices=["enterprise", "official"], default="enterprise")
    args = parser.parse_args()
    generate(args.source, args.target, args.chart, args.style, args.analysis)
