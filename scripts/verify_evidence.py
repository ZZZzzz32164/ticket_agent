"""一键自检：把简历/README 里的关键数字与仓库产物对一遍，输出 PASS/FAIL 表。

用法：
    py -3.12 -m scripts.verify_evidence          # 静态检查（默认）
    py -3.12 -m scripts.verify_evidence --live   # 额外检查本地服务 /health 与 /api/stats
    py -3.12 -m scripts.verify_evidence --tests  # 额外真实跑一遍 pytest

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

# 简历/README 中对外承诺的基线数字
BASELINE = {
    "classification_accuracy": 0.8077,
    "classification_macro_f1": 0.7521,
    "reply_citation_valid_rate": 1.0,
    "auto_resolve_rate": 0.6,
    "adopt_rate": 0.6923,
    "tests_passed": 11,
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

    # 2) 评估产物与简历数字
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
            "分类准确率与简历一致（±0.05）",
            isinstance(acc, (int, float)) and abs(acc - BASELINE["classification_accuracy"]) <= 0.05,
            f"{ev.name}: accuracy={acc}（基线 {BASELINE['classification_accuracy']}）",
        )
        check(
            "分类宏 F1 与简历一致（±0.05）",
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
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    check(
        "compose 可一键起服务",
        "app:" in compose and "8000:8000" in compose and (ROOT / "Dockerfile").exists(),
        "docker-compose.yml 单服务 app + SQLite 卷 + Dockerfile",
    )
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    check("README 链接证据链", "docs/EVIDENCE.md" in readme, "README.md")

    pytest_txt = ROOT / "evidence" / "artifacts" / "pytest.txt"
    if pytest_txt.exists():
        raw = pytest_txt.read_bytes()
        content = ""
        for enc in ("utf-8", "utf-16", "gbk"):
            try:
                content = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        check("pytest 记录为 11 passed", "11 passed" in content, "evidence/artifacts/pytest.txt")

    # 4) 业务演示指标（种子数据，非线上）
    stats_file = ROOT / "evidence" / "artifacts" / "stats_overview.json"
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
            check("在线统计与证据一致", abs(stats.get("adopt_rate", 0) - 0.6923) < 1e-3,
                  f"adopt_rate={stats.get('adopt_rate')} auto={stats.get('auto_resolve_rate')}")
        except Exception as exc:  # noqa: BLE001
            check("本地服务可用（--live）", False, str(exc))

    if args.tests:
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT, capture_output=True, text=True)
        tail = (proc.stdout or "").strip().splitlines()[-1:] or ["(no output)"]
        check("pytest 实际运行", proc.returncode == 0 and "passed" in tail[0], tail[0][:160])

    print("| # | 检查项 | 结果 | 说明 |")
    print("|---|---|---|---|")
    for i, (name, ok, detail) in enumerate(RESULTS, 1):
        mark = "✅ PASS" if ok else "❌ FAIL"
        print(f"| {i} | {name} | {mark} | {detail.replace('|', '/')} |")
    failed = [r for r in RESULTS if not r[1]]
    print()
    print(f"共 {len(RESULTS)} 项，PASS {len(RESULTS) - len(failed)}，FAIL {len(failed)}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
