import sqlite3

def audit_and_fix():
    # Get all roots + their strongs
    cursor.execute("SELECT root, strongs, eroot FROM greek_roots ORDER BY strongs")
    roots_data = cursor.fetchall()

    for root, strongs, eroot in roots_data:
        br = False
        if not strongs:
            continue

        strongs_list = [s.strip() for s in strongs.split(",") if s.strip()]

        for s in strongs_list:
            if s == "-1":
                continue
            cursor.execute("SELECT ident, roots, english, greek FROM word_map WHERE strongs = ?", (s,))
            wordmap_rows = cursor.fetchall()
            ot_cursor.execute("SELECT ident, roots, english, greek FROM parsings WHERE strongs = ?", (s,))
            ot_rows = ot_cursor.fetchall()

            for source, ident, wm_root, english, greek in (
                [("NT", *row) for row in wordmap_rows]
                + [("OT", *row) for row in ot_rows]
            ):
                if wm_root == None and english != None:
                    print("\n--- MISMATCH FOUND ---")
                    print(f"greek_roots.root: {root} | {eroot}")
                    print(f"greek_roots.strongs: {s}")
                    print(f"{source} ident: {ident}, strongs: {s}, greek: {greek}, english: {english}")
                    print(f"{source} roots: {wm_root}")

                    choice = input(f"Set {source} roots for ident {ident} to '{root}'? (y/n): ").strip().lower()
                    if choice != "n":
                        if source == "NT":
                            cursor.execute("UPDATE word_map SET roots = ? WHERE ident = ?", (root, ident))
                        else:
                            ot_cursor.execute("UPDATE parsings SET roots = ? WHERE ident = ?", (root, ident))

                        print(f"✔ Updated {source} ident {ident} to roots='{root}'")
                        br = True
                        conn.commit()
                        ot_conn.commit()
                    else:
                        print("Skipped.")

                if br:
                    break


    conn.commit()
    print("\nAudit complete.")

def check_roots():
    # Pull all entries sorted by strongs
    cursor.execute("SELECT rowid, english, greek, strongs, roots FROM word_map ORDER BY strongs")
    rows = cursor.fetchall()
    rows = [("NT", *row) for row in rows]

    ot_cursor.execute("SELECT ident, english, greek, strongs, roots FROM parsings WHERE count != 0 ORDER BY strongs")
    ot_rows = ot_cursor.fetchall()
    rows.extend(("OT", *row) for row in ot_rows)

    # Group rows by strongs
    strongs_groups = {}
    for source, rowid, english, greek, strongs, roots in rows:
        if strongs not in strongs_groups:
            strongs_groups[strongs] = []
        strongs_groups[strongs].append((source, rowid, english, greek, roots))

    # Iterate over each strongs group
    for strongs, entries in strongs_groups.items():
        if strongs is None:
            entries = [
                e for e in entries
                if e[3] == "none"  # greek
            ]
            if not entries:
                continue


        roots_values = [e[4] for e in entries]
        if all(r is None or r == "" for r in roots_values):
            # all empty, skip
            continue
        elif all(r not in (None, "") for r in roots_values):
            # all have roots, skip
            continue
        else:
            print(f"\n⚠ Mixed roots for strongs {strongs}:")
            for source, rowid, english, greek, roots in entries:
                print(f"  {source} id {rowid}: {english} / {greek} | roots: {roots}")
            
            # Ask user if they want to fill empty roots
            fill = input("Do you want to fill empty roots with the existing value? (y/n) ").lower()
            if fill != 'n':
                # Find the non-empty root to use
                non_empty_root = next(r for r in roots_values if r not in (None, ""))
                for source, rowid, english, greek, roots in entries:
                    if roots in (None, ""):
                        if source == "NT":
                            cursor.execute("UPDATE word_map SET roots = ? WHERE rowid = ?", (non_empty_root, rowid))
                        else:
                            ot_cursor.execute("UPDATE parsings SET roots = ? WHERE ident = ?", (non_empty_root, rowid))
                conn.commit()
                ot_conn.commit()
                print("Empty roots filled.")

    print("Done checking empty roots.")

