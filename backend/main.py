from contextlib import asynccontextmanager
from fastapi import FastAPI, Query, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Optional
import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "gwent.db")

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# Automatic DB validation check on start
@asynccontextmanager
async def lifespan(app: FastAPI):
    if not os.path.exists(DB_PATH):
        print(f"CRITICAL ERROR: Database file not found at {DB_PATH}. Please run db_builder.py first.")
    else:
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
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
            conn.close()
            print("meta_decks database table initialized or verified successfully.")
        except Exception as e:
            print(f"ERROR initializing meta_decks table on startup: {e}")
    yield

app = FastAPI(title="Gwent AI Deckbuilder API", version="1.0.0", lifespan=lifespan)

# Enable CORS for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # For local setup
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Response Models
class CardResponse(BaseModel):
    id: int
    art_id: int
    name: str
    set_name: Optional[str]
    type: str
    armor: int
    color: str
    power: int
    artist: Optional[str]
    rarity: str
    faction: str
    faction_secondary: Optional[str]
    provision: int
    ability: Optional[str]
    ability_html: Optional[str]
    flavor: Optional[str]
    categories: List[str]

class DeckValidationRequest(BaseModel):
    leader_id: Optional[int] = None
    stratagem_id: Optional[int] = None
    card_ids: List[int] = Field(default_factory=list)

class ValidationStats(BaseModel):
    total_cards: int
    unit_count: int
    provisions_used: int
    provision_limit: int
    gold_count: int
    bronze_count: int

class DeckValidationResponse(BaseModel):
    is_valid: bool
    errors: List[str]
    stats: ValidationStats

class DeckRecommendationRequest(BaseModel):
    leader_id: int
    faction: str
    current_deck: List[int]
    missing_count: int

class RecommendedCard(BaseModel):
    card_id: int
    name: str
    type: str
    provision: int
    full_card: dict

class SlotRecommendation(BaseModel):
    slot: str
    cards: List[RecommendedCard]

class DeckRecommendationResponse(BaseModel):
    recommendations: List[SlotRecommendation]

# Endpoints
@app.get("/api/factions", response_model=List[str])
def get_factions():
    """Get all unique factions in the game."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT faction FROM cards WHERE faction != '' ORDER BY faction")
    factions = [row["faction"] for row in cursor.fetchall()]
    conn.close()
    return factions

@app.get("/api/categories", response_model=List[str])
def get_categories():
    """Get all unique card categories/tags (e.g. Witcher, Mage)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT category FROM card_categories ORDER BY category")
    categories = [row["category"] for row in cursor.fetchall()]
    conn.close()
    return categories

@app.get("/api/cards")
def get_cards(
    search: Optional[str] = Query(None, description="Search by card name, ability or flavor"),
    faction: Optional[str] = Query(None, description="Filter by faction"),
    type: Optional[str] = Query(None, description="Filter by type (Unit, Special, Artifact, Stratagem, etc.)"),
    color: Optional[str] = Query(None, description="Filter by color (Gold, Bronze, Leader)"),
    rarity: Optional[str] = Query(None, description="Filter by rarity"),
    category: Optional[str] = Query(None, description="Filter by category/tag"),
    provision_min: Optional[int] = Query(None, ge=0),
    provision_max: Optional[int] = Query(None, ge=0),
    power_min: Optional[int] = Query(None, ge=0),
    power_max: Optional[int] = Query(None, ge=0),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0)
):
    """Retrieve cards with extensive filtering capabilities."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    query_parts = ["1=1"]
    params = []
    
    # Do not return Leader cards or Stratagems by default unless color/type is explicitly queried
    if not color and not type:
        query_parts.append("color != 'Leader' AND type != 'Stratagem'")
    
    if search:
        query_parts.append("(name LIKE ? OR ability LIKE ? OR flavor LIKE ?)")
        search_param = f"%{search}%"
        params.extend([search_param, search_param, search_param])
        
    if faction:
        query_parts.append("(faction = ? OR faction_secondary = ?)")
        params.extend([faction, faction])
        
    if type:
        query_parts.append("type = ?")
        params.append(type)
        
    if color:
        query_parts.append("color = ?")
        params.append(color)
        
    if rarity:
        query_parts.append("rarity = ?")
        params.append(rarity)
        
    if provision_min is not None:
        query_parts.append("provision >= ?")
        params.append(provision_min)
        
    if provision_max is not None:
        query_parts.append("provision <= ?")
        params.append(provision_max)
        
    if power_min is not None:
        query_parts.append("power >= ?")
        params.append(power_min)
        
    if power_max is not None:
        query_parts.append("power <= ?")
        params.append(power_max)

    if category:
        query_parts.append("id IN (SELECT card_id FROM card_categories WHERE category = ?)")
        params.append(category)
        
    where_clause = " AND ".join(query_parts)
    sql = f"""
        SELECT * FROM cards 
        WHERE {where_clause} 
        ORDER BY provision DESC, name ASC 
        LIMIT ? OFFSET ?
    """
    params.extend([limit, offset])
    
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    
    # Fetch categories for the returned cards
    cards = []
    for row in rows:
        card_id = row["id"]
        cursor.execute("SELECT category FROM card_categories WHERE card_id = ?", (card_id,))
        cats = [c_row["category"] for c_row in cursor.fetchall()]
        
        cards.append({
            "id": row["id"],
            "art_id": row["art_id"],
            "name": row["name"],
            "set_name": row["set_name"],
            "type": row["type"],
            "armor": row["armor"],
            "color": row["color"],
            "power": row["power"],
            "artist": row["artist"],
            "rarity": row["rarity"],
            "faction": row["faction"],
            "faction_secondary": row["faction_secondary"],
            "provision": row["provision"],
            "ability": row["ability"],
            "ability_html": row["ability_html"],
            "flavor": row["flavor"],
            "categories": cats
        })
        
    conn.close()
    return cards

@app.get("/api/leaders", response_model=List[CardResponse])
def get_leaders(faction: Optional[str] = None):
    """Retrieve all Leader Abilities, optionally filtered by faction."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    sql = "SELECT * FROM cards WHERE color = 'Leader'"
    params = []
    if faction:
        sql += " AND faction = ?"
        params.append(faction)
        
    sql += " ORDER BY name ASC"
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    
    leaders = []
    for row in rows:
        cursor.execute("SELECT category FROM card_categories WHERE card_id = ?", (row["id"],))
        cats = [c_row["category"] for c_row in cursor.fetchall()]
        leaders.append({**dict(row), "categories": cats})
        
    conn.close()
    return leaders

