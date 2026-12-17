"""Safe source ingestion for AI-assisted opportunity drafts.

A creator can supply pasted text, a public URL, or a PDF/DOCX upload. Every
source is reduced to plain text and handed to the prompt as *untrusted data*;
nothing here executes instructions found in the source.

Network rules are deliberately strict:
  * only http/https on ports 80/443;
  * no credentials in the URL;
  * DNS results must all be globally routable (blocks loopback, RFC1918,
    link-local/metadata addresses and reserved ranges);
  * redirects are followed manually and each hop is revalidated.
"""

from __future__ import annotations

import io
import ipaddress
import os
import re
import socket
from typing import Any, Dict, List
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from src.routes.cv_upload import (
    _extract_text_from_docx,
    _extract_text_from_pdf,
    _normalize_text,
    _validate_upload,
)
from src.services.document_ocr_service import (
    IMAGE_EXTENSIONS,
    IMAGE_SIGNATURES,
    scan_image,
    scan_pdf,
)

MAX_FETCH_BYTES = 2 * 1024 * 1024
MAX_TEXT_CHARS = 12000
FETCH_TIMEOUT = (4, 8)
MAX_REDIRECTS = 3
ALLOWED_PORTS = {80, 443}
ALLOWED_CONTENT_TYPES = (
    'text/html',
    'text/plain',
    'application/xhtml+xml',
    'application/pdf',
)

ALLOWED_DOCUMENT_EXTENSIONS = {'.pdf', '.docx'} | IMAGE_EXTENSIONS
_DOCUMENT_SIGNATURES = {
    '.pdf': (b'%PDF',),
    '.docx': (b'PK\x03\x04',),
    **IMAGE_SIGNATURES,
}


def validate_public_url(raw_url: str) -> str:
    """Return a validated URL or raise ValueError with a safe message."""
    value = (raw_url or '').strip()
    if not value:
        raise ValueError('Enter a URL to fetch.')
    if len(value) > 2000:
        raise ValueError('URL is too long.')

    parsed = urlparse(value)
    if parsed.scheme not in ('http', 'https'):
        raise ValueError('Only public http and https URLs can be fetched.')
    if parsed.username or parsed.password:
        raise ValueError('URLs with embedded credentials are not allowed.')
    host = (parsed.hostname or '').lower().rstrip('.')
    if not host:
        raise ValueError('URL has no hostname.')
    try:
        port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    except ValueError as exc:
        raise ValueError('URL has an invalid port.') from exc
    if port not in ALLOWED_PORTS:
        raise ValueError('Only standard web ports (80/443) are allowed.')
    if host == 'localhost' or host.endswith('.localhost') or host.endswith('.local') or host.endswith('.internal'):
        raise ValueError('Local or internal hostnames cannot be fetched.')

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError('The URL hostname could not be resolved.') from exc
    if not infos:
        raise ValueError('The URL hostname could not be resolved.')
    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address.split('%')[0])
        except ValueError as exc:
            raise ValueError('The URL resolved to an invalid address.') from exc
        if not ip.is_global:
            raise ValueError('The URL resolves to a private or restricted address.')

    return value


def _decode_html(payload: bytes) -> str:
    soup = BeautifulSoup(payload.decode('utf-8', errors='ignore'), 'html.parser')
    for tag in soup(['script', 'style', 'noscript', 'svg', 'nav', 'footer', 'header', 'form', 'iframe']):
        tag.decompose()
    node = soup.find('article') or soup.find('main') or soup.body or soup
    return node.get_text('\n', strip=True)


def _decode_pdf(payload: bytes) -> str:
    try:
        with pdfplumber_open(payload) as pdf:
            return '\n\n'.join((page.extract_text() or '') for page in pdf.pages)
    except Exception as exc:  # pdfplumber raises a variety of parser errors
        raise ValueError('The fetched PDF could not be read.') from exc


def pdfplumber_open(payload: bytes):
    import pdfplumber

    return pdfplumber.open(io.BytesIO(payload))


