import sqlite3
import os
import re

DB_PATH = r"c:\Users\alper\Projects\GwentAI\backend\gwent.db"

# Dictionary of Keywords mapping to Tags
# Using regex for case-insensitivity and word boundaries
KEYWORD_RULES = {
    "Thinning": [
        r"summon a copy from your deck",
        r"play a( \w+)? card from your deck",
        r"draw a card",
        r"\becho\b",
        r"\btutor\b",
        r"look at the top \d+ cards from your deck", # e.g. Oneiromancy, Royal Decree etc.
        r"play a bronze"
    ],
    "Control": [
        r"\bdamage\b",
        r"\bdestroy\b",
        r"\block\b",
        r"\bpoison\b",
        r"\bbanish\b",
        r"\bpurify\b",
        r"\bmove\b",
        r"\bdrain\b",
        r"\bseize\b"
    ],
    "Engine": [
        r"at the end of your turn",
        r"whenever you play",
        r"fee:",
        r"charge:",
        r"timer \d+:",
        r"\bthrive\b",
        r"\bassimilate\b",
        r"\bsymbiosis\b"
    ],
    "Pointslam": [
        r"\bboost\b",
        r"\bspawn\b",
        r"\bvitality\b",
        r"\bheal\b"
    ]
}

def tag_cards():
    if not os.path.exists(DB_PATH):
        print(f"Error: Database not found at {DB_PATH}")
        return

    print(f"Connecting to database at {DB_PATH}...")
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Create card_tags table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS card_tags (
            card_id INTEGER,
            tag TEXT NOT NULL,
            PRIMARY KEY (card_id, tag),
            FOREIGN KEY (card_id) REFERENCES cards(id) ON DELETE CASCADE
        )
    """)
    
    # Clear existing tags in case of re-run
    cursor.execute("DELETE FROM card_tags")
    
    # Fetch all cards
    cursor.execute("SELECT id, name, ability, power, type FROM cards")
    cards = cursor.fetchall()
    
    tags_to_insert = []
    
    for card_id, name, ability, power, card_type in cards:
        if not ability:
            ability = ""
            
        ability_lower = ability.lower()
        assigned_tags = set()
        
        # Apply keyword matching
        for tag, patterns in KEYWORD_RULES.items():
            for pattern in patterns:
                if re.search(pattern, ability_lower):
                    assigned_tags.add(tag)
                    break # No need to check other patterns for the same tag
                    
        # Special Heuristic for Pointslam:
        # If a Unit card has no assigned tags and its base power is relatively high (e.g., >= 7),
        # it is purely a Pointslam card.
        if card_type == "Unit" and not assigned_tags and power and power >= 7:
            assigned_tags.add("Pointslam")
            
        # Optional: Some Leader abilities don't fit perfectly here, we can ignore or tag them too.
            
        for tag in assigned_tags:
            tags_to_insert.append((card_id, tag))
            
    # Insert tags into DB
    if tags_to_insert:
        cursor.executemany("INSERT INTO card_tags (card_id, tag) VALUES (?, ?)", tags_to_insert)
        conn.commit()
        
    print(f"Successfully tagged {len(tags_to_insert)} card-tag relationships.")
    
    # Print statistics
    cursor.execute("SELECT tag, count(*) FROM card_tags GROUP BY tag")
    stats = cursor.fetchall()
    print("\n--- Tag Statistics ---")
    for tag, count in stats:
        print(f"- {tag}: {count} cards")
        
    # Find untagged cards
    cursor.execute("""
        SELECT id, name FROM cards 
        WHERE id NOT IN (SELECT card_id FROM card_tags)
    """)
    untagged = cursor.fetchall()
    print(f"\n--- Untagged Cards ({len(untagged)}) ---")
    for c_id, c_name in untagged[:20]: # Print first 20
        print(f"- {c_name}")
    if len(untagged) > 20:
        print("... and more")
        
    # Find multi-tagged cards
    cursor.execute("""
        SELECT c.name, GROUP_CONCAT(ct.tag, ', ') 
        FROM cards c
        JOIN card_tags ct ON c.id = ct.card_id
        GROUP BY c.id
        HAVING COUNT(ct.tag) > 1
    """)
    multi_tagged = cursor.fetchall()
    print(f"\n--- Multi-Tagged Cards ({len(multi_tagged)}) ---")
    for c_name, tags in multi_tagged[:20]: # Print first 20
        print(f"- {c_name}: {tags}")
    if len(multi_tagged) > 20:
        print("... and more")
        
    conn.close()

if __name__ == "__main__":
    tag_cards()