@app.get("/api/stratagems", response_model=List[CardResponse])
def get_stratagems():
    """Retrieve all Stratagem cards."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM cards WHERE type = 'Stratagem' ORDER BY name ASC")
    rows = cursor.fetchall()
    
    stratagems = []
    for row in rows:
        cursor.execute("SELECT category FROM card_categories WHERE card_id = ?", (row["id"],))
        cats = [c_row["category"] for c_row in cursor.fetchall()]
        stratagems.append({**dict(row), "categories": cats})
        
    conn.close()
    return stratagems

@app.post("/api/validate", response_model=DeckValidationResponse)
def validate_deck(deck: DeckValidationRequest):
    """Validate a deck against standard Gwent deckbuilding rules."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    errors = []
    
    # 1. Fetch Leader details
    leader = None
    provision_limit = 150  # Base provisions
    leader_faction = None
    
    if deck.leader_id:
        cursor.execute("SELECT * FROM cards WHERE id = ? AND color = 'Leader'", (deck.leader_id,))
        row = cursor.fetchone()
        if row:
            leader = dict(row)
            provision_limit += leader["provision"]
            leader_faction = leader["faction"]
        else:
            errors.append(f"Invalid Leader ID: {deck.leader_id}")
    else:
        errors.append("Leader Ability is required.")
        
    # 2. Fetch Stratagem details
    stratagem = None
    if deck.stratagem_id:
        cursor.execute("SELECT * FROM cards WHERE id = ? AND type = 'Stratagem'", (deck.stratagem_id,))
        row = cursor.fetchone()
        if not row:
            errors.append(f"Invalid Stratagem ID: {deck.stratagem_id}")
            
    # 3. Fetch Deck Cards details
    cards = []
    if deck.card_ids:
        # Prevent SQL injection by parameterizing the IN clause
        placeholders = ",".join("?" for _ in deck.card_ids)
        cursor.execute(f"SELECT * FROM cards WHERE id IN ({placeholders})", deck.card_ids)
        rows = cursor.fetchall()
        
        # Mapping to easily fetch duplicate cards (since SELECT IN only returns unique rows)
        cards_by_id = {row["id"]: dict(row) for row in rows}
        for card_id in deck.card_ids:
            if card_id in cards_by_id:
                cards.append(cards_by_id[card_id])
            else:
                errors.append(f"Card ID {card_id} not found in database.")
                
    conn.close()
    
    # Statistics counts
    total_cards = len(cards)
    unit_count = sum(1 for c in cards if c["type"] == "Unit")
    provisions_used = sum(c["provision"] for c in cards)
    gold_count = sum(1 for c in cards if c["color"] == "Gold")
    bronze_count = sum(1 for c in cards if c["color"] == "Bronze")
    
    # Apply Gwent Validation Rules
    if total_cards < 25:
        errors.append(f"Deck contains {total_cards} cards. It must contain at least 25 cards.")
        
    if unit_count < 13:
        errors.append(f"Deck contains {unit_count} units. It must contain at least 13 unit cards.")
        
    if provisions_used > provision_limit:
        errors.append(f"Provisions limit exceeded: {provisions_used} / {provision_limit} provisions used.")
        
    # Copy count constraints (Gold max 1, Bronze max 2)
    card_counts = {}
    for c in cards:
        c_id = c["id"]
        card_counts[c_id] = card_counts.get(c_id, 0) + 1
        
    for c in cards:
        c_id = c["id"]
        count = card_counts[c_id]
        if c["color"] == "Gold" and count > 1:
            err_msg = f"Multiple copies of Gold card '{c['name']}' found. Gold cards are limited to 1 copy."
            if err_msg not in errors:
                errors.append(err_msg)
        elif c["color"] == "Bronze" and count > 2:
            err_msg = f"Too many copies of Bronze card '{c['name']}' ({count} copies). Bronze cards are limited to 2 copies."
            if err_msg not in errors:
                errors.append(err_msg)
                
    # Faction Compatibility validation
    if leader_faction:
        for c in cards:
            c_fac = c["faction"]
            c_sec = c["faction_secondary"]
            
            # A card is valid if it belongs to Neutral, or if its faction (or secondary faction) matches the leader's faction
            is_compatible = (
                c_fac == "Neutral" or 
                c_fac == leader_faction or 
                (c_sec and c_sec == leader_faction)
            )
            if not is_compatible:
                errors.append(f"Card '{c['name']}' ({c_fac}) is not compatible with a {leader_faction} leader.")
                
    is_valid = len(errors) == 0
    
    return {
        "is_valid": is_valid,
        "errors": errors,
        "stats": {
            "total_cards": total_cards,
            "unit_count": unit_count,
            "provisions_used": provisions_used,
            "provision_limit": provision_limit,
            "gold_count": gold_count,
            "bronze_count": bronze_count
        }
    }

