"""
GwentAI - Gelişmiş Deste Öneri Modeli (v2)
===========================================
Görev:
  1. Leader ability verildiğinde sıfırdan deste önerisi
  2. Mevcut desteden N kart çıkarıldığında yerine kart önerisi

v2 İyileştirmeleri:
  - Daha geniş mimari: EMBEDDING_DIM=256, 8 head, 4 katman
  - Renk (Bronze/Gold) gömme katmanı eklendi
  - Data Augmentation: eğitim sırasında rastgele kart düşürme
  - Stratejik maskeleme: Altın kartların kayıp ağırlığı 3x artırıldı
  - Positional Encoding YOK (deste = sırasız set)
"""

import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from sklearn.model_selection import train_test_split
import random
import json
import sqlite3
from collections import defaultdict
import os


# ==========================================
# 1. KONFİGÜRASYON
# ==========================================
class Config:
    # --- Veritabanı ---
    DB_PATH = "c:/Users/alper/Projects/GwentAI/backend/gwent.db"
    MAX_PROVISION_TRAIN = 172

    # --- Tokenizer / Vocab ---
    PAD_TOKEN_ID   = 0
    MASK_TOKEN_ID  = 1
    UNK_TOKEN_ID   = 2
    CLS_TOKEN_ID   = 3
    SPECIAL_TOKENS = 4

    MAX_DECK_SIZE  = 27
    MAX_SEQ_LEN    = 30

    # --- Segment Türleri (Type Embedding) ---
    # 0: Pad, 1: Unit, 2: Special, 3: Artifact, 4: Leader, 5: Stratagem
    NUM_CARD_TYPES = 6

    # --- Renk Embedding (v2) ---
    # 0: Pad/Unknown, 1: Bronze, 2: Gold, 3: Leader
    NUM_COLORS = 4
    COLOR_MAP = {
        "Bronze": 1,
        "Gold":   2,
        "Leader": 3,
    }

    # --- Faksiyon Embedding ---
    NUM_FACTIONS   = 7
    FACTION_MAP    = {
        "Monster":          1,
        "Nilfgaard":        2,
        "Scoiatael":        3,
        "Northern Realms":  4,
        "Skellige":         5,
        "Syndicate":        6,
    }

    # --- Model Boyutları (v2: daha güçlü) ---
    EMBEDDING_DIM  = 256           # 128 → 256
    NUM_HEADS      = 8             # 4 → 8 (256/8=32, uyumlu)
    NUM_LAYERS     = 4             # 3 → 4
    FFN_DIM        = 1024          # 512 → 1024
    DROPOUT        = 0.15          # küçük artış: daha büyük model için

    # --- Eğitim ---
    BATCH_SIZE     = 24            # daha büyük model → biraz küçülttük
    EPOCHS         = 100
    LEARNING_RATE  = 5e-5          # daha hassas
    WEIGHT_DECAY   = 1e-2
    MASKING_PROB   = 0.20
    MASK_REPLACE_PROB   = 0.80
    RANDOM_REPLACE_PROB = 0.10

    # --- v2: Altın Kart Loss Ağırlığı ---
    GOLD_LOSS_WEIGHT = 3.0         # Gold kart maskesi için loss 3x

    # --- v2: Data Augmentation ---
    AUG_PROB       = 0.50          # %50 ihtimalle augmentation uygula
    AUG_DROP_MIN   = 2             # en az 2 kart düşür
    AUG_DROP_MAX   = 5             # en fazla 5 kart düşür

    # --- Early Stopping ---
    PATIENCE       = 15            # 15 epoch iyileşme olmazsa dur

    # --- Checkpoint ---
    SAVE_DIR       = "./checkpoints"
    BEST_MODEL_PATH = "./checkpoints/gwent_best.pt"

    TEST_SPLIT     = 0.15
    SEED           = 42


