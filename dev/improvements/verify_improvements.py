#!/usr/bin/env python3
"""Acceptance checks for dev/improvements/WORK_ORDER.md.

Stdlib only. Runs on any OS. Builds its own synthetic HWPX fixture in a temp
directory, runs the skill's scripts as subprocesses (python -I -B, from an
unrelated working directory), imports a few pure helpers for unit checks, and
prints one line per check:

    PASS W10.a  replace-batch: counts match, text replaced
    FAIL W11.b  set-cell: wrong --expect must exit 2 ... (reason)
    SKIP W60.a  live selftest (needs --live on Windows with Hangul)

Usage:
    python dev/improvements/verify_improvements.py            # all checks
    python dev/improvements/verify_improvements.py --only W10,W11,R
    python dev/improvements/verify_improvements.py --list
    python dev/improvements/verify_improvements.py --json report.json
    python dev/improvements/verify_improvements.py --live     # + Hangul selftest (Windows)
    python dev/improvements/verify_improvements.py --keep     # keep the temp fixtures

Exit 0 when no check FAILs (SKIP is allowed), 1 otherwise, 2 on usage error.
IDs: Rxx = regression of existing behaviour (must PASS before and after the
work); Wxx = work-order items; Bxx = fixes of bugs found in field use
(B01, B02: dev/improvements/feedback/field-feedback-bindata.md). The verifier is
the contract: do not edit it to make a check pass. If a check is wrong, say so
in the final report.
"""
import argparse
import ast
import copy
import importlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import traceback
import zipfile
import zlib
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SCRIPTS = ROOT / "scripts"
SCRIPT_NAMES = ("hwp_com.py", "hwpx_check.py", "hwpx_edit.py", "hwp_text.py")
TIMEOUT = 180

NS = {
    "hp": "http://www.hancom.co.kr/hwpml/2011/paragraph",
    "hs": "http://www.hancom.co.kr/hwpml/2011/section",
    "hh": "http://www.hancom.co.kr/hwpml/2011/head",
    "hc": "http://www.hancom.co.kr/hwpml/2011/core",
}
HP = "{%s}" % NS["hp"]
HH = "{%s}" % NS["hh"]
for _prefix, _uri in NS.items():
    ET.register_namespace(_prefix, _uri)

LB = "⏎"  # ⏎


# --------------------------------------------------------------------------
# framework
# --------------------------------------------------------------------------

class Fail(Exception):
    pass


class Skip(Exception):
    pass


CHECKS = []


def check(cid, title):
    def wrap(func):
        CHECKS.append((cid, title, func))
        return func
    return wrap


def require(cond, message):
    if not cond:
        raise Fail(message)


class Result:
    def __init__(self, code, out, err, raw):
        self.code, self.out, self.err, self.raw = code, out, err, raw

    def __repr__(self):
        tail = (self.out + self.err).strip().splitlines()[-6:]
        return f"exit={self.code} last={tail!r}"


CTX = {}


def workdir():
    return CTX["work"]


def run(script, *args, wrapper=None, timeout=TIMEOUT, cwd=None):
    """Run a skill script isolated (-I -B) from an unrelated directory."""
    path = SCRIPTS / script
    argv = [str(a) for a in args]
    if wrapper:
        cmd = [sys.executable, "-I", "-B", "-c", wrapper, str(path)] + argv
    else:
        cmd = [sys.executable, "-I", "-B", str(path)] + argv
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout,
                              cwd=str(cwd or CTX["cwd"]))
    except subprocess.TimeoutExpired:
        raise Fail(f"{script} {' '.join(argv[:3])} timed out after {timeout}s")
    out = proc.stdout.decode("utf-8", "replace")
    err = proc.stderr.decode("utf-8", "replace")
    return Result(proc.returncode, out, err, proc.stdout)


# Replaces stdout/stderr with strict cp949 streams (a Korean Windows console),
# then runs the script as __main__. A script that does not switch its own
# streams to UTF-8 either crashes on ⏎ or prints it escaped.
CP949_WRAPPER = r"""
import io, runpy, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="cp949", errors="strict")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="cp949", errors="strict")
sys.argv = sys.argv[1:]
code = 0
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
except SystemExit as exc:
    code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
sys.stdout.flush(); sys.stderr.flush()
raise SystemExit(code)
"""


def module(name):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    try:
        return importlib.import_module(name)
    except ImportError as exc:
        raise Fail(f"cannot import {name}: {exc}")


def attr(mod, name):
    if not hasattr(mod, name):
        raise Fail(f"{mod.__name__}.{name} is missing")
    return getattr(mod, name)


def copy_fixture(name="doc.hwpx", source=None):
    dst = workdir() / name
    shutil.copyfile(source or CTX["fixture"], dst)
    return dst


def specs(path):
    return module("hwpx_check").table_specs(str(path))


def cell_text(path, table, row, col):
    for cell in specs(path)[table]["cells"]:
        if (cell["row"], cell["col"]) == (row, col):
            return cell["text"]
    raise Fail(f"cell {table}:{row}:{col} not found in {path.name}")


def section(path):
    with zipfile.ZipFile(path) as zf:
        return ET.fromstring(zf.read("Contents/section0.xml"))


def header(path):
    with zipfile.ZipFile(path) as zf:
        return ET.fromstring(zf.read("Contents/header.xml"))


def tables_of(root):
    return list(root.iter(HP + "tbl"))


def patch_section(src, dst, func):
    """Copy an HWPX file, letting func(root) modify section0.xml."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "Contents/section0.xml":
                root = ET.fromstring(data)
                func(root)
                data = ET.tostring(root, encoding="UTF-8", xml_declaration=True)
            zout.writestr(item, data)
    return dst


def patch_header(src, dst, func):
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "Contents/header.xml":
                root = ET.fromstring(data)
                func(root)
                data = ET.tostring(root, encoding="UTF-8", xml_declaration=True)
            zout.writestr(item, data)
    return dst


def help_has(script, sub, *flags):
    args = ([sub] if sub else []) + ["--help"]
    res = run(script, *args)
    require(res.code == 0, f"{script} {sub or ''} --help failed: {res!r}")
    missing = [flag for flag in flags if flag not in res.out]
    require(not missing, f"{script} {sub or ''} --help lacks {missing}")
    return res


def frag(xml):
    """Parse an hp-namespaced XML fragment into an element."""
    return ET.fromstring(f'<w xmlns:hp="{NS["hp"]}" xmlns:hc="{NS["hc"]}">{xml}</w>')[0]


def usage_error(res, word):
    """Exit 2 from the command's own validation (not argparse rejecting an unknown option)."""
    text = res.out + res.err
    require(res.code == 2, f"expected exit 2: {res!r}")
    require("unrecognized arguments" not in text and "invalid choice" not in text,
            f"option/command not implemented: {text.strip()[-200:]!r}")
    require(word.lower() in text.lower(), f"message must mention {word!r}: {text.strip()[-200:]!r}")


def kv(line):
    return dict(re.findall(r"(\w+)=(\S+)", line))


def last_line(text, prefix):
    lines = [line for line in text.splitlines() if line.startswith(prefix)]
    require(lines, f"no line starting {prefix!r} in output")
    return lines[-1]


# --------------------------------------------------------------------------
# fixture: a synthetic but structurally faithful HWPX report
# --------------------------------------------------------------------------

def esc(text):
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


LINESEG = ('<hp:linesegarray><hp:lineseg textpos="0" vertpos="0" vertsize="1000" '
           'textheight="1000" baseline="850" spacing="600" horzpos="0" horzsize="42520" '
           'flags="393216"/></hp:linesegarray>')


def para(inner, para_pr=0, page_break=0):
    return (f'<hp:p id="0" paraPrIDRef="{para_pr}" styleIDRef="0" pageBreak="{page_break}" '
            f'columnBreak="0" merged="0">{inner}{LINESEG}</hp:p>')


def text_run(text, char=0):
    return f'<hp:run charPrIDRef="{char}"><hp:t>{esc(text)}</hp:t></hp:run>'


def sublist(paras, width=0):
    return ('<hp:subList id="" textDirection="HORIZONTAL" lineWrap="BREAK" vertAlign="CENTER" '
            'linkListIDRef="0" linkListNextIDRef="0" '
            f'textWidth="{width}" textHeight="0" hasTextRef="0" hasNumRef="0">{paras}</hp:subList>')


def cell(row, col, paras, width, height=1000, rs=1, cs=1, has_margin=0,
         margin=(510, 510, 141, 141)):
    return ('<hp:tc name="" header="0" '
            f'hasMargin="{has_margin}" protect="0" editable="0" dirty="0" borderFillIDRef="2">'
            + sublist(paras)
            + f'<hp:cellAddr colAddr="{col}" rowAddr="{row}"/>'
            f'<hp:cellSpan colSpan="{cs}" rowSpan="{rs}"/>'
            f'<hp:cellSz width="{width}" height="{height}"/>'
            f'<hp:cellMargin left="{margin[0]}" right="{margin[1]}" top="{margin[2]}" '
            f'bottom="{margin[3]}"/></hp:tc>')


def pos(treat=1):
    return (f'<hp:pos treatAsChar="{treat}" affectLSpacing="0" flowWithText="1" '
            'allowOverlap="0" holdAnchorAndSO="0" vertRelTo="PARA" horzRelTo="PARA" '
            'vertAlign="TOP" horzAlign="LEFT" vertOffset="0" horzOffset="0"/>')


def caption(prefix, num, kind, suffix, side="TOP", width=42520, leading_empty=False):
    first = para('<hp:run charPrIDRef="0"><hp:t/></hp:run>') if leading_empty else ""
    body = para(f'<hp:run charPrIDRef="0"><hp:t>{esc(prefix)}</hp:t><hp:ctrl>'
                f'<hp:autoNum num="{num}" numType="{kind}"><hp:autoNumFormat type="DIGIT" '
                'userChar="" prefixChar="" suffixChar="" supscript="0"/></hp:autoNum>'
                f'</hp:ctrl><hp:t>{esc(suffix)}</hp:t></hp:run>')
    return (f'<hp:caption side="{side}" fullSz="0" width="{width}" gap="850" '
            f'lastWidth="{width}">' + sublist(first + body) + '</hp:caption>')


def table(tid, rows, row_cnt, col_cnt, width, height, numbering="TABLE", cap="",
          in_margin=(0, 0, 0, 0)):
    return (f'<hp:tbl id="{tid}" zOrder="0" numberingType="{numbering}" '
            'textWrap="TOP_AND_BOTTOM" textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" '
            f'pageBreak="CELL" repeatHeader="1" rowCnt="{row_cnt}" colCnt="{col_cnt}" '
            'cellSpacing="0" borderFillIDRef="2" noAdjust="0">'
            f'<hp:sz width="{width}" widthRelTo="ABSOLUTE" height="{height}" '
            'heightRelTo="ABSOLUTE" protect="0"/>' + pos()
            + '<hp:outMargin left="0" right="0" top="0" bottom="0"/>' + cap
            + f'<hp:inMargin left="{in_margin[0]}" right="{in_margin[1]}" '
            f'top="{in_margin[2]}" bottom="{in_margin[3]}"/>'
            + "".join(f"<hp:tr>{row}</hp:tr>" for row in rows) + '</hp:tbl>')


