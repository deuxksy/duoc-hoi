"""약국 상품·페어·비교 view를 로컬 SQLite에서 D1로 옮긴다. wrangler 헬퍼는 decathlon/sync.py를 그대로 쓴다.

fx_rate는 건드리지 않는다 — D1 쪽 일별 이력이 그대로 살아 있어야 view의 환산이 맞는다.
"""

import argparse
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from duoc_hoi.decathlon import sync as decathlon
from duoc_hoi.pharmacy import scrape


def build_push_pharmacy_sql(conn: sqlite3.Connection, *, batch_size: int = decathlon.BATCH_SIZE) -> str:
    # id를 그대로 실어 D1에서도 같은 번호가 되게 한다. 페어의 kr_product_id·vn_product_id가 그 번호를 가리킨다.
    parts = [
        scrape.PHARMACY_PRODUCT_DDL.strip(),
        scrape.PHARMACY_PAIR_DDL.strip(),
        "DROP VIEW IF EXISTS pharmacy_compare;",
        "DELETE FROM pharmacy_pair;",
        "DELETE FROM pharmacy_product;",
    ]
    product_rows = conn.execute(f"SELECT id, {', '.join(scrape.PHARMACY_PRODUCT_COLUMNS)} FROM pharmacy_product ORDER BY id").fetchall()
    pair_rows = conn.execute(f"SELECT {', '.join(scrape.PAIR_COLUMNS)} FROM pharmacy_pair ORDER BY pair_id").fetchall()
    parts.extend(decathlon.batched_inserts("pharmacy_product", ["id", *scrape.PHARMACY_PRODUCT_COLUMNS], product_rows, batch_size))
    parts.extend(decathlon.batched_inserts("pharmacy_pair", scrape.PAIR_COLUMNS, pair_rows, batch_size))
    parts.append(scrape.PHARMACY_VIEW_DDL.strip())
    return "\n\n".join(parts) + "\n"


def push_pharmacy(
    db_path: Path = scrape.DB_PATH,
    *,
    dry_run: bool = False,
    database: str = decathlon.DATABASE_NAME,
    config: Path = decathlon.WRANGLER_CONFIG,
    run_cmd=subprocess.run,
) -> dict:
    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
        product_count = conn.execute("SELECT COUNT(*) FROM pharmacy_product").fetchone()[0]
        pair_count = conn.execute("SELECT COUNT(*) FROM pharmacy_pair").fetchone()[0]
        if product_count == 0 or pair_count == 0:
            raise RuntimeError(f"로컬 DB가 비어 있음: product={product_count}, pair={pair_count}")
        sql = build_push_pharmacy_sql(conn)

    with tempfile.NamedTemporaryFile(mode="w", suffix=".sql", encoding="utf-8", delete=True) as tmp:
        tmp.write(sql)
        tmp.flush()
        size = len(sql.encode("utf-8"))
        if dry_run:
            print(f"[dry-run] push-pharmacy 준비 완료: product={product_count}, pair={pair_count}, sql={size:,} bytes")
        else:
            decathlon.d1_execute_file(Path(tmp.name), database=database, config=config, run_cmd=run_cmd)
            print(f"push-pharmacy 완료: product={product_count}, pair={pair_count}, sql={size:,} bytes")
    return {"product": product_count, "pair": pair_count, "sql_bytes": size}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="로컬 약국 상품·페어·view를 Cloudflare D1에 반영 (fx_rate 보존)")
    sub = parser.add_subparsers(dest="command", required=True)
    push = sub.add_parser("push", help="로컬 pharmacy_product·pharmacy_pair·pharmacy_compare view를 D1에 반영")
    push.add_argument("--dry-run", action="store_true", help="실제 D1 반영 없이 SQL 생성과 건수만 확인")
    args = parser.parse_args(argv)
    push_pharmacy(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