# ==========================================
# 2. KART SÖZLÜĞÜ (Vocab)
# ==========================================
class CardVocab:
    """
    Veritabanındaki ham kart ID'lerini 0-N arasına mapleyerek
    güvenli bir token sözlüğü oluşturur.
    """
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.card_to_idx = {}
        self.idx_to_card = {}
        self.card_meta   = {}
        self.vocab_size  = cfg.SPECIAL_TOKENS

    def build_from_db(self, db_path: str):
        """cards tablosundan tüm kartları çekip vocab oluşturur."""
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, name, type, faction, provision, color
            FROM cards
        """)
        rows = cursor.fetchall()
        conn.close()

        for row in rows:
            card_id = row["id"]
            idx = self.vocab_size
            self.card_to_idx[card_id] = idx
            self.idx_to_card[idx] = card_id
            self.card_meta[card_id] = {
                "name":      row["name"],
                "type":      row["type"],
                "faction":   row["faction"],
                "provision": row["provision"] or 0,
                "color":     row["color"] or "Bronze",   # v2: renk bilgisi
            }
            self.vocab_size += 1

        print(f"[Vocab] {self.vocab_size - self.cfg.SPECIAL_TOKENS} kart yüklendi. "
              f"Toplam vocab_size={self.vocab_size}")

    def get_type_id(self, card_id) -> int:
        type_map = {
            "Unit":      1,
            "Special":   2,
            "Artifact":  3,
            "Leader":    4,
            "Stratagem": 5,
        }
        meta = self.card_meta.get(card_id, {})
        return type_map.get(meta.get("type", ""), 1)

    def get_color_id(self, card_id) -> int:
        """v2: Kart rengini embedding ID'sine çevirir."""
        meta = self.card_meta.get(card_id, {})
        return self.cfg.COLOR_MAP.get(meta.get("color", "Bronze"), 1)

    def encode(self, card_id) -> int:
        return self.card_to_idx.get(card_id, self.cfg.UNK_TOKEN_ID)

    def decode(self, idx) -> int:
        return self.idx_to_card.get(idx, None)


