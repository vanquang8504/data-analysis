"""Đọc lộ trình chuẩn do người gán trong file Excel (sheet PHIEU_nguoi_A)."""
from pathlib import Path

import openpyxl

ROUTE_COL = 9  # cột I: lộ trình người gán


def load_gold(xlsx: Path) -> dict[str, dict]:
    ws = openpyxl.load_workbook(xlsx, read_only=True, data_only=True).worksheets[0]
    gold, header_found = {}, False
    for row in ws.iter_rows(values_only=True):
        if not header_found:
            header_found = row and row[0] == "post_id"
            continue
        if row[0] is None:
            continue
        pid = str(row[0]).strip().removesuffix(".0")
        gold[pid] = {
            "tang": row[1],
            "url": row[7] if len(row) > 7 else None,
            "route": (str(row[ROUTE_COL - 1]).strip() if len(row) >= ROUTE_COL and row[ROUTE_COL - 1] else ""),
        }
    return gold
