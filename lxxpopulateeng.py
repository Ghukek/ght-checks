import sqlite3
import re
import sys


# ----------------- Normalization Helpers -----------------

def normalize_word(word):
    """Strip 'to{' or 'of{' wrappers."""
    return re.sub(r'^(to|of)\{(.*)\}$', r'\2', word)

def strip_brackets(word):
    """Remove bracketed content [like this]."""
    return re.sub(r'\[.*?\]', '', word)

def reduce_pronoun_does(word):
    """
    Reduce words like:
    - he-does-say -> say
    - she-do-say -> say
    - they-run -> run
    - does-say -> say
    - is-running -> running
    Leaves other words untouched if nothing matches.
    """
    pronouns = {"he", "she", "it", "they", "we", "i", "you"}
    auxiliaries = {"do", "does", "is", "are"}

    parts = word.split("-")
    reduced_parts = [p for p in parts if p.lower() not in pronouns and p.lower() not in auxiliaries]

    return "-".join(reduced_parts) if reduced_parts else ""

def normalize_english_verb(option):
    """
    Split by /, normalize each part for comparison.
    Returns a set of fully reduced words only.
    """
    parts = option.split("/")
    normalized_parts = set()
    for p in parts:
        p = normalize_word(p)       # strip to{} / of{}
        p = strip_brackets(p)       # remove [brackets]
        p = reduce_pronoun_does(p) # reduce pronoun-does/do
        normalized_parts.add(p)
    return normalized_parts

def are_similar_words(a, b):
    """
    Determine if two reduced words are similar.
    For now, simple heuristic: exact match or trailing 's' difference.
    """
    a, b = a.lower(), b.lower()
    if a == b:
        return True
    if a + "s" == b or a == b + "s":
        return True
    return False

def select_english_option(options, word_map_counts):
    """
    options: list of original English strings
    word_map_counts: dict mapping original English -> count

    Returns:
        - For a single cluster: the original string with highest count
        - For multiple clusters: the original string that contains all reduced words, 
          with highest count, or "" if none qualifies
    """
    if not options:
        return ""

    # 1. Reduce words
    reduced_map = {}
    for o in options:
        reduced_word = next(iter(normalize_english_verb(o)))  # assume single word per part
        reduced_map.setdefault(reduced_word, []).append(o)

    reduced_words = list(reduced_map.keys())

    # 2. Cluster similar words
    clusters = []
    for rw in reduced_words:
        placed = False
        for cluster in clusters:
            if any(are_similar_words(rw, x) for x in cluster):
                cluster.append(rw)
                placed = True
                break
        if not placed:
            clusters.append([rw])

    if len(clusters) == 1:
        # Single cluster → pick best candidate by count
        cluster = clusters[0]
        candidates = [o for rw in cluster for o in reduced_map[rw]]

        # Prefer candidates whose original option exactly matches one of the reduced_words
        reduced_candidates = [o for o in candidates if o in reduced_words]

        if reduced_candidates:
            return max(reduced_candidates, key=lambda o: word_map_counts.get(o, 0))
        else:
            return max(candidates, key=lambda o: word_map_counts.get(o, 0))

    else:
        # Multiple clusters → look for original option that contains all reduced words
        all_cluster_words = [w for cluster in clusters for w in cluster]
        candidates = []
        for o in options:
            reduced_parts = set(next(iter(normalize_english_verb(p))) for p in o.split("/"))
            if all(word in reduced_parts for word in all_cluster_words):
                candidates.append(o)

        if candidates:
            return max(candidates, key=lambda o: word_map_counts.get(o, 0))

    # No valid option found → blank
    return ""

# ----------------- Raw Formatting Helpers -----------------

import difflib

