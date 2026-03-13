# EPUB Sender

EPUB Sender is a small self-hosted Flask app that scans a configured library folder for `.epub` files, lets you search and select one in a simple web UI, and sends it as an email attachment to a configured recipient.

## Project structure

```text
.
|-- .env.example
|-- Dockerfile
|-- README.md
|-- app.py
|-- docker-compose.yml
|-- library.py
|-- mailer.py
|-- requirements.txt
|-- static/
|   `-- styles.css
`-- templates/
    |-- base.html
    `-- index.html
```

## Features

- Recursively scans the configured library root for `.epub` files only.
- Shows filename and relative folder path for each book.
- Supports simple substring search on filename and path.
- Sends only to recipients listed in the saved allowed-recipient list.
- Lets you edit the library root and SMTP settings from the navbar `Manage > Settings` page.
- Lets you add recipients from the navbar `Manage > Recipients` page.
- Logs startup, scans, rescan requests, send attempts, and send results to stdout.
- Remembers the last selected recipient in the browser session.
- Shows total EPUB count and last scan timestamp.

## Requirements

- Python 3.10+ for local development
- SMTP account details
- A folder containing EPUB files

## Configuration

Copy `.env.example` to `.env` and update the values.

### Required environment variables

- `ALLOWED_RECIPIENTS`: Comma-separated list of allowed recipient email addresses used as the initial default before recipients are saved in the app
- `SECRET_KEY`: Flask secret key for sessions and CSRF token storage

### Optional environment variables

- `LIBRARY_ROOT`: Used only as the initial default before settings are saved in the app
- `SMTP_HOST`: Used only as the initial default before settings are saved in the app
- `SMTP_PORT`: Used only as the initial default before settings are saved in the app
- `SMTP_USERNAME`: Used only as the initial default before settings are saved in the app
- `SMTP_PASSWORD`: Used only as the initial default before settings are saved in the app
- `SMTP_USE_TLS`: Used only as the initial default before settings are saved in the app
- `SMTP_USE_SSL`: Used only as the initial default before settings are saved in the app
- `MAIL_FROM`: Used only as the initial default before settings are saved in the app
- `MAX_ATTACHMENT_MB`: Maximum attachment size allowed before send is blocked. Default: `50`
- `PORT`: App port. Default: `5000`

## Local development on Windows

These steps work well in VS Code on Windows PowerShell.

1. Create and activate a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

3. Create your `.env` file:

   ```powershell
   Copy-Item .env.example .env
   ```

4. Start the app:

   ```powershell
   python app.py
   ```

5. Open `http://localhost:5000`.

6. Open `Manage > Settings` to save your library root and SMTP settings locally to `app_settings.json`.
7. Open `Manage > Recipients` to add approved recipient email addresses.

## Docker usage

Build and run directly:

```bash
docker build -t epub-sender .
docker run --rm -p 5000:5000 --env-file .env -v /path/to/your/epub-library:/library:ro epub-sender
```

Set the library root in the app to `/library` so the container scans the mounted folder.

## Docker Compose for ZimaOS

1. Copy `.env.example` to `.env` and set at least `SECRET_KEY` and `ALLOWED_RECIPIENTS`.
2. Update the volume path in `docker-compose.yml` to your actual EPUB library path on ZimaOS.
3. Start the app:

   ```bash
   docker compose up -d --build
   ```

4. Open `http://<your-zimaos-host>:5000`.

The container listens on `0.0.0.0:5000`.

## SMTP notes

- Many email providers require an app password instead of your normal account password.
- If you are sending to Kindle, Amazon may require you to approve the sender address in your Send to Kindle settings.
- Use either TLS or SSL based on your provider's instructions, not both.

## Security notes

- The UI only allows recipients from the saved allowed-recipient list.
- Selected file paths are validated against the configured library root before sending.
- SMTP passwords are stored locally in `app_settings.json` on the machine running the app.
- Basic CSRF protection is included with a session token.
- There is no authentication in v1, so keep this app on a trusted network.

## Assumptions

- This app is for personal use on a trusted network.
- A simple in-memory library index is enough for v1.
- A fixed attachment size check is acceptable because SMTP providers often reject large files.
- The mounted library folder is read-only in Docker because the app only needs to read files.

## Troubleshooting

- If the library is empty, verify the saved library root points to the correct folder and contains `.epub` files.
- If sending fails, verify SMTP host, port, encryption mode, username, password, and sender address.
- If a file disappears after a scan, rescan the library and try again.
