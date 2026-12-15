"""결과 엑셀 작성: 교육이수현황.xlsx, 검토대상.xlsx"""
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from .matcher import CONFIRMED, REVIEW, UNSIGNED
from .normalize import normalize_id

HEADER_FILL = PatternFill("solid", fgColor="DDE7F3")
INPUT_FILL = PatternFill("solid", fgColor="FFF4CC")


def _style(ws, widths=None, freeze="A2"):
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = freeze
    ws.auto_filter.ref = ws.dimensions
    for i, col in enumerate(ws.iter_cols(min_row=1, max_row=min(ws.max_row, 200)), start=1):
        w = (widths or {}).get(ws.cell(1, i).value)
        if w is None:
            w = max(len(str(c.value or "")) for c in col) * 1.6 + 2
        ws.column_dimensions[get_column_letter(i)].width = min(max(w, 6), 50)


# ---------------------------------------------------------------- 검토대상
REVIEW_COLS = ["키", "파일", "페이지", "행", "교육일자", "교육명", "읽은사번", "읽은성명", "읽은부서",
               "서명", "사번신뢰도", "사유", "후보(사번 성명 부서)", "확정사번", "결정", "메모", "원본이미지"]


def load_decisions(path: Path):
    if not path.exists():
        return {}
    df = pd.read_excel(path, sheet_name="검토대상", dtype=str).fillna("")
    out = {}
    for r in df.to_dict("records"):
        if r.get("결정", "").strip():
            out[r["키"]] = {"결정": r["결정"].strip(), "확정사번": r.get("확정사번", "").strip(),
                           "교육일자": r.get("교육일자", "").strip(), "메모": r.get("메모", "")}
    return out


def write_review(records, path: Path, decisions, page_image_dir: Path):
    """검토가 필요한 행 + 이미 결정한 행을 함께 쓴다. 이미 적어 둔 결정은 그대로 유지된다."""
    rows = []
    for r in records:
        d = decisions.get(r.key)
        if r.status != REVIEW and not d:
            continue
        first = r.candidates[0].split(" ")[0] if len(r.candidates) == 1 else ""
        img = page_image_dir / Path(r.pdf).stem / f"p{r.page:03d}.png"
        rows.append({
            "키": r.key, "파일": r.pdf, "페이지": r.page, "행": r.row_no or r.row_index,
            "교육일자": (d or {}).get("교육일자") or r.date or "", "교육명": r.course,
            "읽은사번": r.raw_id or "", "읽은성명": r.raw_name or "", "읽은부서": r.raw_dept or "",
            "서명": {"yes": "있음", "no": "없음", "unclear": "불명확"}[r.signed], "사번신뢰도": r.confidence,
            "사유": r.reason if not d else f"(결정완료) {r.reason}",
            "후보(사번 성명 부서)": "\n".join(r.candidates),
            "확정사번": (d or {}).get("확정사번") or first, "결정": (d or {}).get("결정", ""),
            "메모": (d or {}).get("메모", ""), "원본이미지": str(img) if img.exists() else "",
        })
    df = pd.DataFrame(rows, columns=REVIEW_COLS)
    df.to_excel(path, sheet_name="검토대상", index=False)

    wb = load_workbook(path)
    ws = wb["검토대상"]
    dv = DataValidation(type="list", formula1='"이수,제외"', allow_blank=True)
    ws.add_data_validation(dv)
    col = {c.value: c.column for c in ws[1]}
    for row in range(2, ws.max_row + 1):
        dv.add(ws.cell(row, col["결정"]))
        for name in ("확정사번", "결정", "교육일자"):
            ws.cell(row, col[name]).fill = INPUT_FILL
        ws.cell(row, col["후보(사번 성명 부서)"]).alignment = Alignment(wrap_text=True, vertical="top")
        link = ws.cell(row, col["원본이미지"])
        if link.value:
            link.hyperlink = link.value
            link.value = "열기"
            link.font = Font(color="0563C1", underline="single")
    _style(ws, widths={"키": 10, "후보(사번 성명 부서)": 34, "사유": 30, "교육명": 24})
    ws.column_dimensions["A"].hidden = True
    guide = wb.create_sheet("사용법", 0)
    for line in [
        "검토 방법",
        "1. '검토대상' 시트에서 노란 칸만 채웁니다.",
        "2. 결정: 이수(교육 이수로 인정) / 제외(인정 안 함) 중 선택",
        "3. 확정사번: 이수일 때 해당 직원의 사번. 후보가 하나면 미리 채워져 있습니다.",
        "4. 교육일자가 비어 있으면 YYYY-MM-DD로 적어 주세요.",
        "5. '원본이미지'의 '열기'를 누르면 스캔 페이지를 볼 수 있습니다.",
        "6. 저장한 뒤 'python run.py process'를 다시 실행하면 결과에 반영됩니다.",
        "   (다시 실행해도 이미 적은 결정은 지워지지 않습니다.)",
    ]:
        guide.append([line])
    guide["A1"].font = Font(bold=True, size=13)
    guide.column_dimensions["A"].width = 90
    wb.save(path)
    return len(rows)


