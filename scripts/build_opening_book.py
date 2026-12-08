"""Regenerate the bundled position-keyed opening book from the source TSV."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.opening_book import BOOK_JSON_PATH, build_opening_book, load_opening_lines


def main():
    """Build the book offline and write a deterministic compact JSON file."""
    lines = load_opening_lines()
    book = build_opening_book(lines)
    with BOOK_JSON_PATH.open("w", encoding="utf-8", newline="\n") as book_file:
        json.dump(book, book_file, separators=(",", ":"), sort_keys=True)
        book_file.write("\n")
    move_count = sum(len(moves) for moves in book.values())
    print(f"Wrote {len(book)} positions and {move_count} weighted moves from {len(lines)} lines.")


if __name__ == "__main__":
    main()
