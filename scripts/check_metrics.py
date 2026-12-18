"""核对脚本：把 README 里的关键数字与仓库产物对一遍，输出 PASS/FAIL 表。

用法：
    py -3.12 -m scripts.check_metrics          # 静态检查（默认）
    py -3.12 -m scripts.check_metrics --live   # 额外检查本地服务 /health 与 /api/stats
    py -3.12 -m scripts.check_metrics --tests  # 额外真实跑一遍 pytest

退出码：全部 PASS 时为 0，否则为 1。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = os.getenv("DEMO_BASE", "http://127.0.0.1:8000")

# 控制台默认编码可能是 GBK，中文输出统一走 UTF-8
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

# README / 文档中记录的基线数字
BASELINE = {
    "classification_accuracy": 0.8077,
    "classification_macro_f1": 0.7521,
    "reply_citation_valid_rate": 1.0,
    "auto_resolve_rate": 0.6,
    "adopt_rate": 0.6923,
    "tests_passed": 20,
    "endpoints": 19,
    "tables": 8,
}

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str) -> None:
    RESULTS.append((name, ok, detail))


def latest_eval() -> Path | None:
    files = sorted(glob.glob(str(ROOT / "eval" / "results" / "eval_*.json")))
    return Path(files[-1]) if files else None


def count_endpoints() -> int:
    pattern = re.compile(r"^@router\.(get|post|patch|put|delete)\(", re.M)
    total = 0
    for py in (ROOT / "app" / "routers").glob("*.py"):
        total += len(pattern.findall(py.read_text(encoding="utf-8")))
    return total


def count_tables() -> int:
    text = (ROOT / "app" / "models.py").read_text(encoding="utf-8")
    return len(re.findall(r'__tablename__\s*=\s*"', text))


def http_json(path: str) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="检查本地运行中的服务")
    ap.add_argument("--tests", action="store_true", help="真实运行 pytest")
    args = ap.parse_args()

    # 1) 代码规模：接口与数据表
    endpoints = count_endpoints()
    check("REST 接口数 = 19", endpoints == BASELINE["endpoints"], f"实际 {endpoints}（app/routers/*.py 装饰器计数）")
    tables = count_tables()
    check("数据表数 = 8", tables == BASELINE["tables"], f"实际 {tables}（app/models.py __tablename__ 计数）")

    # 2) 评估产物与基线数字
    ev = latest_eval()
    if not ev:
        check("存在评估结果 JSON", False, "eval/results/eval_*.json 缺失，请先运行 scripts.eval")
    else:
        data = json.loads(ev.read_text(encoding="utf-8"))
        cls = data.get("classification", {})
        rep = data.get("reply", {})
        acc = cls.get("accuracy")
        f1 = cls.get("macro_f1")
        cite = rep.get("citation_valid_rate")
        check(
            "分类准确率与基线一致（±0.05）",
            isinstance(acc, (int, float)) and abs(acc - BASELINE["classification_accuracy"]) <= 0.05,
            f"{ev.name}: accuracy={acc}（基线 {BASELINE['classification_accuracy']}）",
        )
        check(
            "分类宏 F1 与基线一致（±0.05）",
            isinstance(f1, (int, float)) and abs(f1 - BASELINE["classification_macro_f1"]) <= 0.05,
            f"{ev.name}: macro_f1={f1}（基线 {BASELINE['classification_macro_f1']}）",
        )
        check(
            "引用合法率 ≥ 95%",
            isinstance(cite, (int, float)) and cite >= 0.95,
            f"{ev.name}: citation_valid_rate={cite}，样本 n={rep.get('n')}",
        )
        check("评估 JSON 含混淆矩阵/错误清单", "confusion" in cls and "errors" in cls,
              f"confusion 键 {len(cls.get('confusion', {}))} 个；errors {len(cls.get('errors', []))} 条")

    # 3) 静态产物
    for shot in ["shot_login.png", "shot_board.png", "shot_detail.png", "shot_report.png"]:
        p = ROOT / "docs" / shot
        check(f"截图 {shot} 存在", p.exists() and p.stat().st_size > 20_000,
              f"{p.relative_to(ROOT)} {p.stat().st_size // 1024}KB" if p.exists() else "缺失")
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    check("CI 含 pytest 与镜像构建", "pytest tests -q" in workflow and "docker build" in workflow, ".github/workflows/ci.yml")
    check("CI docker job 含 compose 起栈验证",
          "docker compose up -d --build" in workflow and "scripts.mysql_check" in workflow, ".github/workflows/ci.yml")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    check(
        "compose 编排 app + MySQL（db 服务 + 自动迁移）",
        "db:" in compose and "mysql:8.0" in compose and "alembic upgrade head" in compose and "8000:8000" in compose,
        "docker-compose.yml：db(mysql:8.0) + app(alembic upgrade head → uvicorn)",
    )
    check(
        "compose 端口避冲突且强制 JWT_SECRET",
        "3308:3306" in compose and "JWT_SECRET:?" in compose,
        "docker-compose.yml：db 映射宿主 3308；JWT_SECRET 未设置时 compose 直接报错",
    )
    check(
        "Alembic 迁移可用（ini + versions）",
        (ROOT / "alembic.ini").exists() and bool(list((ROOT / "migrations" / "versions").glob("*.py"))),
        "alembic.ini + migrations/versions/*.py",
    )
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    check("依赖含 pymysql / alembic / cryptography", all(k in req.lower() for k in ("pymysql", "alembic", "cryptography")),
          "requirements.txt")
    deps = [line.strip() for line in req.splitlines() if line.strip() and not line.strip().startswith("#")]
    check(
        "requirements 依赖版本全部锁定（==）",
        bool(deps) and all("==" in line for line in deps) and not any(">=" in line for line in deps),
        f"{len(deps)} 个直接依赖全部 == 锁定",
    )
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    check("README 链接验证文档", "docs/VERIFICATION.md" in readme, "README.md")
    config_py = (ROOT / "app" / "config.py").read_text(encoding="utf-8")
    main_py = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    check(
        "安全默认值：JWT 启动校验 + CORS 白名单",
        "CORS_ORIGINS" in config_py
        and 'allow_origins=["*"]' not in main_py
        and "dev-secret-please-change" not in config_py
        and "JWT_SECRET 长度不足" in config_py,
        "config.py：JWT_SECRET 为空生成临时随机密钥、<32 字节启动报错；main.py 使用 CORS_ORIGINS 白名单",
    )

    pytest_txt = ROOT / "verification" / "artifacts" / "pytest.txt"
    if pytest_txt.exists():
        raw = pytest_txt.read_bytes()
        content = ""
        for enc in ("utf-8", "utf-16", "gbk"):
            try:
                content = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        expected = f"{BASELINE['tests_passed']} passed"
        check("pytest 记录为 20 passed", expected in content, "verification/artifacts/pytest.txt")

    # 3.1) MySQL 双跑检查
    mysql_check = ROOT / "verification" / "artifacts" / "mysql_check.json"
    if mysql_check.exists():
        mc = json.loads(mysql_check.read_text(encoding="utf-8"))
        rows = mc.get("row_counts", {})
        check(
            "MySQL 实例与迁移已实测",
            str(mc.get("version", "")).startswith("8.")
            and "alembic_version" in mc.get("tables", [])
            and rows.get("users") == 5
            and rows.get("tickets") == 26,
            f"MySQL {mc.get('version')} 库 {mc.get('current_db')} 表 {len(mc.get('tables', []))} Alembic {mc.get('alembic_version')}",
        )
    health_mysql = ROOT / "verification" / "artifacts" / "health_mysql.json"
    if health_mysql.exists():
        hm = json.loads(health_mysql.read_text(encoding="utf-8"))
        check("/health 在 MySQL 上返回 db=mysql", hm.get("db") == "mysql" and hm.get("db_ok") is True,
              json.dumps(hm, ensure_ascii=False))
    pytest_mysql = ROOT / "verification" / "artifacts" / "pytest_mysql.txt"
    if pytest_mysql.exists():
        check("MySQL 上 pytest 20 passed", "20 passed" in pytest_mysql.read_text(encoding="utf-8"),
              "verification/artifacts/pytest_mysql.txt")
    alembic_txt = ROOT / "verification" / "artifacts" / "alembic_mysql.txt"
    if alembic_txt.exists():
        text = alembic_txt.read_text(encoding="utf-8", errors="replace")
        check("alembic current=head 且 check 无漂移",
              "e5475ec4e04c (head)" in text and "No new upgrade operations detected" in text,
              "verification/artifacts/alembic_mysql.txt")

    # 4) 业务演示指标（种子数据，非线上）
    stats_file = ROOT / "verification" / "artifacts" / "stats_overview.json"
    if stats_file.exists():
        stats = json.loads(stats_file.read_text(encoding="utf-8"))["stats_overview"]
        check("自动解决率 = 60%", abs(stats.get("auto_resolve_rate", 0) - 0.6) < 1e-6,
              f"auto_resolve_rate={stats.get('auto_resolve_rate')}（seed 演示数据）")
        check("AI 采纳率 = 69.2%（9/13）", abs(stats.get("adopt_rate", 0) - 0.6923) < 1e-3,
              f"adopt_rate={stats.get('adopt_rate')}（{stats.get('adopt_count')}/{stats.get('suggest_count')}）")

    # 5) Git 与仓库信息
    try:
        commit = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
        branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip()
        check("当前分支 main 且有提交", branch == "main" and len(commit) >= 7, f"branch={branch} commit={commit}")
    except Exception as exc:  # noqa: BLE001
        check("git 信息可读", False, str(exc))

    # 6) 可选：在线检查
    if args.live:
        try:
            health = http_json("/health")
            check("本地服务 /health 正常", health.get("status") == "ok", json.dumps(health, ensure_ascii=False))
            check("在线数据库类型可识别", health.get("db") in ("sqlite", "mysql"),
                  f"db={health.get('db')} db_ok={health.get('db_ok')}")
            with urllib.request.urlopen(
                urllib.request.Request(
                    BASE + "/api/auth/login",
                    data=json.dumps({"username": "zhuguan", "password": "123456"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                ),
                timeout=10,
            ) as resp:
                token = json.loads(resp.read().decode("utf-8"))["token"]
            req = urllib.request.Request(BASE + "/api/stats/overview", headers={"Authorization": "Bearer " + token})
            with urllib.request.urlopen(req, timeout=10) as resp:
                stats = json.loads(resp.read().decode("utf-8"))
            check("在线统计与证据一致（容差）",
                  stats.get("total") == 26
                  and abs(stats.get("auto_resolve_rate", 0) - 0.6) < 1e-6
                  and 0.60 <= stats.get("adopt_rate", 0) <= 0.72,
                  f"total={stats.get('total')} auto={stats.get('auto_resolve_rate')} adopt={stats.get('adopt_rate')}")
        except Exception as exc:  # noqa: BLE001
            check("本地服务可用（--live）", False, str(exc))

    if args.tests:
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT, capture_output=True, text=True)
        tail = (proc.stdout or "").strip().splitlines()[-1:] or ["(no output)"]
        check("pytest 实际运行", proc.returncode == 0 and "passed" in tail[0], tail[0][:160])

    print("| # | 检查项 | 结果 | 说明 |")
    print("|---|---|---|---|")
    for i, (name, ok, detail) in enumerate(RESULTS, 1):
        mark = "PASS" if ok else "FAIL"
        print(f"| {i} | {name} | {mark} | {detail.replace('|', '/')} |")
    failed = [r for r in RESULTS if not r[1]]
    print()
    print(f"共 {len(RESULTS)} 项，PASS {len(RESULTS) - len(failed)}，FAIL {len(failed)}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
