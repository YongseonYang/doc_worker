import json
import re
import requests

DOCUMENT_TYPES = ['견적서', '계약서', '제안서', '인보이스', '발주서', '참고자료', '기타']


def extract_json_text(text: str) -> str:
    if not text:
        return ""

    cleaned = text.strip()

    # ```json ... ``` 제거
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    cleaned = cleaned.strip()

    # 혹시 앞뒤에 설명 문장이 붙은 경우 첫 { 부터 마지막 } 까지만 추출
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start:end + 1]

    return cleaned.strip()


class Classifier:
    def __init__(self, gateway_url: str, pat: str, model: str):
        self.gateway_url = gateway_url
        self.pat = pat
        self.model = model

    def classify(self, file_meta: dict, extracted: dict) -> dict:
        prompt = "\n".join([
            "당신은 구매/조달 문서 자동분류 시스템이다.",
            "입력된 파일명과 본문을 보고 문서유형과 업체명을 판별하라.",
            "",
            "[문서유형 후보]",
            "견적서, 계약서, 제안서, 인보이스, 발주서, 참고자료, 기타",
            "",
            "[문서유형 판별 기준]",
            "- 견적서: 견적서, quotation, quote, estimate, 공급가액, VAT, 합계금액, 단가, 수량, 금액",
            "- 계약서: 계약서, contract, agreement, 당사자, 계약기간, 서명, 날인",
            "- 제안서: 제안서, proposal, 제안 배경, 추진 계획, 기대 효과, 제안 내용",
            "- 인보이스: invoice, billing, 청구서, 세금계산서, amount due, billed to",
            "- 발주서: 발주서, purchase order, PO, 주문서, 발주 번호, 납기",
            "- 참고자료: 매뉴얼, 가이드, reference, spec, 안내문, 설명자료",
            "",
            "[업체명 판별 기준]",
            "- 문서 상단/하단의 회사명, 공급자명, 고객명, 거래처명을 우선 사용",
            "- 파일명에 업체명이 포함되어 있으면 참고",
            "- 확실하지 않으면 UNKNOWN",
            "- 억지 추론 금지",
            "",
            "[출력 규칙]",
            "- 반드시 JSON만 반환",
            "- 마크다운 코드블록 사용 금지",
            "- documentType은 후보 중 하나만 선택",
            "- companyName은 문자열 또는 UNKNOWN",
            "- confidence는 0~1 숫자",
            "- reasoning은 짧고 명확하게",
            "- evidence는 본문 단서 배열",
            "",
            f"[파일명] {file_meta.get('name', '')}",
            f"[확장자] {file_meta.get('extension', '')}",
            f"[파일크기] {file_meta.get('size', 0)}",
            f"[추출소스] {extracted.get('source', '')}",
            f"[추출품질] {extracted.get('quality', '')}",
            "",
            "[본문]",
            extracted.get("text", "")[:12000],
            "",
            '{"documentType":"견적서|계약서|제안서|인보이스|발주서|참고자료|기타","companyName":"문자열 또는 UNKNOWN","confidence":0.0,"reasoning":"짧은 근거","evidence":["근거1","근거2"]}'
        ])

        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "너는 사내 문서 자동분류 엔진이다. 지정된 JSON만 반환하라. 코드블록 사용 금지."},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.1
        }

        resp = requests.post(
            self.gateway_url,
            headers={
                "Authorization": f"Bearer {self.pat}",
                "Content-Type": "application/json",
            },
            json=body,
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")

        normalized_content = extract_json_text(content)

        try:
            parsed = json.loads(normalized_content)
        except Exception:
            parsed = {
                "documentType": "기타",
                "companyName": "UNKNOWN",
                "confidence": 0.0,
                "reasoning": "json-parse-failed",
                "evidence": [content[:300]],
            }

        doc_type = parsed.get("documentType", "기타")
        if doc_type not in DOCUMENT_TYPES:
            doc_type = "기타"

        company_name = (parsed.get("companyName") or "UNKNOWN").strip()
        confidence = float(parsed.get("confidence") or 0.0)
        reasoning = str(parsed.get("reasoning") or "").strip()
        evidence = parsed.get("evidence") or []
        if not isinstance(evidence, list):
            evidence = [str(evidence)]

        return {
            "documentType": doc_type,
            "companyName": company_name or "UNKNOWN",
            "confidence": confidence,
            "reason": " | ".join([
                "GATEWAY",
                f"confidence={confidence}",
                f"reasoning={reasoning}",
                f"evidence={'; '.join(map(str, evidence))}"
            ])
        }