def _case_style(old_english, old_raw):
    """
    Determine the capitalization style used by old_raw.

    Returns:
        "lower"
        "upper"
        "capitalized"
        "mixed"
    """

    old_letters = [
        char
        for char in old_english
        if char.isalpha()
    ]

    raw_letters = [
        char
        for char in old_raw
        if char.isalpha()
    ]

    if not old_letters or not raw_letters:
        return "lower"

    # If everything in raw is uppercase.
    if all(char.isupper() for char in raw_letters):
        return "upper"

    # If everything is lowercase.
    if all(char.islower() for char in raw_letters):
        return "lower"

    # If the first letter is uppercase and the rest are lowercase.
    if (
        raw_letters[0].isupper()
        and all(char.islower() for char in raw_letters[1:])
    ):
        return "capitalized"

    return "mixed"


def _apply_case_style(text, style):
    """
    Apply the capitalization style of the old raw value
    to the new English value.
    """

    if style == "upper":
        return text.upper()

    if style == "lower":
        return text.lower()

    if style == "capitalized":

        chars = list(text)

        for i, char in enumerate(chars):

            if char.isalpha():
                chars[i] = char.upper()
                break

        for i in range(len(chars)):

            if chars[i].isalpha():

                # Everything after the first letter is lowercase.
                if not (
                    i == next(
                        j
                        for j, c in enumerate(chars)
                        if c.isalpha()
                    )
                ):
                    chars[i] = chars[i].lower()

        return "".join(chars)

    return text


def _get_raw_formatting(
    old_english,
    old_raw,
):
    """
    Compare old English and old raw and determine which
    characters are formatting supplied by raw.

    The comparison is case-insensitive so that capitalization
    is treated as formatting rather than as a textual change.

    Returns:

        kept:
            Characters from old English that actually appear
            in old raw, together with their raw representation.

        inserted:
            Characters appearing in raw that do not exist in
            English, together with their position.

        deleted:
            Characters present in English but absent from raw.
    """

    old_lower = old_english.lower()
    raw_lower = old_raw.lower()

    matcher = difflib.SequenceMatcher(
        None,
        old_lower,
        raw_lower,
        autojunk=False,
    )

    kept = {}
    inserted = []
    deleted = set()

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():

        if tag == "equal":

            for old_index, raw_index in zip(
                range(i1, i2),
                range(j1, j2),
            ):
                kept[old_index] = old_raw[raw_index]

        elif tag == "delete":

            for old_index in range(i1, i2):
                deleted.add(old_index)

        elif tag == "insert":

            inserted.append(
                (
                    i1,
                    old_raw[j1:j2],
                )
            )

        elif tag == "replace":

            # A true replacement is unusual here. Treat the
            # old English characters as missing and preserve
            # the raw characters as formatting.
            for old_index in range(i1, i2):
                deleted.add(old_index)

            inserted.append(
                (
                    i1,
                    old_raw[j1:j2],
                )
            )

    return kept, inserted, deleted


def _map_old_position_to_new(
    old_position,
    old_english,
    new_english,
):
    """
    Map a character/boundary position in old English to
    the corresponding position in new English.

    This allows punctuation occurring inside the old word
    to remain approximately in the same relative location
    after the English word changes.
    """

    if old_position <= 0:
        return 0

    if old_position >= len(old_english):
        return len(new_english)

    old_lower = old_english.lower()
    new_lower = new_english.lower()

    matcher = difflib.SequenceMatcher(
        None,
        old_lower,
        new_lower,
        autojunk=False,
    )

    opcodes = matcher.get_opcodes()

    for tag, i1, i2, j1, j2 in opcodes:

        if i1 <= old_position <= i2:

            if tag == "equal":

                return j1 + (old_position - i1)

            if tag == "delete":

                return j1

            if tag == "insert":

                return j2

            if tag == "replace":

                old_length = i2 - i1
                new_length = j2 - j1

                if old_length <= 0:
                    return j1

                ratio = (
                    (old_position - i1)
                    / old_length
                )

                return j1 + round(
                    ratio * new_length
                )

    return len(new_english)


