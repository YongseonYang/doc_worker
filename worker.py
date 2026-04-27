import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

from classifier import Classifier
from repository import Repository
from file_extractor import extract_text

load_dotenv(dotenv_path=".env")

AUTO_CONFIDENCE = float(os.getenv("AUTO_CONFIDENCE", "0.65"))

PROCESSED_MAP = {
    "견적서": os.environ["PROCESSED_QUOTE_DIR"],
    "계약서": os.environ["PROCESSED_CONTRACT_DIR"],
    "제안서": os.environ["PROCESSED_PROPOSAL_DIR"],
    "인보이스": os.environ["PROCESSED_INVOICE_DIR"],
    "발주서": os.environ["PROCESSED_PO_DIR"],
    "참고자료": os.environ["PROCESSED_REFERENCE_DIR"],
    "기타": os.environ["PROCESSED_ETC_DIR"],
}

COMPANY_HINTS = {
    "kakao": "카카오",
    "카카오": "카카오",
    "naver": "네이버",
    "네이버": "네이버",
    "samsung": "삼성전자",
    "삼성": "삼성전자",
    "lg": "LG전자",
    "lotte": "롯데",
    "롯데": "롯데",
    "sk": "SK",
    "line": "LINE",
    "라인": "LINE",
    "daou": "다우데이타",
    "daoudata": "다우데이타",
    "다우": "다우데이타",
    "다우데이타": "다우데이타",
    "geniel": "제니엘맥",
    "제니엘": "제니엘맥",
    "제니엘맥": "제니엘맥",
}


def sanitize_filename(name: str) -> str:
    invalid = '\\/:*?"<>|'
    result = str(name or "").strip()
    for ch in invalid:
        result = result.replace(ch, "_")
    return result


def extract_year_month(text: str, filename: str) -> str:
    source = f"{text}\n{filename}"

    # 1) 2026년 4월 / 2026년04월
    m = re.search(r"(20\d{2})\s*년\s*(\d{1,2})\s*월", source)
    if m:
        year = m.group(1)
        month = m.group(2).zfill(2)
        return f"{year}{month}"

    # 2) 2026-04 / 2026.04 / 2026/04
    m = re.search(r"(20\d{2})[-./](\d{1,2})", source)
    if m:
        year = m.group(1)
        month = m.group(2).zfill(2)
        return f"{year}{month}"

    # 3) 202604 형태
    m = re.search(r"(20\d{2})(0[1-9]|1[0-2])", source)
    if m:
        return f"{m.group(1)}{m.group(2)}"

    # 4) 연도만 있으면 현재 월 사용
    m = re.search(r"(20\d{2})", source)
    if m:
        year = m.group(1)
        current_month = datetime.now().strftime("%m")
        return f"{year}{current_month}"

    # 5) fallback: 현재 연월
    return datetime.now().strftime("%Y%m")


def build_processed_filename(original_name: str, document_type: str, company_name: str, text: str = "") -> str:
    ext = Path(original_name).suffix
    yyyymm = extract_year_month(text, original_name)
    return f"{sanitize_filename(document_type)}_{sanitize_filename(company_name)}_{yyyymm}{ext}"


def build_review_filename(original_name: str, document_type: str, company_name: str, text: str = "") -> str:
    p = Path(original_name)
    yyyymm = extract_year_month(text, original_name)
    return f"[REVIEW]_{sanitize_filename(document_type)}_{sanitize_filename(company_name)}_{yyyymm}_{p.stem}{p.suffix}"


def infer_company_from_filename(filename: str) -> str:
    lower = filename.lower()
    for key, val in COMPANY_HINTS.items():
        if key.lower() in lower:
            return val
    return "UNKNOWN"


def infer_doc_type_from_filename(filename: str) -> str:
    lower = filename.lower()

    if any(x in lower for x in ["견적", "quotation", "quote", "estimate", "rfq", "가격표", "단가표"]):
        return "견적서"
    if any(x in lower for x in ["계약", "contract", "agreement", "mou"]):
        return "계약서"
    if any(x in lower for x in ["제안", "proposal"]):
        return "제안서"
    if any(x in lower for x in ["invoice", "인보이스", "청구서", "세금계산서"]):
        return "인보이스"
    if any(x in lower for x in ["발주", "purchase order", "po", "주문서"]):
        return "발주서"
    if any(x in lower for x in ["manual", "guide", "reference", "spec", "매뉴얼", "가이드", "참고"]):
        return "참고자료"

    return "기타"


