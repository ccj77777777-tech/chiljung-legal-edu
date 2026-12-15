"""서명지 한 페이지에서 AI가 뽑아내는 데이터의 형식(스키마)."""
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class SignRow(BaseModel):
    row_no: Optional[int] = Field(None, description="표의 번호(순번) 칸. 없으면 null")
    employee_id: Optional[str] = Field(
        None, description="사번 칸에 적힌 그대로의 문자열. 읽을 수 없으면 null"
    )
    name: Optional[str] = Field(None, description="성명 칸의 이름. 읽을 수 없으면 null")
    department: Optional[str] = Field(None, description="부서/소속 칸. 없으면 null")
    signed: Literal["yes", "no", "unclear"] = Field(
        description="서명(또는 날인)란에 서명이 있으면 yes, 비어 있으면 no, 판단이 어려우면 unclear"
    )
    confidence: Literal["high", "medium", "low"] = Field(
        description="이 행의 사번을 정확히 읽었다는 확신 정도"
    )
    note: Optional[str] = Field(None, description="취소선, 덧쓴 글씨 등 특이사항")


class PageExtraction(BaseModel):
    is_sign_sheet: bool = Field(description="교육 서명지(출석부) 페이지이면 true, 표지·빈 페이지 등은 false")
    course_name: Optional[str] = Field(None, description="교육명/과정명")
    training_date: Optional[str] = Field(
        None, description="교육일자. YYYY-MM-DD 형식. 기간이면 시작일. 없으면 null"
    )
    rows: List[SignRow] = Field(default_factory=list, description="표의 모든 데이터 행(빈 행 제외)")
