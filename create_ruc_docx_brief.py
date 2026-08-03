# -*- coding: utf-8 -*-
"""
Create a polished DOCX meeting brief without external DOCX dependencies.

The document is generated directly as an OOXML package so it can run in the
project's existing environment even when python-docx is unavailable.
"""

from __future__ import annotations

import html
import shutil
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
from PIL import Image


REPORT_DIR = Path("reports/ruc_summary")
ASSET_DIR = REPORT_DIR / "assets"
OUT_DIR = REPORT_DIR / "doc"
DOCX_PATH = OUT_DIR / "California_RUC_Meeting_Brief.docx"

EMU_PER_INCH = 914400
CONTENT_WIDTH_EMU = int(6.5 * EMU_PER_INCH)

ACCENT = "2F7D62"
DARK = "18212F"
MUTED = "657181"
LIGHT_FILL = "F3F7F5"
LIGHT_BLUE = "EFF4FA"
BORDER = "D8DEE7"
WARN = "B94A48"


def money_b(value: float) -> str:
    return f"${value / 1e9:,.2f}B"


def cents(value: float) -> str:
    return f"{value * 100:.3f} cents/mile"


def w_t(text: str) -> str:
    return f'<w:t xml:space="preserve">{escape(str(text))}</w:t>'


def run(text: str, bold: bool = False, color: str | None = None, size: int | None = None) -> str:
    props = []
    if bold:
        props.append("<w:b/>")
    if color:
        props.append(f'<w:color w:val="{color}"/>')
    if size:
        props.append(f'<w:sz w:val="{size * 2}"/>')
    rpr = f"<w:rPr>{''.join(props)}</w:rPr>" if props else ""
    return f"<w:r>{rpr}{w_t(text)}</w:r>"


def para(
    text: str = "",
    style: str | None = None,
    bold: bool = False,
    color: str | None = None,
    size: int | None = None,
    before: int | None = None,
    after: int | None = None,
    align: str | None = None,
) -> str:
    ppr = []
    if style:
        ppr.append(f'<w:pStyle w:val="{style}"/>')
    if before is not None or after is not None:
        ppr.append(f'<w:spacing w:before="{before or 0}" w:after="{after or 0}"/>')
    if align:
        ppr.append(f'<w:jc w:val="{align}"/>')
    ppr_xml = f"<w:pPr>{''.join(ppr)}</w:pPr>" if ppr else ""
    return f"<w:p>{ppr_xml}{run(text, bold=bold, color=color, size=size)}</w:p>"


def rich_para(parts: list[tuple[str, bool, str | None]], style: str | None = None, after: int = 120) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/><w:spacing w:after="{after}"/></w:pPr>' if style else f'<w:pPr><w:spacing w:after="{after}"/></w:pPr>'
    return f"<w:p>{ppr}{''.join(run(text, bold=bold, color=color) for text, bold, color in parts)}</w:p>"


def bullet(text: str) -> str:
    return (
        '<w:p><w:pPr><w:pStyle w:val="BodyText"/>'
        '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
        '<w:spacing w:after="80"/></w:pPr>'
        f"{run(text)}</w:p>"
    )


def cell(content: str, width: int, fill: str = "FFFFFF", valign: str = "center") -> str:
    return (
        "<w:tc>"
        "<w:tcPr>"
        f'<w:tcW w:w="{width}" w:type="dxa"/>'
        f'<w:shd w:fill="{fill}"/>'
        f'<w:vAlign w:val="{valign}"/>'
        '<w:tcMar><w:top w:w="120" w:type="dxa"/><w:left w:w="140" w:type="dxa"/>'
        '<w:bottom w:w="120" w:type="dxa"/><w:right w:w="140" w:type="dxa"/></w:tcMar>'
        "</w:tcPr>"
        f"{content}"
        "</w:tc>"
    )