def update_raw(
    old_english,
    old_raw,
    new_english,
):
    """
    Create a new raw value by transferring the formatting
    of old_raw onto new_english.

    Examples:

        children, / children / offspring
            -> offspring,

        Children, / children / offspring
            -> Offspring,

        of{children / of{children} / of{offspring}
            -> of{offspring

        children} / children} / offspring}
            -> offspring}
    """

    if new_english is None:
        return new_english

    if old_english is None:
        return new_english

    if old_raw is None:
        old_raw = old_english

    # If there is no old English value, there is nothing
    # meaningful from which to derive formatting.
    if old_english == "":
        return new_english

    kept, inserted, deleted = _get_raw_formatting(
        old_english,
        old_raw,
    )

    # --------------------------------------------------
    # Determine capitalization.
    # --------------------------------------------------

    case_style = _case_style(
        old_english,
        old_raw,
    )

    result = _apply_case_style(
        new_english,
        case_style,
    )

    # --------------------------------------------------
    # Remove characters that existed in old English but
    # were absent from old raw.
    #
    # Example:
    #
    # old English: of{children}
    # old raw:     of{children
    #
    # The final } is deleted from the new English too.
    # --------------------------------------------------

    if deleted:

        chars = list(result)

        # Map old deleted positions to the new English.
        new_positions = []

        for old_position in deleted:

            new_position = _map_old_position_to_new(
                old_position,
                old_english,
                result,
            )

            new_positions.append(new_position)

        for position in sorted(
            set(new_positions),
            reverse=True,
        ):

            if 0 <= position < len(chars):
                chars.pop(position)

        result = "".join(chars)

    # --------------------------------------------------
    # Insert punctuation which existed in raw but not
    # in English.
    # --------------------------------------------------

    for old_position, text in reversed(inserted):

        new_position = _map_old_position_to_new(
            old_position,
            old_english,
            result,
        )

        new_position = max(
            0,
            min(new_position, len(result))
        )

        result = (
            result[:new_position]
            + text
            + result[new_position:]
        )

    return result

# ----------------- Update Script -----------------

import sqlite3
import json
import os

