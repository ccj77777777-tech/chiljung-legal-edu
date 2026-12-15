"""테스트용 가짜 데이터를 만든다. (실제 개인정보 없음)

만드는 것
  data/사원명부.xlsx                     가짜 직원 5,000명
  input/*.pdf                            가짜 서명지 PDF 3개 (인쇄된 명단 + 손서명 흉내)
  mock/<pdf이름>/p001.json ...           AI가 읽었다고 가정한 결과 (일부러 오독·애매한 서명 섞음)
  mock/ground_truth.csv                  실제로 서명한 사람 정답표 (정확도 측정용)

실행: python tools/make_sample_data.py
"""
import csv
import json
import random
import sys
from pathlib import Path

import pandas as pd
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
rng = random.Random(42)

SURNAMES = list("김이박최정강조윤장임한오서신권황안송류전홍고문양손배백허유남심노하곽성차주우구민진나지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용")
GIVEN = list("민서지현준우예도하윤수연영진성호재은경미정혜승원태동상희나라주아인유소채가다석한결빈규훈철범")
# 소속 = 본부 사업부 실
ORG = {
    "생산본부": {"당진사업부": ["제강실", "압연실", "설비보전실", "안전환경실"],
                "인천사업부": ["제강실", "압연실", "품질관리실"]},
    "경영지원본부": {"경영관리사업부": ["인사실", "재무실", "구매실"],
                  "IT사업부": ["IT기획실", "IT운영실"]},
    "영업본부": {"국내영업사업부": ["영업1실", "영업2실"], "해외영업사업부": ["수출실"]},
}
UNITS = [(b, d, s) for b, ds in ORG.items() for d, ss in ds.items() for s in ss]


def make_roster(n=5000):
    ids = rng.sample(range(1000000, 2999999), n)
    rows = []
    for i in ids:
        name = rng.choice(SURNAMES) + rng.choice(GIVEN) + rng.choice(GIVEN)
        b, d, s = rng.choice(UNITS)
        rows.append({"사번": str(i), "본부": b, "사업부": d, "실": s, "성명": name,
                     "직급": rng.choice(["사원", "대리", "과장", "차장", "부장"]),
                     "직책": rng.choice(["", "", "", "", "파트장", "실장"])})
    # 일부러 동명이인을 만든다
    for k in range(30):
        rows[k * 7 + 1]["성명"] = rows[k * 7]["성명"]
    return pd.DataFrame(rows)


def short_dept(p):
    """서명지에는 소속 중 '실' 이름만 인쇄돼 있다고 가정"""
    return p["실"]