def fetch_url_text(raw_url: str) -> Dict[str, Any]:
    """Fetch a public URL and return bounded plain text plus metadata."""
    url = validate_public_url(raw_url)
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        try:
            response = requests.get(
                current,
                headers={
                    'User-Agent': 'TalentSphere-Opportunity-Extractor/1.0',
                    'Accept': ', '.join(ALLOWED_CONTENT_TYPES),
                },
                timeout=FETCH_TIMEOUT,
                stream=True,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            raise ValueError('The URL could not be fetched.') from exc

        if response.status_code in (301, 302, 303, 307, 308):
            location = response.headers.get('Location')
            response.close()
            if not location:
                raise ValueError('The URL returned an empty redirect.')
            current = validate_public_url(urljoin(current, location))
            continue

        if response.status_code != 200:
            response.close()
            raise ValueError(f'The URL returned HTTP {response.status_code}.')

        content_type = (response.headers.get('Content-Type') or '').split(';')[0].strip().lower()
        if content_type not in ALLOWED_CONTENT_TYPES:
            response.close()
            raise ValueError('Only HTML, plain text and PDF pages can be extracted.')

        try:
            payload = response.raw.read(MAX_FETCH_BYTES + 1, decode_content=True)
        except requests.RequestException as exc:
            raise ValueError('The URL response could not be read.') from exc
        finally:
            response.close()
        if len(payload) > MAX_FETCH_BYTES:
            raise ValueError('The URL content is too large to extract.')

        if content_type == 'application/pdf':
            if not payload.startswith(b'%PDF'):
                raise ValueError('The URL did not return a valid PDF.')
            text = _decode_pdf(payload)
        elif content_type == 'text/plain':
            text = payload.decode('utf-8', errors='ignore')
        else:
            text = _decode_html(payload)

        normalised = _normalize_text(text)
        truncated = len(normalised) > MAX_TEXT_CHARS
        return {
            'text': normalised[:MAX_TEXT_CHARS],
            'source_url': current,
            'content_type': content_type,
            'char_count': len(normalised),
            'truncated': truncated,
        }
    raise ValueError('The URL redirected too many times.')


def extract_upload_text(uploaded) -> Dict[str, Any]:
    """Extract bounded text from a PDF, DOCX or image upload.

    Images are read with OCR. PDFs use their embedded text layer when present
    and fall back to page-by-page OCR for scanned documents. The extraction
    method is returned so the UI can label OCR-derived suggestions honestly.
    """
    filename = (uploaded.filename or '').strip()
    extension = os.path.splitext(filename)[1].lower()
    if extension not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise ValueError('Upload a PDF, DOCX, PNG, JPG, JPEG, TIFF or WEBP file.')
    _extension, payload = _validate_upload(uploaded)
    if extension != _extension or not any(payload.startswith(prefix) for prefix in _DOCUMENT_SIGNATURES[extension]):
        raise ValueError('File content does not match its extension.')

    if extension == '.pdf':
        extraction = scan_pdf(payload, _decode_pdf)
    elif extension in IMAGE_EXTENSIONS:
        extraction = scan_image(payload)
    else:
        # The parsers need a seekable binary stream; test clients may supply a
        # SpooledTemporaryFile without seekable(), so always hand them a BytesIO.
        class _Payload:
            def __init__(self, data: bytes):
                self.stream = io.BytesIO(data)

        docx_extraction = _extract_text_from_docx(_Payload(payload))
        extraction = {
            'text': docx_extraction.get('extracted_text', ''),
            'method': 'text',
            'pages': docx_extraction.get('pages'),
            'ocr_pages': 0,
            'confidence': None,
        }

    normalised = _normalize_text(extraction.get('text', ''))
    if len(normalised) < 20:
        raise ValueError('No readable text was found in the document. Try a clearer scan or paste the text.')
    truncated = len(normalised) > MAX_TEXT_CHARS
    return {
        'text': normalised[:MAX_TEXT_CHARS],
        'filename': filename[:200],
        'char_count': len(normalised),
        'truncated': truncated,
        'method': extraction.get('method', 'text'),
        'pages': extraction.get('pages'),
        'ocr_pages': extraction.get('ocr_pages', 0),
        'confidence': extraction.get('confidence'),
    }


def joined_source_text(sources: List[Dict[str, Any]]) -> str:
    """Combine labelled sources so the prompt can keep provenance distinct."""
    chunks = []
    for source in sources:
        label = source.get('label') or 'source'
        chunks.append(f'[{label}]\n{source["text"]}')
    return '\n\n'.join(chunks)[:MAX_TEXT_CHARS]