# ==========================================
# 3. VERİ YÜKLEME
# ==========================================
def load_decks(cfg: Config, vocab: CardVocab):
    conn = sqlite3.connect(cfg.DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, name, faction, leader_id, stratagem_id, card_ids
        FROM meta_decks
    """)
    rows = cursor.fetchall()
    conn.close()

    decks = []
    skipped = 0

    for deck_id, name, faction, leader_id, stratagem_id, card_ids_str in rows:
        try:
            card_ids = json.loads(card_ids_str)
        except Exception:
            skipped += 1
            continue

        all_ids = []
        if leader_id:    all_ids.append(leader_id)
        if stratagem_id: all_ids.append(stratagem_id)
        all_ids.extend(card_ids)

        tokens    = [vocab.encode(cid) for cid in all_ids]
        type_ids  = []
        color_ids = []  # v2

        if leader_id:
            type_ids.append(4)
            color_ids.append(cfg.COLOR_MAP.get("Leader", 3))
        if stratagem_id:
            type_ids.append(5)
            color_ids.append(1)  # Stratagem = Bronze

        for cid in card_ids:
            type_ids.append(vocab.get_type_id(cid))
            color_ids.append(vocab.get_color_id(cid))   # v2

        faction_id   = cfg.FACTION_MAP.get(faction, 0)
        leader_token = tokens[0] if tokens else cfg.UNK_TOKEN_ID

        decks.append({
            "faction_id":   faction_id,
            "card_tokens":  tokens,
            "type_ids":     type_ids,
            "color_ids":    color_ids,  # v2
            "leader_token": leader_token,
            "deck_name":    name,
            "raw_ids":      all_ids,    # v2: augmentation için ham ID'ler
        })

    print(f"[Data] {len(decks)} geçerli deste yüklendi, {skipped} atlandı.")
    return decks


# ==========================================
# 4. DATASET
# ==========================================
class GwentDeckDataset(Dataset):
    def __init__(self, decks, cfg: Config, vocab: CardVocab, augment: bool = True):
        self.decks   = decks
        self.cfg     = cfg
        self.vocab   = vocab
        self.augment = augment

    def __len__(self):
        return len(self.decks)

    def __getitem__(self, idx):
        deck       = self.decks[idx]
        cfg        = self.cfg

        card_tokens = deck["card_tokens"].copy()
        type_ids    = deck["type_ids"].copy()
        color_ids   = deck["color_ids"].copy()   # v2
        faction_id  = deck["faction_id"]
        leader_token = deck["leader_token"]

        # v2: Data Augmentation — eğitim sırasında rastgele kart düşür
        # Leader (index 0) asla düşürülmez
        if self.augment and len(card_tokens) > 3 and random.random() < cfg.AUG_PROB:
            n_drop = random.randint(cfg.AUG_DROP_MIN,
                                    min(cfg.AUG_DROP_MAX, len(card_tokens) - 1))
            drop_indices = random.sample(range(1, len(card_tokens)), n_drop)
            drop_set = set(drop_indices)
            card_tokens = [t for i, t in enumerate(card_tokens) if i not in drop_set]
            type_ids    = [t for i, t in enumerate(type_ids)    if i not in drop_set]
            color_ids   = [t for i, t in enumerate(color_ids)   if i not in drop_set]

        # Kırp
        if len(card_tokens) > cfg.MAX_SEQ_LEN:
            card_tokens = card_tokens[:cfg.MAX_SEQ_LEN]
            type_ids    = type_ids[:cfg.MAX_SEQ_LEN]
            color_ids   = color_ids[:cfg.MAX_SEQ_LEN]

        seq_len = len(card_tokens)

        # MLM: Rastgele kart maskele
        input_ids  = card_tokens.copy()
        labels     = [-100] * seq_len
        gold_mask  = [False] * seq_len  # v2: altın kart pozisyonları

        for i in range(1, seq_len):  # 0. index = leader
            # v2: Gold kart ise işaretle
            if color_ids[i] == cfg.COLOR_MAP.get("Gold", 2):
                gold_mask[i] = True

            if random.random() < cfg.MASKING_PROB:
                labels[i] = input_ids[i]
                r = random.random()
                if r < cfg.MASK_REPLACE_PROB:
                    input_ids[i] = cfg.MASK_TOKEN_ID
                elif r < cfg.MASK_REPLACE_PROB + cfg.RANDOM_REPLACE_PROB:
                    input_ids[i] = random.randint(
                        cfg.SPECIAL_TOKENS, cfg.SPECIAL_TOKENS + seq_len - 1
                    )

        # Padding
        pad_len    = cfg.MAX_SEQ_LEN - seq_len
        input_ids  = input_ids  + [cfg.PAD_TOKEN_ID] * pad_len
        type_ids   = type_ids   + [0]               * pad_len
        color_ids  = color_ids  + [0]               * pad_len
        labels     = labels     + [-100]             * pad_len
        gold_mask  = gold_mask  + [False]            * pad_len

        attention_mask = [1] * seq_len + [0] * pad_len
        faction_ids    = [faction_id] * cfg.MAX_SEQ_LEN

        return {
            "input_ids":      torch.tensor(input_ids,   dtype=torch.long),
            "type_ids":       torch.tensor(type_ids,    dtype=torch.long),
            "color_ids":      torch.tensor(color_ids,   dtype=torch.long),   # v2
            "faction_ids":    torch.tensor(faction_ids, dtype=torch.long),
            "attention_mask": torch.tensor(attention_mask, dtype=torch.float),
            "labels":         torch.tensor(labels,      dtype=torch.long),
            "gold_mask":      torch.tensor(gold_mask,   dtype=torch.bool),   # v2
            "leader_token":   torch.tensor(leader_token, dtype=torch.long),
        }


# ==========================================
# 5. MODEL (v2)
# ==========================================
class GwentSetTransformer(nn.Module):
    """
    v2 Set Transformer.
    - Positional Encoding YOK (sırasız set)
    - Card ID + Type + Faction + Color (YENİ) Embedding
    - Daha geniş mimari: 256 dim, 8 head, 4 katman
    """
    def __init__(self, cfg: Config, vocab_size: int):
        super().__init__()
        self.cfg        = cfg
        self.vocab_size = vocab_size

        # v2: 4 embedding katmanı
        self.card_embedding    = nn.Embedding(vocab_size,        cfg.EMBEDDING_DIM, padding_idx=cfg.PAD_TOKEN_ID)
        self.type_embedding    = nn.Embedding(cfg.NUM_CARD_TYPES, cfg.EMBEDDING_DIM, padding_idx=0)
        self.faction_embedding = nn.Embedding(cfg.NUM_FACTIONS,  cfg.EMBEDDING_DIM, padding_idx=0)
        self.color_embedding   = nn.Embedding(cfg.NUM_COLORS,    cfg.EMBEDDING_DIM, padding_idx=0)  # v2

        self.embed_norm    = nn.LayerNorm(cfg.EMBEDDING_DIM)
        self.embed_dropout = nn.Dropout(cfg.DROPOUT)

        # Transformer Encoder
        encoder_layer = nn.TransformerEncoderLayer(
            d_model        = cfg.EMBEDDING_DIM,
            nhead          = cfg.NUM_HEADS,
            dim_feedforward= cfg.FFN_DIM,
            dropout        = cfg.DROPOUT,
            batch_first    = True,
            norm_first     = True,
        )
        self.transformer = nn.TransformerEncoder(encoder_layer, num_layers=cfg.NUM_LAYERS)

        # MLM çıktı kafası
        self.prediction_head = nn.Sequential(
            nn.Linear(cfg.EMBEDDING_DIM, cfg.EMBEDDING_DIM),
            nn.GELU(),
            nn.LayerNorm(cfg.EMBEDDING_DIM),
            nn.Linear(cfg.EMBEDDING_DIM, vocab_size),
        )

    def forward(self, input_ids, type_ids, faction_ids, attention_mask, color_ids=None):
        """
        input_ids:      (B, L)
        type_ids:       (B, L)
        faction_ids:    (B, L)
        attention_mask: (B, L)
        color_ids:      (B, L)  — v2, opsiyonel (geriye dönük uyumluluk)
        """
        x = (
            self.card_embedding(input_ids)
            + self.type_embedding(type_ids)
            + self.faction_embedding(faction_ids)
        )

        # v2: renk embedding ekle
        if color_ids is not None:
            x = x + self.color_embedding(color_ids)

        x = self.embed_dropout(self.embed_norm(x))

        padding_mask = (attention_mask == 0)
        encoded = self.transformer(x, src_key_padding_mask=padding_mask)

        logits = self.prediction_head(encoded)  # (B, L, vocab_size)
        return logits


# ==========================================
# 6. EĞİTİM DÖNGÜSÜ (v2)
# ==========================================
def train_model():
    cfg = Config()
    random.seed(cfg.SEED)
    torch.manual_seed(cfg.SEED)

    os.makedirs(cfg.SAVE_DIR, exist_ok=True)

    # --- Vocab ---
    vocab = CardVocab(cfg)
    vocab.build_from_db(cfg.DB_PATH)

    # --- Veri ---
    all_decks = load_decks(cfg, vocab)

    train_decks, test_decks = train_test_split(
        all_decks, test_size=cfg.TEST_SPLIT, random_state=cfg.SEED
    )
    print(f"[Split] Train: {len(train_decks)}, Test: {len(test_decks)}")

    faction_count = defaultdict(int)
    for d in train_decks:
        faction_count[d["faction_id"]] += 1
    rev_map = {v: k for k, v in cfg.FACTION_MAP.items()}
    print("[Train Faksiyon Dağılımı]")
    for fid, cnt in sorted(faction_count.items()):
        print(f"  {rev_map.get(fid, '?')}: {cnt}")

    # v2: augment=True sadece train için
    train_ds = GwentDeckDataset(train_decks, cfg, vocab, augment=True)
    test_ds  = GwentDeckDataset(test_decks,  cfg, vocab, augment=False)

    train_loader = DataLoader(train_ds, batch_size=cfg.BATCH_SIZE, shuffle=True,  num_workers=0, pin_memory=True)
    test_loader  = DataLoader(test_ds,  batch_size=cfg.BATCH_SIZE, shuffle=False, num_workers=0, pin_memory=True)

    # --- Model ---
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[Device] {device}")

    model = GwentSetTransformer(cfg, vocab.vocab_size).to(device)
    total_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"[Model] Toplam eğitilebilir parametre: {total_params:,}")

    optimizer = optim.AdamW(
        model.parameters(),
        lr=cfg.LEARNING_RATE,
        weight_decay=cfg.WEIGHT_DECAY,
    )
    scheduler = optim.lr_scheduler.OneCycleLR(
        optimizer,
        max_lr=cfg.LEARNING_RATE,
        steps_per_epoch=len(train_loader),
        epochs=cfg.EPOCHS,
        pct_start=0.1,
    )

    # v2: Ağırlıklı loss — Gold kartların tahmini için 3x kayıp
    # Bunu batch sırasında manuel uygulayacağız (element-wise)
    base_criterion = nn.CrossEntropyLoss(ignore_index=-100, reduction="none")

    use_amp = (device.type == "cuda")
    scaler  = torch.cuda.amp.GradScaler(enabled=use_amp)

    best_val_loss    = float("inf")
    patience_counter = 0

    print("\n" + "="*60)
    print("EĞİTİM BAŞLIYOR (v2)")
    print("="*60)

    for epoch in range(cfg.EPOCHS):
        # TRAIN
        model.train()
        total_train_loss = 0.0

        for batch in train_loader:
            optimizer.zero_grad()

            input_ids      = batch["input_ids"].to(device)
            type_ids       = batch["type_ids"].to(device)
            color_ids      = batch["color_ids"].to(device)       # v2
            faction_ids    = batch["faction_ids"].to(device)
            attention_mask = batch["attention_mask"].to(device)
            labels         = batch["labels"].to(device)
            gold_mask      = batch["gold_mask"].to(device)       # v2

            with torch.cuda.amp.autocast(enabled=use_amp):
                logits = model(input_ids, type_ids, faction_ids, attention_mask, color_ids)

                # v2: Element-wise loss → Gold kartlar için ağırlık uygula
                loss_per_token = base_criterion(
                    logits.view(-1, vocab.vocab_size),
                    labels.view(-1)
                )  # (B*L,)

                # Gold mask'i düzleştir ve ağırlık çarpanını oluştur
                weights = torch.ones_like(loss_per_token)
                gold_flat = gold_mask.view(-1)
                label_flat = labels.view(-1)
                # Sadece maskelenmiş VE Gold olan pozisyonların ağırlığını artır
                active_gold = gold_flat & (label_flat != -100)
                weights[active_gold] = cfg.GOLD_LOSS_WEIGHT

                loss = (loss_per_token * weights).mean()

            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()

            total_train_loss += loss.item()

        avg_train = total_train_loss / len(train_loader)

        # VALIDATION
        model.eval()
        total_val_loss  = 0.0
        correct         = 0
        correct_gold    = 0   # v2: ayrıca altın kart doğruluğu
        total_masked    = 0
        total_gold      = 0

        with torch.no_grad():
            for batch in test_loader:
                input_ids      = batch["input_ids"].to(device)
                type_ids       = batch["type_ids"].to(device)
                color_ids      = batch["color_ids"].to(device)
                faction_ids    = batch["faction_ids"].to(device)
                attention_mask = batch["attention_mask"].to(device)
                labels         = batch["labels"].to(device)
                gold_mask      = batch["gold_mask"].to(device)

                with torch.cuda.amp.autocast(enabled=use_amp):
                    logits = model(input_ids, type_ids, faction_ids, attention_mask, color_ids)
                    # Validation loss: saf CE (ağırlıksız)
                    loss_per_token = base_criterion(
                        logits.view(-1, vocab.vocab_size),
                        labels.view(-1)
                    )
                    loss = loss_per_token[labels.view(-1) != -100].mean()

                total_val_loss += loss.item()

                preds      = logits.argmax(dim=-1)
                active     = (labels != -100)
                correct       += (preds[active] == labels[active]).sum().item()
                total_masked  += active.sum().item()

                # v2: Gold kart doğruluğu
                active_gold = active & gold_mask
                correct_gold  += (preds[active_gold] == labels[active_gold]).sum().item()
                total_gold    += active_gold.sum().item()

        avg_val  = total_val_loss / len(test_loader)
        accuracy = correct      / total_masked if total_masked > 0 else 0.0
        gold_acc = correct_gold / total_gold   if total_gold   > 0 else 0.0

        if (epoch + 1) % 5 == 0 or epoch == 0:
            lr_now = scheduler.get_last_lr()[0]
            print(
                f"Epoch {epoch+1:3d}/{cfg.EPOCHS} | "
                f"Train: {avg_train:.4f} | "
                f"Val: {avg_val:.4f} | "
                f"Acc: {accuracy*100:.1f}% | "
                f"GoldAcc: {gold_acc*100:.1f}% | "   # v2
                f"LR: {lr_now:.2e}"
            )

        if avg_val < best_val_loss:
            best_val_loss    = avg_val
            patience_counter = 0
            torch.save({
                "epoch":       epoch + 1,
                "model_state": model.state_dict(),
                "optimizer_state": optimizer.state_dict(),
                "val_loss":    best_val_loss,
                "vocab_size":  vocab.vocab_size,
                "card_to_idx": vocab.card_to_idx,
                "idx_to_card": vocab.idx_to_card,
                "card_meta":   vocab.card_meta,
                "cfg": {
                    "EMBEDDING_DIM":  cfg.EMBEDDING_DIM,
                    "NUM_HEADS":      cfg.NUM_HEADS,
                    "NUM_LAYERS":     cfg.NUM_LAYERS,
                    "FFN_DIM":        cfg.FFN_DIM,
                    "DROPOUT":        cfg.DROPOUT,
                    "NUM_CARD_TYPES": cfg.NUM_CARD_TYPES,
                    "NUM_FACTIONS":   cfg.NUM_FACTIONS,
                    "NUM_COLORS":     cfg.NUM_COLORS,
                    "MAX_SEQ_LEN":    cfg.MAX_SEQ_LEN,
                }
            }, cfg.BEST_MODEL_PATH)
        else:
            patience_counter += 1
            if patience_counter >= cfg.PATIENCE:
                print(f"\n[Early Stop] {cfg.PATIENCE} epoch boyunca iyileşme olmadı.")
                print(f"En iyi Val Loss: {best_val_loss:.4f}")
                break

    print(f"\nEğitim tamamlandı. En iyi model: {cfg.BEST_MODEL_PATH}")
    return vocab


# ==========================================
# 7. INFERENCE (v2)
# ==========================================
class GwentRecommender:
    """
    Eğitilmiş modeli kullanarak kart önerir.
    v2: color_ids desteği ile güncellendi.
    """

    def __init__(self, checkpoint_path: str, cfg: Config):
        self.cfg = cfg

        ckpt = torch.load(checkpoint_path, map_location="cpu", weights_only=False)

        self.card_to_idx = ckpt["card_to_idx"]
        self.idx_to_card = ckpt["idx_to_card"]
        self.card_meta   = ckpt["card_meta"]
        self.vocab_size  = ckpt["vocab_size"]

        # v2: checkpoint'te NUM_COLORS yoksa geriye dönük uyumlu çalış
        saved_cfg = ckpt.get("cfg", {})
        if "NUM_COLORS" in saved_cfg:
            cfg.NUM_COLORS = saved_cfg["NUM_COLORS"]

        self.model = GwentSetTransformer(cfg, self.vocab_size)
        self.model.load_state_dict(ckpt["model_state"])
        self.model.eval()

        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model.to(self.device)

    def _get_type_id(self, card_id):
        meta = self.card_meta.get(card_id, {})
        type_map = {"Unit": 1, "Special": 2, "Artifact": 3, "Leader": 4, "Stratagem": 5}
        return type_map.get(meta.get("type", ""), 1)

    def _get_color_id(self, card_id):
        """v2: renk ID'sini döndürür."""
        meta  = self.card_meta.get(card_id, {})
        return self.cfg.COLOR_MAP.get(meta.get("color", "Bronze"), 1)

    def recommend_replacements(
        self,
        current_deck: list,
        missing_count: int,
        faction: str,
        max_provision: int = 172,
        top_k: int = 10,
    ):
        cfg = self.cfg

        masked_deck    = current_deck.copy()
        mask_positions = []
        for _ in range(missing_count):
            mask_positions.append(len(masked_deck))
            masked_deck.append(None)

        tokens    = []
        type_ids  = []
        color_ids = []   # v2

        for cid in masked_deck:
            if cid is None:
                tokens.append(cfg.MASK_TOKEN_ID)
                type_ids.append(1)   # Unit varsayılan
                color_ids.append(1)  # Bronze varsayılan
            else:
                tokens.append(self.card_to_idx.get(cid, cfg.UNK_TOKEN_ID))
                type_ids.append(self._get_type_id(cid))
                color_ids.append(self._get_color_id(cid))

        seq_len   = min(len(tokens), cfg.MAX_SEQ_LEN)
        tokens    = tokens[:seq_len]
        type_ids  = type_ids[:seq_len]
        color_ids = color_ids[:seq_len]

        pad_len       = cfg.MAX_SEQ_LEN - seq_len
        input_ids     = tokens    + [cfg.PAD_TOKEN_ID] * pad_len
        type_ids_pad  = type_ids  + [0]                * pad_len
        color_ids_pad = color_ids + [0]                * pad_len
        attn_mask     = [1] * seq_len + [0] * pad_len

        fid         = cfg.FACTION_MAP.get(faction, 0)
        faction_ids = [fid] * cfg.MAX_SEQ_LEN

        inp_t = torch.tensor([input_ids],     dtype=torch.long).to(self.device)
        typ_t = torch.tensor([type_ids_pad],  dtype=torch.long).to(self.device)
        col_t = torch.tensor([color_ids_pad], dtype=torch.long).to(self.device)  # v2
        fac_t = torch.tensor([faction_ids],   dtype=torch.long).to(self.device)
        att_t = torch.tensor([attn_mask],     dtype=torch.float).to(self.device)

        with torch.no_grad():
            logits = self.model(inp_t, typ_t, fac_t, att_t, col_t)  # (1, L, V)

        recommendations = {}
        existing_ids    = set(current_deck)
        current_prov    = sum(
            self.card_meta.get(c, {}).get("provision", 0) for c in current_deck if c
        )

        for pos in mask_positions:
            if pos >= seq_len:
                continue
            slot_logits = logits[0, pos].clone()  # (V,)

            # Özel tokenları sıfırla
            for special_id in range(cfg.SPECIAL_TOKENS):
                slot_logits[special_id] = float("-inf")

            # Zaten destede olan kartları çıkar
            for cid in existing_ids:
                tidx = self.card_to_idx.get(cid, -1)
                if 0 <= tidx < slot_logits.shape[0]:
                    slot_logits[tidx] = float("-inf")

            top_indices = torch.topk(slot_logits, k=top_k).indices.tolist()
            top_cards   = []
            for tidx in top_indices:
                ham_id = self.idx_to_card.get(tidx)
                if ham_id is None:
                    continue
                meta = self.card_meta.get(ham_id, {})
                if current_prov + meta.get("provision", 0) <= max_provision:
                    top_cards.append({
                        "card_id":   ham_id,
                        "name":      meta.get("name",      "?"),
                        "type":      meta.get("type",      "?"),
                        "provision": meta.get("provision", 0),
                        "color":     meta.get("color",     "Bronze"),  # v2
                    })

            recommendations[f"slot_{pos}"] = top_cards

        return recommendations


# ==========================================
# MAIN
# ==========================================
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["train", "infer"], default="train")
    parser.add_argument("--checkpoint", default=Config.BEST_MODEL_PATH)
    args = parser.parse_args()

    if args.mode == "train":
        train_model()
    else:
        cfg   = Config()
        rec   = GwentRecommender(args.checkpoint, cfg)
        sample_deck    = [101, 205, 310, 412]
        sample_faction = "Monster"
        results = rec.recommend_replacements(
            current_deck  = sample_deck,
            missing_count = 3,
            faction       = sample_faction,
            max_provision = 172,
            top_k         = 5,
        )
        for slot, cards in results.items():
            print(f"\n{slot} için öneriler:")
            for c in cards:
                print(f"  {c['name']} ({c['color']}, {c['type']}, {c['provision']} prov)")