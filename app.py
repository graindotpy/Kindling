import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for

from library import LibraryError, LibraryIndex
from mailer import MailConfigError, MailSendError, send_epub
from settings import SettingsError, load_settings, save_settings


load_dotenv()


class CsrfError(Exception):
    pass


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "")
    app.config["ALLOWED_RECIPIENTS"] = []
    app.config["MAX_ATTACHMENT_MB"] = _parse_int(os.getenv("MAX_ATTACHMENT_MB", "50"), 50)
    app.config["SETTINGS_PATH"] = Path(app.root_path) / "app_settings.json"

    if not app.config["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY is required.")

    _configure_logging()
    _load_runtime_settings(app)

    app.library = LibraryIndex()

    with app.app_context():
        _initial_scan(app)

    @app.before_request
    def ensure_csrf_token() -> None:
        session.setdefault("csrf_token", secrets.token_hex(16))

    @app.context_processor
    def inject_template_data() -> dict:
        return {
            "allowed_recipients": app.config["ALLOWED_RECIPIENTS"],
            "last_selected_recipient": session.get("last_selected_recipient", ""),
            "csrf_token": session.get("csrf_token", ""),
            "settings_path": app.config["SETTINGS_PATH"].name,
            "current_endpoint": request.endpoint,
        }

    @app.get("/")
    def index():
        book_options = [
            {
                "filename": book["filename"],
                "relative_path": book["relative_path"],
                "relative_folder": book["relative_folder"],
            }
            for book in app.library.books
        ]
        return render_template(
            "index.html",
            books=book_options,
            total_books=len(app.library.books),
            last_scan_at=app.library.last_scan_at,
            library_root=app.library.root_display or app.config["LIBRARY_ROOT"],
        )

    @app.get("/settings")
    def settings_page():
        return render_template("settings.html", settings_form=_settings_form_data(app))

    @app.get("/recipients")
    def recipients_page():
        return render_template("recipients.html")

    @app.post("/settings")
    def update_settings():
        try:
            _validate_csrf(request.form.get("csrf_token", ""))
        except CsrfError as exc:
            flash(str(exc), "error")
            return redirect(url_for("settings_page"))

        updated_settings = {
            "LIBRARY_ROOT": request.form.get("library_root", "").strip(),
            "SMTP_HOST": request.form.get("smtp_host", "").strip(),
            "SMTP_PORT": request.form.get("smtp_port", "").strip() or "587",
            "SMTP_USERNAME": request.form.get("smtp_username", "").strip(),
            "SMTP_PASSWORD": app.config["SMTP_PASSWORD"],
            "SMTP_USE_TLS": request.form.get("smtp_use_tls") == "on",
            "SMTP_USE_SSL": request.form.get("smtp_use_ssl") == "on",
            "MAIL_FROM": request.form.get("mail_from", "").strip(),
            "ALLOWED_RECIPIENTS": list(app.config["ALLOWED_RECIPIENTS"]),
        }

        submitted_password = request.form.get("smtp_password", "")
        clear_password = request.form.get("clear_smtp_password") == "on"
        if clear_password:
            updated_settings["SMTP_PASSWORD"] = ""
        elif submitted_password:
            updated_settings["SMTP_PASSWORD"] = submitted_password

        if updated_settings["SMTP_USE_TLS"] and updated_settings["SMTP_USE_SSL"]:
            flash("TLS and SSL cannot both be enabled at the same time.", "error")
            return redirect(url_for("settings_page"))

        try:
            save_settings(app.config["SETTINGS_PATH"], updated_settings)
            _apply_runtime_settings(app, updated_settings)
        except SettingsError as exc:
            flash(str(exc), "error")
            return redirect(url_for("settings_page"))

        if updated_settings["LIBRARY_ROOT"]:
            try:
                count = _scan_library(app)
            except LibraryError as exc:
                app.library = LibraryIndex()
                flash(
                    f"Settings saved, but the library could not be scanned: {exc}",
                    "error",
                )
            else:
                flash(
                    f"Settings saved. Library scan complete. Found {count} EPUB file(s).",
                    "success",
                )
        else:
            app.library = LibraryIndex()
            flash("Settings saved. Configure a library root to scan for EPUB files.", "success")

        return redirect(url_for("settings_page"))

    @app.post("/recipients")
    def create_recipient():
        try:
            _validate_csrf(request.form.get("csrf_token", ""))
        except CsrfError as exc:
            flash(str(exc), "error")
            return redirect(url_for("recipients_page"))

        recipient = request.form.get("recipient_email", "").strip()
        if not recipient:
            flash("Enter an email address for the new recipient.", "error")
            return redirect(url_for("recipients_page"))

        if "@" not in recipient or recipient.startswith("@") or recipient.endswith("@"):
            flash("Enter a valid email address.", "error")
            return redirect(url_for("recipients_page"))

        existing = app.config["ALLOWED_RECIPIENTS"]
        if recipient in existing:
            flash("That recipient already exists.", "error")
            return redirect(url_for("recipients_page"))

        updated_settings = _current_settings(app)
        updated_settings["ALLOWED_RECIPIENTS"] = sorted(existing + [recipient])

        try:
            save_settings(app.config["SETTINGS_PATH"], updated_settings)
            _apply_runtime_settings(app, updated_settings)
        except SettingsError as exc:
            flash(str(exc), "error")
            return redirect(url_for("recipients_page"))

        flash(f"Recipient {recipient} added.", "success")
        return redirect(url_for("recipients_page"))

    @app.post("/recipients/delete")
    def delete_recipient():
        try:
            _validate_csrf(request.form.get("csrf_token", ""))
        except CsrfError as exc:
            flash(str(exc), "error")
            return redirect(url_for("recipients_page"))

        recipient = request.form.get("recipient", "").strip()
        existing = app.config["ALLOWED_RECIPIENTS"]

        if recipient not in existing:
            flash("That recipient was not found.", "error")
            return redirect(url_for("recipients_page"))

        updated_settings = _current_settings(app)
        updated_settings["ALLOWED_RECIPIENTS"] = [item for item in existing if item != recipient]

        try:
            save_settings(app.config["SETTINGS_PATH"], updated_settings)
            _apply_runtime_settings(app, updated_settings)
        except SettingsError as exc:
            flash(str(exc), "error")
            return redirect(url_for("recipients_page"))

        if session.get("last_selected_recipient") == recipient:
            session["last_selected_recipient"] = ""

        flash(f"Recipient {recipient} removed.", "success")
        return redirect(url_for("recipients_page"))

    @app.post("/rescan")
    def rescan():
        try:
            _validate_csrf(request.form.get("csrf_token", ""))
        except CsrfError as exc:
            flash(str(exc), "error")
            return redirect(url_for("index"))
        app.logger.info("Rescan requested")
        try:
            count = _scan_library(app)
        except LibraryError as exc:
            app.library = LibraryIndex()
            flash(str(exc), "error")
        else:
            flash(f"Library scan complete. Found {count} EPUB file(s).", "success")
        return redirect(url_for("index"))

    @app.post("/send")
    def send():
        try:
            _validate_csrf(request.form.get("csrf_token", ""))
        except CsrfError as exc:
            flash(str(exc), "error")
            return redirect(url_for("index"))

        relative_path = request.form.get("book_path", "").strip()
        recipient = request.form.get("recipient", "").strip()
        session["last_selected_recipient"] = recipient

        if not relative_path:
            flash("Please select an EPUB to send.", "error")
            return redirect(url_for("index"))

        if recipient not in app.config["ALLOWED_RECIPIENTS"]:
            flash("The selected recipient is not allowed.", "error")
            return redirect(url_for("index"))

        try:
            book = app.library.get(relative_path)
            app.logger.info(
                "Send attempt recipient=%s file=%s",
                recipient,
                relative_path,
            )
            send_epub(
                app.config,
                library_root=app.library.root_path,
                book=book,
                recipient=recipient,
            )
        except (LibraryError, MailConfigError, MailSendError) as exc:
            app.logger.warning(
                "Send failed recipient=%s file=%s reason=%s",
                recipient,
                relative_path,
                exc,
            )
            flash(str(exc), "error")
        else:
            app.logger.info("Send success recipient=%s file=%s", recipient, relative_path)
            flash(f'Sent "{book["filename"]}" to {recipient}.', "success")

        return redirect(url_for("index"))

    return app


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )


