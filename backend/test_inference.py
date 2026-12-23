import sqlite3
import torch
from Gwent_Deck_Model import Config, GwentRecommender, CardVocab

def get_leaders(db_path):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, faction, provision FROM cards WHERE type='Ability'")
    leaders = cursor.fetchall()
    conn.close()
    return leaders

def build_deck(rec: GwentRecommender, leader_id: int, faction: str, leader_provision_bonus: int):
    # Base provision is typically 150 + leader bonus
    max_provision = 150 + leader_provision_bonus
    
    print(f"\n--- Deste Oluşturuluyor ---")
    print(f"Faksiyon: {faction} | Maksimum Provizyon: {max_provision}")
    
    # Leader and Stratagem (we can let the model pick stratagem or we pick one randomly, or let model pick everything)
    # Stratagems have 0 provision. Let's just ask the model for 25 cards + 1 stratagem = 26 missing.
    deck = [leader_id]
    
    # Stratagem (Tip: 5) and Units/Specials (Tip: 1,2,3)
    # Gwent decks need exactly 25 cards minimum (not including stratagem and leader)
    # So we need 1 Stratagem + 25 cards = 26 iterations
    
    for i in range(26):
        # Ask for 1 replacement
        results = rec.recommend_replacements(
            current_deck=deck, 
            missing_count=1, 
            faction=faction, 
            max_provision=max_provision,
            top_k=3
        )
        
        slot_key = f"slot_{len(deck)}"
        if slot_key not in results or not results[slot_key]:
            print(f"Uygun kart bulunamadı! Mevcut kart sayısı: {len(deck)}")
            break
            
        # En iyi 1. kartı seç (Bazen stratagem, bazen unit)
        best_card = results[slot_key][0]
        deck.append(best_card["card_id"])
        
        print(f"{i+1:2d}. Eklendi: {best_card['name']:30s} | Tip: {best_card['type']:10s} | Prov: {best_card['provision']}")
    
    # Toplam hesap
    total_prov = sum(rec.card_meta.get(c, {}).get("provision", 0) for c in deck)
    print("-" * 50)
    print(f"Deste tamamlandı! Toplam Kart (Lider hariç): {len(deck)-1} | Toplam Provizyon: {total_prov}/{max_provision}")
    return deck

if __name__ == "__main__":
    cfg = Config()
    
    # Modeli Yükle
    print("Model yükleniyor...")
    try:
        rec = GwentRecommender(cfg.BEST_MODEL_PATH, cfg)
        print("Model başarıyla yüklendi!")
    except Exception as e:
        print(f"Model yüklenemedi: {e}")
        exit()
        
    # Liderleri çek
    leaders = get_leaders(cfg.DB_PATH)
    
    # Test için "Pirate Cove" bulalım
    target_leader = next((l for l in leaders if "Pirate Cove" in l[1]), None)
    if not target_leader:
        target_leader = next((l for l in leaders if "Monster" in l[2]), leaders[0])
        
    lid, lname, lfac, lprov = target_leader
    print(f"\nTEST EDİLİYOR: {lname} ({lfac})")
    
    build_deck(rec, lid, lfac, lprov)