def picture(pid, image, width, height, numbering="PICTURE", cap=""):
    return (f'<hp:pic id="{pid}" zOrder="1" numberingType="{numbering}" '
            'textWrap="TOP_AND_BOTTOM" textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" '
            f'href="" groupLevel="0" instid="{pid}" reverse="0">'
            '<hp:offset x="0" y="0"/>'
            f'<hp:orgSz width="{width}" height="{height}"/>'
            f'<hp:curSz width="{width}" height="{height}"/>'
            '<hp:flip horizontal="0" vertical="0"/>'
            '<hp:rotationInfo angle="0" centerX="0" centerY="0" rotateimage="1"/>'
            f'<hc:img binaryItemIDRef="{image}" bright="0" contrast="0" effect="REAL_PIC" '
            'alpha="0"/>'
            f'<hp:sz width="{width}" widthRelTo="ABSOLUTE" height="{height}" '
            'heightRelTo="ABSOLUTE" protect="0"/>' + pos()
            + '<hp:outMargin left="0" right="0" top="0" bottom="0"/>' + cap + '</hp:pic>')


def object_run(xml):
    return f'<hp:run charPrIDRef="0">{xml}<hp:t/></hp:run>'


def section_xml():
    sec_pr = (
        '<hp:secPr id="" textDirection="HORIZONTAL" spaceColumns="1134" tabStop="8000" '
        'outlineShapeIDRef="1" memoShapeIDRef="0" textVerticalWidthHead="0" '
        'masterPageCnt="0"><hp:startNum pageStartsOn="BOTH" page="0" pic="0" tbl="0" '
        'equation="0"/><hp:pagePr landscape="WIDELY" width="59528" height="84186" '
        'gutterType="LEFT_ONLY"><hp:margin header="4252" footer="4252" gutter="0" '
        'left="8504" right="8504" top="5668" bottom="4252"/></hp:pagePr></hp:secPr>'
        '<hp:ctrl><hp:colPr id="" type="NEWSPAPER" layout="LEFT" colCount="1" sameSz="1" '
        'sameGap="0"/></hp:ctrl>'
        '<hp:ctrl><hp:header id="1" applyPageType="BOTH">'
        + sublist(para(text_run("보고서 머리말")), 42520) + '</hp:header></hp:ctrl>')
    # table 0: 4x3, row 0 merged across, (2,0) spans two rows, inMargin 0 but
    # cells carry cellMargin with hasMargin=0 (lint L001).
    t0_rows = [
        cell(0, 0, para(text_run("측정 결과 요약")), 42520, cs=3),
        cell(1, 0, para(text_run("구분")), 19134)
        + cell(1, 1, para(text_run("값")), 4252)
        + cell(1, 2, para(text_run("비고")), 19134),
        cell(2, 0, para(text_run("A")), 19134, height=2000, rs=2)
        + cell(2, 1, para(text_run("2.696")), 4252)
        + cell(2, 2, para(text_run("정상")), 19134),
        cell(3, 1, para(text_run("3.1")), 4252)
        + cell(3, 2, para(text_run("Draft")), 19134),
    ]
    table0 = table(1001, t0_rows, 4, 3, 42520, 4000,
                   cap=caption("<표 1.1.", 1, "TABLE", "> 측정 결과"))
    # table 2 (nested, document order index 2) and an in-cell numbered picture
    nested = table(1003, [cell(0, 0, para(text_run("n1")), 9000)
                          + cell(0, 1, para(text_run("n2")), 9000)],
                   1, 2, 18000, 1000, numbering="NONE")
    in_cell = picture(2002, "image2", 9000, 5000)
    t1_rows = [
        cell(0, 0, para(text_run("항목")), 21260, has_margin=1, margin=(141,) * 4)
        + cell(0, 1, para(text_run("첫째")) + para(text_run("둘째")), 21260,
               has_margin=1, margin=(141,) * 4),
        cell(1, 0, para(object_run(nested) + object_run(in_cell)), 21260, height=6000,
             has_margin=1, margin=(141,) * 4)
        + cell(1, 1, para('<hp:run charPrIDRef="2"/>'), 21260, height=6000,
               has_margin=1, margin=(141,) * 4),
    ]
    table1 = table(1002, t1_rows, 2, 2, 42520, 7000, in_margin=(510, 510, 141, 141),
                   cap=caption("<표 1.2.", 2, "TABLE", "> 시험 조건"))
    pic1 = picture(2001, "image1", 14173, 8504,
                   cap=caption("<그림 1.1.", 1, "PICTURE", "> 위치도", side="BOTTOM",
                               width=14173))
    pic3 = picture(2003, "image1", 14173, 8504,
                   cap=caption("<그림 1.2.", 3, "PICTURE", "> 시험 장치", side="BOTTOM",
                               width=14173))
    body = [
        para(f'<hp:run charPrIDRef="0">{sec_pr}</hp:run>' + text_run("제1장 서론", 1), 1),  # @0
        para(text_run("1.1 개요", 1), 1),                                                # @1
        para('<hp:run charPrIDRef="0"><hp:t>측정 개요<hp:lineBreak/>두 번째 줄</hp:t></hp:run>'),  # @2
        para(object_run(table0)),                                                        # @3
        para(text_run("본문은 <표 1.1.1>과 <그림 1.1.1>을 참조한다.")),                  # @4
        para(object_run(pic1)),                                                          # @5
        para(text_run("1.2 방법", 1), 1),                                                # @6
        para(object_run(table1)),                                                        # @7
        para(object_run(pic3)),                                                          # @8
        para(text_run("결과는 <표 1.2.1>과 <그림 1.2.1 (a)>에 보였다. "
                      "범위는 <표 1.1.1>~<표 1.2.1>이다.")),                              # @9
        para(text_run("1.3 결론", 1), 1, page_break=1),                                  # @10
        para(text_run("끝.")),                                                           # @11
    ]
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<hs:sec xmlns:hp="{NS["hp"]}" xmlns:hs="{NS["hs"]}" xmlns:hc="{NS["hc"]}" '
            f'xmlns:hh="{NS["hh"]}">' + "".join(body) + '</hs:sec>')


def char_pr(cid, height, color="#000000", extra=""):
    return (f'<hh:charPr id="{cid}" height="{height}" textColor="{color}" shadeColor="none" '
            'useFontSpace="0" useKerning="0" symMark="NONE" borderFillIDRef="1">'
            '<hh:fontRef hangul="0" latin="0" hanja="0" japanese="0" other="0" symbol="0" '
            'user="0"/><hh:ratio hangul="100" latin="100" hanja="100" japanese="100" '
            'other="100" symbol="100" user="100"/>'
            '<hh:spacing hangul="0" latin="0" hanja="0" japanese="0" other="0" symbol="0" '
            'user="0"/>' + extra + '</hh:charPr>')


def para_pr(pid, spacing):
    return (f'<hh:paraPr id="{pid}" tabPrIDRef="0" condense="0" fontLineHeight="0" '
            'snapToGrid="1" suppressLineNumbers="0" checked="0">'
            '<hh:align horizontal="JUSTIFY" vertical="BASELINE"/>'
            '<hh:breakSetting breakLatinWord="KEEP_WORD" breakNonLatinWord="KEEP_WORD" '
            'widowOrphan="0" keepWithNext="0" keepLines="0" pageBreakBefore="0" '
            'lineWrap="BREAK"/>'
            f'<hh:lineSpacing type="PERCENT" value="{spacing}" unit="HWPUNIT"/></hh:paraPr>')


def border_fill(bid):
    return (f'<hh:borderFill id="{bid}" threeD="0" shadow="0" centerLine="NONE" '
            'breakCellSeparateLine="0"><hh:leftBorder type="SOLID" width="0.12 mm" '
            'color="#000000"/></hh:borderFill>')


def header_xml():
    chars = (char_pr(0, 1000) + char_pr(1, 1200, extra="<hh:bold/>")
             + char_pr(2, 900, "#FF0000", '<hh:italic/><hh:underline type="BOTTOM" '
                       'shape="SOLID" color="#000000"/>'))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<hh:head xmlns:hh="{NS["hh"]}" xmlns:hc="{NS["hc"]}" version="1.4" secCnt="1">'
            '<hh:beginNum page="1" footnote="1" endnote="1" pic="1" tbl="1" equation="1"/>'
            '<hh:refList>'
            '<hh:fontfaces itemCnt="1"><hh:fontface lang="HANGUL" fontCnt="1">'
            '<hh:font id="0" face="함초롬바탕" type="TTF" isEmbedded="0"/></hh:fontface>'
            '</hh:fontfaces>'
            f'<hh:borderFills itemCnt="2">{border_fill(1)}{border_fill(2)}</hh:borderFills>'
            f'<hh:charProperties itemCnt="3">{chars}</hh:charProperties>'
            f'<hh:paraProperties itemCnt="2">{para_pr(0, 160)}{para_pr(1, 130)}'
            '</hh:paraProperties>'
            '<hh:styles itemCnt="2">'
            '<hh:style id="0" type="PARA" name="바탕글" engName="Normal" paraPrIDRef="0" '
            'charPrIDRef="0" nextStyleIDRef="0" langID="1042" lockForm="0"/>'
            '<hh:style id="1" type="PARA" name="개요 1" engName="Outline 1" paraPrIDRef="1" '
            'charPrIDRef="1" nextStyleIDRef="0" langID="1042" lockForm="0"/>'
            '</hh:styles></hh:refList></hh:head>')


def tiny_png(rgb=(200, 30, 30)):
    raw = b"\x00" + bytes(rgb)
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


CONTENT_HPF = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<opf:package xmlns:opf="http://www.idpf.org/2007/opf/" version="" '
    'unique-identifier="" id=""><opf:metadata><opf:title/></opf:metadata><opf:manifest>'
    '<opf:item id="header" href="Contents/header.xml" media-type="application/xml"/>'
    '<opf:item id="image1" href="BinData/image1.png" media-type="image/png" isEmbeded="1"/>'
    '<opf:item id="image2" href="BinData/image2.png" media-type="image/png" isEmbeded="1"/>'
    '<opf:item id="section0" href="Contents/section0.xml" media-type="application/xml"/>'
    '<opf:item id="settings" href="settings.xml" media-type="application/xml"/>'
    '</opf:manifest><opf:spine><opf:itemref idref="header" linear="yes"/>'
    '<opf:itemref idref="section0" linear="yes"/></opf:spine></opf:package>')


