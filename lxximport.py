import sqlite3
import sys
import os

def load_textfile_to_db(filename, book_number, db_path):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # Make sure table exists
    cur.execute("""
    CREATE TABLE IF NOT EXISTS entries (
        english TEXT,
        greek TEXT,
        uid REAL,
        raw TEXT,
        guid REAL,
        ident INTEGER
    )
    """)

    with open(filename, "r", encoding="utf-8") as f:
        lines = f.readlines()

    # Ignore the first line
    lines = lines[1:]

    chapter = None
    verse = None

    for line in lines:
        line = line.strip()
        if not line:
            continue

        # Chapter line = just a number
        if line.isdigit():
            chapter = int(line)
            continue

        # Verse line = starts with a number
        parts = line.split()
        if parts[0].isdigit():
            verse = int(parts[0])
            words = parts[1:]
            for i, word in enumerate(words, start=1):
                uid = f"{book_number:02d}{chapter:03d}{verse:03d}.{i:02d}"
                cur.execute("""
                    INSERT INTO entries (uid, guid, ident, raw, greek, english)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (uid, uid, "", "", word, ""))

    conn.commit()
    conn.close()

if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Usage: python load_lxx.py <bookfile.txt> <book_number> <db_path>")
        sys.exit(1)

    filename = sys.argv[1]
    try:
        book_number = int(sys.argv[2])
    except ValueError:
        print("Book number must be an integer.")
        sys.exit(1)

    db_path = sys.argv[3]

    if not os.path.isfile(filename):
        print(f"File not found: {filename}")
        sys.exit(1)

    print(f"Loading {filename} as book {book_number:02d}...")
    load_textfile_to_db(filename, book_number, db_path)
    print("Done.")
