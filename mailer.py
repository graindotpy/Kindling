from __future__ import annotations

import mimetypes
import smtplib
import socket
from email.message import EmailMessage
from pathlib import Path


class MailConfigError(Exception):
    pass


class MailSendError(Exception):
    pass


def send_epub(config: dict, library_root: Path, book: dict, recipient: str) -> None:
    smtp_host = config.get("SMTP_HOST", "").strip()
    mail_from = config.get("MAIL_FROM", "").strip()
    smtp_username = config.get("SMTP_USERNAME", "").strip()
    smtp_password = config.get("SMTP_PASSWORD", "").strip()
    smtp_port = _parse_port(config.get("SMTP_PORT"))
    use_tls = bool(config.get("SMTP_USE_TLS"))
    use_ssl = bool(config.get("SMTP_USE_SSL"))
    max_attachment_mb = int(config.get("MAX_ATTACHMENT_MB", 50))

    if not smtp_host:
        raise MailConfigError("SMTP_HOST is not configured.")
    if not mail_from:
        raise MailConfigError("MAIL_FROM is not configured.")
    if use_tls and use_ssl:
        raise MailConfigError("SMTP_USE_TLS and SMTP_USE_SSL cannot both be enabled.")
    if smtp_username and not smtp_password:
        raise MailConfigError("SMTP_PASSWORD is required when SMTP_USERNAME is set.")

    attachment_path = Path(book["full_path"]).resolve()
    try:
        attachment_path.relative_to(library_root)
    except ValueError as exc:
        raise MailConfigError("The selected file is outside the configured library root.") from exc

    if not attachment_path.exists() or not attachment_path.is_file():
        raise MailSendError("The selected EPUB file no longer exists.")

    size_bytes = attachment_path.stat().st_size
    max_size_bytes = max_attachment_mb * 1024 * 1024
    if size_bytes > max_size_bytes:
        raise MailSendError(
            f'Attachment is too large ({size_bytes // (1024 * 1024)} MB). '
            f"Current limit is {max_attachment_mb} MB."
        )

    message = EmailMessage()
    message["Subject"] = f'EPUB: {book["filename"]}'
    message["From"] = mail_from
    message["To"] = recipient
    message.set_content(
        f'Attached is "{book["filename"]}" from EPUB Sender.\n'
        f'Library path: {book["relative_path"]}\n'
    )

    mime_type, _ = mimetypes.guess_type(attachment_path.name)
    maintype, subtype = (mime_type or "application/epub+zip").split("/", 1)
    with attachment_path.open("rb") as epub_file:
        message.add_attachment(
            epub_file.read(),
            maintype=maintype,
            subtype=subtype,
            filename=attachment_path.name,
        )

    try:
        if use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30) as server:
                _login_if_needed(server, smtp_username, smtp_password)
                server.send_message(message)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
                server.ehlo()
                if use_tls:
                    server.starttls()
                    server.ehlo()
                _login_if_needed(server, smtp_username, smtp_password)
                server.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise MailSendError("SMTP authentication failed. Check your username and password.") from exc
    except smtplib.SMTPConnectError as exc:
        raise MailSendError("Could not connect to the SMTP server.") from exc
    except smtplib.SMTPException as exc:
        raise MailSendError(f"SMTP error: {exc}") from exc
    except (socket.timeout, OSError) as exc:
        raise MailSendError(f"Mail delivery failed: {exc}") from exc


def _parse_port(value: object) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise MailConfigError("SMTP_PORT must be a valid integer.") from exc


def _login_if_needed(server: smtplib.SMTP, username: str, password: str) -> None:
    if username:
        server.login(username, password)
