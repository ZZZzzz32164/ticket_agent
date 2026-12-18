# -*- coding: utf-8 -*-
"""MySQL 运行检查：版本、Alembic 版本、表清单、各表行数。

用法：
    DATABASE_URL="mysql+pymysql://ticket:ticket@127.0.0.1:3307/ticket_agent?charset=utf8mb4" \
        py -3.12 -m scripts.mysql_check --out verification/artifacts/mysql_check.json
"""
import argparse
import json
import pathlib

from sqlalchemy import text

from app.config import DB_URL
from app.db import engine


def collect() -> dict:
    out = {"dialect": engine.dialect.name, "dsn": DB_URL.split("@")[-1] if "@" in DB_URL else DB_URL}
    with engine.connect() as conn:
        out["version"] = conn.execute(text("SELECT VERSION()")).scalar()
        out["current_db"] = conn.execute(text("SELECT DATABASE()")).scalar()
        tables = [row[0] for row in conn.execute(text("SHOW TABLES"))]
        out["tables"] = tables
        counts = {}
        for table in tables:
            counts[table] = conn.execute(text("SELECT COUNT(*) FROM `%s`" % table)).scalar()
        out["row_counts"] = counts
        try:
            out["alembic_version"] = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
        except Exception:  # noqa: BLE001  未建迁移表时允许为空
            out["alembic_version"] = None
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="", help="输出 JSON 文件路径（UTF-8）")
    args = parser.parse_args()
    data = collect()
    text_out = json.dumps(data, ensure_ascii=False, indent=2)
    if args.out:
        path = pathlib.Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text_out + "\n", encoding="utf-8")
        print("wrote", path)
    print(text_out)


if __name__ == "__main__":
    main()
