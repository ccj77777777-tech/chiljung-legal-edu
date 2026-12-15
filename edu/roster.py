"""사원명부 불러오기. 엑셀(xlsx) 또는 CSV, 열 이름은 config.json에서 지정."""
from pathlib import Path

import pandas as pd

from .normalize import normalize_id, normalize_name


def _cell(rec, col):
    if not col:
        return ""
    v = rec.get(col)
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return str(v).strip()


class Roster:
    def __init__(self, df: pd.DataFrame, cols: dict, inactive_values, id_cfg: dict):
        self.df = df
        self.cols = cols
        self.id_cfg = id_cfg
        self.by_id = {}
        self.by_name = {}
        inactive = set(inactive_values or [])
        dept_cols = cols.get("department") or []
        if isinstance(dept_cols, str):
            dept_cols = [dept_cols]
        for rec in df.to_dict("records"):
            eid = normalize_id(rec.get(cols["employee_id"]), **id_cfg)
            if not eid:
                continue
            status = _cell(rec, cols.get("status"))
            person = {
                "employee_id": eid,
                "name": _cell(rec, cols["name"]),
                # 소속: 본부 → 사업부 → 실 순서. 여러 열이면 띄어쓰기로 이어 붙인다.
                "department": " ".join(v for v in (_cell(rec, c) for c in dept_cols) if v),
                "inactive": bool(status) and status in inactive,
            }
            self.by_id[eid] = person
            self.by_name.setdefault(normalize_name(person["name"]), []).append(person)

    def __len__(self):
        return len(self.by_id)

    def get(self, eid):
        return self.by_id.get(eid)

    def find_by_name(self, name):
        return list(self.by_name.get(normalize_name(name), []))


def load_roster(cfg) -> Roster:
    rc = cfg["roster"]
    path = Path(rc["path"])
    if not path.exists():
        raise FileNotFoundError(f"사원명부 파일이 없습니다: {path}")
    if path.suffix.lower() == ".csv":
        df = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
    else:
        df = pd.read_excel(path, sheet_name=rc.get("sheet") or 0, dtype=str)
    df.columns = [str(c).strip() for c in df.columns]
    cols = rc["columns"]
    dept = cols.get("department") or []
    wanted = [cols["employee_id"], cols["name"], cols.get("status")] + ([dept] if isinstance(dept, str) else dept)
    missing = [c for c in wanted if c and c not in df.columns]
    if missing:
        raise ValueError(f"사원명부에 열이 없습니다: {missing}. config.json의 roster.columns를 확인하세요. "
                         f"현재 열: {list(df.columns)}")
    return Roster(df, rc["columns"], rc.get("inactive_values"), cfg["employee_id"])
