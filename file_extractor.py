import io
from pathlib import Path
from pypdf import PdfReader
from docx import Document
from openpyxl import load_workbook


def extract_pdf_text(file_path: Path) -> str:
    try:
        reader = PdfReader(str(file_path))
        texts = []
        for page in reader.pages[:20]:
            texts.append(page.extract_text() or "")
        return "\n".join(texts).strip()
    except Exception:
        return ""


def extract_docx_text(file_path: Path) -> str:
    try:
        doc = Document(str(file_path))
        return "\n".join(p.text for p in doc.paragraphs if p.text).strip()
    except Exception:
        return ""


def extract_xlsx_text(file_path: Path) -> str:
    try:
        wb = load_workbook(str(file_path), read_only=True, data_only=True)
        chunks = []
        for sheet in wb.worksheets[:3]:
            chunks.append(f"[시트명] {sheet.title}")
            for row in list(sheet.iter_rows(values_only=True))[:30]:
                values = [str(v) for v in row if v is not None]
                if values:
                    chunks.append(" ".join(values))
        return "\n".join(chunks).strip()
    except Exception:
        return ""


def extract_text(file_path: Path) -> dict:
    suffix = file_path.suffix.lower()

    try:
        if suffix == ".pdf":
            text = extract_pdf_text(file_path)
            if text:
                return {"text": text[:12000], "source": "PDF_TEXT", "quality": "MEDIUM"}

        if suffix == ".docx":
            text = extract_docx_text(file_path)
            if text:
                return {"text": text[:12000], "source": "DOCX_TEXT", "quality": "MEDIUM"}

        if suffix in [".xlsx", ".xlsm", ".xls"]:
            text = extract_xlsx_text(file_path)
            if text:
                return {"text": text[:12000], "source": "XLSX_TEXT", "quality": "MEDIUM"}

        if suffix in [".txt", ".md", ".csv"]:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            return {"text": text[:12000], "source": "TEXT", "quality": "HIGH"}

    except Exception as e:
        return {"text": f"[추출오류] {e}", "source": "EXTRACT_ERROR", "quality": "LOW"}

    return {
        "text": f"[파일명] {file_path.name}\n[확장자] {file_path.suffix}\n본문 추출 실패",
        "source": "FALLBACK_METADATA_ONLY",
        "quality": "LOW"
    }