def is_strongs_present(existing_strongs, strongs):
    return f",{strongs}," in f",{existing_strongs}," if existing_strongs else False

def append_strongs(existing_strongs, strongs):
    if not existing_strongs:
        return strongs
    return f"{existing_strongs},{strongs}"

def ensure_greek_root(cursor, root, changed, strongs=None, eroot=None, rtype=None, subs=None):
    """
    Ensure a root exists in greek_roots. Recursively ensure all subs exist.
    """

    cursor.execute("SELECT rowid, subs, strongs FROM greek_roots WHERE root = ?", (root,))
    row = cursor.fetchone()

    if not row:
        # Prompt or use defaults
        strongs = strongs or input(f"Enter strongs for root '{root}': ").strip()
        eroot = eroot or input(f"Enter eroot for root '{root}': ").strip()
        rtype = rtype or input(f"Enter type for root '{root}': ").strip()
        subs = subs or input(f"Enter subs for root '{root}': ").strip()
        if subs == "":
            subs = None
        cursor.execute(
            "INSERT INTO greek_roots (root, eroot, type, strongs, subs) VALUES (?, ?, ?, ?, ?)",
            (root, eroot, rtype, strongs, subs)
        )
        rowid = cursor.lastrowid
        print(f"Inserted new greek_roots row: root='{root}', strongs='{strongs}'")
        changed = True
    else:
        rowid, subs, existing_strongs = row
        if strongs is not None and not is_strongs_present(existing_strongs, strongs):
            updated = append_strongs(existing_strongs, strongs)
            cursor.execute("UPDATE greek_roots SET strongs = ? WHERE rowid = ?", (updated, rowid))
            print(f"Inserted strongs: root='{root}', strongs='{strongs}'")
            changed = True
        subs = subs or None
    
    # Recursively ensure sub-roots exist
    if subs:
        for sub in [s.strip() for s in subs.split(',') if s.strip()]:
            changed = ensure_greek_root(cursor, sub, changed)

    return changed

# -------------------------
# MAIN SCRIPT
# -------------------------
conn = sqlite3.connect("concordance.db")
cursor = conn.cursor()
ot_conn = sqlite3.connect("lxx-wh.db")
ot_cursor = ot_conn.cursor()

check_roots()
audit_and_fix()
check_roots()


cursor.execute("SELECT rowid, greek, english, roots, strongs, count FROM word_map")
word_map_entries = [("NT", *row) for row in cursor.fetchall()]

ot_cursor.execute("SELECT ident, greek, english, roots, strongs, count FROM parsings WHERE strongs IS NOT NULL")
ot_entries = [("OT", *row) for row in ot_cursor.fetchall()]

all_entries = sorted(
    word_map_entries + ot_entries,
    key=lambda row: row[6],
    reverse=True
)

filled_count = 0

for source, wm_rowid, greek, english, roots, strongs, count in all_entries:
    changed = False
    if not roots or not roots.strip():
        print(f"[NO ROOTS #{filled_count + 1}] {source} id={wm_rowid}, greek='{greek}', english='{english}', strongs={strongs}")
        roots = input(f"Enter new root for this {source} entry (q to quit): ").strip()
        if roots.lower() == "q":
            break
        if source == "NT":
            cursor.execute("UPDATE word_map SET roots=? WHERE rowid=?", (roots, wm_rowid))
        else:
            ot_cursor.execute("UPDATE parsings SET roots=? WHERE ident=?", (roots, wm_rowid))
        changed = True
        filled_count += 1

    changed = ensure_greek_root(cursor, roots, changed, strongs)
    
    if changed:
      input("Finished")
      conn.commit()
      ot_conn.commit()
      changed = False

conn.commit()
conn.close()
ot_conn.commit()
ot_conn.close()
print("All NT and OT roots verified in greek_roots, subs recursively ensured.")