def _parse_int(value: str, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _initial_scan(app: Flask) -> None:
    app.logger.info("Starting EPUB Sender")
    try:
        _scan_library(app)
    except LibraryError as exc:
        app.library = LibraryIndex()
        app.logger.warning("Initial library scan failed: %s", exc)


def _scan_library(app: Flask) -> int:
    library_root = app.config["LIBRARY_ROOT"]
    if not library_root:
        raise LibraryError("LIBRARY_ROOT is not configured.")

    count = app.library.scan(Path(library_root))
    app.logger.info("Library scan complete count=%s", count)
    return count


def _load_runtime_settings(app: Flask) -> None:
    try:
        settings = load_settings(app.config["SETTINGS_PATH"], os.environ)
    except SettingsError as exc:
        raise RuntimeError(str(exc)) from exc

    _apply_runtime_settings(app, settings)


def _apply_runtime_settings(app: Flask, settings: dict) -> None:
    app.config["LIBRARY_ROOT"] = settings.get("LIBRARY_ROOT", "").strip()
    app.config["SMTP_HOST"] = settings.get("SMTP_HOST", "").strip()
    app.config["SMTP_PORT"] = str(settings.get("SMTP_PORT", "587")).strip() or "587"
    app.config["SMTP_USERNAME"] = settings.get("SMTP_USERNAME", "").strip()
    app.config["SMTP_PASSWORD"] = settings.get("SMTP_PASSWORD", "")
    app.config["SMTP_USE_TLS"] = bool(settings.get("SMTP_USE_TLS"))
    app.config["SMTP_USE_SSL"] = bool(settings.get("SMTP_USE_SSL"))
    app.config["MAIL_FROM"] = settings.get("MAIL_FROM", "").strip()
    app.config["ALLOWED_RECIPIENTS"] = list(settings.get("ALLOWED_RECIPIENTS", []))


def _settings_form_data(app: Flask) -> dict:
    return {
        "library_root": app.config["LIBRARY_ROOT"],
        "smtp_host": app.config["SMTP_HOST"],
        "smtp_port": app.config["SMTP_PORT"],
        "smtp_username": app.config["SMTP_USERNAME"],
        "smtp_use_tls": app.config["SMTP_USE_TLS"],
        "smtp_use_ssl": app.config["SMTP_USE_SSL"],
        "mail_from": app.config["MAIL_FROM"],
        "has_smtp_password": bool(app.config["SMTP_PASSWORD"]),
    }


def _current_settings(app: Flask) -> dict:
    return {
        "LIBRARY_ROOT": app.config["LIBRARY_ROOT"],
        "SMTP_HOST": app.config["SMTP_HOST"],
        "SMTP_PORT": app.config["SMTP_PORT"],
        "SMTP_USERNAME": app.config["SMTP_USERNAME"],
        "SMTP_PASSWORD": app.config["SMTP_PASSWORD"],
        "SMTP_USE_TLS": app.config["SMTP_USE_TLS"],
        "SMTP_USE_SSL": app.config["SMTP_USE_SSL"],
        "MAIL_FROM": app.config["MAIL_FROM"],
        "ALLOWED_RECIPIENTS": list(app.config["ALLOWED_RECIPIENTS"]),
    }


def _validate_csrf(token: str) -> None:
    if not token or token != session.get("csrf_token"):
        raise CsrfError("Your session expired or the form is invalid. Please try again.")


app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port)
