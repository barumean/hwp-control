"""Read HWP 5.0 body text without Hangul — needs `olefile` (pip install olefile).

Run from any working directory:
    python hwp_text.py FILE.hwp [--out OUT.txt]

Sections are returned in numeric order (Section2 before Section10). Tabs stay
tab characters and each paragraph ends with a newline. Consecutive literal code
units are decoded together as UTF-16LE so supplementary characters (e.g. 𠮷
U+20BB7) survive a UTF-8 save. With --out, writes UTF-8 and re-reads it
to confirm the round-trip.

Adapted from jkf87/hwp-mcp (https://github.com/jkf87/hwp-mcp, MIT),
src/tools/hwp_reader.py. See NOTICE.md.
"""
import argparse
import struct
import zlib

import olefile

EXTENDED = {1, 2, 3, 11, 12, 14, 15, 16, 17, 18, 21, 22, 23}
INLINE = {4, 5, 6, 7, 8, 9, 19, 20}


def para_text(payload):
    out = []
    run_start = None
    offset = 0
    while offset + 2 <= len(payload):
        code = struct.unpack_from("<H", payload, offset)[0]
        if code >= 32:
            if run_start is None:
                run_start = offset
            offset += 2
            continue
        if run_start is not None:
            out.append(payload[run_start:offset].decode("utf-16-le"))
            run_start = None
        if code in EXTENDED or code in INLINE:
            if code == 9:
                out.append("\t")
            offset += 16
        elif code in (10, 13):
            out.append("\n")
            offset += 2
        elif code == 24:
            out.append("-")
            offset += 2
        elif code in (30, 31):
            out.append(" ")
            offset += 2
        else:
            offset += 2
    if run_start is not None:
        out.append(payload[run_start:].decode("utf-16-le"))
    return "".join(out)


def section_number(entry):
    return int(entry[1][len("Section"):])


def read_hwp_text(path):
    with olefile.OleFileIO(path) as ole:
        header = ole.openstream("FileHeader").read()
        if not header.startswith(b"HWP Document File"):
            raise ValueError("not an HWP 5.0 file")
        flags = struct.unpack_from("<I", header, 36)[0]
        if flags & 0x02:
            return [ole.openstream("PrvText").read().decode("utf-16-le")]
        entries = sorted((entry for entry in ole.listdir()
                          if entry[0] == "BodyText"), key=section_number)
        sections = []
        for entry in entries:
            raw = ole.openstream(entry).read()
            if flags & 0x01:
                raw = zlib.decompress(raw, -15)
            texts = []
            pos = 0
            while pos + 4 <= len(raw):
                record = struct.unpack_from("<I", raw, pos)[0]
                pos += 4
                tag = record & 0x3FF
                size = (record >> 20) & 0xFFF
                if size == 0xFFF:
                    size = struct.unpack_from("<I", raw, pos)[0]
                    pos += 4
                if tag == 67:
                    texts.append(para_text(raw[pos:pos + size]))
                pos += size
            sections.append("".join(texts))
        return sections


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file")
    ap.add_argument("--out", help="write joined text as UTF-8 and verify round-trip")
    args = ap.parse_args()
    sections = read_hwp_text(args.file)
    joined = "".join(sections)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(joined)
        with open(args.out, encoding="utf-8") as fh:
            if fh.read() != joined:
                raise SystemExit("UTF-8 round-trip mismatch")
        print(f"{len(sections)} sections -> {args.out} (UTF-8 round-trip OK)")
    else:
        print(f"{len(sections)} sections")
        for i, text in enumerate(sections):
            print(f"--- Section{i} ---")
            print(text)


if __name__ == "__main__":
    main()