def update_entries(
    lxx_path="lxx.db",
    concordance_path="concordance.db",
    pcodeormac="pcode",
    switches_path="accepted_switches.json"
):
    # --- Load or initialize accepted switches ---
    if os.path.exists(switches_path):
        with open(switches_path, "r", encoding="utf-8") as f:
            accepted_switches = json.load(f)
    else:
        accepted_switches = {}

    def save_switches():
        # Only save the keys where value is False
        rejected_keys = {k: v for k, v in accepted_switches.items() if v is False}
        with open(switches_path, "w", encoding="utf-8") as f:
            json.dump(rejected_keys, f, ensure_ascii=False, indent=2)

    # --- Connect to databases ---
    lxx = sqlite3.connect(lxx_path)
    conc = sqlite3.connect(concordance_path)
    lxx_cur = lxx.cursor()
    conc_cur = conc.cursor()

    # --- Load word_map into memory ---
    if pcodeormac == "pcode":
        conc_cur.execute("SELECT greek, english, ident, pcode, strongs, count FROM word_map")
    else:
        conc_cur.execute("SELECT greek, english, ident, mac, strongs, count FROM parsings")
    word_map = {}
    for greek, english, ident, pcode, strongs, count in conc_cur.fetchall():
        word_map.setdefault(greek, []).append((english, ident, pcode, strongs, count))

    # --- Iterate entries ---
    lxx_cur.execute("SELECT rowid, greek, english, raw FROM entries")
    entries = lxx_cur.fetchall()

    for rowid, greek, english, raw in entries:
        if rowid % 10000 == 0:
            print(rowid)
        matches = word_map.get(greek, [])
        if not matches:
            continue

        cont = ""
        if len(matches) == 1:
            eng, ident, _, _, _ = matches[0]
            if eng == None:
                continue
            key = f"{english}|{eng}"  # JSON-friendly string key

            if key in accepted_switches:
                choice = accepted_switches[key]
                if choice is False:
                    #print(f"Skipping rejected switch {english} → {eng}")
                    save_switches()
                    continue
                elif choice is True:
                    cont = "y"
            elif english != eng and english != "":
                cont = input(f"Change {english} to {eng}? (y/n) ").strip().lower()
                accepted_switches[key] = (cont == "y")
                save_switches()

            if english == "" or cont == "y" or accepted_switches.get(key):
                print(f"Switching {english} to {eng}.")
                new_raw = update_raw(
                    english,
                    raw,
                    eng,
                )
                print(f"And {raw} to {new_raw}.")

                lxx_cur.execute("""
                    UPDATE entries
                    SET english=?, raw=?, ident=?
                    WHERE rowid=?
                """, (
                    eng,
                    new_raw,
                    ident,
                    rowid,
                ))
            continue

        if any(m[0] == None for m in matches):
            continue

        # --- Multiple matches ---
        pcodes = {m[2] for m in matches}
        strongs = {m[3] for m in matches}

        if len(pcodes) == 1 and len(strongs) == 1:
            eng_options = [m[0] for m in matches]
            if english in eng_options:
                #print(f"Skipping {english}")
                continue
            counts = {m[0]: (m[4] if m[4] is not None else 0) for m in matches} # count column

            selected = select_english_option(eng_options, counts)
            key = f"{english}|{selected}"

            if selected:
                if key in accepted_switches:
                    choice = accepted_switches[key]
                    if choice is False:
                        #print(f"Skipping rejected switch {english} → {selected}")
                        continue
                    elif choice is True:
                        cont = "y"
                elif english != selected and english != "":
                    cont = input(f"Change {english} to {selected}? (y/n) ").strip().lower()
                    accepted_switches[key] = (cont == "y")
                    save_switches()

                if english == "" or cont == "y" or accepted_switches.get(key):
                    print(f"Switching {english} to {selected}.")
                    ident = next(m[1] for m in matches if m[0] == selected)
                    new_raw = update_raw(
                        english,
                        raw,
                        selected,
                    )
                    print(f"And {raw} to {new_raw}.")

                    lxx_cur.execute("""
                        UPDATE entries
                        SET english=?, raw=?, ident=?
                        WHERE rowid=?
                    """, (
                        selected,
                        new_raw,
                        ident,
                        rowid,
                    ))
                continue

        # --- Fallback if no English ---
#        if english == "":
#            lxx_cur.execute("SELECT english, ident FROM word_map WHERE greek=?", (greek,))
#            row = lxx_cur.fetchone()
#
#            if row is None:
#                total_count = sum(m[4] for m in matches)
#                lxx_cur.execute("""
#                    INSERT INTO word_map (english, greek, count, pcode, strongs, roots, gcode, ident)
#                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
#                """, ("", greek, total_count, "", 0, "", 0, 0))
#                eng_value = ""
#                ident_value = ""
#            else:
#                eng_value = (row[0] or "").strip()
#                ident_value = row[1]
#
#            lxx_cur.execute("""
#                UPDATE entries
#                SET english=?, raw=?, ident=?
#                WHERE rowid=?
#            """, (eng_value, eng_value, ident_value, rowid))
#            continue

    # --- Final save ---
    save_switches()
    lxx.commit()
    lxx.close()
    conc.close()
    print(f"✅ Saved accepted_switches to {switches_path}")

if __name__ == "__main__":
    lxx_path = sys.argv[1] if len(sys.argv) > 1 else "lxx.db"
    concordance_path = sys.argv[2] if len(sys.argv) > 2 else "concordance.db"
    update_entries(lxx_path, concordance_path)
    update_entries(lxx_path, "lxx-wh.db", "mac")
