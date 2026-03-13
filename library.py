from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path


class LibraryError(Exception):
    pass


@dataclass
class LibraryIndex:
    books: list[dict] = field(default_factory=list)
    root_path: Path | None = None
    root_display: str = ""
    last_scan_at: datetime | None = None

    def scan(self, root: Path) -> int:
        resolved_root = root.expanduser().resolve()
        if not resolved_root.exists():
            raise LibraryError(f"Library root does not exist: {resolved_root}")
        if not resolved_root.is_dir():
            raise LibraryError(f"Library root is not a directory: {resolved_root}")

        books: list[dict] = []
        for path in resolved_root.rglob("*"):
            if not path.is_file() or path.suffix.lower() != ".epub":
                continue

            relative_path = path.relative_to(resolved_root)
            relative_folder = str(relative_path.parent).replace("\\", "/")
            books.append(
                {
                    "filename": path.name,
                    "full_path": path,
                    "relative_path": str(relative_path).replace("\\", "/"),
                    "relative_folder": "." if relative_folder == "." else relative_folder,
                }
            )

        books.sort(key=lambda item: item["relative_path"].lower())

        self.books = books
        self.root_path = resolved_root
        self.root_display = str(resolved_root)
        self.last_scan_at = datetime.now(timezone.utc)
        return len(books)

    def filter(self, query: str) -> list[dict]:
        if not query:
            return self.books

        needle = query.lower()
        return [
            book
            for book in self.books
            if needle in book["filename"].lower() or needle in book["relative_path"].lower()
        ]

    def get(self, relative_path: str) -> dict:
        if self.root_path is None:
            raise LibraryError("Library has not been scanned yet.")

        normalized = relative_path.replace("\\", "/").lstrip("/")
        for book in self.books:
            if book["relative_path"] == normalized:
                full_path = Path(book["full_path"]).resolve()
                try:
                    full_path.relative_to(self.root_path)
                except ValueError as exc:
                    raise LibraryError("Selected file is outside the library root.") from exc

                if not full_path.exists() or not full_path.is_file():
                    raise LibraryError("The selected EPUB file no longer exists.")
                return book

        raise LibraryError("The selected EPUB file was not found in the current library scan.")
