"""추출 에이전트: 서명지 페이지 이미지 → PageExtraction(JSON).

- ClaudeExtractor : Claude API(비전 + 구조화 출력)로 실제 이미지를 읽는다.
- MockExtractor   : 미리 만들어 둔 JSON을 돌려준다. API 키 없이 전체 흐름을 시험할 때 쓴다.
"""
import base64
import json
from pathlib import Path

from .schema import PageExtraction

PROMPT = """이 이미지는 회사 교육 참석자 서명지(출석부)를 스캔한 한 페이지입니다.
표의 내용을 한 행도 빠뜨리지 말고 그대로 옮겨 주세요.

규칙
- 사번은 보이는 글자 그대로 적습니다. 추측해서 고치지 마세요. 읽을 수 없으면 null.
- 성명, 부서도 보이는 그대로 적습니다.
- 서명란: 서명·날인·이름 등 손으로 쓴 흔적이 있으면 yes, 비어 있으면 no,
  얼룩·점·아주 짧은 선처럼 판단이 어려우면 unclear.
- 줄이 그어져 취소된 행, 덧쓴 사번 등은 note에 적고, 사번 confidence를 낮추세요.
- 사람 이름이 전혀 없는 빈 행은 넣지 않습니다.
- 교육명과 교육일자는 페이지 상단(머리글)에서 찾고, 날짜는 YYYY-MM-DD로 바꿔 적습니다.
- 서명지가 아닌 페이지(표지, 안내문, 빈 페이지)면 is_sign_sheet=false, rows는 빈 배열."""


class ExtractionError(Exception):
    pass


class ClaudeExtractor:
    def __init__(self, model="claude-opus-5-5", effort="medium"):
        import anthropic  # 모의 실행만 할 때는 설치돼 있지 않아도 되도록 여기서 불러온다

        self.anthropic = anthropic
        self.client = anthropic.Anthropic()  # ANTHROPIC_API_KEY 또는 `ant auth login` 자격 증명을 사용
        self.model = model
        self.effort = effort

    def extract(self, image_path: Path, pdf_name: str, page_no: int) -> PageExtraction:
        data = base64.standard_b64encode(image_path.read_bytes()).decode("utf-8")
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # 안전 분류기가 거절하면 서버가 다른 모델로 자동 재시도
            output_config={"effort": self.effort},
            output_format=PageExtraction,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}},
                    {"type": "text", "text": PROMPT},
                ],
            }],
        )
        if response.stop_reason == "refusal":
            raise ExtractionError(f"{pdf_name} p{page_no}: 모델이 처리를 거절함")
        if response.stop_reason == "max_tokens":
            raise ExtractionError(f"{pdf_name} p{page_no}: 출력이 잘림(max_tokens)")
        if response.parsed_output is None:
            raise ExtractionError(f"{pdf_name} p{page_no}: 구조화 결과 없음")
        return response.parsed_output


class MockExtractor:
    """mock/<pdf이름>/pNNN.json 을 읽어 돌려준다."""

    def __init__(self, mock_dir: Path):
        self.mock_dir = mock_dir

    def extract(self, image_path: Path, pdf_name: str, page_no: int) -> PageExtraction:
        f = self.mock_dir / Path(pdf_name).stem / f"p{page_no:03d}.json"
        if not f.exists():
            raise ExtractionError(f"모의 데이터 없음: {f}")
        return PageExtraction.model_validate(json.loads(f.read_text(encoding="utf-8")))
