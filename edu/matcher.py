"""매칭·검증: 추출된 행을 사원명부와 대조해 '자동확정 / 검토필요 / 미서명'으로 나눈다.

사번이 기본 키다. 판정 순서
 1. 사번이 명부에 있고 성명도 맞다           → 자동확정
 2. 사번이 명부에 없지만, 같은 이름의 직원 중
    사번이 한 자리만 다른 사람이 딱 한 명    → 자동확정(사번보정)
 3. 사번을 못 읽었지만 성명+부서가 한 명에게만 일치 → 자동확정(성명+부서)
 4. 그 밖(사번-성명 불일치, 후보 여러 명, 후보 없음) → 검토필요
 추가로 서명이 불명확하거나 퇴직자면 → 검토필요
"""
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
import re

from .normalize import dept_match, id_distance, name_similar, normalize_date, normalize_id, normalize_name

AUTO = "자동확정"
AUTO_FIXED = "자동확정(사번보정)"
AUTO_NAME = "자동확정(성명+부서)"
REVIEW = "검토필요"
UNSIGNED = "미서명"
REVIEWED = "검토확정"
EXCLUDED = "검토제외"
DUPLICATE = "중복"
CONFIRMED = {AUTO, AUTO_FIXED, AUTO_NAME, REVIEWED}


@dataclass
class Record:
    key: str                 # 파일|페이지|행 — 검토 결정과 연결하는 고유 키
    pdf: str
    page: int
    row_index: int
    row_no: int | None
    course: str | None
    date: str | None
    raw_id: str | None
    raw_name: str | None
    raw_dept: str | None
    signed: str
    confidence: str
    note: str | None
    status: str = REVIEW
    employee_id: str | None = None
    reason: str = ""
    candidates: list = field(default_factory=list)


def _fmt(p):
    return f"{p['employee_id']} {p['name']} {p['department']}".strip()


def resolve_person(rec: Record, roster, id_cfg):
    """(status, employee_id, reason, candidates)"""
    eid = normalize_id(rec.raw_id, **id_cfg)
    name = rec.raw_name

    if eid:
        person = roster.get(eid)
        if person:
            if name and not name_similar(name, person["name"]):
                same_name = roster.find_by_name(name)
                return (REVIEW, None, f"사번-성명 불일치(명부상 {person['name']})",
                        [person] + same_name)
            if not name and rec.confidence != "high":
                return REVIEW, None, "성명 판독불가 + 사번 신뢰도 낮음", [person]
            return AUTO, eid, "", []
        # 사번이 명부에 없음 → 같은 이름 중 한 자리 차이 찾기
        same_name = roster.find_by_name(name) if name else []
        close = [p for p in same_name if id_distance(eid, p["employee_id"]) <= 1]
        if len(close) == 1:
            return AUTO_FIXED, close[0]["employee_id"], f"사번 {eid}→{close[0]['employee_id']} 보정", []
        if close:
            return REVIEW, None, "명부에 없는 사번, 비슷한 후보 여러 명", close
        return REVIEW, None, "명부에 없는 사번", same_name

    # 사번을 읽지 못함 → 성명(+부서)
    if not name:
        return REVIEW, None, "사번·성명 모두 판독불가", []
    same_name = roster.find_by_name(name)
    if rec.raw_dept:
        same_dept = [p for p in same_name if dept_match(rec.raw_dept, p["department"])]
        if len(same_dept) == 1:
            return AUTO_NAME, same_dept[0]["employee_id"], "사번 판독불가, 성명+부서로 확인", []
    if not same_name:
        return REVIEW, None, "사번 판독불가, 같은 이름 없음", []
    return REVIEW, None, f"사번 판독불가, 같은 이름 {len(same_name)}명", same_name


def date_from_filename(pdf_name, pattern):
    m = re.search(pattern, pdf_name)
    return normalize_date("-".join(m.groups())) if m else None


