"""Access logs must not keep personal data (DPDP, audit P6-02).

Uvicorn's access log prints the full URL, and query strings carry GPS (`lat`/`lng` on discovery), phone numbers
(admin user search `q`) and search words. This filter keeps the path and drops every query value, so a log line
still shows which endpoint was called and with which parameter names, but never what was sent.
"""
import logging
from urllib.parse import parse_qsl, urlsplit


def scrub_path(full_path: str) -> str:
    parts = urlsplit(full_path)
    if not parts.query:
        return full_path
    names = sorted({k for k, _ in parse_qsl(parts.query, keep_blank_values=True)})
    return f"{parts.path}?" + "&".join(f"{k}=…" for k in names)


class DropQueryValues(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        # uvicorn.access: (client_addr, method, full_path, http_version, status_code)
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            record.args = (*args[:2], scrub_path(args[2]), *args[3:])
        return True


def install() -> None:
    logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, DropQueryValues) for f in logger.filters):
        logger.addFilter(DropQueryValues())
