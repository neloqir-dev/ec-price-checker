"""架空のサンプル履歴(90日分)を作り、sample/ と docs/data/(公開画面)に置く。

使い方:
    PYTHONPATH=src python scripts/make_sample_data.py --end 2026-11-27
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import date, timedelta
from pathlib import Path

from price_checker import sample_source
from price_checker.history import Record, merge, write_history
from price_checker.main import collect, write_shops

ROOT = Path(__file__).resolve().parent.parent
DAYS = 90


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--end", required=True, help="最後の日付(YYYY-MM-DD)")
    args = parser.parse_args()

    end = date.fromisoformat(args.end)
    history: list[Record] = []
    for offset in range(DAYS - 1, -1, -1):
        day = (end - timedelta(days=offset)).isoformat()
        shops: dict[str, list[dict]] = {}
        records, _ = collect(sample_source.products(), "sample", day, history, shops=shops)
        history = merge(history, records)

    sample_dir = ROOT / "sample"
    write_history(sample_dir / "history.csv", history)
    (sample_dir / "meta.json").write_text(
        json.dumps(
            {
                "mode": "sample",
                "updated_at": f"{end.isoformat()}T06:00:00+09:00",
                "last_date": end.isoformat(),
                "ok": len(sample_source.CATALOG),
                "failed": [],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    (sample_dir / "shops.json").unlink(missing_ok=True)
    write_shops(sample_dir / "shops.json", end.isoformat(), shops)

    data_dir = ROOT / "docs" / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    for name in ("history.csv", "meta.json", "shops.json"):
        shutil.copyfile(sample_dir / name, data_dir / name)
    print(f"{len(history)}行のサンプル履歴を作成しました")


if __name__ == "__main__":
    main()