# --- AI Recommendation Logic ---
gwent_recommender = None

def get_recommender():
    global gwent_recommender
    if gwent_recommender is None:
        import sys
        sys.path.append(os.path.dirname(__file__))
        try:
            from Gwent_Deck_Model import Config, GwentRecommender
            cfg = Config()
            gwent_recommender = GwentRecommender(cfg.BEST_MODEL_PATH, cfg)
            print("Successfully loaded Gwent AI Synergy Model.")
        except Exception as e:
            print(f"Error loading AI model: {e}")
            raise HTTPException(status_code=500, detail="AI Model could not be loaded.")
    return gwent_recommender

@app.post("/api/recommend", response_model=DeckRecommendationResponse)
def recommend_cards(req: DeckRecommendationRequest):
    """Get AI recommendations for missing cards in a deck.
    
    Pipeline:
      1. Transformer -> top-20 sinerji adayı (ham logit sıralaması)
      2. Rule Engine -> Gwent kuralları filtresi + skor yeniden sıralama
      3. Son top-5 sonuç UI'a döner
    """
    from rule_engine import build_context, apply_rules

    rec = get_recommender()
    conn = get_db_connection()
    cursor = conn.cursor()

    # Lider provizyon bonusu
    cursor.execute("SELECT provision FROM cards WHERE id = ?", (req.leader_id,))
    leader_row = cursor.fetchone()
    if not leader_row:
        conn.close()
        raise HTTPException(status_code=400, detail="Invalid leader ID.")

    leader_bonus = leader_row["provision"]
    max_provision = 150 + leader_bonus

    # Mevcut destede kullanılan provizyon
    current_prov = 0
    if req.current_deck:
        placeholders = ",".join("?" * len(req.current_deck))
        cursor.execute(
            f"SELECT SUM(provision) FROM cards WHERE id IN ({placeholders})",
            req.current_deck,
        )
        row = cursor.fetchone()
        current_prov = row[0] or 0

    # ---- 1. Transformer: top-20 ham öneri ----
    deck_to_predict = [req.leader_id] + req.current_deck
    try:
        raw_results = rec.recommend_replacements(
            current_deck=deck_to_predict,
            missing_count=req.missing_count,
            faction=req.faction,
            max_provision=max_provision,
            top_k=20,          # Kural motoru için geniş havuz
        )
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=f"Model inference failed: {e}")

    # ---- 2. Rule Engine bağlamını oluştur ----
    ctx = build_context(
        leader_id=req.leader_id,
        faction=req.faction,
        current_deck_ids=req.current_deck,
        missing_count=req.missing_count,
        provisions_used=current_prov,
        max_provision=max_provision,
        conn=conn,
    )

    # ---- 3. Her slot için kuralları uygula ve DB verisini ekle ----
    response_recommendations = []
    # Çeşitlilik için: her slot için seçilen Top-1 kartı bir sonraki slota yasak listesi olarak geç
    excluded_ids: set = set()

    for slot_key, raw_cards in raw_results.items():
        # Transformer'ın verdiği adayları normalise ederek score'a çevir
        n = len(raw_cards)
        candidates_with_score = []
        for rank, card in enumerate(raw_cards):
            score = (n - rank) / max(n, 1)
            candidates_with_score.append({**card, "score": score})

        # Rule Engine: kurallar + nihai Gold-öncelikli skor + diversity
        filtered = apply_rules(
            candidates=candidates_with_score,
            ctx=ctx,
            conn=conn,
            top_k=5,
            excluded_ids=excluded_ids,
        )

        # Bu slotun Top-1 seçimini bir sonraki slota yasak listesine ekle
        if filtered:
            top_pick = filtered[0]
            top_pick_id = top_pick["card_id"]
            excluded_ids.add(top_pick_id)
            # Context'i güncelle: seçilen kartın provisyonunu kullanıldı say
            ctx.provisions_used += top_pick.get("provision", 0)
            ctx.missing_count = max(0, ctx.missing_count - 1)
            # Seçilen kartın adını current_card_names'e ekle (Shupe/Renfri kuralları için)
            ctx.current_card_names.add((top_pick.get("name") or "").lower())

        # Tam kart verisini resolve et (UI'ın beklediği format)
        slot_cards = []
        for c in filtered:
            full_card = resolve_card_ids([c["card_id"]], conn)
            if full_card:
                fc = full_card[0]
                slot_cards.append({
                    "card_id":   c["card_id"],
                    "name":      c.get("name", "?"),
                    "type":      c.get("type", "?"),
                    "provision": c.get("provision", 0),
                    "color":     fc.get("color", "Bronze"),
                    "full_card": fc,
                })

        response_recommendations.append({
            "slot":  slot_key,
            "cards": slot_cards,
        })

    conn.close()
    return {"recommendations": response_recommendations}