def build_fixture(path):
    entries = [
        ("mimetype", b"application/hwp+zip", zipfile.ZIP_STORED),
        ("version.xml", ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                         '<hv:HCFVersion xmlns:hv="http://www.hancom.co.kr/hwpml/2011/version" '
                         'tagetApplication="WORDPROCESSOR" major="5" minor="1" micro="0" '
                         'buildNumber="1" os="1" xmlVersion="1.4" application="Hancom Office '
                         'Hangul" appVersion="11.0.0.0"/>').encode(), zipfile.ZIP_DEFLATED),
        ("Contents/header.xml", header_xml().encode(), zipfile.ZIP_DEFLATED),
        ("Contents/section0.xml", section_xml().encode(), zipfile.ZIP_DEFLATED),
        ("BinData/image1.png", tiny_png(), zipfile.ZIP_STORED),
        ("BinData/image2.png", tiny_png((30, 30, 200)), zipfile.ZIP_STORED),
        ("settings.xml", ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                          '<ha:HWPApplicationSetting xmlns:ha="http://www.hancom.co.kr/hwpml/'
                          '2011/app"><ha:CaretPosition listIDRef="0" paraIDRef="0" pos="0"/>'
                          '</ha:HWPApplicationSetting>').encode(), zipfile.ZIP_DEFLATED),
        ("Contents/content.hpf", CONTENT_HPF.encode(), zipfile.ZIP_DEFLATED),
        ("META-INF/container.xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<ocf:container xmlns:ocf="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<ocf:rootfiles><ocf:rootfile full-path="Contents/content.hpf" '
            'media-type="application/hwpml-package+xml"/></ocf:rootfiles></ocf:container>'
        ).encode(), zipfile.ZIP_DEFLATED),
        ("META-INF/manifest.xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<odf:manifest xmlns:odf="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"/>'
        ).encode(), zipfile.ZIP_DEFLATED),
    ]
    with zipfile.ZipFile(path, "w") as zf:
        for name, data, method in entries:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 2, 3, 4, 6))
            info.compress_type = method
            zf.writestr(info, data)
    return path


# Facts about the fixture the checks rely on (document order, zero-based):
#   body paragraphs @0..@11; forced page break on @10 "1.3 결론"
#   table 0 (@3): 4x3, cols 19134/4252/19134, row 0 = one cell spanning 3 cols,
#                 (2,0) spans rows 2-3, inMargin 0 + cellMargin 510 hasMargin=0,
#                 caption "<표 1.1." autoNum TABLE num=1
#   table 1 (@7): 2x2, cols 21260/21260, inMargin 510, every cell hasMargin=1,
#                 (0,1) has two paragraphs "첫째","둘째", (1,0) holds nested
#                 table 2 + a numbered in-cell picture (no caption),
#                 (1,1) is an empty run without hp:t (charPrIDRef=2),
#                 caption "<표 1.2." num=2
#   table 2: nested in table 1 (1,0), numberingType NONE, 1x2 "n1","n2"
#   pictures: @5 caption "<그림 1.1." num=1; in-cell (effective 2);
#             @8 caption "<그림 1.2." num=3
#   refs in @4 and @9: <표 1.1.1>, <그림 1.1.1>, <표 1.2.1>, <그림 1.2.1 (a)>,
#             range <표 1.1.1>~<표 1.2.1>
#   effective numbers: TABLE 1,2 ; PICTURE 1,2,3 (no newNum anywhere)
#   inventory: tbl=3 tc=15 pic=3 autoNum=4 newNum=0 header=1 bindata=2


# --------------------------------------------------------------------------
# R: regression (existing behaviour; must PASS before and after)
# --------------------------------------------------------------------------

@check("R01", "fixture: manifest OK, sections, 3 tables")
def r01():
    res = run("hwpx_check.py", "manifest", CTX["fixture"])
    require(res.code == 0 and "manifest OK" in res.out, f"manifest: {res!r}")
    res = run("hwpx_check.py", "tables", CTX["fixture"], "--brief")
    require(res.code == 0 and res.out.count("table ") == 3, f"tables --brief: {res!r}")


@check("R02", "text --structure: labels, cells, captions, header, line break")
def r02():
    res = run("hwpx_check.py", "text", CTX["fixture"], "--structure")
    require(res.code == 0, repr(res))
    for needle in ("[@0 header] 보고서 머리말", "[@3 table 0 (2,1)] 2.696",
                   "[@3 caption table 0] <표 1.1.1> 측정 결과", f"측정 개요{LB}두 번째 줄",
                   "[@10 page-break] 1.3 결론", "[@7 table 2 (0,0)] n1"):
        require(needle in res.out, f"missing {needle!r}")


@check("R03", "replace --cell / --nth / --after still verified")
def r03():
    out = workdir() / "r03.hwpx"
    res = run("hwpx_edit.py", "replace", CTX["fixture"], "--cell", "0:3:2", "Draft", "Final",
              "--out", out)
    require(res.code == 0 and cell_text(out, 0, 3, 2) == "Final", repr(res))
    res = run("hwpx_edit.py", "replace", CTX["fixture"], "1.2.1", "1.2.9", "--nth", "1",
              "--out", out)
    require(res.code == 0, repr(res))


@check("R04", "fill by label / address still works")
def r04():
    out = workdir() / "r04.hwpx"
    res = run("hwpx_edit.py", "fill", CTX["fixture"], "--cell", "1:1:1=42", "--out", out)
    require(res.code == 0 and cell_text(out, 1, 1, 1) == "42", repr(res))


@check("R05", "width / delete-range / insert-after / page-break still verified")
def r05():
    out = workdir() / "r05.hwpx"
    res = run("hwpx_edit.py", "width", CTX["fixture"], "--table", "0", "--mm", "140",
              "--out", out)
    require(res.code == 0, f"width {res!r}")
    res = run("hwpx_edit.py", "delete-range", CTX["fixture"], "@11", "--out", out)
    require(res.code == 0, f"delete-range {res!r}")
    res = run("hwpx_edit.py", "insert-after", CTX["fixture"], "@11", "추가", "--out", out)
    require(res.code == 0, f"insert-after {res!r}")
    res = run("hwpx_edit.py", "page-break", CTX["fixture"], "@10", "--off", "--out", out)
    require(res.code == 0, f"page-break {res!r}")


@check("R06", "compare / diff / find / breaks still behave")
def r06():
    res = run("hwpx_check.py", "compare", CTX["fixture"], CTX["fixture"])
    require(res.code == 0, f"compare {res!r}")
    res = run("hwpx_check.py", "diff", CTX["fixture"], CTX["fixture"])
    require(res.code == 0 and "text identical" in res.out, f"diff {res!r}")
    res = run("hwpx_check.py", "find", CTX["fixture"], "<표 1.2.1>")
    require(res.code == 0 and "1: [@9]" in res.out, f"find {res!r}")
    res = run("hwpx_check.py", "breaks", CTX["fixture"])
    require("page break before @10" in res.out, f"breaks {res!r}")


@check("R07", "hwp_com: --help of every existing subcommand, probe runs on any OS")
def r07():
    for sub in ("probe", "info", "pages", "layout-diff", "convert", "replace", "fill",
                "width", "delete-range", "move-range", "insert-after", "join",
                "page-break", "selftest"):
        res = run("hwp_com.py", sub, "--help")
        require(res.code == 0, f"{sub} --help: {res!r}")
    res = run("hwp_com.py", "probe")
    require(res.code == 0 and "COM:" in res.out, f"probe {res!r}")


# --------------------------------------------------------------------------
# W0x: foundation
# --------------------------------------------------------------------------

def utf8_bytes(res, what):
    require(LB.encode("utf-8") in res.raw,
            f"{what}: stdout lacks UTF-8 bytes of U+23CE under a cp949 console "
            f"({res!r}; stderr tail {res.err.strip()[-200:]!r})")


@check("W01.a", "UTF-8 stdout: hwpx_check text --structure under a strict cp949 console")
def w01a():
    res = run("hwpx_check.py", "text", CTX["fixture"], "--structure", wrapper=CP949_WRAPPER)
    require(res.code == 0, f"crashed: {res.err.strip()[-300:]}")
    utf8_bytes(res, "hwpx_check")


@check("W01.b", "UTF-8 stdout: hwpx_edit and hwp_com error messages with a ⏎ path")
def w01b():
    ghost = workdir() / f"없음{LB}.hwpx"
    res = run("hwpx_edit.py", "replace", ghost, "a", "b", "--nth", "0",
              wrapper=CP949_WRAPPER)
    utf8_bytes(res, "hwpx_edit")
    res = run("hwp_com.py", "info", ghost, wrapper=CP949_WRAPPER)
    utf8_bytes(res, "hwp_com")


@check("W01.c", "UTF-8: every script reconfigures stdout and stderr to utf-8")
def w01c():
    pattern = re.compile(r"(stdout|stderr)\.reconfigure\([^)]*encoding\s*=\s*['\"]utf-?8")
    for name in SCRIPT_NAMES:
        found = {m.group(1) for m in pattern.finditer((SCRIPTS / name).read_text("utf-8"))}
        require(found == {"stdout", "stderr"}, f"{name}: utf-8 reconfigure for {found or 'none'}")


@check("W02.a", "VERSION + CHANGELOG.md entry")
def w02a():
    vfile = ROOT / "VERSION"
    require(vfile.is_file(), "VERSION file missing")
    version = vfile.read_text("utf-8").strip()
    require(re.fullmatch(r"\d+\.\d+\.\d+", version), f"VERSION {version!r} is not X.Y.Z")
    log = ROOT / "CHANGELOG.md"
    require(log.is_file(), "CHANGELOG.md missing")
    require(f"## [{version}]" in log.read_text("utf-8"), f"CHANGELOG lacks ## [{version}]")
    CTX["version"] = version


@check("W02.b", "--version on every script (hwp_text without olefile too)")
def w02b():
    version = (ROOT / "VERSION").read_text("utf-8").strip() if (ROOT / "VERSION").is_file() else "?"
    for name in SCRIPT_NAMES:
        res = run(name, "--version")
        require(res.code == 0 and f"hwp-control {version}" in res.out + res.err,
                f"{name} --version: {res!r}")


@check("W03.a", "hwpx_lib.write_package keeps order, ZipInfo, mimetype first/stored")
def w03a():
    lib = module("hwpx_lib")
    out = workdir() / "w03a.hwpx"
    root = attr(lib, "read_part")(str(CTX["fixture"]), "Contents/section0.xml")
    data = attr(lib, "serialize")(root)
    require(isinstance(data, bytes) and data.startswith(b"<?xml"), "serialize() must return XML bytes")
    attr(lib, "write_package")(str(CTX["fixture"]), str(out), {"Contents/section0.xml": data})
    with zipfile.ZipFile(CTX["fixture"]) as a, zipfile.ZipFile(out) as b:
        ia, ib = a.infolist(), b.infolist()
        require([i.filename for i in ia] == [i.filename for i in ib], "entry order changed")
        require(ib[0].filename == "mimetype" and ib[0].compress_type == zipfile.ZIP_STORED,
                "mimetype not first/stored")
        for x, y in zip(ia, ib):
            require((x.compress_type, x.date_time) == (y.compress_type, y.date_time),
                    f"{x.filename}: ZipInfo not preserved")


@check("W03.b", "hwpx_lib.HeaderRegistry: clone, dedupe, itemCnt")
def w03b():
    lib = module("hwpx_lib")
    reg = attr(lib, "HeaderRegistry")(header(CTX["fixture"]))
    first = reg.clone("charPr", "0", {"height": "1100"})
    again = reg.clone("charPr", "0", {"height": "1100"})
    same = reg.clone("charPr", "0", {})
    require(first == again, f"identical clone not deduplicated ({first} vs {again})")
    require(same == "0", f"clone without changes must return the source id, got {same}")
    require(first not in ("0", "1", "2"), f"new id collides: {first}")
    para = reg.clone("paraPr", "1", {})
    require(para == "1", "paraPr clone without changes must return '1'")
    fill = reg.clone("borderFill", "2", {"threeD": "1"})
    require(fill not in ("1", "2"), "borderFill clone needs a new id")
    root = reg.root
    cnt = root.find(f".//{HH}charProperties")
    require(cnt.get("itemCnt") == str(len(cnt.findall(HH + "charPr"))) == "4",
            f"charProperties itemCnt {cnt.get('itemCnt')}")
    require(not attr(reg, "item_count_problems")(), "item_count_problems() not empty")