def build_records(extractions, cfg):
    """extractions: [(pdf_name, page_no, PageExtraction|None, error|None)] (파일·페이지 순)
    페이지에 교육명/일자가 없으면 같은 파일의 앞 페이지 값을, 그것도 없으면 파일명을 쓴다."""
    records, page_log = [], []
    last = {}
    for pdf, page, ext, err in extractions:
        if err or ext is None:
            page_log.append({"파일": pdf, "페이지": page, "상태": "오류", "내용": err or ""})
            continue
        if not ext.is_sign_sheet:
            page_log.append({"파일": pdf, "페이지": page, "상태": "서명지 아님", "내용": ""})
            continue
        prev_course, prev_date = last.get(pdf, (None, None))
        course = (ext.course_name or "").strip() or prev_course or Path(pdf).stem
        date = (normalize_date(ext.training_date) or prev_date
                or date_from_filename(pdf, cfg["filename_date_pattern"]))
        last[pdf] = (course, date)
        for i, r in enumerate(ext.rows):
            records.append(Record(
                key=f"{pdf}|{page}|{i + 1}", pdf=pdf, page=page, row_index=i + 1, row_no=r.row_no,
                course=course, date=date, raw_id=r.employee_id, raw_name=r.name, raw_dept=r.department,
                signed=r.signed, confidence=r.confidence, note=r.note))
        page_log.append({"파일": pdf, "페이지": page, "상태": "처리", "내용": f"{len(ext.rows)}행",
                         "교육명": course, "교육일자": date or "(날짜 없음)"})
    return records, page_log


def match_records(records, roster, cfg, decisions=None):
    """decisions: {key: {"결정": "이수"/"제외", "확정사번": "..."}} — 사람이 검토한 결과"""
    id_cfg = cfg["employee_id"]
    decisions = decisions or {}
    for rec in records:
        status, eid, reason, cands = resolve_person(rec, roster, id_cfg)
        # 후보 중복 제거
        seen, uniq = set(), []
        for p in cands:
            if p["employee_id"] not in seen:
                seen.add(p["employee_id"])
                uniq.append(p)
        rec.candidates = [_fmt(p) for p in uniq[:5]]
        if rec.signed == "no":
            rec.status, rec.employee_id, rec.reason = UNSIGNED, eid, "서명란 비어 있음"
        else:
            rec.status, rec.employee_id, rec.reason = status, eid, reason
            if rec.status in CONFIRMED:
                if rec.signed == "unclear":
                    rec.status, rec.reason = REVIEW, "서명 불명확"
                    rec.candidates = [_fmt(roster.get(eid))]
                elif roster.get(eid)["inactive"]:
                    rec.status, rec.reason = REVIEW, "명부상 퇴직/휴직자"
                    rec.candidates = [_fmt(roster.get(eid))]
                elif not rec.date:
                    rec.status, rec.reason = REVIEW, "교육일자를 알 수 없음"
                    rec.candidates = [_fmt(roster.get(eid))]

        d = decisions.get(rec.key)
        if d and d.get("결정") in ("이수", "제외"):
            if d["결정"] == "제외":
                rec.status, rec.reason = EXCLUDED, "검토자가 제외"
            else:
                eid2 = normalize_id(d.get("확정사번"), **id_cfg)
                if eid2 and roster.get(eid2):
                    rec.status, rec.employee_id, rec.reason = REVIEWED, eid2, "검토자가 확정"
                    if d.get("교육일자"):
                        rec.date = normalize_date(d["교육일자"]) or rec.date
                else:
                    rec.status, rec.reason = REVIEW, f"검토 결정의 확정사번({d.get('확정사번')})이 명부에 없음"

    # 같은 사람이 같은 교육에 두 번 → 첫 건만 남긴다
    seen = set()
    for rec in records:
        if rec.status in CONFIRMED:
            k = (rec.employee_id, rec.course, rec.date)
            if k in seen:
                rec.status, rec.reason = DUPLICATE, "같은 교육 중복 서명"
            seen.add(k)
    return records


def summarize(records):
    return Counter(r.status for r in records)
