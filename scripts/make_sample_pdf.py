"""Generate minimal pure-Python 1-page synthetic PDF SOP matching tpc1_preclinical_sop.txt."""

from __future__ import annotations

from pathlib import Path


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_minimal_pdf(lines: list[str]) -> bytes:
    """Build a valid single-page PDF 1.4 using standard Helvetica Type1 font."""
    stream_lines = ["BT", "/F1 11 Tf", "50 760 Td", "16 TL"]
    for line in lines:
        stream_lines.append(f"({_escape_pdf_text(line)}) Tj T*")
    stream_lines.append("ET")
    stream_bytes = "\n".join(stream_lines).encode("latin-1", errors="replace")

    objs: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        f"5 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
        + stream_bytes
        + b"\nendstream\nendobj\n",
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(out)


def main() -> None:
    repo = Path(__file__).resolve().parent.parent
    src_txt = repo / "fixtures" / "sample_protocols" / "tpc1_preclinical_sop.txt"
    dst_pdf = repo / "fixtures" / "sample_protocols" / "tpc1_preclinical_sop.pdf"
    lines = [ln.strip() for ln in src_txt.read_text(encoding="utf-8").splitlines() if ln.strip()]
    dst_pdf.write_bytes(build_minimal_pdf(lines))
    print(f"Wrote {dst_pdf} ({dst_pdf.stat().st_size} bytes, 1 page)")


if __name__ == "__main__":
    main()
