"""사번·이름·날짜 정규화."""
import re
import unicodedata

# 손글씨/스캔에서 숫자와 자주 헷갈리는 글자
_DIGIT_LOOKALIKE = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "I": "1", "l": "1", "|": "1",
                                  "i": "1", "Z": "2", "z": "2", "S": "5", "s": "5", "B": "8", "g": "9"})


def normalize_id(value, length=None, numeric_only=True):
    if value is None:
        return None
    s = unicodedata.normalize("NFKC", str(value)).strip()
    if s.lower() in ("", "nan", "none", "null"):
        return None
    if re.fullmatch(r"\d+\.0", s):  # 엑셀이 숫자로 저장한 사번
        s = s[:-2]
    if numeric_only:
        s = s.translate(_DIGIT_LOOKALIKE)
        s = re.sub(r"\D", "", s)
        if length and s and len(s) < length:
            s = s.zfill(length)  # 앞자리 0이 빠진 경우
    else:
        s = re.sub(r"[\s\-_.]", "", s).upper()
    return s or None


def normalize_name(value):
    if value is None:
        return ""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value)))


def name_similar(a, b):
    """같거나, 3글자 이상 이름에서 한 글자만 다르면 비슷한 이름으로 본다."""
    a, b = normalize_name(a), normalize_name(b)
    if not a or not b:
        return False
    if a == b:
        return True
    return len(a) == len(b) >= 3 and sum(x != y for x, y in zip(a, b)) == 1


_DEPT_SPLIT = re.compile(r"[\s/>,·|\\-]+")


def dept_match(sheet_dept, roster_dept):
    """서명지에 적힌 부서가 명부의 소속(본부 사업부 실)과 맞는지.
    서명지에는 보통 '실'이나 '사업부'만 적으므로, 서명지 쪽 단어가 모두 소속 안에 있으면 일치로 본다.
    예) '안전환경실' ↔ '생산본부 당진사업부 안전환경실' → 일치"""
    if not sheet_dept or not roster_dept:
        return False
    s = [t for t in _DEPT_SPLIT.split(unicodedata.normalize("NFKC", str(sheet_dept))) if t]
    r = [t for t in _DEPT_SPLIT.split(unicodedata.normalize("NFKC", str(roster_dept))) if t]
    if not s:
        return False
    if "".join(s) == "".join(r):
        return True
    return all(t in r for t in s)


def id_distance(a, b):
    """두 사번 사이의 편집 거리(삽입·삭제·치환). 2 이상이면 2로 자른다."""
    if a == b:
        return 0
    if abs(len(a) - len(b)) > 1:
        return 2
    if len(a) == len(b):
        d = sum(x != y for x, y in zip(a, b))
        if d == 1:
            return 1
        # 인접한 두 자리가 뒤바뀐 경우
        diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        if len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]:
            return 1
        return 2
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    for i in range(len(long_)):
        if long_[:i] + long_[i + 1:] == short:
            return 1
    return 2


def normalize_date(value):
    """'2026.04.12', '2026년 6월 20일', '26-03-05' 등을 'YYYY-MM-DD'로. 실패하면 None."""
    if not value:
        return None
    s = unicodedata.normalize("NFKC", str(value))
    m = re.search(r"(\d{4}|\d{2})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})", s)
    if not m:
        m = re.search(r"(20\d{2})(\d{2})(\d{2})", s)
    if not m:
        return None
    y, mo, d = m.groups()
    y = int(y) + (2000 if len(y) == 2 else 0)
    mo, d = int(mo), int(d)
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return None
    return f"{y:04d}-{mo:02d}-{d:02d}"
