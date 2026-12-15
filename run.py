"""교육 서명지 → 사원명부 이수기록 자동화

사용법
  python run.py extract [--mock]   input 폴더의 PDF를 페이지별로 읽어 추출 (결과는 캐시, 다시 실행하면 이어서)
  python run.py process            사원명부와 대조 → output/교육이수현황.xlsx, output/검토대상.xlsx
  python run.py all [--mock]       extract + process
  python run.py evaluate           (테스트용) mock/ground_truth.csv 와 비교해 정확도 출력
옵션
  --mock        Claude API 대신 mock 폴더의 가짜 추출 결과 사용
  --config 경로  다른 설정 파일 사용
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from edu.config import ROOT, load_config

for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8")
    except Exception:
        pass


def cache_dirs(cfg):
    base = cfg["output_dir"] / "cache"
    return base / "pages", base / "extract"


def cmd_extract(cfg, mock=False):
    from edu.extractor import ClaudeExtractor, MockExtractor
    from edu.pdf_pages import render_pages

    pdfs = sorted(cfg["input_dir"].glob("*.pdf"))
    if not pdfs:
        print(f"PDF가 없습니다: {cfg['input_dir']}")
        return
    pages_dir, ext_dir = cache_dirs(cfg)
    ex = cfg["extract"]
    extractor = MockExtractor(ROOT / "mock") if mock else ClaudeExtractor(ex["model"], ex["effort"])

    jobs = []
    for pdf in pdfs:
        for page_no, png in render_pages(pdf, pages_dir / pdf.stem, ex["dpi"]):
            out = ext_dir / pdf.stem / f"p{page_no:03d}.json"
            if not out.exists():
                jobs.append((pdf.name, page_no, png, out))
    print(f"PDF {len(pdfs)}개, 새로 읽을 페이지 {len(jobs)}쪽 ({'모의' if mock else ex['model']})")

    def work(job):
        name, page_no, png, out = job
        err_file = out.with_suffix(".error.txt")
        try:
            result = extractor.extract(png, name, page_no)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(result.model_dump_json(indent=1), encoding="utf-8")
            err_file.unlink(missing_ok=True)
            return name, page_no, None
        except Exception as e:  # 한 페이지 실패가 전체를 멈추지 않도록
            out.parent.mkdir(parents=True, exist_ok=True)
            err_file.write_text(f"{type(e).__name__}: {e}", encoding="utf-8")
            return name, page_no, e

    done = fail = 0
    with ThreadPoolExecutor(max_workers=1 if mock else ex["workers"]) as pool:
        for fut in as_completed([pool.submit(work, j) for j in jobs]):
            name, page_no, err = fut.result()
            done += 1
            if err:
                fail += 1
                print(f"  [실패] {name} p{page_no}: {err}")
            elif done % 10 == 0 or done == len(jobs):
                print(f"  {done}/{len(jobs)} 쪽 완료")
    print(f"추출 끝: 성공 {done - fail}, 실패 {fail} (실패한 페이지는 다시 실행하면 재시도)")


def load_extractions(cfg):
    from edu.schema import PageExtraction

    pages_dir, ext_dir = cache_dirs(cfg)
    items = []
    for pdf in sorted(cfg["input_dir"].glob("*.pdf")):
        pngs = sorted((pages_dir / pdf.stem).glob("p*.png"))
        for png in pngs:
            page_no = int(png.stem[1:])
            js = ext_dir / pdf.stem / f"p{page_no:03d}.json"
            er = js.with_suffix(".error.txt")
            if js.exists():
                items.append((pdf.name, page_no,
                              PageExtraction.model_validate_json(js.read_text(encoding="utf-8")), None))
            else:
                items.append((pdf.name, page_no, None,
                              er.read_text(encoding="utf-8") if er.exists() else "아직 추출 안 됨"))
    return items


def cmd_process(cfg):
    from edu.matcher import build_records, match_records, summarize
    from edu.report import load_decisions, write_report, write_review
    from edu.roster import load_roster

    roster = load_roster(cfg)
    print(f"사원명부: {len(roster)}명")
    extractions = load_extractions(cfg)
    if not extractions:
        print("추출 결과가 없습니다. 먼저 'python run.py extract'를 실행하세요.")
        return
    out = cfg["output_dir"]
    out.mkdir(parents=True, exist_ok=True)
    review_path = out / "검토대상.xlsx"
    report_path = out / "교육이수현황.xlsx"
    decisions = load_decisions(review_path)

    records, page_log = build_records(extractions, cfg)
    match_records(records, roster, cfg, decisions)
    n_review = write_review(records, review_path, decisions, cache_dirs(cfg)[0])
    n_hist = write_report(records, roster, page_log, report_path)

    print(f"서명지 {len(extractions)}쪽, 읽은 행 {len(records)}개")
    for k, v in sorted(summarize(records).items()):
        print(f"  {k}: {v}")
    print(f"이수기록 {n_hist}건 → {report_path}")
    print(f"검토대상 {n_review}건 → {review_path}")


def cmd_evaluate(cfg):
    import pandas as pd

    truth_path = ROOT / "mock" / "ground_truth.csv"
    report = cfg["output_dir"] / "교육이수현황.xlsx"
    truth = pd.read_csv(truth_path, dtype=str)
    got = pd.read_excel(report, sheet_name="이수기록", dtype=str)
    t = set(zip(truth["사번"], truth["교육일자"]))
    g = set(zip(got["사번"], got["교육일자"]))
    tp = len(t & g)
    print(f"정답 {len(t)}건 / 자동·검토 확정 {len(g)}건")
    print(f"  맞게 확정: {tp}")
    print(f"  잘못 확정(오류): {len(g - t)}  {sorted(g - t)[:5]}")
    print(f"  아직 확정 안 됨(검토 대기 등): {len(t - g)}")
    print(f"  정밀도 {tp / max(len(g), 1):.1%}, 재현율 {tp / max(len(t), 1):.1%}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["extract", "process", "all", "evaluate"])
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_config(a.config)
    if a.command in ("extract", "all"):
        cmd_extract(cfg, a.mock)
    if a.command in ("process", "all"):
        cmd_process(cfg)
    if a.command == "evaluate":
        cmd_evaluate(cfg)


if __name__ == "__main__":
    main()
