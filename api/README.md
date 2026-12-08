# Chess API request format

The API keeps no game state between requests. Send `start_position` and the full
`moves` list to `legal-moves` and `ai-move`; moves are replayed from a fresh board
and rejected with HTTP 400 if any one is illegal.

Use this standard start description:

```json
{"type": "standard"}
```

Custom starts use the actual piece placement rather than piece counts. The desktop
menu chooses counts and then places pieces randomly, so sending the resulting
squares makes that custom start reproducible. Each piece's `first_move` value
preserves castling rights. Pieces must have exactly one king per color and pawns
cannot start on the first or eighth rank.

```json
{
  "type": "custom",
  "turn": "white",
  "pieces": [
    {"type": "king", "color": "white", "square": "e1", "first_move": true},
    {"type": "king", "color": "black", "square": "e8", "first_move": true},
    {"type": "rook", "color": "white", "square": "h1", "first_move": true},
    {"type": "rook", "color": "black", "square": "h8", "first_move": true}
  ]
}
```

Moves are sent in order, for example `{"from":"e2","to":"e4"}`. A promotion
must include `"promotion":"Q"`, `"R"`, `"B"`, or `"N"`. Example request:

```json
{
  "start_position": {"type": "standard"},
  "moves": [{"from": "e2", "to": "e4"}, {"from": "e7", "to": "e5"}]
}
```

`new-game` accepts an optional `start_position` and returns it with an empty move
list and legal moves. Its default is the standard board. API responses use
`evaluation` in centipawns from White's point of view. The AI search result also
includes its completed depth or iteration count, work count, and elapsed seconds.

The AI checks a small bundled opening book before searching. If the current
position matches and is within the book limit, it returns a weighted legal book
move immediately with `"source":"book"`; the response includes the resulting
position and static evaluation but no search statistics. Otherwise it runs the
requested search and returns `"source":"search"` with the usual statistics.
This applies to either algorithm and to any start position whose current board
matches a book position.

The book is keyed by the first four fields of FEN: piece placement, side to
move, castling rights, and en-passant target when a legal capture is available.
The halfmove clock and fullmove number are omitted. `api/openings.tsv` bundles
all 3,865 opening lines from the dataset's `a.tsv` through `e.tsv`, converted
from PGN to UCI. The book builder traverses shared line prefixes from the
standard start, adds each line's frequency to its next-move weight, and merges
matching positions across transpositions. This data is CC0 from the
[Lichess chess-openings dataset](https://github.com/lichess-org/chess-openings).
The 5,579 distinct position keys are cached after the first book lookup; the
API performs no network requests or external data conversion. The runtime
loads the precomputed `api/opening_book.json` instead of replaying the source
lines, avoiding a multi-second cold-start build.

After changing `api/openings.tsv`, regenerate the JSON from the repository root
with `python scripts/build_opening_book.py`. The checked-in JSON is the
position-keyed output of that offline build; keep it in sync with the TSV.

The default limit is 16 plies. Send optional `"book_max_plies": N` with an
integer from 0 to 400 to change it for a request; 0 disables the book for that
request. The limit counts all moves in the replayed `moves` list, including
moves from a custom start.