def table(rows: list[list[str]], widths: list[int], fills: list[str] | None = None) -> str:
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    tbl_rows = []
    for row_idx, row in enumerate(rows):
        row_fill = fills[row_idx] if fills else "FFFFFF"
        tbl_rows.append("<w:tr>" + "".join(cell(row[i], widths[i], fill=row_fill) for i in range(len(widths))) + "</w:tr>")
    return (
        "<w:tbl>"
        "<w:tblPr>"
        '<w:tblW w:w="9360" w:type="dxa"/>'
        '<w:tblInd w:w="120" w:type="dxa"/>'
        '<w:tblBorders>'
        f'<w:top w:val="single" w:sz="4" w:color="{BORDER}"/>'
        f'<w:left w:val="single" w:sz="4" w:color="{BORDER}"/>'
        f'<w:bottom w:val="single" w:sz="4" w:color="{BORDER}"/>'
        f'<w:right w:val="single" w:sz="4" w:color="{BORDER}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:color="{BORDER}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:color="{BORDER}"/>'
        "</w:tblBorders>"
        "</w:tblPr>"
        f"<w:tblGrid>{grid}</w:tblGrid>"
        f"{''.join(tbl_rows)}"
        "</w:tbl>"
    )


def metric_cell(label: str, value: str, accent: str = ACCENT) -> str:
    return (
        para(label, color=MUTED, size=8, after=40)
        + para(value, bold=True, color=accent, size=15, after=0)
    )


def image_xml(rel_id: str, filename: str, doc_pr_id: int, width_inches: float = 6.2) -> str:
    img_path = ASSET_DIR / filename
    with Image.open(img_path) as img:
        width_px, height_px = img.size
    cx = int(width_inches * EMU_PER_INCH)
    cy = int(cx * height_px / width_px)
    return f"""
<w:p>
  <w:pPr><w:spacing w:before="80" w:after="160"/><w:jc w:val="center"/></w:pPr>
  <w:r>
    <w:drawing>
      <wp:inline distT="0" distB="0" distL="0" distR="0">
        <wp:extent cx="{cx}" cy="{cy}"/>
        <wp:effectExtent l="0" t="0" r="0" b="0"/>
        <wp:docPr id="{doc_pr_id}" name="{escape(filename)}"/>
        <wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>
        <a:graphic>
          <a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
            <pic:pic>
              <pic:nvPicPr>
                <pic:cNvPr id="{doc_pr_id}" name="{escape(filename)}"/>
                <pic:cNvPicPr/>
              </pic:nvPicPr>
              <pic:blipFill>
                <a:blip r:embed="{rel_id}"/>
                <a:stretch><a:fillRect/></a:stretch>
              </pic:blipFill>
              <pic:spPr>
                <a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>
                <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
              </pic:spPr>
            </pic:pic>
          </a:graphicData>
        </a:graphic>
      </wp:inline>
    </w:drawing>
  </w:r>
</w:p>
"""


def page_break() -> str:
    return '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


