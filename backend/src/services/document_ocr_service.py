"""OCR for scanned documents used by the AI-assisted opportunity composer.

Security and correctness rules:

* Every upload is untrusted binary data. OCR returns plain text only and is
  handed to the prompt as data, never as instructions.
* Page/image counts and pixel dimensions are capped so a hostile file cannot
  exhaust memory or CPU. Tesseract runs with a timeout.
* OCR output is always labelled by method (``text``, ``ocr`` or ``hybrid``) so
  the UI can tell a human that a field came from a scanned image.
* Nothing here writes to the database, submits an application or publishes an
  opportunity.
"""

from __future__ import annotations

import io
import logging
from typing import Any, Dict, Tuple

from PIL import Image, ImageEnhance, ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)

OCR_MAX_PAGES = 10
OCR_DPI = 200
OCR_TIMEOUT_SECONDS = 20
OCR_MAX_PIXELS = 25_000_000
OCR_MIN_UPSCALE = 1200
MIN_USEFUL_TEXT_CHARS = 20

IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.tif', '.tiff', '.webp', '.bmp'}
IMAGE_SIGNATURES: Dict[str, Tuple[bytes, ...]] = {
    '.png': (b'\x89PNG\r\n\x1a\n',),
    '.jpg': (b'\xff\xd8\xff',),
    '.jpeg': (b'\xff\xd8\xff',),
    '.tif': (b'II*\x00', b'MM\x00*'),
    '.tiff': (b'II*\x00', b'MM\x00*'),
    '.webp': (b'RIFF',),
    '.bmp': (b'BM',),
}


def _pytesseract():
    import pytesseract

    return pytesseract


def _open_bounded_image(payload: bytes) -> Image.Image:
    """Open an image and refuse decompression-bomb dimensions."""
    with Image.open(io.BytesIO(payload)) as raw:
        if raw.width * raw.height > OCR_MAX_PIXELS:
            raise ValueError('The image is too large to scan.')
        image = ImageOps.exif_transpose(raw).convert('L')
    return image


def _preprocess(image: Image.Image) -> Image.Image:
    """Normalise a scan for OCR: greyscale, upscale small text, boost contrast."""
    if max(image.size) < OCR_MIN_UPSCALE:
        ratio = OCR_MIN_UPSCALE / max(image.size)
        image = image.resize(
            (max(1, int(image.width * ratio)), max(1, int(image.height * ratio))),
            Image.Resampling.LANCZOS,
        )
    return ImageEnhance.Contrast(image).enhance(1.6)


def _run_ocr(image: Image.Image) -> Tuple[str, float | None]:
    """One Tesseract pass returning reconstructed text and mean confidence."""
    try:
        data = _pytesseract().image_to_data(
            image,
            config='--oem 3 --psm 6',
            timeout=OCR_TIMEOUT_SECONDS,
            output_type=_pytesseract().Output.DICT,
        )
    except Exception as exc:
        logger.warning('OCR failed: %s', exc)
        raise ValueError('The image could not be scanned. Please try a clearer image.') from exc

    lines: Dict[Tuple[int, int, int], list] = {}
    words = data.get('text') or []
    for index, word in enumerate(words):
        if not str(word).strip():
            continue
        key = (
            int(data['block_num'][index]),
            int(data['par_num'][index]),
            int(data['line_num'][index]),
        )
        lines.setdefault(key, []).append(str(word).strip())
    text = '\n'.join(' '.join(group) for group in lines.values())

    confidences = []
    for value in data.get('conf') or []:
        try:
            score = float(value)
        except (TypeError, ValueError):
            continue
        if score > 0:
            confidences.append(score)
    confidence = round(sum(confidences) / len(confidences), 1) if confidences else None
    return text, confidence


def scan_image(payload: bytes) -> Dict[str, Any]:
    """OCR a single supported image and return bounded text plus metadata."""
    try:
        image = _preprocess(_open_bounded_image(payload))
    except UnidentifiedImageError as exc:
        raise ValueError('Could not read the image file.') from exc
    text, confidence = _run_ocr(image)
    return {
        'text': text,
        'method': 'ocr',
        'pages': 1,
        'ocr_pages': 1,
        'confidence': confidence,
    }


def scan_pdf(payload: bytes, extract_text_layer) -> Dict[str, Any]:
    """Extract embedded PDF text, falling back to OCR for scanned pages.

    ``extract_text_layer`` is a callable taking PDF bytes and returning a string;
    injecting it keeps this module testable without a real PDF parser.
    """
    if not payload.startswith(b'%PDF'):
        raise ValueError('The file is not a valid PDF.')

    try:
        embedded = extract_text_layer(payload) or ''
    except Exception as exc:  # a broken text layer should still allow OCR
        logger.warning('PDF text layer extraction failed, using OCR: %s', exc)
        embedded = ''

    if len(embedded.strip()) >= MIN_USEFUL_TEXT_CHARS:
        return {'text': embedded, 'method': 'text', 'pages': None, 'ocr_pages': 0, 'confidence': None}

    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise ValueError('Scanned PDFs cannot be read on this server. Upload a text PDF or an image.') from exc

    try:
        document = pdfium.PdfDocument(payload)
    except Exception as exc:
        raise ValueError('The PDF could not be opened for scanning.') from exc

    page_count = min(len(document), OCR_MAX_PAGES)
    chunks = []
    ocr_pages = 0
    confidences = []
    try:
        for index in range(page_count):
            page = document[index]
            bitmap = page.render(scale=OCR_DPI / 72)
            pil_image = bitmap.to_pil().convert('L')
            try:
                # pypdfium2 exposes the raw bytes so the same bounded path is used.
                buffer = io.BytesIO()
                pil_image.save(buffer, format='PNG')
                result = scan_image(buffer.getvalue())
            finally:
                bitmap.close()
                page.close()
            if result['text'].strip():
                chunks.append(result['text'])
                ocr_pages += 1
                if result['confidence'] is not None:
                    confidences.append(result['confidence'])
    finally:
        document.close()

    text = '\n\n'.join(chunks)
    if len(text.strip()) < MIN_USEFUL_TEXT_CHARS:
        raise ValueError('No readable text was found in the scanned PDF.')
    return {
        'text': text,
        'method': 'hybrid' if embedded.strip() else 'ocr',
        'pages': page_count,
        'ocr_pages': ocr_pages,
        'confidence': round(sum(confidences) / len(confidences), 1) if confidences else None,
    }
