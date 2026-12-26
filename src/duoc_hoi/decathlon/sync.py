"""로컬 SQLite와 Cloudflare D1 간 테이블 단위 동기화. 실행: uv run python -m duoc_hoi.decathlon.sync <pull-fx|push-catalog> [--dry-run]"""

import argparse
import json
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from .scrape import (
    CATALOG_COLUMNS,
    CATALOG_DDL,
    COLUMNS,
    DB_PATH,
    FX_COLUMNS,
    FX_RATE_DDL,
    PRODUCT_DDL,
    PRODUCT_IMAGE_COLUMNS,
    PRODUCT_IMAGE_DDL,
    PRODUCT_REVIEW_COLUMNS,
    PRODUCT_REVIEW_DDL,
    SCHEMA,
    VIEWS_DDL,
)

DATABASE_NAME = "shopping-db"
WRANGLER_CONFIG = Path(__file__).resolve().parents[3] / "web" / "wrangler.toml"
BATCH_SIZE = 50


def sql_literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def batched_inserts(
    table: str,
    columns: list[str],
    rows: list[tuple],
    batch_size: int = BATCH_SIZE,
    *,
    or_ignore: bool = False,
) -> list[str]:
    if not rows:
        return []
    verb = "INSERT OR IGNORE" if or_ignore else "INSERT"
    col_list = ", ".join(columns)
    statements = []
    for start in range(0, len(rows), batch_size):
        chunk = rows[start : start + batch_size]
        values = ",\n".join("(" + ", ".join(sql_literal(v) for v in row) + ")" for row in chunk)
        statements.append(f"{verb} INTO {table} ({col_list}) VALUES\n{values};")
    return statements


def fx_rate_state(columns: list[str]) -> str:
    if not columns:
        return "missing"
    if "rate_date" in columns and "rates_json" in columns:
        return "current"
    return "legacy"


def build_push_sql(
    conn: sqlite3.Connection,
    *,
    fx_state: str = "current",
    batch_size: int = BATCH_SIZE,
) -> str:
    if fx_state not in {"current", "legacy", "missing"}:
        raise ValueError(f"Unknown fx_state: {fx_state}")

    parts = [PRODUCT_DDL.strip(), PRODUCT_IMAGE_DDL.strip(), PRODUCT_REVIEW_DDL.strip()]
    if fx_state == "legacy":
        parts.extend(
            [
                "DROP TABLE IF EXISTS fx_rate_old;",
                "ALTER TABLE fx_rate RENAME TO fx_rate_old;",
                FX_RATE_DDL.strip(),
                (
                    "INSERT OR IGNORE INTO fx_rate (rate_date, captured_at, rates_json) "
                    "SELECT substr(captured_at, 1, 10), captured_at, json_object('USD', 1.0, 'KRW', usd_krw, 'VND', usd_vnd) FROM fx_rate_old;"
                ),
                "DROP TABLE fx_rate_old;",
            ]
        )
    elif fx_state == "missing":
        parts.append(FX_RATE_DDL.strip())
        local_fx = conn.execute(f"SELECT {', '.join(FX_COLUMNS)} FROM fx_rate ORDER BY rate_date").fetchall()
        parts.extend(batched_inserts("fx_rate", FX_COLUMNS, local_fx, batch_size, or_ignore=True))

    parts.append("DROP TABLE IF EXISTS catalog;")
    parts.append(CATALOG_DDL.strip())
    parts.append(VIEWS_DDL.strip())
    parts.append("DELETE FROM product;")

    product_rows = conn.execute(f"SELECT {', '.join(COLUMNS)} FROM product ORDER BY country, model_id").fetchall()
    catalog_rows = conn.execute(f"SELECT {', '.join(CATALOG_COLUMNS)} FROM catalog ORDER BY model_id").fetchall()
    parts.extend(batched_inserts("product", COLUMNS, product_rows, batch_size))
    parts.extend(batched_inserts("catalog", CATALOG_COLUMNS, catalog_rows, batch_size))
    for table, columns in (("product_image", PRODUCT_IMAGE_COLUMNS), ("product_review", PRODUCT_REVIEW_COLUMNS)):
        parts.append(f"DELETE FROM {table};")
        if conn.execute("SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = ?", (table,)).fetchone():
            rows = conn.execute(f"SELECT {', '.join(columns)} FROM {table} ORDER BY country, model_id").fetchall()
            parts.extend(batched_inserts(table, columns, rows, batch_size))
    return "\n\n".join(parts) + "\n"


