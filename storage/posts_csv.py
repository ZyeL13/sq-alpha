# storage/posts_csv.py — per-post experiment log (step 1).
#
# One row per scheduled post, written at schedule time (the
# commitment point). Columns: time_wib, symbol, angle, card_type,
# word_count, model, provider, prompt_version, views_1h, replies_1h,
# format, mode, hypothesis, variable_tested, views_6h, age_h,
# replies_24h. The views/replies columns are blank at write time;
# zyel fills them manually from the Square views harvest. The CSV is
# the human-filled experiment record; the audit logs stay machine
# text. Appended columns keep old rows' shape (new fields are
# empty on old rows).
# Header is written once (create-if-missing or empty file).
# POSTS_CSV_PATH is module-level so tests can point it at a tmp file.
import csv
import os
import shutil
from datetime import datetime

from config import BASE_DIR, WIB

POSTS_CSV_PATH = os.path.join(BASE_DIR, "logs", "posts.csv")

COLUMNS = ["time_wib", "symbol", "angle", "card_type", "word_count",
           "model", "provider", "prompt_version", "views_1h", "replies_1h",
           "format", "mode", "hypothesis", "variable_tested",
           "views_6h", "age_h", "replies_24h"]


def migrate_header(csv_path=None):
    """Migrate an old-header posts.csv to the full COLUMNS header.

    The live file predates the experiment columns: its header is
    the old 10-column one while new rows already carry the extra
    values positionally. Rewrites the header to COLUMNS and pads
    existing rows to the new width — never drops data. Backs the
    file up first (same dir, .bak-<timestamp>). Returns
    (migrated, backup_path): migrated is False when the file is
    missing/empty, already has the full header, or has a header
    that is not a prefix of COLUMNS (an unknown shape is left
    untouched — not ours to rewrite). Safe to call on every
    append; a no-op when there is nothing to do."""
    path = csv_path or POSTS_CSV_PATH
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False, None
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return False, None
    header = rows[0]
    if header == COLUMNS:
        return False, None
    if header != COLUMNS[:len(header)]:
        return False, None
    stamp = datetime.now(WIB).strftime("%Y%m%d-%H%M%S")
    backup = f"{path}.bak-{stamp}"
    shutil.copyfile(path, backup)
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for row in rows[1:]:
            writer.writerow(row + [""] * max(0, len(COLUMNS) - len(row)))
    return True, backup


def append_post_row(*, symbol, angle, card_type, word_count, model,
                    provider, prompt_version, csv_path=None,
                    format="short", mode="", hypothesis="",
                    variable_tested="", views_6h="", age_h="",
                    replies_24h=""):
    """Append one row. Returns the path written. Best-effort: a
    logging failure must never break scheduling, so callers swallow
    exceptions from this function."""
    path = csv_path or POSTS_CSV_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # One-time migration: a file created before the experiment
    # columns gets its header rewritten (backed up first) so new
    # rows line up with the header. A failed migration must never
    # block the append — the positional count fallback in
    # schedulers/experiment.py still reads such a file.
    try:
        migrate_header(path)
    except OSError:
        pass
    write_header = (not os.path.exists(path)
                    or os.path.getsize(path) == 0)
    with open(path, "a", newline="") as f:
        writer = csv.writer(f)
        if write_header:
            writer.writerow(COLUMNS)
        writer.writerow([
            datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S"),
            symbol,
            angle or "",
            card_type or "none",
            word_count,
            model or "",
            provider or "",
            prompt_version,
            "",
            "",
            format or "short",
            mode or "",
            hypothesis or "",
            variable_tested or "",
            views_6h,
            age_h,
            replies_24h,
        ])
    return path