# In-memory status tracker for sync progress
SYNC_STATUS = {
    "status": "idle", # "idle" | "running" | "completed" | "failed"
    "progress": 0,
    "total": 0,
    "message": ""
}

def resolve_faction_name(abbrev: str) -> str:
    abbrev_upper = abbrev.upper().strip()
    if abbrev_upper in ["SK", "SKELLIGE"]: return "Skellige"
    elif abbrev_upper in ["NR", "NORTHERN REALMS"]: return "Northern Realms"
    elif abbrev_upper in ["MO", "MONSTER", "MONSTERS"]: return "Monster"
    elif abbrev_upper in ["NG", "NILFGAARD"]: return "Nilfgaard"
    elif abbrev_upper in ["ST", "SCOIATAEL"]: return "Scoiatael"
    elif abbrev_upper in ["SY", "SYNDICATE"]: return "Syndicate"
    return "Neutral"

def bg_sync_meta_decks(sheet_url: str):
    global SYNC_STATUS
    import urllib.request
    import zipfile
    import io
    import re
    import json
    import xml.etree.ElementTree as ET
    
    SYNC_STATUS["status"] = "running"
    SYNC_STATUS["progress"] = 0
    SYNC_STATUS["total"] = 0
    SYNC_STATUS["message"] = "Fetching Google Sheets data..."
    
    try:
        # Convert spreadsheet URL to XLSX export URL
        id_match = re.search(r'/d/([a-zA-Z0-9-_]+)', sheet_url)
        if not id_match:
            raise ValueError("Invalid Google Sheets URL format. Could not extract spreadsheet ID.")
        spreadsheet_id = id_match.group(1)
        xlsx_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=xlsx"
        
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        request = urllib.request.Request(xlsx_url, headers=headers)
        with urllib.request.urlopen(request) as response:
            xlsx_data = response.read()
            
        with zipfile.ZipFile(io.BytesIO(xlsx_data)) as z:
            # 1. Parse shared strings
            shared_strings = []
            if "xl/sharedStrings.xml" in z.namelist():
                ss_data = z.read("xl/sharedStrings.xml")
                root = ET.fromstring(ss_data)
                ns = {'ns': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                for si in root.findall('ns:si', ns):
                    t_elem = si.find('ns:t', ns)
                    if t_elem is not None and t_elem.text:
                        shared_strings.append(t_elem.text)
                    else:
                        shared_strings.append("")
                        
            # 2. Parse workbook.xml to get all sheet names and rIds in order
            sheets_info = []
            if "xl/workbook.xml" in z.namelist():
                wb_content = z.read("xl/workbook.xml")
                wb_root = ET.fromstring(wb_content)
                wb_ns = {'ns': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                for sheet in wb_root.findall('.//ns:sheet', wb_ns):
                    sheets_info.append({
                        'name': sheet.get('name'),
                        'sheet_id': sheet.get('sheetId'),
                        'r_id': sheet.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
                    })
                    
            if not sheets_info:
                raise ValueError("No worksheets found inside the workbook.")
                
            # 3. Read workbook relationship targets to resolve sheet XML paths
            rels_map = {}
            if "xl/_rels/workbook.xml.rels" in z.namelist():
                rels_content = z.read("xl/_rels/workbook.xml.rels")
                rels_root = ET.fromstring(rels_content)
                rel_ns = {'ns': 'http://schemas.openxmlformats.org/package/2006/relationships'}
                for rel in rels_root.findall('ns:Relationship', rel_ns):
                    rels_map[rel.get('Id')] = rel.get('Target')
                    
            decks_to_import = []
            all_cols = [chr(i) for i in range(ord('A'), ord('Z')+1)]
            
            # Loop through all worksheets in the workbook
            for sheet_item in sheets_info:
                sheet_name = sheet_item['name']
                r_id = sheet_item['r_id']
                
                target_path = rels_map.get(r_id, "")
                if not target_path:
                    continue
                if not target_path.startswith("xl/"):
                    target_path = "xl/" + target_path
                    
                if target_path not in z.namelist():
                    continue
                    
                # Parse worksheet relationships for hyperlinks
                sheet_rels = {}
                sheet_file_name = target_path.split('/')[-1]
                sheet_rels_file = f"xl/worksheets/_rels/{sheet_file_name}.rels"
                if sheet_rels_file in z.namelist():
                    rels_data = z.read(sheet_rels_file)
                    root = ET.fromstring(rels_data)
                    rel_ns = {'ns': 'http://schemas.openxmlformats.org/package/2006/relationships'}
                    for rel in root.findall('ns:Relationship', rel_ns):
                        sheet_rels[rel.get('Id')] = rel.get('Target')
                        
                # Parse worksheet grid
                sheet_data = z.read(target_path)
                root = ET.fromstring(sheet_data)
                ns = {'ns': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                
                grid = {}
                for row in root.findall('.//ns:row', ns):
                    row_num = int(row.get('r'))
                    for c in row.findall('ns:c', ns):
                        ref = c.get('r')
                        match = re.match(r'([A-Z]+)([0-9]+)', ref)
                        if not match:
                            continue
                        col_name = match.group(1)
                        t = c.get('t')
                        v_elem = c.find('ns:v', ns)
                        val = ""
                        if v_elem is not None and v_elem.text:
                            val = v_elem.text
                            if t == 's':
                                idx = int(val)
                                if idx < len(shared_strings):
                                    val = shared_strings[idx]
                        grid[(row_num, col_name)] = val
                        
                cell_hyperlinks = {}
                for hl in root.findall('.//ns:hyperlink', ns):
                    ref = hl.get('ref')
                    r_id_hl = hl.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
                    if r_id_hl in sheet_rels:
                        cell_hyperlinks[ref] = sheet_rels[r_id_hl]
                        
                max_row = max(coord[0] for coord in grid.keys()) if grid else 0
                if max_row == 0:
                    continue
                    
                # Header detection for this worksheet
                header_row_num = None
                header_indices = {}
                has_headers = False
                
                for r in range(1, min(6, max_row + 1)):
                    row_vals = {col: grid.get((r, col), "").strip() for col in all_cols}
                    has_link = any("playgwent.com" in val for val in row_vals.values())
                    has_hl = any(f"{col}{r}" in cell_hyperlinks and "playgwent.com" in cell_hyperlinks[f"{col}{r}"] for col in all_cols)
                    
                    if not has_link and not has_hl:
                        for col, val in row_vals.items():
                            val_lower = val.lower()
                            if "link" in val_lower or "url" in val_lower:
                                header_indices["link"] = col
                            elif "name" in val_lower or "deck" in val_lower:
                                header_indices["name"] = col
                            elif "faction" in val_lower:
                                header_indices["faction"] = col
                                
                        if len(header_indices) >= 2 or "link" in header_indices:
                            header_row_num = r
                            has_headers = True
                            break
                            
                data_start_row = (header_row_num + 1) if has_headers else 1
                
                for r in range(data_start_row, max_row + 1):
                    row_vals = {col: grid.get((r, col), "").strip() for col in all_cols}
                    if not any(row_vals.values()):
                        continue
                        
                    row_links = []
                    # Check cell hyperlinks
                    for col in all_cols:
                        hl = cell_hyperlinks.get(f"{col}{r}", "")
                        if hl and "playgwent.com" in hl:
                            row_links.append((col, hl, row_vals.get(col, "")))
                    # Check plain text values in cells
                    for col, val in row_vals.items():
                        if "playgwent.com" in val:
                            url_match = re.search(r'(https?://[^\s",]+playgwent\.com[^\s",]*)', val)
                            if url_match:
                                row_links.append((col, url_match.group(1), ""))
                                
                    if not row_links:
                        continue
                        
                    # Deduplicate same playgwent links in the same row
                    unique_row_links = {}
                    for col, link_url, cell_text in row_links:
                        norm_url = link_url.strip().lower()
                        if norm_url not in unique_row_links:
                            unique_row_links[norm_url] = (col, link_url, cell_text)
                            
                    for col, link_url, cell_text in unique_row_links.values():
                        # Resolve Faction
                        faction = "Neutral"
                        if has_headers and "faction" in header_indices:
                            faction = resolve_faction_name(row_vals[header_indices["faction"]])
                        else:
                            for val in row_vals.values():
                                if val.upper() in ["SK", "NR", "MO", "NG", "ST", "SY", "SKELLIGE", "MONSTERS", "MONSTER", "NILFGAARD", "NORTHERN REALMS", "SCOIATAEL", "SYNDICATE"]:
                                    faction = resolve_faction_name(val)
                                    break
                                    
                        # Resolve Name
                        name = ""
                        generic_titles = ["link", "deck link", "url", "click here", "gwent: the witcher card game", "playgwent", "gwent: the witcher card game (playgwent.com)", "playgwent.com"]
                        
                        if has_headers:
                            if cell_text and not any(gt in cell_text.lower() for gt in generic_titles):
                                name = cell_text
                            if not name and "name" in header_indices:
                                name = row_vals[header_indices["name"]]
                            if not name:
                                candidates = [val for c, val in row_vals.items() if val and c != col and c != header_indices.get("faction")]
                                if candidates:
                                    name = candidates[0]
                        else:
                            if cell_text and not any(gt in cell_text.lower() for gt in generic_titles):
                                name = cell_text
                            else:
                                candidates = [val for c, val in row_vals.items() if val and c != col]
                                if candidates:
                                    name = " ".join(candidates[:2])
                                    
                        if not name:
                            name = f"Imported Deck {r}"
                            
                        # Format the name: Append sheet tab name (e.g. May 2026) to prevent same-name duplicates across months
                        final_name = f"{name.strip()} ({sheet_name})"
                        
                        decks_to_import.append({
                            "name": final_name,
                            "faction": faction,
                            "url": link_url,
                            "description": f"Imported from sheet tab '{sheet_name}' ({faction})"
                        })
                        
        SYNC_STATUS["total"] = len(decks_to_import)
        SYNC_STATUS["message"] = f"Found {len(decks_to_import)} decks to sync in all sheets. Starting scraping..."
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        synced_count = 0
        for i, deck in enumerate(decks_to_import):
            url = deck["url"]
            name = deck["name"]
            faction = deck["faction"]
            desc = deck["description"]
            
            SYNC_STATUS["progress"] = i + 1
            SYNC_STATUS["message"] = f"Scraping ({i+1}/{len(decks_to_import)}): {name}..."
            
            # Check if url already exists in DB
            cursor.execute("SELECT id FROM meta_decks WHERE playgwent_url = ?", (url,))
            if cursor.fetchone():
                continue
                
            try:
                scraped = scrape_playgwent_deck(url, conn)
                
                # Faction from leader takes priority, else falls back to spreadsheet parsed faction
                final_faction = scraped.get("faction") or faction
                
                # Save to database
                cursor.execute("""
                    INSERT INTO meta_decks (
                        name, faction, leader_id, stratagem_id, description, playgwent_url, card_ids
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    name,
                    final_faction,
                    scraped["leader"]["id"] if scraped.get("leader") else None,
                    scraped["stratagem"]["id"] if scraped.get("stratagem") else None,
                    desc,
                    url,
                    json.dumps(scraped["card_ids"])
                ))
                conn.commit()
                synced_count += 1
            except Exception as ex:
                print(f"Error syncing deck {name} from {url}: {ex}")
                
        conn.close()
        SYNC_STATUS["status"] = "completed"
        SYNC_STATUS["message"] = f"Sync complete! Successfully imported {synced_count} new decks."
    except Exception as e:
        SYNC_STATUS["status"] = "failed"
        SYNC_STATUS["message"] = f"Sync failed: {str(e)}"

class SyncDecksRequest(BaseModel):
    sheet_url: str

@app.post("/api/meta-decks/sync")
def sync_meta_decks(req: SyncDecksRequest, background_tasks: BackgroundTasks):
    """Trigger background synchronization of meta decks from Google Sheets."""
    global SYNC_STATUS
    if SYNC_STATUS["status"] == "running":
        raise HTTPException(status_code=400, detail="Synchronization is already in progress.")
        
    background_tasks.add_task(bg_sync_meta_decks, req.sheet_url)
    return {"message": "Sync started in background.", "status": "running"}

@app.get("/api/meta-decks/sync-status")
def get_sync_status():
    """Get the current progress of the background synchronization."""
    global SYNC_STATUS
    return SYNC_STATUS

def resolve_card_ids(card_ids: List[int], conn: sqlite3.Connection):
    """Utility to query and return full card dictionaries for a list of card IDs (preserving duplicates)."""
    if not card_ids:
        return []
    cursor = conn.cursor()
    placeholders = ",".join("?" for _ in card_ids)
    cursor.execute(f"SELECT * FROM cards WHERE id IN ({placeholders})", card_ids)
    rows = cursor.fetchall()
    
    cards_by_id = {row["id"]: dict(row) for row in rows}
    db_cards = []
    for cid in card_ids:
        if cid in cards_by_id:
            db_cards.append(cards_by_id[cid].copy())
            
    # Fetch categories for resolved cards
    for card in db_cards:
        cursor.execute("SELECT category FROM card_categories WHERE card_id = ?", (card["id"],))
        card["categories"] = [c_row["category"] for c_row in cursor.fetchall()]
        
    return db_cards

@app.get("/api/meta-decks")
def get_meta_decks():
    """Return pre-made meta deck templates (populated with full card data objects) to load directly into the UI."""
    import json
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM meta_decks ORDER BY faction, name")
    rows = cursor.fetchall()
    
    decks = []
    for row in rows:
        try:
            card_ids = json.loads(row["card_ids"])
        except Exception:
            card_ids = []
            
        db_cards = resolve_card_ids(card_ids, conn)
        
        decks.append({
            "id": row["id"],
            "name": row["name"],
            "faction": row["faction"],
            "leader_id": row["leader_id"],
            "stratagem_id": row["stratagem_id"],
            "description": row["description"] or "",
            "playgwent_url": row["playgwent_url"] or "",
            "card_ids": card_ids,
            "cards": db_cards
        })
        
    if not decks:
        # Fallback to hardcoded decks if database table is empty
        fallback_decks = [
            {
                "name": "Monster Carapace Frost (White Frost)",
                "faction": "Monster",
                "leader_id": 131101,  # Carapace
                "stratagem_id": 202562,  # Crystal Skull
                "description": "A control/pointslam deck focusing on spawning Frost on enemy rows, freezing them with the Wild Hunt units.",
                "card_ids": [
                    132105, 132105, 132213, 132213, 132214, 132214, 132313, 132313,
                    132402, 132402, 132216, 132216, 132107, 132108, 132205, 132104,
                    132206, 131104, 132109, 112103, 112210, 202273, 132401, 132306
                ]
            },
            {
                "name": "Nilfgaard Imperial Decision (Double Cross)",
                "faction": "Nilfgaard",
                "leader_id": 161102,  # Double Cross
                "stratagem_id": 202542,  # Tactical Advantage
                "description": "An assimilation deck that plays cards from the opponent's deck and hand, gaining massive boosts.",
                "card_ids": [
                    162211, 162211, 162311, 162311, 162213, 162213, 162309, 162309,
                    162208, 162208, 162402, 162402, 162104, 162103, 162102, 162201,
                    162107, 162203, 162105, 162108, 112101, 112102, 112201
                ]
            }
        ]
        for deck in fallback_decks:
            deck["cards"] = resolve_card_ids(deck["card_ids"], conn)
        conn.close()
        return fallback_decks
        
    conn.close()
    return decks


class ImportUrlRequest(BaseModel):
    url: str

def scrape_playgwent_deck(url: str, conn: sqlite3.Connection):
    """Scrapes a playgwent.com deck or guide URL, matching cards with local database."""
    import urllib.request
    import html as html_lib
    import json
    import re
    
    # Clean URL to avoid query parameters and anchors
    url_clean = url.split("?")[0].split("#")[0].strip()
    
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    request = urllib.request.Request(url_clean, headers=headers)
    with urllib.request.urlopen(request) as response:
        html_content = response.read().decode('utf-8')
        
    match = re.search(r'data-state=[\'"]({.*?})[\'"]', html_content)
    if not match:
        match = re.search(r"data-state='({.*?})'", html_content)
        
    if not match:
        raise ValueError("Could not find deck data in the page HTML. Make sure the deck/guide is public.")
        
    decoded_json_str = html_lib.unescape(match.group(1))
    deck_data = json.loads(decoded_json_str)
    
    # Support both regular decks and guide URLs
    deck_info = deck_data.get("deck")
    if not deck_info and "guide" in deck_data:
        deck_info = deck_data["guide"].get("deck")
        
    if not deck_info:
        raise ValueError("Invalid deck or guide structure on playgwent.com.")
        
    leader_info = deck_info.get("leader", {})
    leader_id = leader_info.get("id") if leader_info else None
    
    stratagem_info = deck_info.get("stratagem", {})
    stratagem_id = stratagem_info.get("id") if stratagem_info else None
    
    card_ids = []
    cards_list = deck_info.get("cards", [])
    for c in cards_list:
        c_id = c.get("id")
        if c_id:
            # Gwent cards list has a 'repeatCount' indicating how many copies are in the deck (0 means 1 copy, 1 means 2 copies)
            repeat_count_val = c.get("repeatCount")
            if repeat_count_val is None:
                repeat_count = 0
            else:
                try:
                    repeat_count = int(repeat_count_val)
                except (TypeError, ValueError):
                    repeat_count = 0
            
            for _ in range(1 + repeat_count):
                card_ids.append(int(c_id))
                
    cursor = conn.cursor()
    
    # 1. Match Leader
    db_leader = None
    if leader_id:
        cursor.execute("SELECT * FROM cards WHERE id = ? AND color = 'Leader'", (leader_id,))
        row = cursor.fetchone()
        if row:
            db_leader = dict(row)
        else:
            l_name = leader_info.get("name")
            if l_name:
                cursor.execute("SELECT * FROM cards WHERE name LIKE ? AND color = 'Leader'", (l_name,))
                row = cursor.fetchone()
                if row:
                    db_leader = dict(row)
                    
    # 2. Match Stratagem
    db_stratagem = None
    if stratagem_id:
        cursor.execute("SELECT * FROM cards WHERE id = ? AND type = 'Stratagem'", (stratagem_id,))
        row = cursor.fetchone()
        if row:
            db_stratagem = dict(row)
        else:
            s_name = stratagem_info.get("name")
            if s_name:
                cursor.execute("SELECT * FROM cards WHERE name LIKE ? AND type = 'Stratagem'", (s_name,))
                row = cursor.fetchone()
                if row:
                    db_stratagem = dict(row)
                    
    # 3. Match Cards
    db_cards = []
    if card_ids:
        placeholders = ",".join("?" for _ in card_ids)
        cursor.execute(f"SELECT * FROM cards WHERE id IN ({placeholders})", card_ids)
        rows = cursor.fetchall()
        
        cards_by_id = {row["id"]: dict(row) for row in rows}
        for cid in card_ids:
            if cid in cards_by_id:
                db_cards.append(cards_by_id[cid].copy())
            else:
                c_item = next((item for item in cards_list if item.get("id") == cid), None)
                if c_item and c_item.get("name"):
                    cursor.execute("SELECT * FROM cards WHERE name LIKE ?", (c_item.get("name"),))
                    row = cursor.fetchone()
                    if row:
                        db_cards.append(dict(row).copy())
                        
    # Fetch categories for all components
    for card in db_cards:
        cursor.execute("SELECT category FROM card_categories WHERE card_id = ?", (card["id"],))
        card["categories"] = [c_row["category"] for c_row in cursor.fetchall()]
        
    if db_leader:
        cursor.execute("SELECT category FROM card_categories WHERE card_id = ?", (db_leader["id"],))
        db_leader["categories"] = [c_row["category"] for c_row in cursor.fetchall()]
        
    if db_stratagem:
        cursor.execute("SELECT category FROM card_categories WHERE card_id = ?", (db_stratagem["id"],))
        db_stratagem["categories"] = [c_row["category"] for c_row in cursor.fetchall()]
        
    return {
        "leader": db_leader,
        "stratagem": db_stratagem,
        "cards": db_cards,
        "card_ids": card_ids,
        "faction": db_leader.get("faction") if db_leader else "Neutral"
    }

@app.post("/api/import-url")
def import_deck_from_url(req: ImportUrlRequest):
    """Fetch and parse a playgwent.com deck URL, matching cards with local database."""
    url = req.url
    if not (url.startswith("https://www.playgwent.com/") or url.startswith("https://playgwent.com/")):
        raise HTTPException(status_code=400, detail="Only playgwent.com deck URLs are supported.")
        
    try:
        conn = get_db_connection()
        scraped = scrape_playgwent_deck(url, conn)
        conn.close()
        
        return {
            "leader": scraped["leader"],
            "stratagem": scraped["stratagem"],
            "cards": scraped["cards"],
            "success": True
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to import deck from URL: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)