def document_xml() -> str:
    revenue = pd.read_csv(REPORT_DIR / "data" / "revenue_comparison.csv")
    fleet = pd.read_csv(REPORT_DIR / "data" / "fleet_by_class.csv")
    latest_year = int(revenue["year"].max())
    latest = revenue[revenue["year"].eq(latest_year)].iloc[0]
    latest_fleet = fleet[fleet["year"].eq(latest_year)].sort_values("vehicle_share", ascending=False)

    metric_rows = [
        [
            metric_cell("All-ICE baseline", money_b(latest["baseline_all_ice_state_gas_tax_revenue"])),
            metric_cell("Actual modeled", money_b(latest["actual_modeled_state_gas_tax_revenue"])),
            metric_cell("Revenue gap", money_b(latest["state_revenue_gap_due_to_electrification"]), WARN),
        ],
        [
            metric_cell("Uniform RUC", cents(latest["uniform_ruc_rate_to_close_gap_per_mile"])),
            metric_cell("EV-only RUC", cents(latest["ev_only_ruc_rate_to_close_gap_per_mile"]), WARN),
            metric_cell("VMT method", "vehicle-share fallback", MUTED),
        ],
    ]

    fleet_table_rows = [
        [
            para("Vehicle class", bold=True, color=DARK, size=9, after=0),
            para("Vehicles", bold=True, color=DARK, size=9, after=0),
            para("Share", bold=True, color=DARK, size=9, after=0),
        ]
    ]
    for _, row in latest_fleet.iterrows():
        fleet_table_rows.append(
            [
                para(row["class"], size=9, after=0),
                para(f"{row['vehicle_count']:,.0f}", size=9, after=0),
                para(f"{row['vehicle_share'] * 100:.1f}%", size=9, after=0),
            ]
        )

    body = []
    body.append(para("California RUC Revenue Brief", style="TitleStyle"))
    body.append(
        para(
            "First-pass data deliverable for meeting discussion: all-ICE baseline, actual modeled gas-tax revenue, electrification gap, and initial RUC rates.",
            style="SubtitleStyle",
        )
    )
    body.append(
        table(
            [[para("Prepared for mentor discussion", bold=True, size=9, after=0), para(f"Latest model year: {latest_year}", size=9, after=0)]],
            [4680, 4680],
            fills=[LIGHT_BLUE],
        )
    )
    body.append(para("", after=80))
    body.append(
        rich_para(
            [
                ("Core takeaway: ", True, DARK),
                (
                    f"Under the current fallback VMT allocation, the model estimates a {money_b(latest['state_revenue_gap_due_to_electrification'])} state gas-tax revenue gap in {latest_year}. ",
                    False,
                    None,
                ),
                (
                    f"Closing that gap requires about {cents(latest['uniform_ruc_rate_to_close_gap_per_mile'])} under a uniform RUC, or {cents(latest['ev_only_ruc_rate_to_close_gap_per_mile'])} under an EV-only RUC.",
                    False,
                    None,
                ),
            ],
            after=160,
        )
    )
    body.append(table(metric_rows, [3120, 3120, 3120], fills=[LIGHT_FILL, "FFFFFF"]))
    body.append(para("What I Built", style="Heading1"))
    body.extend(
        [
            bullet("A reproducible data pipeline that pulls/uses FHWA VMT, DMV vehicle fuel-type counts, EPA fuel economy, CDTFA gasoline-tax revenue, and tax rates."),
            bullet("Clean task outputs: tax rates, fleet by class, efficiency by class, VMT by class, revenue comparison, source registry, and quality checks."),
            bullet("A report package with charts, copied CSVs, and this meeting-ready brief."),
        ]
    )
    body.append(para("Main Caveat To Say Out Loud", style="Heading1"))
    body.append(
        rich_para(
            [
                ("The weak point is class-level VMT. ", True, WARN),
                (
                    "Right now, class VMT uses a vehicle-share fallback: each fuel class is assumed to drive the same annual miles per vehicle, then scaled to match FHWA statewide VMT. This is transparent and useful for a first pass, but should be replaced with EMFAC class VMT or NHTS-derived mileage multipliers before final analysis.",
                    False,
                    None,
                ),
            ],
            after=140,
        )
    )
    body.append(para(f"{latest_year} Fleet Snapshot", style="Heading1"))
    body.append(table(fleet_table_rows, [3600, 2880, 2880], fills=[LIGHT_BLUE] + ["FFFFFF"] * len(latest_fleet)))
    body.append(page_break())
    body.append(para("Visual Results", style="TitleStyle", size=22))
    body.append(para("Revenue comparison", style="Heading1"))
    body.append(image_xml("rIdImage1", "revenue_baseline_actual_gap.png", 1))
    body.append(para("RUC rates needed to close the gap", style="Heading1"))
    body.append(image_xml("rIdImage2", "ruc_rates_to_close_gap.png", 2))
    body.append(page_break())
    body.append(para("Fleet And VMT Context", style="TitleStyle", size=22))
    body.append(para("Fleet composition by class", style="Heading1"))
    body.append(image_xml("rIdImage3", "fleet_share_by_class.png", 3))
    body.append(para("Estimated VMT by class", style="Heading1"))
    body.append(image_xml("rIdImage4", "vmt_by_class.png", 4))
    body.append(para("Suggested Ask For Mentor", style="Heading1"))
    body.append(
        rich_para(
            [
                ("Question: ", True, DARK),
                (
                    "For V_k, should I prioritize extracting class-level VMT from EMFAC, or should I use NHTS mileage multipliers combined with DMV fleet counts as the next refinement?",
                    False,
                    None,
                ),
            ],
            after=140,
        )
    )

    sect = (
        "<w:sectPr>"
        '<w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/>'
        "</w:sectPr>"
    )
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document
 xmlns:wpc="http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas"
 xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
 xmlns:o="urn:schemas-microsoft-com:office:office"
 xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
 xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"
 xmlns:v="urn:schemas-microsoft-com:vml"
 xmlns:wp14="http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing"
 xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
 xmlns:w10="urn:schemas-microsoft-com:office:word"
 xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
 xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"
 xmlns:wpg="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"
 xmlns:wpi="http://schemas.microsoft.com/office/word/2010/wordprocessingInk"
 xmlns:wne="http://schemas.microsoft.com/office/word/2006/wordml"
 xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
 xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
 xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"
 mc:Ignorable="w14 wp14">
 <w:body>
  {''.join(body)}
  {sect}
 </w:body>