@check("W03.c", "hwpx_lib.HeaderRegistry.derive_char keeps color/bold/italic/underline/...")
def w03c():
    lib = module("hwpx_lib")
    reg = lib.HeaderRegistry(header(CTX["fixture"]))
    new = attr(reg, "derive_char")("1", "2")  # target style charPr 1, keep looks of charPr 2
    node = next(c for c in reg.root.iter(HH + "charPr") if c.get("id") == new)
    require(node.get("height") == "1200", "height must come from the target (1200)")
    require(node.get("textColor") == "#FF0000", "textColor must be kept (#FF0000)")
    tags = {child.tag.split("}")[1] for child in node}
    require("italic" in tags and "underline" in tags, f"italic/underline lost: {tags}")
    require("bold" not in tags, "bold must follow the kept charPr (it has none)")
    require(reg.derive_char("1", "2") == new, "derive_char not deduplicated")


@check("W03.d", "hwpx_lib table walker: cells, column widths through merges, nested")
def w03d():
    lib = module("hwpx_lib")
    root = section(CTX["fixture"])
    t0, t1, t2 = attr(lib, "iter_tables")([("Contents/section0.xml", root)])
    t0, t1, t2 = t0[-1], t1[-1], t2[-1]
    cells = attr(lib, "table_cells")(t0)
    require(len(cells) == 9, f"table 0 has 9 cells, got {len(cells)}")
    merged = [c for c in cells if (c.row, c.col) == (2, 0)][0]
    require((merged.row_span, merged.col_span, merged.width, merged.height) == (2, 1, 19134, 2000),
            f"cell (2,0) {merged}")
    require(attr(lib, "column_widths")(t0) == [19134, 4252, 19134], "table 0 widths")
    nested = attr(lib, "nested_tables")([c for c in lib.table_cells(t1) if (c.row, c.col) == (1, 0)][0].tc)
    require(len(nested) == 1 and nested[0] is t2, "nested table of table 1 (1,0)")
    # columns only derivable through merged cells
    synthetic = ET.fromstring(
        f'<hp:tbl xmlns:hp="{NS["hp"]}" rowCnt="2" colCnt="3"><hp:sz width="4000"/>'
        '<hp:tr>' + cell(0, 0, "", 3000, cs=2) + cell(0, 2, "", 1000) + '</hp:tr>'
        '<hp:tr>' + cell(1, 0, "", 1000) + cell(1, 1, "", 3000, cs=2) + '</hp:tr></hp:tbl>')
    require(lib.column_widths(synthetic) == [1000, 2000, 1000],
            f"inferred widths {lib.column_widths(synthetic)}")


@check("W03.e", "hwpx_edit uses hwpx_lib (no private copies of write_package etc.)")
def w03e():
    lib, edit = module("hwpx_lib"), module("hwpx_edit")
    for name in ("write_package", "serialize", "strip_layout"):
        if hasattr(edit, name):
            require(getattr(edit, name) is getattr(lib, name),
                    f"hwpx_edit.{name} is its own copy, not hwpx_lib.{name}")


@check("W04.a", "scripts: stdlib (+olefile/pyhwpx/pywin32) only, Python 3.9 syntax")
def w04a():
    allowed = set(getattr(sys, "stdlib_module_names", ())) | {
        "olefile", "pyhwpx", "pythoncom", "win32com", "pywintypes", "winreg", "win32api",
        "win32con", "win32process", "_winapi", "msvcrt"}
    local = {p.stem for p in SCRIPTS.glob("*.py")}
    for path in sorted(SCRIPTS.glob("*.py")):
        source = path.read_text("utf-8")
        try:
            tree = ast.parse(source, feature_version=(3, 9))
        except SyntaxError as exc:
            raise Fail(f"{path.name}: not Python 3.9 syntax ({exc})")
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            bad = [n for n in names if n not in allowed and n not in local]
            require(not bad, f"{path.name} imports {bad}")


# --------------------------------------------------------------------------
# W1x: edit with guards, verification
# --------------------------------------------------------------------------

def tsv(name, lines):
    path = workdir() / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@check("W10.a", "replace-batch: COUNT column matches, scopes all/cell/@N applied")
def w10a():
    out = workdir() / "w10a.hwpx"
    pairs = tsv("w10a.tsv", ["<표 1.2.1>\t<표 1.2.2>\t2",
                             "Draft\tFinal\t1\tcell 0:3:2",
                             "끝.\t끝!\t1\t@11",
                             "2.696\t2.700"])
    res = run("hwpx_edit.py", "replace-batch", CTX["fixture"], "--pairs", pairs, "--out", out)
    require(res.code == 0 and out.is_file(), repr(res))
    text = module("hwpx_check").document_text(str(out))
    require("<표 1.2.2>" in text and "<표 1.2.1>" not in text, "scope all")
    require(cell_text(out, 0, 3, 2) == "Final" and "끝!" in text and "2.700" in text, "scopes")
    require(len(re.findall(r"^PAIR \d+: \d+ x ", res.out, re.M)) == 4, "one PAIR line per pair")


@check("W10.b", "replace-batch: every COUNT mismatch listed, exit 2, nothing written")
def w10b():
    out = workdir() / "w10b.hwpx"
    pairs = tsv("w10b.tsv", ["<표 1.2.1>\t<표 1.2.2>\t3", "Draft\tFinal\t1",
                             "정상\t양호\t5\tcell 0:2:2"])
    res = run("hwpx_edit.py", "replace-batch", CTX["fixture"], "--pairs", pairs, "--out", out)
    require(res.code == 2, f"expected exit 2: {res!r}")
    require(not out.exists(), "output written despite mismatch")
    require("line 1" in res.out and "line 3" in res.out and "line 2" not in res.out,
            f"must list lines 1 and 3 only: {res.out[-400:]!r}")


@check("W10.c", "replace-batch: scope @N limits to that paragraph and what is nested in it")
def w10c():
    out = workdir() / "w10c.hwpx"
    pairs = tsv("w10c.tsv", ["<표 1.1.1>\t<표 1.1.9>\t1\t@4"])
    res = run("hwpx_edit.py", "replace-batch", CTX["fixture"], "--pairs", pairs, "--out", out)
    require(res.code == 0, repr(res))
    text = module("hwpx_check").document_text(str(out))
    require(text.count("<표 1.1.9>") == 1 and text.count("<표 1.1.1>") == 1, "only @4 changed")


@check("W10.d", "hwp_com replace --pairs documents COUNT/SCOPE columns")
def w10d():
    res = help_has("hwp_com.py", "replace", "--pairs")
    require(re.search(r"COUNT", res.out) and re.search(r"SCOPE", res.out),
            "replace --help must describe the COUNT and SCOPE columns")


@check("W11.a", "set-cell: whole-cell value with --expect guard")
def w11a():
    out = workdir() / "w11a.hwpx"
    res = run("hwpx_edit.py", "set-cell", CTX["fixture"], "0:2:1", "2.70", "--expect", "2.696",
              "--out", out)
    require(res.code == 0, repr(res))
    require(cell_text(out, 0, 2, 1) == "2.70", "cell value")
    before = {(c["row"], c["col"]): c["text"] for c in specs(CTX["fixture"])[0]["cells"]}
    after = {(c["row"], c["col"]): c["text"] for c in specs(out)[0]["cells"]}
    before[(2, 1)] = "2.70"
    require(before == after, "other cells changed")
    res = run("hwpx_edit.py", "set-cell", CTX["fixture"], "1:1:1", "N/A", "--expect", "",
              "--out", out)
    require(res.code == 0 and cell_text(out, 1, 1, 1) == "N/A", f"empty cell: {res!r}")


@check("W11.b", "set-cell: wrong --expect, object cell, multi-paragraph cell are refused")
def w11b():
    out = workdir() / "w11b.hwpx"
    res = run("hwpx_edit.py", "set-cell", CTX["fixture"], "0:2:1", "9", "--expect", "2.69",
              "--out", out)
    require(res.code == 2 and not out.exists() and "2.696" in res.out,
            f"wrong expect must exit 2 and show the current value: {res!r}")
    res = run("hwpx_edit.py", "set-cell", CTX["fixture"], "1:1:0", "x", "--expect", "n1",
              "--out", out)
    require(res.code == 2 and not out.exists(), f"object cell: {res!r}")
    res = run("hwpx_edit.py", "set-cell", CTX["fixture"], "1:0:1", "하나", "--expect",
              "첫째\n둘째", "--out", out)
    require(res.code == 2 and "--collapse" in res.out, f"multi-paragraph needs --collapse: {res!r}")
    res = run("hwpx_edit.py", "set-cell", CTX["fixture"], "1:0:1", "하나", "--expect",
              "첫째\n둘째", "--collapse", "--out", out)
    require(res.code == 0 and cell_text(out, 1, 0, 1) == "하나", f"--collapse: {res!r}")


@check("W12.a", "fill --cell into an empty run (no hp:t) keeps the run's charPrIDRef")
def w12a():
    out = workdir() / "w12a.hwpx"
    res = run("hwpx_edit.py", "fill", CTX["fixture"], "--cell", "1:1:1=7", "--out", out)
    require(res.code == 0, repr(res))
    tbl = tables_of(section(out))[1]
    for tc in tbl.iter(HP + "tc"):
        addr = tc.find(HP + "cellAddr")
        if (addr.get("rowAddr"), addr.get("colAddr")) == ("1", "1"):
            runs = [r for r in tc.iter(HP + "run") if "".join(r.itertext())]
            require(runs and runs[0].get("charPrIDRef") == "2", "charPrIDRef 2 not kept")
            return
    raise Fail("cell (1,1) not found")


@check("W12.b", "fill refusal names the blocking element (hp:tbl / hp:pic)")
def w12b():
    res = run("hwpx_edit.py", "fill", CTX["fixture"], "--cell", "1:1:0=x",
              "--out", workdir() / "w12b.hwpx")
    require(res.code == 2 and ("hp:tbl" in res.out or "hp:pic" in res.out), repr(res))


@check("W13.a", "--expect-pages offered by hwp_com commands that write a document")
def w13a():
    for sub in ("convert", "replace", "fill", "set-cell", "delete-row", "delete-range",
                "insert-after", "width", "rebuild"):
        help_has("hwp_com.py", sub, "--expect-pages")


@check("W13.b", "hwp_com.page_guard semantics")
def w13b():
    guard = attr(module("hwp_com"), "page_guard")
    require(guard(None, 19, 20) == [], "no spec -> no problem")
    require(guard("same", 19, 19) == [], "same ok")
    require(guard("same", 19, 20) and "page count" in guard("same", 19, 20)[0], "same fails")
    require(guard("21", 19, 21) == [] and guard("21", 21, 20), "explicit N")
    try:
        guard("abc", 1, 1)
    except ValueError:
        return
    raise Fail("page_guard('abc') must raise ValueError")