def register_font():
    for p in [r"C:\Windows\Fonts\malgun.ttf", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"]:
        if Path(p).exists():
            pdfmetrics.registerFont(TTFont("KR", p))
            return "KR"
    sys.exit("한글 글꼴(malgun.ttf)을 찾지 못했습니다.")


def scribble(c, x, y, w, h):
    """서명처럼 보이는 낙서."""
    c.setLineWidth(1.1)
    c.setStrokeColorRGB(0.1, 0.1, 0.35)
    p = c.beginPath()
    px, py = x + rng.uniform(4, 12), y + rng.uniform(h * 0.3, h * 0.7)
    p.moveTo(px, py)
    for _ in range(rng.randint(3, 6)):
        nx = min(x + w - 4, px + rng.uniform(8, 25))
        p.curveTo(px + rng.uniform(-5, 10), y + rng.uniform(2, h - 2),
                  nx - rng.uniform(0, 8), y + rng.uniform(2, h - 2), nx, y + rng.uniform(4, h - 4))
        px = nx
    c.drawPath(p)
    c.setStrokeColorRGB(0, 0, 0)


def draw_sheet(c, font, course, date, people, signed_flags, page_no, total):
    W, H = A4
    c.setFont(font, 16)
    c.drawCentredString(W / 2, H - 60, "교육 참석자 서명부")
    c.setFont(font, 10.5)
    c.drawString(50, H - 95, f"교육명 : {course}")
    c.drawString(50, H - 113, f"교육일자 : {date}")
    c.drawRightString(W - 50, H - 113, f"{page_no} / {total} 쪽")
    cols = [("번호", 40), ("사번", 90), ("성명", 90), ("부서", 120), ("서명", 155)]
    x0, y = 50, H - 135
    rh = 30
    c.setFont(font, 10)
    x = x0
    for title, w in cols:
        c.rect(x, y - rh, w, rh)
        c.drawCentredString(x + w / 2, y - rh + 10, title)
        x += w
    for i in range(20):
        y -= rh
        x = x0
        vals = ["", "", "", "", ""]
        if i < len(people):
            p = people[i]
            vals = [str((page_no - 1) * 20 + i + 1), p["사번"], p["성명"], short_dept(p), ""]
        for (title, w), v in zip(cols, vals):
            c.rect(x, y - rh, w, rh)
            if v:
                c.drawCentredString(x + w / 2, y - rh + 10, v)
            x += w
        if i < len(people) and signed_flags[i]:
            scribble(c, x - cols[-1][1], y - rh, cols[-1][1], rh)
    c.showPage()


def mutate_id(eid):
    i = rng.randrange(len(eid))
    return eid[:i] + str((int(eid[i]) + rng.randint(1, 9)) % 10) + eid[i + 1:]


def main():
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "input").mkdir(exist_ok=True)
    mock_root = ROOT / "mock"
    mock_root.mkdir(exist_ok=True)

    roster = make_roster()
    roster.to_excel(ROOT / "data" / "사원명부.xlsx", index=False)
    people = roster.to_dict("records")
    print(f"사원명부: {len(people)}명")

    font = register_font()
    sessions = [
        ("2026-03-05_산업안전보건교육.pdf", "2026년 1분기 산업안전보건교육", "2026-03-05", 75, True),
        ("2026-04-12_개인정보보호교육.pdf", "개인정보보호 법정의무교육", "2026.04.12", 58, False),
        ("2026-06-20_직장내괴롭힘예방교육.pdf", "직장 내 괴롭힘 예방교육", "2026년 6월 20일", 44, False),
    ]
    truth = []
    for fname, course, date_txt, n, with_cover in sessions:
        iso = fname[:10]
        attendees = rng.sample(people, n)
        # 사원명부에 없는 사람(퇴직자 등) 한 명 끼워 넣기 → 검토대상으로 가야 정상
        attendees[3] = {"사번": "3999999", "성명": "명부없음", "실": "제강실"}
        signed = [rng.random() > 0.06 for _ in attendees]
        pages = [attendees[i:i + 20] for i in range(0, n, 20)]
        c = canvas.Canvas(str(ROOT / "input" / fname), pagesize=A4)
        stem = Path(fname).stem
        mdir = mock_root / stem
        mdir.mkdir(exist_ok=True)
        page_idx = 0
        if with_cover:
            c.setFont(font, 22)
            c.drawCentredString(A4[0] / 2, A4[1] / 2, course)
            c.showPage()
            page_idx += 1
            (mdir / f"p{page_idx:03d}.json").write_text(json.dumps(
                {"is_sign_sheet": False, "course_name": course, "training_date": None, "rows": []},
                ensure_ascii=False, indent=1), encoding="utf-8")
        for pi, chunk in enumerate(pages):
            flags = signed[pi * 20: pi * 20 + len(chunk)]
            draw_sheet(c, font, course, date_txt, chunk, flags, pi + 1, len(pages))
            page_idx += 1
            rows = []
            for k, (p, s) in enumerate(zip(chunk, flags)):
                if s and p["사번"] != "3999999":
                    truth.append({"사번": p["사번"], "교육명": course, "교육일자": iso})
                eid, name, conf, sg = p["사번"], p["성명"], "high", "yes" if s else "no"
                r = rng.random()
                if r < 0.04:                      # 사번 한 자리 오독
                    eid, conf = mutate_id(eid), "medium"
                elif r < 0.05:                    # 사번 판독 불가
                    eid, conf = None, "low"
                elif r < 0.06 and s:              # 서명이 흐릿함
                    sg = "unclear"
                rows.append({"row_no": pi * 20 + k + 1, "employee_id": eid, "name": name,
                             "department": short_dept(p), "signed": sg, "confidence": conf, "note": None})
            # 날짜는 페이지마다 인쇄돼 있지만, 한 페이지는 AI가 날짜를 못 읽은 상황을 흉내
            page_date = None if (pi == 1 and not with_cover) else date_txt
            (mdir / f"p{page_idx:03d}.json").write_text(json.dumps(
                {"is_sign_sheet": True, "course_name": course, "training_date": page_date, "rows": rows},
                ensure_ascii=False, indent=1), encoding="utf-8")
        c.save()
        print(f"서명지: {fname}  ({page_idx}쪽, 참석 {n}명, 서명 {sum(signed)}명)")

    with open(mock_root / "ground_truth.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["사번", "교육명", "교육일자"])
        w.writeheader()
        w.writerows(truth)
    print(f"정답표: mock/ground_truth.csv ({len(truth)}건)")


if __name__ == "__main__":
    main()
