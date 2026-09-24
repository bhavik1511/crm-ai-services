import os
import base64
from typing import Optional, List, Dict, Any, Tuple

# Default maximum combined image size: 10MB (10 * 1024 * 1024 = 10,485,760 bytes)
MAX_TOTAL_IMAGE_SIZE_BYTES = int(os.getenv("MAX_TOTAL_IMAGE_SIZE_BYTES", str(10 * 1024 * 1024)))

# Default maximum email thread text limit in characters
MAX_EMAIL_TEXT_CHARS = int(os.getenv("MAX_EMAIL_TEXT_CHARS", "100000"))

# Default maximum attachment count
MAX_ATTACHMENT_COUNT = int(os.getenv("MAX_ATTACHMENT_COUNT", "20"))

IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tiff', '.svg')


# ─── Structured Exception Hierarchy ──────────────────────────────────────────

class AIServiceException(Exception):
    """Base class for structured AI service exceptions."""
    def __init__(self, message: str, error_code: str = "AI_SERVICE_ERROR", status_code: int = 500, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.details = details or {}

    def to_dict(self) -> Dict[str, Any]:
        result = {
            "success": False,
            "error": self.error_code,
            "message": self.message,
            "detail": self.message  # Provides string fallback for legacy UI toasts
        }
        if self.details:
            result["details"] = self.details
        return result


class ImagePayloadTooLargeException(AIServiceException):
    def __init__(self, message: str = "The combined image size must be 10MB or smaller.", details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, error_code="IMAGE_PAYLOAD_TOO_LARGE", status_code=400, details=details)


class RequestEntityTooLargeException(AIServiceException):
    def __init__(self, message: str = "The request payload exceeds the server limit (50MB).", details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, error_code="REQUEST_ENTITY_TOO_LARGE", status_code=413, details=details)


class AITimeoutException(AIServiceException):
    def __init__(self, message: str = "The mail is too large to process. Please try again with a different mail.", details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, error_code="AI_TIMEOUT", status_code=504, details=details)



class AIProviderException(AIServiceException):
    def __init__(self, message: str = "The AI provider encountered an error while processing the request.", details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, error_code="AI_PROVIDER_ERROR", status_code=502, details=details)


class UnicodeProcessingException(AIServiceException):
    def __init__(self, message: str = "The input contains invalid or unsupported character encodings.", details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, error_code="UNICODE_PROCESSING_ERROR", status_code=400, details=details)


class ThreadTooLargeException(AIServiceException):
    def __init__(self, message: str = "The email thread is too large to process. Please forward only the relevant message.", details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, error_code="THREAD_TOO_LARGE", status_code=400, details=details)


# ─── Image Size & Attachment Validation ──────────────────────────────────────

def get_decoded_image_size(content: Any) -> int:
    """
    Computes exact binary byte size of a base64 encoded string or raw bytes.
    Accounts for base64 padding '=' characters accurately without memory overhead.
    """
    if not content:
        return 0
    if isinstance(content, (bytes, bytearray)):
        return len(content)
    if not isinstance(content, str):
        return 0
    s = content.strip()
    if not s:
        return 0
    # Strip data URI prefix if present (e.g. "data:image/jpeg;base64,")
    if "," in s and s.startswith("data:"):
        s = s.split(",", 1)[1].strip()
    
    # Calculate decoded binary length
    padding = 0
    if s.endswith("=="):
        padding = 2
    elif s.endswith("="):
        padding = 1
    raw_len = len(s)
    if raw_len == 0:
        return 0
    return max(0, (raw_len * 3) // 4 - padding)


def is_image_attachment(att: Dict[str, Any]) -> bool:
    """Checks whether an attachment is an image based on contentType, name, or metadata."""
    if not isinstance(att, dict):
        return False
    ct = (att.get("contentType") or "").lower().strip()
    name = (att.get("name") or "").lower().strip()
    if "image" in ct:
        return True
    if any(name.endswith(ext) for ext in IMAGE_EXTENSIONS):
        return True
    if att.get("is_image") is True or str(att.get("type", "")).lower() == "image":
        return True
    return False


def validate_image_payload_size(
    attachments: Optional[List[Dict[str, Any]]],
    max_bytes: Optional[int] = None
) -> Tuple[int, int]:
    """
    Validates that the TOTAL COMBINED size of all images in the attachments
    does not exceed max_bytes (default: MAX_TOTAL_IMAGE_SIZE_BYTES = 10MB).
    
    Non-image attachments (PDFs, DOCX, XLSX, etc.) are NOT counted towards this limit.
    
    Returns:
        tuple (total_image_bytes, image_count)
    Raises:
        ImagePayloadTooLargeException if total_image_bytes > max_bytes
    """
    if max_bytes is None:
        max_bytes = int(os.getenv("MAX_TOTAL_IMAGE_SIZE_BYTES", str(10 * 1024 * 1024)))
        
    if not attachments:
        return 0, 0
        
    total_image_bytes = 0
    image_count = 0
    
    for att in attachments:
        if not isinstance(att, dict):
            continue
        if is_image_attachment(att):
            content = att.get("contentBytes") or att.get("content") or att.get("base64") or ""
            size = get_decoded_image_size(content)
            total_image_bytes += size
            image_count += 1
            
    if total_image_bytes > max_bytes:
        raise ImagePayloadTooLargeException(
            "The combined image size must be 10MB or smaller.",
            details={
                "total_image_size_bytes": total_image_bytes,
                "max_allowed_bytes": max_bytes,
                "total_image_size_mb": round(total_image_bytes / (1024 * 1024), 2),
                "max_allowed_mb": round(max_bytes / (1024 * 1024), 2),
                "image_count": image_count
            }
        )
        
    return total_image_bytes, image_count


def validate_email_thread_limits(
    email_text: Optional[str] = "",
    attachments: Optional[List[Dict[str, Any]]] = None
) -> None:
    """
    Validates that the raw email text character count and attachment count do not
    exceed configured limits.
    """
    max_chars = int(os.getenv("MAX_EMAIL_TEXT_CHARS", "100000"))
    max_att_count = int(os.getenv("MAX_ATTACHMENT_COUNT", "20"))
    
    if email_text and len(email_text) > max_chars:
        raise ThreadTooLargeException(
            f"The email thread text exceeds the maximum limit of {max_chars:,} characters. Please forward only the relevant message.",
            details={"text_length": len(email_text), "max_chars": max_chars}
        )
        
    if attachments and len(attachments) > max_att_count:
        raise ThreadTooLargeException(
            f"The email contains {len(attachments)} attachments, exceeding the maximum limit of {max_att_count}. Please select relevant attachments.",
            details={"attachment_count": len(attachments), "max_attachment_count": max_att_count}
        )


# ─── Image Optimization for AI Vision ────────────────────────────────────────

def optimize_image_for_vision(content_bytes: str, max_dimension: int = 1600, quality: int = 85) -> str:
    """
    Creates an optimized base64 string solely for LLM Vision multimodal processing.
    The original stored attachment is NEVER modified and preserved separately.
    If Pillow is not installed or an error occurs, cleanly returns the original base64.
    """
    if not content_bytes:
        return content_bytes
    try:
        import io
        try:
            from PIL import Image  # type: ignore
        except ImportError:
            return content_bytes
        
        s = content_bytes.strip()
        if "," in s and s.startswith("data:"):
            s = s.split(",", 1)[1].strip()
            
        raw_data = base64.b64decode(s)
        img = Image.open(io.BytesIO(raw_data))
        
        # Only downscale if larger than max_dimension or raw binary > 1MB
        w, h = img.size
        if max(w, h) > max_dimension or len(raw_data) > 1024 * 1024:
            ratio = min(max_dimension / w, max_dimension / h, 1.0)
            if ratio < 1.0:
                new_size = (max(1, int(w * ratio)), max(1, int(h * ratio)))
                resample_method = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS', getattr(Image, 'LANCZOS', 1))
                img = img.resize(new_size, resample_method)
                
            out_format = "JPEG"
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
                
            out_buf = io.BytesIO()
            img.save(out_buf, format=out_format, quality=quality, optimize=True)
            return base64.b64encode(out_buf.getvalue()).decode("ascii")
            
        return s
    except Exception:
        # Fallback safely to uncompressed base64 if Pillow is absent or fails
        return content_bytes



# ─── Unicode-Safe Debug Logging ──────────────────────────────────────────────

def safe_log_debug(filepath: str, message: str) -> None:
    """
    Safely appends message to a log file using UTF-8 encoding and error replacement.
    Guarantees that Windows charmap / UnicodeEncodeError will NEVER crash the caller.
    """
    try:
        with open(filepath, "a", encoding="utf-8", errors="replace") as f:
            f.write(message)
    except Exception:
        pass