@check("W13.c", "--expect-pages bad value: usage error before Hangul starts")
def w13c():
    res = run("hwp_com.py", "convert", CTX["fixture"], "--out", workdir() / "x.hwp",
              "--expect-pages", "many")
    usage_error(res, "expect-pages")


@check("W14.a", "hwpx_check objects FILE: inventory incl. BinData")
def w14a():
    res = run("hwpx_check.py", "objects", CTX["fixture"])
    require(res.code == 0, repr(res))
    counts = kv(last_line(res.out, "OBJECTS"))
    want = {"tbl": "3", "tc": "15", "pic": "3", "autoNum": "4", "header": "1", "bindata": "2"}
    got = {k: counts.get(k, "0") for k in want}
    require(got == want, f"inventory {got} != {want}")
    require(counts.get("newNum", "0") == "0", "newNum must be 0")


@check("W14.b", "hwpx_check objects BEFORE AFTER: deltas, --allow")
def w14b():
    res = run("hwpx_check.py", "objects", CTX["fixture"], CTX["fixture"])
    require(res.code == 0, f"identical must exit 0: {res!r}")
    gone = patch_section(CTX["fixture"], workdir() / "w14b.hwpx",
                         lambda root: [p.remove(pic) for p in root.iter(HP + "run")
                                       for pic in list(p.findall(HP + "pic"))
                                       if pic.get("id") == "2003"])
    res = run("hwpx_check.py", "objects", CTX["fixture"], gone)
    require(res.code == 1 and re.search(r"DELTA pic 3 -> 2", res.out), f"pic delta: {res!r}")
    res = run("hwpx_check.py", "objects", CTX["fixture"], gone, "--allow", "pic=-1",
              "--allow", "autoNum=-1")
    require(res.code == 0, f"allowed delta must exit 0: {res!r}")


@check("W14.c", "edit commands report the object inventory (OBJECTS line)")
def w14c():
    out = workdir() / "w14c.hwpx"
    res = run("hwpx_edit.py", "delete-range", CTX["fixture"], "@3", "--out", out)
    require(res.code == 0, repr(res))
    line = last_line(res.out, "OBJECTS")
    require("tbl -1" in line and "tc -9" in line and "expected" in line, line)
    res = run("hwpx_edit.py", "replace", CTX["fixture"], "--cell", "0:3:2", "Draft", "X",
              "--out", out)
    require(last_line(res.out, "OBJECTS").strip() == "OBJECTS same", "unchanged inventory")


@check("W15.a", "hwpx_check verify-edit: one RESULT line, changed count, object guard")
def w15a():
    res = run("hwpx_check.py", "verify-edit", CTX["fixture"], CTX["fixture"])
    line = last_line(res.out, "RESULT")
    require(res.code == 0 and line.startswith("RESULT OK verify-edit"), line)
    require(kv(line).get("changed") == "0", line)
    edited = workdir() / "w15a.hwpx"
    run("hwpx_edit.py", "replace", CTX["fixture"], "--cell", "0:3:2", "Draft", "X",
        "--out", edited)
    res = run("hwpx_check.py", "verify-edit", CTX["fixture"], edited, "--max-changed", "1")
    require(res.code == 0 and kv(last_line(res.out, "RESULT")).get("changed") == "1", repr(res))
    res = run("hwpx_check.py", "verify-edit", CTX["fixture"], edited, "--max-changed", "0")
    require(res.code == 1, f"--max-changed 0 must fail: {res!r}")
    gone = patch_section(CTX["fixture"], workdir() / "w15a_gone.hwpx",
                         lambda root: [p.remove(pic) for p in root.iter(HP + "run")
                                       for pic in list(p.findall(HP + "pic"))
                                       if pic.get("id") == "2002"])
    res = run("hwpx_check.py", "verify-edit", CTX["fixture"], gone)
    line = last_line(res.out, "RESULT")
    require(res.code == 1 and line.startswith("RESULT FAIL") and kv(line).get("objects") == "diff",
            line)


@check("W15.b", "hwp_com rebuild: exists; EDITED must be .hwpx (usage error before launch)")
def w15b():
    help_has("hwp_com.py", "rebuild", "--allow", "--max-changed", "--expect-pages", "--out")
    res = run("hwp_com.py", "rebuild", CTX["fixture"], workdir() / "edited.hwp",
              "--out", workdir() / "final.hwp")
    usage_error(res, ".hwpx")


# --------------------------------------------------------------------------
# W16 / W44: images
# --------------------------------------------------------------------------