</w:document>"""


def styles_xml() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
    <w:qFormat/>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="22"/><w:color w:val="{DARK}"/></w:rPr>
    <w:pPr><w:spacing w:after="120" w:line="264" w:lineRule="auto"/></w:pPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="BodyText">
    <w:name w:val="Body Text"/>
    <w:basedOn w:val="Normal"/>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="22"/><w:color w:val="{DARK}"/></w:rPr>
    <w:pPr><w:spacing w:after="120" w:line="280" w:lineRule="auto"/></w:pPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="TitleStyle">
    <w:name w:val="Brief Title"/>
    <w:basedOn w:val="Normal"/>
    <w:qFormat/>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:b/><w:sz w:val="56"/><w:color w:val="{DARK}"/></w:rPr>
    <w:pPr><w:spacing w:before="0" w:after="80"/></w:pPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="SubtitleStyle">
    <w:name w:val="Brief Subtitle"/>
    <w:basedOn w:val="Normal"/>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="24"/><w:color w:val="{MUTED}"/></w:rPr>
    <w:pPr><w:spacing w:after="240" w:line="280" w:lineRule="auto"/></w:pPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="Heading 1"/>
    <w:basedOn w:val="Normal"/>
    <w:next w:val="Normal"/>
    <w:qFormat/>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:b/><w:sz w:val="32"/><w:color w:val="{ACCENT}"/></w:rPr>
    <w:pPr><w:spacing w:before="280" w:after="120"/></w:pPr>
  </w:style>
</w:styles>"""


def numbering_xml() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:abstractNum w:abstractNumId="0">
    <w:multiLevelType w:val="hybridMultilevel"/>
    <w:lvl w:ilvl="0">
      <w:start w:val="1"/>
      <w:numFmt w:val="bullet"/>
      <w:lvlText w:val="•"/>
      <w:lvlJc w:val="left"/>
      <w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr>
      <w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol" w:hint="default"/></w:rPr>
    </w:lvl>
  </w:abstractNum>
  <w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>
</w:numbering>"""


def content_types_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Default Extension="png" ContentType="image/png"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>
  <Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>
</Types>"""


def root_rels_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""


def document_rels_xml() -> str:
    image_rels = "\n".join(
        f'<Relationship Id="rIdImage{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image{i}.png"/>'
        for i in range(1, 5)
    )
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rIdNumbering" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>
  <Relationship Id="rIdSettings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>
  {image_rels}
</Relationships>"""


def settings_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:zoom w:percent="100"/>
  <w:defaultTabStop w:val="720"/>
</w:settings>"""


def write_docx() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    media = [
        "revenue_baseline_actual_gap.png",
        "ruc_rates_to_close_gap.png",
        "fleet_share_by_class.png",
        "vmt_by_class.png",
    ]
    with zipfile.ZipFile(DOCX_PATH, "w", compression=zipfile.ZIP_DEFLATED) as docx:
        docx.writestr("[Content_Types].xml", content_types_xml())
        docx.writestr("_rels/.rels", root_rels_xml())
        docx.writestr("word/document.xml", document_xml())
        docx.writestr("word/styles.xml", styles_xml())
        docx.writestr("word/numbering.xml", numbering_xml())
        docx.writestr("word/settings.xml", settings_xml())
        docx.writestr("word/_rels/document.xml.rels", document_rels_xml())
        for i, name in enumerate(media, start=1):
            docx.write(ASSET_DIR / name, f"word/media/image{i}.png")


def main() -> None:
    if not (REPORT_DIR / "data" / "revenue_comparison.csv").exists():
        raise SystemExit("Run generate_ruc_report.py first so report data and charts exist.")
    write_docx()
    print(DOCX_PATH)


if __name__ == "__main__":
    main()
