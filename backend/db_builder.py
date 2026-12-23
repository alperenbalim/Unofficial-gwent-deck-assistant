import json
import sqlite3
import os

RAW_DATA_PATH = r"C:\Users\alper\.gemini\antigravity-ide\brain\5ad062d1-f0e7-40a8-82f4-74ff98783e8d\scratch\cards_raw.json"
DB_PATH = r"c:\Users\alper\Projects\GwentAI\backend\gwent.db"

def init_db(conn):
    cursor = conn.cursor()
    
    # Create cards table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cards (
            id INTEGER PRIMARY KEY,
            art_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            set_name TEXT,
            type TEXT NOT NULL,
            armor INTEGER DEFAULT 0,
            color TEXT NOT NULL,
            power INTEGER DEFAULT 0,
            artist TEXT,
            rarity TEXT NOT NULL,
            faction TEXT NOT NULL,
            faction_secondary TEXT,
            provision INTEGER DEFAULT 0,
            ability TEXT,
            ability_html TEXT,
            flavor TEXT
        )
    """)
    
    # Create card categories table (many-to-many link)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS card_categories (
            card_id INTEGER,
            category TEXT NOT NULL,
            PRIMARY KEY (card_id, category),
            FOREIGN KEY (card_id) REFERENCES cards(id) ON DELETE CASCADE
        )
    """)
    
    # Create related cards table (many-to-many link)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS related_cards (
            card_id INTEGER,
            related_card_id INTEGER,
            PRIMARY KEY (card_id, related_card_id),
            FOREIGN KEY (card_id) REFERENCES cards(id) ON DELETE CASCADE
        )
    """)
    
    # Create meta_decks table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS meta_decks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            faction TEXT NOT NULL,
            leader_id INTEGER,
            stratagem_id INTEGER,
            description TEXT,
            playgwent_url TEXT UNIQUE,
            card_ids TEXT NOT NULL
        )
    """)
    
    conn.commit()

def build_database():
    if not os.path.exists(RAW_DATA_PATH):
        print(f"Error: Raw cards data not found at {RAW_DATA_PATH}")
        return
        
    print(f"Loading raw card data from {RAW_DATA_PATH}...")
    with open(RAW_DATA_PATH, "r", encoding="utf-8") as f:
        raw_json = json.load(f)
        
    cards_dict = raw_json.get("response", {})
    if not cards_dict:
        print("Error: No card data found in response block.")
        return
        
    print(f"Connecting to database at {DB_PATH}...")
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)
    
    cursor = conn.cursor()
    
    # Clear existing data to ensure a fresh import
    cursor.execute("DELETE FROM card_categories")
    cursor.execute("DELETE FROM related_cards")
    cursor.execute("DELETE FROM cards")
    
    inserted_cards_count = 0
    
    for key, card in cards_dict.items():
        try:
            # 1. Validation & Data Extraction
            card_id_raw = card.get("id", {}).get("card")
            art_id_raw = card.get("id", {}).get("art")
            
            if card_id_raw is None or art_id_raw is None:
                print(f"Warning: Skipping card with missing ID: {card}")
                continue
                
            # Safely cast IDs to integer
            card_id = int(card_id_raw)
            art_id = int(art_id_raw)
            
            name = str(card.get("name", "Unknown")).strip()
            
            attrs = card.get("attributes", {})
            set_name = str(attrs.get("set", "Unknown")).strip()
            card_type = str(attrs.get("type", "Unit")).strip()
            armor = int(attrs.get("armor", 0))
            color = str(attrs.get("color", "Bronze")).strip()
            power = int(attrs.get("power", 0))
            artist = str(attrs.get("artist", "Unknown")).strip()
            rarity = str(attrs.get("rarity", "Common")).strip()
            faction = str(attrs.get("faction", "Neutral")).strip()
            faction_secondary = str(attrs.get("factionSecondary", "")).strip()
            provision = int(attrs.get("provision", 0))
            
            ability = str(card.get("ability", "")).strip()
            ability_html = str(card.get("ability_html", "")).strip()
            flavor = str(card.get("flavor", "")).strip()
            
            # Security check: Ensure numerical bounds are reasonable
            if card_id <= 0 or art_id <= 0:
                print(f"Warning: Invalid ID range detected for card {name} (ID: {card_id}, Art ID: {art_id}). Skipping.")
                continue
                
            # 2. Insert card details securely using parameterized queries
            cursor.execute("""
                INSERT INTO cards (
                    id, art_id, name, set_name, type, armor, color, power, 
                    artist, rarity, faction, faction_secondary, provision, 
                    ability, ability_html, flavor
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                card_id, art_id, name, set_name, card_type, armor, color, power,
                artist, rarity, faction, faction_secondary or None, provision,
                ability, ability_html, flavor
            ))
            
            # 3. Parse and Insert Categories (split comma-separated list)
            category_raw = card.get("category", "")
            if category_raw:
                categories = [c.strip() for c in category_raw.split(",") if c.strip()]
                for cat in categories:
                    # Sanitize category strings
                    cat_clean = "".join(char for char in cat if char.isalnum() or char in [" ", "-", "'"])
                    cursor.execute("""
                        INSERT OR IGNORE INTO card_categories (card_id, category)
                        VALUES (?, ?)
                    """, (card_id, cat_clean))
            
            # 4. Parse and Insert Related Cards (comma-separated IDs)
            related_raw = attrs.get("related", "")
            if related_raw:
                related_ids = [r.strip() for r in related_raw.split(",") if r.strip()]
                for r_id_str in related_ids:
                    try:
                        r_id = int(r_id_str)
                        cursor.execute("""
                            INSERT OR IGNORE INTO related_cards (card_id, related_card_id)
                            VALUES (?, ?)
                        """, (card_id, r_id))
                    except ValueError:
                        print(f"Warning: Invalid related card ID format '{r_id_str}' for card {name}.")
                        
            inserted_cards_count += 1
            
        except Exception as e:
            print(f"Error processing card {key}: {e}")
            continue
            
    conn.commit()
    conn.close()
    
    print(f"Success! Built database at {DB_PATH}")
    print(f"Inserted {inserted_cards_count} cards.")
    
    # Automatically tag cards after building DB
    import tagger
    print("Running automatic AI tagging...")
    tagger.tag_cards()

if __name__ == "__main__":
    build_database()
