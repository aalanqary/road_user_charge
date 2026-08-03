from __future__ import annotations

import argparse


def parse_period(value: str) -> tuple[int, int]:
    parts = value.strip().split("-")
    if len(parts) == 1:
        year = int(parts[0])
        return year, year
    if len(parts) == 2:
        return int(parts[0]), int(parts[1])
    raise argparse.ArgumentTypeError("Use YYYY or YYYY-YYYY.")


def period_years(period: str) -> list[int]:
    start_year, end_year = parse_period(period)
    if end_year < start_year:
        raise ValueError("End year must be greater than or equal to start year.")
    return list(range(start_year, end_year + 1))