# ---------------------------------------------------------------- 교육이수현황
def write_report(records, roster, page_log, path: Path):
    cols = roster.cols
    confirmed = [r for r in records if r.status in CONFIRMED]

    def person(eid):
        p = roster.get(eid) or {}
        return p.get("name", ""), p.get("department", "")

    # 이수기록 (원본 데이터, 한 행 = 한 사람의 한 교육)
    hist = pd.DataFrame([{
        "사번": r.employee_id, "성명": person(r.employee_id)[0], "부서": person(r.employee_id)[1],
        "교육일자": r.date, "교육명": r.course, "확정방식": r.status, "비고": r.reason,
        "출처파일": r.pdf, "페이지": r.page, "행": r.row_no or r.row_index,
    } for r in confirmed], columns=["사번", "성명", "부서", "교육일자", "교육명", "확정방식", "비고",
                                   "출처파일", "페이지", "행"])
    hist = hist.sort_values(["교육일자", "교육명", "사번"], na_position="last")

    # 요약 (교육별)
    summ = []
    for (date, course), g in pd.DataFrame([{"d": r.date or "(미상)", "c": r.course, "s": r.status}
                                           for r in records]).groupby(["d", "c"]) if records else []:
        st = g["s"]
        summ.append({"교육일자": date, "교육명": course, "서명지 행수": len(g),
                     "이수확정": int(st.isin(CONFIRMED).sum()), "검토대기": int((st == REVIEW).sum()),
                     "미서명": int((st == UNSIGNED).sum()),
                     "기타(중복·제외)": int((~st.isin(CONFIRMED | {REVIEW, UNSIGNED})).sum())})
    summ = pd.DataFrame(summ, columns=["교육일자", "교육명", "서명지 행수", "이수확정", "검토대기", "미서명",
                                       "기타(중복·제외)"])

    # 사원별현황: 사원명부 + 교육(날짜) 열마다 ○
    base = roster.df.copy()
    id_col = cols["employee_id"]
    base["_eid"] = base[id_col].map(lambda v: normalize_id(v, **roster.id_cfg))
    sessions = sorted({(r.date or "(미상)", r.course) for r in confirmed})
    marks = {}
    for r in confirmed:
        marks.setdefault((r.date or "(미상)", r.course), set()).add(r.employee_id)
    for d, c in sessions:
        base[f"{d}\n{c}"] = base["_eid"].map(lambda e, s=marks[(d, c)]: "○" if e in s else "")
    base["이수 횟수"] = base["_eid"].map(lambda e: sum(e in s for s in marks.values()))
    base = base.drop(columns=["_eid"])

    unsigned = pd.DataFrame([{
        "교육일자": r.date, "교육명": r.course, "사번": r.employee_id or r.raw_id, "성명": r.raw_name,
        "부서": r.raw_dept, "출처파일": r.pdf, "페이지": r.page,
    } for r in records if r.status == UNSIGNED])

    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        summ.to_excel(xw, sheet_name="요약", index=False)
        hist.to_excel(xw, sheet_name="이수기록", index=False)
        base.to_excel(xw, sheet_name="사원별현황", index=False)
        unsigned.to_excel(xw, sheet_name="미서명", index=False)
        pd.DataFrame(page_log).to_excel(xw, sheet_name="처리로그", index=False)
    wb = load_workbook(path)
    for name in wb.sheetnames:
        _style(wb[name], widths={"교육명": 28})
    ws = wb["사원별현황"]
    n_base = len(roster.df.columns)
    for i in range(n_base + 1, n_base + len(sessions) + 1):
        ws.column_dimensions[get_column_letter(i)].width = 14
        for row in ws.iter_rows(min_row=2, min_col=i, max_col=i):
            row[0].alignment = Alignment(horizontal="center")
    ws.row_dimensions[1].height = 45
    ws.freeze_panes = ws.cell(2, 3)
    wb.save(path)
    return len(hist)