def merge_fx_rows(db_path: Path, rows: list[dict]) -> int:
    updates = ", ".join(f"{col} = excluded.{col}" for col in FX_COLUMNS[1:])
    sql = (
        f"INSERT INTO fx_rate ({', '.join(FX_COLUMNS)}) VALUES ({', '.join('?' * len(FX_COLUMNS))}) "
        f"ON CONFLICT(rate_date) DO UPDATE SET {updates}"
    )
    values = [[row.get(col) for col in FX_COLUMNS] for row in rows]
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)
        if values:
            conn.executemany(sql, values)
    return len(values)


def d1_query(
    sql: str,
    *,
    database: str = DATABASE_NAME,
    config: Path = WRANGLER_CONFIG,
    run_cmd=subprocess.run,
) -> list[dict]:
    cmd = ["wrangler", "d1", "execute", database, "--remote", "--config", str(config), "--json", "--command", sql]
    completed = run_cmd(cmd, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"wrangler d1 query failed ({completed.returncode}): {completed.stderr or completed.stdout}")
    payload = json.loads(completed.stdout)
    if not payload:
        return []
    return payload[0].get("results", [])


def d1_execute_file(
    sql_path: Path,
    *,
    database: str = DATABASE_NAME,
    config: Path = WRANGLER_CONFIG,
    run_cmd=subprocess.run,
) -> None:
    cmd = ["wrangler", "d1", "execute", database, "--remote", "--config", str(config), "--yes", "--file", str(sql_path)]
    completed = run_cmd(cmd, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"wrangler d1 file execute failed ({completed.returncode}): {completed.stderr or completed.stdout}")


def pull_fx(
    db_path: Path = DB_PATH,
    *,
    database: str = DATABASE_NAME,
    config: Path = WRANGLER_CONFIG,
    run_cmd=subprocess.run,
) -> int:
    rows = d1_query(
        f"SELECT {', '.join(FX_COLUMNS)} FROM fx_rate ORDER BY rate_date",
        database=database,
        config=config,
        run_cmd=run_cmd,
    )
    count = merge_fx_rows(db_path, rows)
    latest = rows[-1]["rate_date"] if rows else "없음"
    print(f"fx_rate 병합 완료: {count}건 (최신 날짜: {latest})")
    return count


def push_catalog(
    db_path: Path = DB_PATH,
    *,
    dry_run: bool = False,
    database: str = DATABASE_NAME,
    config: Path = WRANGLER_CONFIG,
    run_cmd=subprocess.run,
) -> dict:
    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
        product_count = conn.execute("SELECT COUNT(*) FROM product").fetchone()[0]
        catalog_count = conn.execute("SELECT COUNT(*) FROM catalog").fetchone()[0]
        if product_count == 0 or catalog_count == 0:
            raise RuntimeError(f"로컬 DB가 비어 있음: product={product_count}, catalog={catalog_count}")

        if dry_run:
            fx_state = "current"
        else:
            info = d1_query("PRAGMA table_info(fx_rate)", database=database, config=config, run_cmd=run_cmd)
            fx_state = fx_rate_state([row["name"] for row in info])

        sql = build_push_sql(conn, fx_state=fx_state)

    with tempfile.NamedTemporaryFile(mode="w", suffix=".sql", encoding="utf-8", delete=True) as tmp:
        tmp.write(sql)
        tmp.flush()
        size = len(sql.encode("utf-8"))
        if dry_run:
            print(f"[dry-run] push-catalog 준비 완료: product={product_count}, catalog={catalog_count}, fx_state={fx_state}, sql={size:,} bytes")
        else:
            d1_execute_file(Path(tmp.name), database=database, config=config, run_cmd=run_cmd)
            print(f"push-catalog 완료: product={product_count}, catalog={catalog_count}, fx_state={fx_state}, sql={size:,} bytes")
    return {"product": product_count, "catalog": catalog_count, "fx_state": fx_state, "sql_bytes": size}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="로컬 SQLite와 Cloudflare D1 간 테이블 단위 동기화")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("pull-fx", help="D1 fx_rate 이력을 로컬 SQLite로 병합")
    push = sub.add_parser("push-catalog", help="로컬 product·catalog·view를 D1에 반영 (fx_rate 보존)")
    push.add_argument("--dry-run", action="store_true", help="실제 D1 반영 없이 SQL 생성과 건수만 확인")
    args = parser.parse_args(argv)
    if args.command == "pull-fx":
        pull_fx()
    else:
        push_catalog(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