def make_bmp(width, height, pixel, top_down=False, bpp=24):
    row_size = (width * bpp // 8 + 3) & ~3
    rows = []
    for y in range(height):
        row = bytearray()
        for x in range(width):
            r, g, b = pixel(x, y)
            row += bytes((b, g, r)) + (b"\xff" if bpp == 32 else b"")
        row += b"\x00" * (row_size - len(row))
        rows.append(bytes(row))
    data = b"".join(rows if top_down else rows[::-1])
    info = struct.pack("<IiiHHIIiiII", 40, width, -height if top_down else height, 1, bpp,
                       0, len(data), 2835, 2835, 0, 0)
    head = struct.pack("<2sIHHI", b"BM", 14 + 40 + len(data), 0, 0, 54)
    return head + info + data


def png_pixels(png):
    require(png[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG")
    pos, idat, width = 8, b"", None
    while pos < len(png):
        length, kind = struct.unpack(">I4s", png[pos:pos + 8])
        body = png[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            width, height, depth, ctype = struct.unpack(">IIBB", body[:10])
            require((depth, ctype) == (8, 2), "PNG must be 8-bit RGB")
        elif kind == b"IDAT":
            idat += body
        pos += 12 + length
    raw = zlib.decompress(idat)
    stride = width * 3 + 1
    rows, prev = [], bytearray(width * 3)
    for y in range(height):
        ftype, line = raw[y * stride], bytearray(raw[y * stride + 1:(y + 1) * stride])
        for i in range(len(line)):
            a = line[i - 3] if i >= 3 else 0
            b = prev[i]
            c = prev[i - 3] if i >= 3 else 0
            if ftype == 1:
                line[i] = (line[i] + a) & 255
            elif ftype == 2:
                line[i] = (line[i] + b) & 255
            elif ftype == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif ftype == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        rows.append(bytes(line))
        prev = line
    return width, height, rows


@check("W16.a", "imgutil: BMP (24/32-bit, both orientations) -> PNG, crop")
def w16a():
    img = module("imgutil")
    pix = lambda x, y: (x * 10 % 256, y * 20 % 256, 77)
    for top_down in (False, True):
        for bpp in (24, 32):
            bmp = make_bmp(7, 5, pix, top_down, bpp)
            png = attr(img, "bmp_to_png")(bmp)
            w, h, rows = png_pixels(png)
            require((w, h) == (7, 5), f"size {(w, h)}")
            require(rows[3][2 * 3:2 * 3 + 3] == bytes(pix(2, 3)), f"pixel (bpp={bpp}, td={top_down})")
            png = img.bmp_to_png(bmp, clip=(2, 1, 5, 4))
            w, h, rows = png_pixels(png)
            require((w, h) == (3, 3) and rows[0][:3] == bytes(pix(2, 1)), "crop")
    require(attr(img, "mm_to_px")(25.4, 150) == 150, "mm_to_px")


@check("W16.b", "imgutil.contact_sheet composes images in a grid")
def w16b():
    img = module("imgutil")
    a = (4, 3, [bytes((255, 0, 0)) * 4] * 3)
    b = (2, 5, [bytes((0, 0, 255)) * 2] * 5)
    w, h, rows = attr(img, "contact_sheet")([a, b, a], columns=2, gap=1)
    # uniform cells of the largest width x height (4 x 5), gap between them
    require((w, h) == (4 + 1 + 4, 5 + 1 + 5), f"sheet size {(w, h)}")
    require(rows[0][:3] == bytes((255, 0, 0)) and rows[0][5 * 3:5 * 3 + 3] == bytes((0, 0, 255)),
            "placement")
    require(len(attr(img, "write_png")(w, h, rows)) > 50, "write_png")


@check("W16.c", "hwp_com render + layout-diff --render-changed exist; bad --clip is a usage error")
def w16c():
    help_has("hwp_com.py", "render", "--page", "--pages", "--clip", "--dpi", "--outdir")
    help_has("hwp_com.py", "layout-diff", "--render-changed", "--raw")
    res = run("hwp_com.py", "render", CTX["fixture"], "--page", "1", "--clip", "1,2,3",
              "--out", workdir() / "p.png")
    usage_error(res, "clip")


# --------------------------------------------------------------------------
# W2x: captions, numbering, references
# --------------------------------------------------------------------------

def captions_json(path):
    res = run("hwpx_check.py", "captions", path, "--json")
    try:
        data = json.loads(res.out)
    except ValueError:
        raise Fail(f"captions --json is not JSON: {res!r}")
    return res, data


@check("W20.a", "captions --json: type, prefix, key, stored num, effective number")
def w20a():
    res, data = captions_json(CTX["fixture"])
    require(res.code == 0, f"clean fixture must exit 0: {res!r}")
    got = [(c["type"], c["key"], c["num"], c["effective"]) for c in data]
    want = [("TABLE", "표 1.1.1", 1, 1), ("PICTURE", "그림 1.1.1", 1, 1),
            ("TABLE", "표 1.2.2", 2, 2), ("PICTURE", "그림 1.2.3", 3, 3)]
    require(got == want, f"{got} != {want}")
    require(all(c["flags"] == [] for c in data), "no flags expected")
    require(data[0]["label"] == "@3 caption table 0" and data[0]["prefix"] == "<표 1.1.",
            f"label/prefix {data[0]}")


@check("W20.b", "captions flags MISMATCH, LEADING-EMPTY, DUPLICATE; exit 1")
def w20b():
    def tamper(root):
        list(root.iter(HP + "autoNum"))[3].set("num", "7")     # picture @8: stale number
        cap = list(root.iter(HP + "caption"))[1]               # picture @5
        cap.find(HP + "subList").insert(0, frag(para('<hp:run charPrIDRef="0"><hp:t/></hp:run>')))
    bad = patch_section(CTX["fixture"], workdir() / "w20b.hwpx", tamper)
    res, data = captions_json(bad)
    flags = {c["key"]: set(c["flags"]) for c in data}
    require(res.code == 1, f"MISMATCH must exit 1: {res!r}")
    require("MISMATCH" in flags.get("그림 1.2.3", set()), f"MISMATCH: {flags}")
    require("LEADING-EMPTY" in flags.get("그림 1.1.1", set()), f"LEADING-EMPTY: {flags}")
    res = run("hwpx_check.py", "captions", bad)
    require(re.search(r"^CAPTION \[@8 caption\] PICTURE .*MISMATCH", res.out, re.M),
            f"text output line: {res.out[-300:]!r}")

    def restart(root):
        # newNum TABLE in "1.2 방법" restarts the table counter; with the typed
        # prefix changed, table 1 then displays the same key as table 0.
        heading = [p for p in root.findall(HP + "p") if "".join(p.itertext()) == "1.2 방법"][0]
        heading.find(HP + "run").append(frag('<hp:ctrl><hp:newNum num="1" numType="TABLE"/></hp:ctrl>'))
        list(root.iter(HP + "caption"))[2].find(f".//{HP}t").text = "<표 1.1."
    dup = patch_section(CTX["fixture"], workdir() / "w20b_dup.hwpx", restart)
    res, data = captions_json(dup)
    tables = [c for c in data if c["type"] == "TABLE"]
    require([c["key"] for c in tables] == ["표 1.1.1", "표 1.1.1"],
            f"newNum reset not applied: {[c['key'] for c in tables]}")
    require(all("DUPLICATE" in c["flags"] for c in tables), "DUPLICATE flag")
    require(res.code == 1, "DUPLICATE must exit 1")


@check("W21.a", "numbered: objects with numberingType != NONE, in-cell, caption")
def w21a():
    res = run("hwpx_check.py", "numbered", CTX["fixture"], "--json")
    try:
        data = json.loads(res.out)
    except ValueError:
        raise Fail(f"numbered --json is not JSON: {res!r}")
    got = [(o["tag"], o["numberingType"], o["in_cell"], o["caption"], o["effective"])
           for o in data]
    want = [("tbl", "TABLE", False, True, 1), ("pic", "PICTURE", False, True, 1),
            ("tbl", "TABLE", False, True, 2), ("pic", "PICTURE", True, False, 2),
            ("pic", "PICTURE", False, True, 3)]
    require(got == want, f"{got} != {want}")
    res = run("hwpx_check.py", "numbered", CTX["fixture"])
    require("in_cell=1" in res.out and "caption=0" in res.out, "text output")


@check("W22.a", "refs: bracketed references checked against effective caption keys")
def w22a():
    res = run("hwpx_check.py", "refs", CTX["fixture"], "--json")
    try:
        data = json.loads(res.out)
    except ValueError:
        raise Fail(f"refs --json is not JSON: {res!r}")
    missing = sorted({r["key"] for r in data if r["status"] == "MISSING"})
    require(missing == ["그림 1.2.1", "표 1.2.1"], f"missing {missing}")
    require(len(data) == 6, f"6 references expected, got {len(data)}")
    require(not any("caption" in r["label"] for r in data), "captions are not references")
    res = run("hwpx_check.py", "refs", CTX["fixture"])
    require(res.code == 1 and re.search(r"refs: 6 checked, 3 missing", res.out), repr(res))


@check("W23.a", "numbering --in-cells NONE + renumber --restart: numbers and refs line up")
def w23a():
    step1, step2 = workdir() / "w23_1.hwpx", workdir() / "w23_2.hwpx"
    res = run("hwpx_edit.py", "numbering", CTX["fixture"], "--in-cells", "--type", "NONE",
              "--out", step1)
    require(res.code == 0, f"numbering: {res!r}")
    _, data = captions_json(step1)
    require([c["key"] for c in data][3] == "그림 1.2.2" and data[3]["num"] == 2,
            f"stored num must be resynced: {data[3]}")
    res = run("hwpx_edit.py", "renumber", step1, "--restart", "1.2 방법", "--out", step2)
    require(res.code == 0, f"renumber: {res!r}")
    res, data = captions_json(step2)
    require(res.code == 0 and [c["key"] for c in data] ==
            ["표 1.1.1", "그림 1.1.1", "표 1.2.1", "그림 1.2.1"], f"keys {data}")
    require(all(c["num"] == c["effective"] for c in data), "stored num resynced")
    res = run("hwpx_check.py", "refs", step2)
    require(res.code == 0, f"refs must be clean now: {res!r}")
    res = run("hwpx_check.py", "diff", CTX["fixture"], step2)
    require(res.code == 0, f"body text must be unchanged: {res!r}")
    root = section(step2)
    new = [(n.get("num"), n.get("numType")) for n in root.iter(HP + "newNum")]
    require(sorted(new) == [("1", "PICTURE"), ("1", "TABLE")], f"newNum {new}")


@check("W23.b", "numbering refuses NONE on a captioned object without --force")
def w23b():
    res = run("hwpx_edit.py", "numbering", CTX["fixture"], "--object", "0", "--type", "NONE",
              "--out", workdir() / "w23b.hwpx")
    require(res.code == 2 and "--force" in res.out, repr(res))


@check("W24.a", "docs: Korean particle rule after numbers")
def w24a():
    path = ROOT / "references" / "report-conventions.md"
    require(path.is_file(), "references/report-conventions.md missing")
    text = path.read_text("utf-8")
    for pair in ("은/는", "이/가", "을/를", "와/과", "으로/로"):
        require(pair in text, f"particle pair {pair} missing")
    for reading in ("영", "일", "이", "삼", "사", "오", "육", "칠", "팔", "구"):
        require(reading in text, f"digit reading {reading} missing")
    require("report-conventions.md" in (ROOT / "SKILL.md").read_text("utf-8"),
            "SKILL.md does not link report-conventions.md")


# --------------------------------------------------------------------------
# W3x: table edits, lint
# --------------------------------------------------------------------------

@check("W30.a", "delete-row: row overlapped by a rowSpan shrinks the span")
def w30a():
    out = workdir() / "w30a.hwpx"
    res = run("hwpx_edit.py", "delete-row", CTX["fixture"], "--table", "0", "--row", "3",
              "--out", out)
    require(res.code == 0, repr(res))
    tbl = tables_of(section(out))[0]
    require(tbl.get("rowCnt") == "3", "rowCnt")
    require(tbl.find(HP + "sz").get("height") == "3000", "table height must drop by 1000")
    sp = specs(out)[0]
    require({(c["row"], c["col"]) for c in sp["cells"]} ==
            {(0, 0), (1, 0), (1, 1), (1, 2), (2, 0), (2, 1), (2, 2)}, "addresses")
    merged = [c for c in sp["cells"] if (c["row"], c["col"]) == (2, 0)][0]
    require(merged["rowSpan"] == 1, "rowSpan of (2,0) must become 1")
    require("Draft" not in module("hwpx_check").document_text(str(out)), "row text removed")


@check("W30.b", "delete-row: later rows shift up; row starting a rowSpan is refused")
def w30b():
    out = workdir() / "w30b.hwpx"
    res = run("hwpx_edit.py", "delete-row", CTX["fixture"], "--table", "0", "--row", "1",
              "--out", out)
    require(res.code == 0, repr(res))
    texts = {(c["row"], c["col"]): c["text"] for c in specs(out)[0]["cells"]}
    require(texts.get((1, 1)) == "2.696" and texts.get((2, 2)) == "Draft", f"shift {texts}")
    res = run("hwpx_edit.py", "delete-row", CTX["fixture"], "--table", "0", "--row", "2",
              "--out", workdir() / "w30b2.hwpx")
    require(res.code == 2 and "rowSpan" in res.out, repr(res))
    help_has("hwp_com.py", "delete-row", "--table", "--row")


@check("W31.a", "col-width: one column widened, donor narrowed, table width kept")
def w31a():
    lib = module("hwpx_lib")
    out = workdir() / "w31a.hwpx"
    res = run("hwpx_edit.py", "col-width", CTX["fixture"], "--table", "0", "--col", "1",
              "--hu", "5669", "--take-from", "2", "--out", out)
    require(res.code == 0, repr(res))
    tbl = tables_of(section(out))[0]
    require(lib.column_widths(tbl) == [19134, 5669, 17717], f"{lib.column_widths(tbl)}")
    require(tbl.find(HP + "sz").get("width") == "42520", "table width changed")
    row0 = [c for c in lib.table_cells(tbl) if c.row == 0][0]
    require(row0.width == 42520, "spanning cell width must stay the sum")
    require(module("hwpx_check").document_text(str(out))
            == module("hwpx_check").document_text(str(CTX["fixture"])), "text changed")


@check("W31.b", "col-width refuses a too-narrow donor and a donor holding a nested table")
def w31b():
    res = run("hwpx_edit.py", "col-width", CTX["fixture"], "--table", "0", "--col", "0",
              "--hu", "23200", "--take-from", "1", "--out", workdir() / "w31b.hwpx")
    require(res.code == 2, f"donor below 1 mm must be refused: {res!r}")
    res = run("hwpx_edit.py", "col-width", CTX["fixture"], "--table", "1", "--col", "1",
              "--hu", "25000", "--take-from", "0", "--out", workdir() / "w31b2.hwpx")
    require(res.code == 2 and "nested" in res.out and "--force" in res.out, repr(res))


@check("W32.a", "cell-margin: inMargin set; NOTE on narrow numeric column and row growth")
def w32a():
    out = workdir() / "w32a.hwpx"
    res = run("hwpx_edit.py", "cell-margin", CTX["fixture"], "--table", "0", "--left", "510",
              "--right", "510", "--top", "141", "--bottom", "141", "--out", out)
    require(res.code == 0, repr(res))
    m = tables_of(section(out))[0].find(HP + "inMargin")
    require((m.get("left"), m.get("right"), m.get("top"), m.get("bottom")) ==
            ("510", "510", "141", "141"), "inMargin")
    require(re.search(r"NOTE:.*col(umn)? 1.*narrow", res.out, re.I), "narrow-column NOTE")
    require(re.search(r"NOTE:.*(row height|page count)", res.out, re.I), "row-height NOTE")


@check("W32.b", "cell-margin: no-effect NOTE (hasMargin=1); --cells sets cellMargin+hasMargin")
def w32b():
    out = workdir() / "w32b.hwpx"
    res = run("hwpx_edit.py", "cell-margin", CTX["fixture"], "--table", "1", "--left", "283",
              "--out", out)
    require(res.code == 0 and re.search(r"NOTE:.*hasMargin", res.out), repr(res))
    res = run("hwpx_edit.py", "cell-margin", CTX["fixture"], "--table", "0", "--left", "283",
              "--right", "283", "--cells", "--out", out)
    require(res.code == 0, repr(res))
    tbl = tables_of(section(out))[0]
    own = [tc for tr in tbl.findall(HP + "tr") for tc in tr.findall(HP + "tc")]
    require(all(tc.get("hasMargin") == "1" and tc.find(HP + "cellMargin").get("left") == "283"
                for tc in own), "every cell: hasMargin=1, left=283")
    require(module("hwpx_check").document_text(str(out))
            == module("hwpx_check").document_text(str(CTX["fixture"])), "text changed")


@check("W33.a", "insert-before: paragraph placed before ANCHOR; section start refused")
def w33a():
    out = workdir() / "w33a.hwpx"
    res = run("hwpx_edit.py", "insert-before", CTX["fixture"], "1.3 결론", "앞 문단",
              "--like", "@11", "--out", out)
    require(res.code == 0, repr(res))
    lines = run("hwpx_check.py", "text", out, "--structure").out
    require("[@10] 앞 문단" in lines and "[@11 page-break] 1.3 결론" in lines,
            "order / page break must stay on 1.3 결론")
    res = run("hwpx_edit.py", "insert-before", CTX["fixture"], "@0", "x",
              "--out", workdir() / "w33b.hwpx")
    require(res.code == 2, repr(res))
    help_has("hwp_com.py", "insert-before", "--like")


def lint(path):
    res = run("hwpx_check.py", "lint", path)
    codes = re.findall(r"^LINT (L\d{3}) (ERROR|WARN)", res.out, re.M)
    return res, codes


@check("W34.a", "lint: L001 margin ignored, L005 numbered in-cell object; exit 0 on warnings")
def w34a():
    res, codes = lint(CTX["fixture"])
    require(res.code == 0, f"warnings only must exit 0: {res!r}")
    require(("L001", "WARN") in codes and ("L005", "WARN") in codes, f"codes {codes}")
    require(re.search(r"lint: 0 error\(s\), \d+ warning\(s\)", res.out), "summary line")


@check("W34.b", "lint: L003 itemCnt, L004 dangling IDRef are errors (exit 1)")
def w34b():
    bad = patch_header(CTX["fixture"], workdir() / "w34b.hwpx",
                       lambda root: root.find(f".//{HH}charProperties").set("itemCnt", "9"))
    res, codes = lint(bad)
    require(res.code == 1 and ("L003", "ERROR") in codes, f"L003: {codes}")
    bad = patch_section(CTX["fixture"], workdir() / "w34b2.hwpx",
                        lambda root: next(root.iter(HP + "run")).set("charPrIDRef", "99"))
    res, codes = lint(bad)
    require(res.code == 1 and ("L004", "ERROR") in codes, f"L004: {codes}")


@check("W34.c", "lint: L002 narrow numeric column, L006 pictures wider than the cell")
def w34c():
    narrow = workdir() / "w34c.hwpx"
    run("hwpx_edit.py", "cell-margin", CTX["fixture"], "--table", "0", "--left", "510",
        "--right", "510", "--out", narrow)
    _, codes = lint(narrow)
    require(("L002", "WARN") in codes, f"L002: {codes}")
    wide = patch_section(CTX["fixture"], workdir() / "w34c2.hwpx", lambda root: [
        pic.find(HP + "sz").set("width", "30000") for pic in root.iter(HP + "pic")
        if pic.get("id") == "2002"])
    _, codes = lint(wide)
    require(("L006", "WARN") in codes, f"L006: {codes}")


# --------------------------------------------------------------------------
# W4x: COM operation (Linux-checkable parts)
# --------------------------------------------------------------------------

@check("W40.a", "--done-file / --log / final RESULT line, also on failure")
def w40a():
    done, log = workdir() / "done.txt", workdir() / "run.log"
    for p in (done, log):
        if p.exists():
            p.unlink()
    res = run("hwp_com.py", "info", workdir() / "missing.hwpx", "--done-file", done,
              "--log", log)
    require(res.code == 2, repr(res))
    final = res.out.strip().splitlines()[-1] if res.out.strip() else ""
    require(re.fullmatch(r"RESULT FAIL info exit=2 pages=- out=-", final), f"last line {final!r}")
    require(done.is_file() and done.read_text("utf-8").strip() == final, "done-file content")
    require(log.is_file() and final in log.read_text("utf-8"), "log content")


@check("W41.a", "PROGRESS lines on stderr; --quiet suppresses them")
def w41a():
    res = run("hwp_com.py", "info", CTX["fixture"])
    require(re.search(r"^PROGRESS \d+s start info", res.err, re.M), f"stderr {res.err[-300:]!r}")
    require("PROGRESS" not in res.out, "PROGRESS must go to stderr only")
    res = run("hwp_com.py", "info", CTX["fixture"], "--quiet")
    require("PROGRESS" not in res.err, "--quiet")


@check("W42.a", "Hwp.exe PID hygiene helpers + probe line")
def w42a():
    com = module("hwp_com")
    parse = attr(com, "parse_tasklist_csv")
    sample = ('"Hwp.exe","1234","Console","1","123,456 K"\r\n'
              '"Hwp.exe","98","Console","1","1,000 K"\r\n')
    require(parse(sample) == [98, 1234], f"parse {parse(sample)}")
    require(parse("INFO: No tasks are running which match the specified criteria.") == [],
            "no tasks")
    require(attr(com, "stale_pids")([5, 98, 7], [98, 1234, 7]) == [7, 98], "stale_pids")
    res = run("hwp_com.py", "probe")
    require(re.search(r"^Hwp\.exe running: ", res.out, re.M), "probe line")
    help_has("hwp_com.py", "convert", "--kill-stale")


@check("W43.a", "convert --pages for PDF only (usage error otherwise)")
def w43a():
    help_has("hwp_com.py", "convert", "--pages")
    res = run("hwp_com.py", "convert", CTX["fixture"], "--out", workdir() / "x.hwp",
              "--pages", "2-3")
    usage_error(res, "pdf")


@check("W45.a", "layout helpers: normalize_line, first_divergence, parse_page_range, first_body_line")
def w45a():
    com = module("hwp_com")
    norm = attr(com, "normalize_line")
    require(norm("◦  측정 결과") == norm("- 측정결과") == norm("⦁측정 결과") == "측정결과",
            "bullet/whitespace normalization")
    first = attr(com, "first_divergence")
    a = [{"first": "가"}, {"first": "• 나"}, {"first": "다"}]
    b = [{"first": "가"}, {"first": "- 나"}, {"first": "라"}]
    require(first(a, b) == (3, "다", "라"), f"first_divergence {first(a, b)}")
    require(first(a, a) == (None, None, None), "identical")
    require(first(a, b, raw=True)[0] == 2, "raw compare")
    require(first(a, a[:2])[0] == 3, "page count difference")
    rng = attr(com, "parse_page_range")
    require(rng("3-5") == (3, 5) and rng("4") == (4, 4), "parse_page_range")
    for bad in ("5-3", "0", "a-b"):
        try:
            rng(bad)
        except ValueError:
            continue
        raise Fail(f"parse_page_range({bad!r}) must raise ValueError")
    fbl = attr(com, "first_body_line")
    require(fbl(["보고서 머리말", "- 3 -", "본문"], {"보고서 머리말"}) == "본문",
            "header and page number lines skipped")
    help_has("hwp_com.py", "pages", "--range", "--tsv")


@check("W47.a", "convert batch: several files, --outdir/--to; --out with several files refused")
def w47a():
    help_has("hwp_com.py", "convert", "--outdir", "--to")
    res = run("hwp_com.py", "convert", CTX["fixture"], CTX["fixture"],
              "--out", workdir() / "x.hwp")
    usage_error(res, "--outdir")


@check("W48.a", "--merge-cells joins a multi-paragraph cell on one line")
def w48a():
    res = run("hwpx_check.py", "text", CTX["fixture"], "--structure", "--merge-cells")
    require(res.code == 0 and "[@7 table 1 (0,1)] 첫째 | 둘째" in res.out, repr(res))
    require(res.out.count("[@7 table 1 (0,1)]") == 1, "cell printed once")
    help_has("hwp_text.py", None, "--merge-cells")
    help_has("hwp_com.py", "info", "--merge-cells")


# --------------------------------------------------------------------------
# W5x: documentation
# --------------------------------------------------------------------------

def section_body(text, heading):
    match = re.search(rf"^##+ {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    require(match, f"heading '{heading}' missing")
    return match.group(1)


@check("W50.a", "hwpx-xml-editing.md: layout drift checklist, margins, captions")
def w50a():
    text = (ROOT / "references" / "hwpx-xml-editing.md").read_text("utf-8")
    body = section_body(text, "Layout drift checklist")
    require(len(re.findall(r"^\d+\. ", body, re.M)) >= 9, "at least 9 numbered items")
    for word in ("inMargin", "lineSpacing", "treatAsChar", "keepWithNext", "nested",
                 "picture", "layout-diff"):
        require(word in body, f"checklist lacks {word}")
    body = section_body(text, "Cell margin precedence")
    for word in ("hasMargin", "cellMargin", "inMargin"):
        require(word in body, f"margin section lacks {word}")
    body = section_body(text, "Caption numbering")
    for word in ("autoNum", "newNum", "numberingType", "captions", "refs", "renumber"):
        require(word in body, f"caption section lacks {word}")
    body = section_body(text, "Narrow columns")
    require("col-width" in body, "narrow-column section must point to col-width")


@check("W51.a", "SKILL.md: new commands, absolute paths, output locations, UTF-8")
def w51a():
    text = (ROOT / "SKILL.md").read_text("utf-8")
    for name in ("replace-batch", "set-cell", "delete-row", "col-width", "cell-margin",
                 "insert-before", "renumber", "numbering", "captions", "numbered", "refs",
                 "objects", "verify-edit", "lint", "rebuild", "render", "--expect-pages",
                 "--done-file", "--merge-cells", "--outdir"):
        require(name in text, f"SKILL.md does not mention {name}")
    require(re.search(r"absolute path", text, re.I), "absolute-path rule missing")
    section_body(text, "Output locations")
    require("\\u23ce" not in text, "stale cp949 note about \\u23ce still present")
    require(len(text.splitlines()) < 320, "SKILL.md grew past 320 lines; move detail to references")


@check("W53.a", "README and CHANGELOG mention the new commands")
def w53a():
    readme = (ROOT / "README.md").read_text("utf-8")
    for name in ("replace-batch", "set-cell", "captions", "verify-edit", "rebuild"):
        require(name in readme, f"README.md does not mention {name}")


# --------------------------------------------------------------------------
# B01: verify-edit compares BinData by content (field-feedback-bindata.md)
#
# The fixture holds BinData/image1.png (red, item image1) and image2.png (blue,
# item image2); pictures 2001 and 2003 show image1, the in-cell picture 2002
# shows image2 (id = instid). Hangul renumbers BinData entries when it saves,
# so a copy whose entries carry other names but whose pictures still show the
# same images must pass, and every real change to a picture must still fail.
# --------------------------------------------------------------------------

RED, BLUE, GREEN = tiny_png(), tiny_png((30, 30, 200)), tiny_png((0, 160, 0))
IMAGE3_ITEM = '<opf:item id="image3" href="BinData/image3.png" media-type="image/png" isEmbeded="1"/>'


def bindata_variant(name, bindata=None, hrefs=None, extra_items="", section_func=None):
    """A copy of the fixture: BinData entries replaced by `bindata` ({entry: bytes};
    None keeps them), manifest items re-pointed by `hrefs` ({item id: href}),
    `extra_items` appended to the manifest, section0.xml changed by section_func(root)."""
    dst = workdir() / name
    with zipfile.ZipFile(CTX["fixture"]) as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            if bindata is not None and item.filename.startswith("BinData/"):
                continue
            data = zin.read(item.filename)
            if item.filename == "Contents/content.hpf":
                text = data.decode("utf-8")
                for item_id, href in (hrefs or {}).items():
                    old = f'id="{item_id}" href="BinData/{item_id}.png"'
                    require(text.count(old) == 1, f"fixture manifest lacks {old}")
                    text = text.replace(old, f'id="{item_id}" href="{href}"')
                data = text.replace("</opf:manifest>", extra_items + "</opf:manifest>").encode()
            elif item.filename == "Contents/section0.xml" and section_func:
                root = ET.fromstring(data)
                section_func(root)
                data = ET.tostring(root, encoding="UTF-8", xml_declaration=True)
            zout.writestr(item, data)
        for entry, data in (bindata or {}).items():
            zout.writestr(zipfile.ZipInfo(entry, date_time=(2026, 1, 2, 3, 4, 6)), data)
    return dst


def picture_in_run(root, pid):
    """(run, index, pic) of the fixture picture whose id is `pid`."""
    for run_el in root.iter(HP + "run"):
        for index, child in enumerate(list(run_el)):
            if child.tag == HP + "pic" and child.get("id") == pid:
                return run_el, index, child
    raise Fail(f"picture {pid} is not in the fixture")


def image_of(pic):
    return next(el for el in pic.iter() if el.get("binaryItemIDRef") is not None)


def repoint(pid, item_id):
    def func(root):
        image_of(picture_in_run(root, pid)[2]).set("binaryItemIDRef", item_id)
    return func


def remove_picture(pid):
    def func(root):
        run_el, _, pic = picture_in_run(root, pid)
        run_el.remove(pic)
    return func


def duplicate_picture(pid, new_id, item_id):
    """Insert a copy of picture `pid` right after it, with id/instid `new_id`,
    showing manifest item `item_id`."""
    def func(root):
        run_el, index, pic = picture_in_run(root, pid)
        twin = copy.deepcopy(pic)
        twin.set("id", new_id)
        twin.set("instid", new_id)
        image_of(twin).set("binaryItemIDRef", item_id)
        run_el.insert(index + 1, twin)
    return func


def run_verify_edit(after, *allow):
    args = ["verify-edit", CTX["fixture"], after]
    for spec in allow:
        args += ["--allow", spec]
    res = run("hwpx_check.py", *args)
    return res, kv(last_line(res.out, "RESULT"))


def set_attrs(attr, values):
    """Set `attr` of the fixture pictures by id: {"2001": "image2", ...}."""
    def func(root):
        for pid, value in values.items():
            pic = picture_in_run(root, pid)[2]
            (image_of(pic) if attr == "binaryItemIDRef" else pic).set(attr, value)
    return func


@check("B01.a", "verify-edit: BinData renamed or renumbered by a save (same pictures) passes")
def b01a():
    variants = [
        # entry names swapped, the manifest items follow the files
        ("names swapped, hrefs follow", "renamed", bindata_variant(
            "b01a_swapped.hwpx", bindata={"BinData/image1.png": BLUE, "BinData/image2.png": RED},
            hrefs={"image1": "BinData/image2.png", "image2": "BinData/image1.png"})),
        ("renumbered", "renamed", bindata_variant(
            "b01a_renumbered.hwpx", bindata={"BinData/image1.png": BLUE, "BinData/image7.png": RED},
            hrefs={"image1": "BinData/image7.png", "image2": "BinData/image1.png"})),
        # entry names swapped, the item ids stay with the names and every picture's
        # binaryItemIDRef follows its image (the 2026-12-18 field case: image2.jpg and
        # image3.jpg traded names after HWPX -> HWP -> HWPX)
        ("names swapped, references follow", "renamed", bindata_variant(
            "b01a_refs.hwpx", bindata={"BinData/image1.png": BLUE, "BinData/image2.png": RED},
            section_func=set_attrs("binaryItemIDRef",
                                   {"2001": "image2", "2002": "image1", "2003": "image2"}))),
        # a save gave two pictures each other's instid; every position shows the same image
        ("instids reassigned", "reassigned", bindata_variant(
            "b01a_instids.hwpx", section_func=set_attrs("instid", {"2001": "2002", "2002": "2001"}))),
    ]
    for label, note, path in variants:
        res, result = run_verify_edit(path)
        require(res.code == 0 and result.get("bindata") == "same", f"{label}: {res!r}")
        require(note in res.out, f"{label}: no NOTE mentioning {note!r}: {res!r}")


@check("B01.b", "verify-edit: replaced, missing, swapped, re-pointed, deleted pictures fail")
def b01b():
    cases = [
        ("replaced", "2002", bindata_variant(
            "b01b_replaced.hwpx", bindata={"BinData/image1.png": RED, "BinData/image2.png": GREEN})),
        ("missing", "2002", bindata_variant(
            "b01b_missing.hwpx", bindata={"BinData/image1.png": RED})),
        ("swapped", "2001", bindata_variant(
            "b01b_swapped.hwpx",
            hrefs={"image1": "BinData/image2.png", "image2": "BinData/image1.png"})),
        ("re-pointed", "2002", bindata_variant(
            "b01b_repointed.hwpx", section_func=repoint("2002", "image1"))),
    ]
    for label, instid, path in cases:
        res, result = run_verify_edit(path)
        require(res.code == 1 and result.get("bindata") == "diff", f"{label}: {res!r}")
        require(f"instid={instid}" in res.out, f"{label}: no PROBLEM naming picture {instid}: {res!r}")
    deleted = bindata_variant("b01b_deleted.hwpx", section_func=remove_picture("2002"))
    res, result = run_verify_edit(deleted)
    require(res.code == 1 and result.get("objects") == "diff", f"deleted: {res!r}")


@check("B01.c", "verify-edit: a duplicated picture passes with --allow pic=1; new content "
       "needs --allow bindata=1")
def b01c():
    twin = bindata_variant(
        "b01c_twin.hwpx",
        bindata={"BinData/image1.png": RED, "BinData/image2.png": BLUE, "BinData/image3.png": BLUE},
        extra_items=IMAGE3_ITEM, section_func=duplicate_picture("2002", "2004", "image3"))
    res, result = run_verify_edit(twin, "pic=1")
    require(res.code == 0 and result.get("bindata") == "same", f"duplicate: {res!r}")
    res, _ = run_verify_edit(twin)
    require(res.code == 1, f"duplicate without --allow pic=1 must fail: {res!r}")
    new = bindata_variant(
        "b01c_new.hwpx",
        bindata={"BinData/image1.png": RED, "BinData/image2.png": BLUE, "BinData/image3.png": GREEN},
        extra_items=IMAGE3_ITEM, section_func=duplicate_picture("2002", "2004", "image3"))
    res, result = run_verify_edit(new, "pic=1")
    require(res.code == 1 and result.get("bindata") == "diff",
            f"new picture without --allow bindata=1: {res!r}")
    res, result = run_verify_edit(new, "pic=1", "bindata=1")
    require(res.code == 0 and result.get("bindata") == "allowed",
            f"new picture with --allow bindata=1: {res!r}")


# --------------------------------------------------------------------------
# B02: output paths in folders that do not exist (field test 2026-12-18:
# `--out` in a missing folder ended in "Hangul did not write ... (save_as
# returned False)" after launching Hangul)
# --------------------------------------------------------------------------

@check("B02.a", "--out in a missing folder: exit 2 before any work, message names the folder")
def b02a():
    missing = workdir() / "b02_missing"
    res = run("hwpx_edit.py", "replace", CTX["fixture"], "--cell", "0:3:2", "Draft", "X",
              "--out", missing / "out.hwpx")
    usage_error(res, "output folder does not exist")
    require("Traceback" not in res.out + res.err, f"hwpx_edit traceback: {res!r}")
    res = run("hwp_com.py", "convert", CTX["fixture"], "--out", missing / "out.hwp")
    usage_error(res, "output folder does not exist")
    require(last_line(res.out, "RESULT").startswith("RESULT FAIL convert exit=2"), repr(res))
    require(not missing.exists(), "no folder may be created for --out")


@check("B02.b", "hwp_com --log in a missing folder: the folder is created, RESULT stays last")
def b02b():
    log = workdir() / "b02_logs" / "sub" / "run.log"
    res = run("hwp_com.py", "probe", "--log", log)
    require(res.code == 0 and log.is_file(), f"--log in a new folder: {res!r}")
    require(res.out.strip().splitlines()[-1].startswith("RESULT OK probe"), repr(res))
    blocked = workdir() / "b02_blocked"
    (blocked / "run.log").mkdir(parents=True)
    done = blocked / "done.txt"
    res = run("hwp_com.py", "probe", "--log", blocked / "run.log", "--done-file", done)
    require(res.code == 2 and "--log" in res.out and "Traceback" not in res.out + res.err,
            f"unwritable --log: {res!r}")
    require(done.is_file() and done.read_text("utf-8").startswith("RESULT FAIL probe exit=2"),
            "the done file must be written when --log cannot be opened")


# --------------------------------------------------------------------------
# W60: live (Windows + Hangul)
# --------------------------------------------------------------------------

LIVE_STEPS = ("convert --batch", "convert --expect-pages same", "expect-pages guard fails",
              "convert pdf --pages", "pages --range --tsv", "layout-diff first divergence",
              "render page", "rebuild", "replace --pairs counts (hwp)", "set-cell (hwp)",
              "delete-row (hwp)", "col-width (hwp)", "cell-margin (hwp)",
              "insert-before (hwp)", "renumber (hwp)", "done-file")


@check("W60.a", "live selftest: every new step PASSes on Hangul")
def w60a():
    if not CTX["live"]:
        raise Skip("needs --live (Windows + Hangul)")
    if sys.platform != "win32":
        raise Skip("not Windows")
    res = run("hwp_com.py", "selftest", timeout=3600)
    missing = [s for s in LIVE_STEPS if f"PASS {s} (exit" not in res.out]
    require(res.code == 0 and not missing, f"selftest exit {res.code}; not passing: {missing}")


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", help="comma list of IDs or prefixes (W10,W2,R)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--json", metavar="FILE")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--skill", metavar="DIR", help="skill folder (default: repo root)")
    ap.add_argument("-v", "--verbose", action="store_true", help="tracebacks on errors")
    args = ap.parse_args(argv)
    global ROOT, SCRIPTS
    if args.skill:
        ROOT = Path(args.skill).resolve()
        SCRIPTS = ROOT / "scripts"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if args.list:
        for cid, title, _ in CHECKS:
            print(f"{cid:7} {title}")
        return 0
    chosen = CHECKS
    if args.only:
        prefixes = [p.strip() for p in args.only.split(",") if p.strip()]
        chosen = [c for c in CHECKS if any(c[0] == p or c[0].startswith(p) for p in prefixes)]
        if not chosen:
            print("no check matches --only", args.only)
            return 2
    base = Path(tempfile.mkdtemp(prefix="hwp-verify-"))
    CTX.update(work=base, cwd=base / "cwd", live=args.live)
    CTX["cwd"].mkdir()
    CTX["fixture"] = build_fixture(base / "fixture_보고서.hwpx")
    results = []
    for cid, title, func in chosen:
        try:
            func()
            status, reason = "PASS", ""
        except Skip as exc:
            status, reason = "SKIP", str(exc)
        except Fail as exc:
            status, reason = "FAIL", str(exc)
        except Exception as exc:
            status, reason = "FAIL", f"{type(exc).__name__}: {exc}"
            if args.verbose:
                traceback.print_exc()
        results.append({"id": cid, "title": title, "status": status, "reason": reason})
        line = f"{status} {cid:7} {title}"
        if reason:
            line += f"\n       -> {reason[:400]}"
        print(line, flush=True)
    counts = {s: sum(r["status"] == s for r in results) for s in ("PASS", "FAIL", "SKIP")}
    print(f"\nSUMMARY pass={counts['PASS']} fail={counts['FAIL']} skip={counts['SKIP']} "
          f"total={len(results)}")
    if args.json:
        Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    if args.keep:
        print(f"fixtures kept in {base}")
    else:
        shutil.rmtree(base, ignore_errors=True)
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