def build_unique_target_path(target_dir: Path, desired_name: str) -> Path:
    target_path = target_dir / desired_name
    counter = 1

    while target_path.exists():
        stem = Path(desired_name).stem
        suffix = Path(desired_name).suffix
        target_path = target_dir / f"{stem}_{counter}{suffix}"
        counter += 1

    return target_path


def main():
    print("=== WORKER START ===")

    inbox_dir = Path(os.environ["INBOX_DIR"])
    review_dir = Path(os.environ["REVIEW_DIR"])
    error_dir = Path(os.environ["ERROR_DIR"])

    repo = Repository(os.getenv("SQLITE_DB_PATH", "./doc_worker.db"))
    classifier = Classifier(
        gateway_url=os.environ["GENAI_GATEWAY_URL"],
        pat=os.environ["GENAI_GATEWAY_PAT"],
        model=os.getenv("GENAI_GATEWAY_MODEL", "gpt-4o"),
    )

    files = [p for p in inbox_dir.iterdir() if p.is_file()]
    print("Inbox files:", len(files))

    for file_path in files:
        print(">>> LOOP START:", file_path.name)

        original_name = file_path.name
        key = str(file_path.resolve())

        if repo.is_processed(key):
            print("[SKIP] already processed:", original_name)
            continue

        print("[PROCESS]", original_name)

        try:
            extracted = extract_text(file_path)

            print("[DEBUG] source:", extracted.get("source"))
            print("[DEBUG] quality:", extracted.get("quality"))
            print("[DEBUG] text preview:", extracted.get("text", "")[:300])

            file_meta = {
                "name": file_path.name,
                "extension": file_path.suffix,
                "size": file_path.stat().st_size,
            }

            classified = classifier.classify(file_meta, extracted)

            document_type = classified["documentType"]
            company_name = classified["companyName"]
            confidence = classified["confidence"]
            reason = classified["reason"]

            # 회사명 fallback
            if company_name == "UNKNOWN":
                inferred_company = infer_company_from_filename(original_name)
                if inferred_company != "UNKNOWN":
                    company_name = inferred_company
                    reason += f" | filename_company_fallback={inferred_company}"

            # 문서유형 fallback
            if document_type == "기타":
                inferred_type = infer_doc_type_from_filename(original_name)
                if inferred_type != "기타":
                    document_type = inferred_type
                    confidence = max(confidence, 0.70)
                    reason += f" | filename_doctype_fallback={inferred_type}"

            print("[DEBUG] classified:", document_type, company_name, confidence)
            print("[DEBUG] reason:", reason)

            # 자동 처리 여부 판단
            if document_type != "기타" and company_name != "UNKNOWN" and confidence >= AUTO_CONFIDENCE:
                target_dir = Path(PROCESSED_MAP[document_type])
                new_name = build_processed_filename(
                    original_name,
                    document_type,
                    company_name,
                    extracted.get("text", "")
                )
                status = "AUTO_PROCESSED"
            else:
                target_dir = review_dir
                new_name = build_review_filename(
                    original_name,
                    document_type,
                    company_name,
                    extracted.get("text", "")
                )
                status = "REVIEW_REQUIRED"

            target_path = build_unique_target_path(target_dir, new_name)

            shutil.move(str(file_path), str(target_path))

            repo.save_result(
                file_path=key,
                original_name=original_name,
                new_name=target_path.name,
                document_type=document_type,
                company_name=company_name,
                confidence=confidence,
                status=status,
                reason=reason,
            )

            print("[DONE]", status, target_path.name)

        except Exception as e:
            print("[ERROR]", original_name, e)

            try:
                target_path = build_unique_target_path(error_dir, file_path.name)
                shutil.move(str(file_path), str(target_path))
                print("[ERROR_MOVE]", target_path.name)
            except Exception as move_error:
                print("[ERROR] failed to move to error dir:", move_error)

            repo.save_result(
                file_path=key,
                original_name=original_name,
                new_name="",
                document_type="",
                company_name="",
                confidence=0.0,
                status="ERROR",
                reason=str(e),
            )


if __name__ == "__main__":
    main()