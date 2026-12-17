"""Fill the SCG DOCX template with reviewed content. Requires python-docx."""
import argparse
import json
from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.shared import Cm


def generate(source, target, chart=None):
    data = json.loads(source.read_text(encoding="utf-8-sig"))
    template = Path(__file__).resolve().parents[1] / "assets" / "业务分析报告模板.docx"
    if target.suffix.lower() != ".docx" or target.resolve() == template.resolve():
        raise ValueError("请另存为新的 .docx 文件")
    doc = Document(template)
    table = doc.tables[1]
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
            cell.paragraphs[0].runs[0].text = value

    for p in doc.paragraphs:
        for run in p.runs:
            text = run.text
            if "【" not in text:
                continue
            key = text.split("【", 1)[1].split("】")[0]
            if key == "图表":
                run.text = ""
                if chart:
                    image = run.add_picture(str(chart), width=Cm(14.4))
                    if image.height > Cm(8):
                        image.width = round(image.width * Cm(8) / image.height)
                        image.height = Cm(8)
                else:
                    p._p.getparent().remove(p._p)
                continue
            value = data[key]
            if not isinstance(value, str) or not value.strip():
                raise ValueError("缺少" + key)
            run.text = text.replace("【" + key + "】", value)
    doc.core_properties.title = data["报告名称"]
    doc.save(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--chart", type=Path)
    args = parser.parse_args()
    generate(args.source, args.target, args.chart)
