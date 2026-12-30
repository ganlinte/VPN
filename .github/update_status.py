"""Update GitHub project rows in README.md using the authenticated gh CLI."""
import calendar
import re
import subprocess
import unicodedata
from datetime import datetime, timedelta, timezone
from itertools import groupby
from pathlib import Path

BEIJING = timezone(timedelta(hours=8))

ROW = re.compile(
    r"^(\|[^|]+\|[^|]+\|[^|]*\(https://github\.com/([\w.-]+/[\w.-]+)/?\)[^|]*\|)"
    r"([^|\r\n]+)(?=\|[ \t]*\r?$)", re.MULTILINE
)


def months_ago(today, count):
    year, month = divmod(today.year * 12 + today.month - 1 - count, 12)
    day = min(today.day, calendar.monthrange(year, month + 1)[1])
    return today.replace(year=year, month=month + 1, day=day)


def status(last, today):
    for months, label in [(12, "一年未更新"), (6, "半年未更新"), (1, "更新放缓")]:
        if last <= months_ago(today, months):
            return label
    return "维护中"


def api(path, query):
    return subprocess.check_output(
        ["gh", "api", f"repos/{path}", "--jq", query], text=True, timeout=45
    ).strip()


def check(repo, today):
    archived = api(repo, ".archived")
    if archived == "true":
        return "停止维护"
    if archived != "false":
        raise ValueError("缺少归档信息")
    stamp = api(f"{repo}/commits?per_page=1", ".[0].commit.committer.date")
    last = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return status(last.astimezone(BEIJING).date(), today)


STATUS_ORDER = ["维护中", "更新放缓", "半年未更新", "一年未更新", "停止维护"]


def sort_key(line):
    name, author, _, label = (cell.strip() for cell in line.split("|")[1:5])
    rank = STATUS_ORDER.index(label) if label in STATUS_ORDER else len(STATUS_ORDER)
    return rank, name.casefold(), author.casefold()


def sort_tables(source):
    # Keep table headers, platform boundaries and original line endings in place.
    parts = re.split(r"(\r?\n)", source)
    rows = parts[::2]
    ordered = []
    for is_project, group in groupby(rows, key=lambda line: bool(ROW.match(line))):
        ordered.extend(sorted(group, key=sort_key) if is_project else group)
    parts[::2] = ordered
    return "".join(parts)


def update(source, today):
    results = {}
    for repo in sorted({m[2] for m in ROW.finditer(source)}):
        try:
            results[repo] = check(repo, today)
            print(repo, results[repo])
        except (subprocess.SubprocessError, ValueError) as error:
            print(f"::warning::{repo} 查询失败，保留原状态。{error}")
    if not results:
        raise RuntimeError("没有成功检查任何仓库")

    def replace(match):
        prefix, repo, old = match.groups()
        label = results.get(repo)
        if not label or label == old.strip():
            return match[0]
        width = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in old)
        return prefix + " " + label.center(width - 2 - len(label)) + " "

    return sort_tables(ROW.sub(replace, source))


if __name__ == "__main__":
    path = Path("README.md")
    source = path.read_bytes().decode()
    path.write_bytes(update(source, datetime.now(BEIJING).date()).encode())
