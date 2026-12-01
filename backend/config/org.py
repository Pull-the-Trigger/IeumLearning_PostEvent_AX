"""회사 조직 기준(부서·직무) 읽기. 값은 backend/config/org.json, 설명은 docs/org-standard.md."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ORG_PATH = Path(__file__).with_name("org.json")


@lru_cache(maxsize=1)
def load() -> dict:
    """org.json 전체."""
    with ORG_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def departments() -> list[dict]:
    """부서 목록(순서 유지): name, handles, merged_from."""
    return load()["departments"]


def department_names() -> list[str]:
    return [d["name"] for d in departments()]


def default_department() -> str:
    """후속 연락·문의의 기본 부서."""
    return load()["default_department"]


def current_department(name: str | None) -> str | None:
    """부서 이름 → 지금 부서 이름. 지금 이름이면 그대로, 예전 이름(merged_from)이면 새 이름, 모르면 None."""
    if not name:
        return None
    for d in departments():
        if name == d["name"] or name in d.get("merged_from", []):
            return d["name"]
    return None


def roles() -> list[dict]:
    """직무 목록(순서 유지): name, titles, important."""
    return load()["roles"]


def role_of(title: str | None) -> str | None:
    """직함 → 직무 이름. 앞뒤 공백만 정리하고 정확히 일치해야 함, 없으면 None."""
    if not title:
        return None
    t = title.strip()
    for r in roles():
        if t in r["titles"]:
            return r["name"]
    return None


def is_important(title: str | None) -> bool:
    """중요 검토 대상(경영진) 직함인지."""
    name = role_of(title)
    return any(r["name"] == name and r["important"] for r in roles()) if name else False
