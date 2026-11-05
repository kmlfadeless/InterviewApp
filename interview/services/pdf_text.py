import io
import logging

from pypdf import PdfReader

from interview.errors import CvAnalysisError

MAX_MB = 5  # also `server.maxUploadSize` in .streamlit/config.toml
MAX_BYTES = MAX_MB * 1024 * 1024
MAX_PAGES = 10  # a CV is a few pages; reading more only costs time and tokens
MAX_TEXT_CHARS = 30_000  # keeps the LLM prompt bounded

# pypdf logs a warning for every small defect of real-world PDFs; they are not our errors.
logging.getLogger("pypdf").setLevel(logging.ERROR)


def extract_pdf_text(data: bytes) -> str:
    """Plain text of the first pages of a PDF, whitespace-normalised and capped.

    Raises `CvAnalysisError` for files that aren't readable PDFs, are protected, or contain no text
    (e.g. a scanned image without a text layer — we don't do OCR).
    """
    if len(data) > MAX_BYTES:
        raise CvAnalysisError("error.cv_too_large", max_mb=MAX_MB)
    if b"%PDF-" not in data[:1024]:  # the header may follow some junk bytes, as readers allow
        raise CvAnalysisError("error.cv_not_pdf")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):  # many PDFs are "encrypted" with an empty password
            raise CvAnalysisError("error.cv_encrypted")
        pages = [page.extract_text() or "" for page in reader.pages[:MAX_PAGES]]
    except CvAnalysisError:
        raise
    except Exception as exc:  # noqa: BLE001 — pypdf raises many kinds of errors on broken files
        raise CvAnalysisError("error.cv_not_pdf") from exc

    lines = (" ".join(line.split()) for page in pages for line in page.splitlines())
    text = "\n".join(line for line in lines if line)
    if not text:
        raise CvAnalysisError("error.cv_no_text")
    return text[:MAX_TEXT_CHARS]
