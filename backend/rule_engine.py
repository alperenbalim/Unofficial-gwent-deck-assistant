"""
Gwent Heuristic Rule Engine
============================
Transformer'ın ürettiği ham öneri listesini (top_k candidates)
Gwent kurallarına ve deste-spesifik kısıtlara göre filtreler / sıralar.

Akış:
  Transformer (top-k ham öneri)
      -> apply_rules(...)
      -> [Filtrelenmiş & Sıralanmış öneriler]

Her rule fonksiyonu:
  - candidates: List[dict]  (her dict: card_id, score, name, provision, color, faction,
                              type, categories, tags, power, ability)
  - context: DeckContext
  döndürür: List[dict]  (bazı adayları kaldırabilir ya da skor değiştirebilir)
"""

from __future__ import annotations
import sqlite3
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set
import math


# ---------------------------------------------------------------------------
# DeckContext  (rule fonksiyonlarına verilen tüm bağlam)
# ---------------------------------------------------------------------------
@dataclass
class DeckContext:
    leader_id: int
    faction: str
    current_card_ids: List[int]
    missing_count: int
    provisions_used: int
    max_provision: int
    leader_name: str = ""
    leader_ability: str = ""

    # --- DB'den doldurulacak ---
    current_card_names: Set[str]   = field(default_factory=set)
    current_card_provisions: List[int] = field(default_factory=list)
    current_card_colors: List[str]     = field(default_factory=list)
    current_card_types: List[str]      = field(default_factory=list)
    current_thinning_count: int        = 0
    # Tag başına deste sayımı: {"Thinning": 2, "Control": 4, ...}
    tag_counts: Dict[str, int]         = field(default_factory=dict)
    # Arketip / Kategori sayımı: {"Vampire": 5, "Wild Hunt": 3, ...}
    archetype_scores: Dict[str, int]   = field(default_factory=dict)
    has_renfri: bool                   = False
    has_golden_nekker: bool            = False
    has_shupe: bool                    = False
    has_radeyah: bool                  = False

    @property
    def remaining_provision(self) -> int:
        return self.max_provision - self.provisions_used

    @property
    def target_provision_per_slot(self) -> float:
        """Her boş slot için hedef ortalama provizyon."""
        if self.missing_count <= 0:
            return 0
        return self.remaining_provision / self.missing_count


# ---------------------------------------------------------------------------
# DB yardımcısı: context'i DB'den doldur
# ---------------------------------------------------------------------------
def build_context(
    leader_id: int,
    faction: str,
    current_deck_ids: List[int],
    missing_count: int,
    provisions_used: int,
    max_provision: int,
    conn: sqlite3.Connection,
) -> DeckContext:
    cursor = conn.cursor()

    ctx = DeckContext(
        leader_id=leader_id,
        faction=faction,
        current_card_ids=current_deck_ids,
        missing_count=missing_count,
        provisions_used=provisions_used,
        max_provision=max_provision,
    )

    # Lider bilgisi
    cursor.execute("SELECT name, ability FROM cards WHERE id = ?", (leader_id,))
    row = cursor.fetchone()
    if row:
        ctx.leader_name    = (row["name"]    or "").lower()
        ctx.leader_ability = (row["ability"] or "").lower()

    if not current_deck_ids:
        return ctx

    placeholders = ",".join("?" * len(current_deck_ids))

    # Destedeki kartların özellikleri
    cursor.execute(
        f"SELECT id, name, provision, color, type FROM cards WHERE id IN ({placeholders})",
        current_deck_ids,
    )
    rows = cursor.fetchall()
    names_lower = set()
    for r in rows:
        names_lower.add((r["name"] or "").lower())
        ctx.current_card_provisions.append(r["provision"] or 0)
        ctx.current_card_colors.append(r["color"] or "")
        ctx.current_card_types.append(r["type"] or "")

    ctx.current_card_names = names_lower

    # Özel kartları tespit et
    ctx.has_renfri        = any("renfri"         in n for n in names_lower)
    ctx.has_golden_nekker = any("golden nekker"  in n for n in names_lower)
    ctx.has_shupe         = any("shupe"          in n for n in names_lower)
    ctx.has_radeyah       = any("radeyah"        in n for n in names_lower)

    # Tüm tag'lerin sayısı
    cursor.execute(
        f"""SELECT ct.tag, COUNT(DISTINCT ct.card_id)
            FROM card_tags ct
            WHERE ct.card_id IN ({placeholders})
            GROUP BY ct.tag""",
        current_deck_ids,
    )
    ctx.tag_counts = {row["tag"]: row[1] for row in cursor.fetchall()}
    ctx.current_thinning_count = ctx.tag_counts.get("Thinning", 0)

    # Arketip sayımı: card_categories tablosundan kategori frekansları
    cursor.execute(
        f"""SELECT cc.category, COUNT(*) as cnt
            FROM card_categories cc
            WHERE cc.card_id IN ({placeholders})
            GROUP BY cc.category
            ORDER BY cnt DESC""",
        current_deck_ids,
    )
    ctx.archetype_scores = {row["category"]: row["cnt"] for row in cursor.fetchall()}

    return ctx


# ---------------------------------------------------------------------------
# Aday kartlara DB verisi ekle
# ---------------------------------------------------------------------------
def enrich_candidates(candidates: List[dict], conn: sqlite3.Connection) -> List[dict]:
    """
    candidates: [{"card_id": int, "score": float}, ...]
    Her adaya DB'deki tam kart verisini + etiketlerini ekler.
    """
    if not candidates:
        return candidates

    ids = [c["card_id"] for c in candidates]
    placeholders = ",".join("?" * len(ids))

    cursor = conn.cursor()
    cursor.execute(
        f"""SELECT id, name, provision, color, type, faction, power, ability
            FROM cards WHERE id IN ({placeholders})""",
        ids,
    )
    card_rows = {r["id"]: dict(r) for r in cursor.fetchall()}

    # Etiketleri toplu çek
    cursor.execute(
        f"""SELECT card_id, GROUP_CONCAT(tag, ',') AS tags
            FROM card_tags WHERE card_id IN ({placeholders})
            GROUP BY card_id""",
        ids,
    )
    tags_map = {r["card_id"]: set(r["tags"].split(",")) if r["tags"] else set() for r in cursor.fetchall()}

    # Kategorileri toplu çek (arketip uyumu için)
    cursor.execute(
        f"""SELECT card_id, GROUP_CONCAT(category, '|') AS cats
            FROM card_categories WHERE card_id IN ({placeholders})
            GROUP BY card_id""",
        ids,
    )
    cats_map = {r["card_id"]: set(r["cats"].split("|")) if r["cats"] else set() for r in cursor.fetchall()}

    enriched = []
    for c in candidates:
        cid = c["card_id"]
        row = card_rows.get(cid)
        if not row:
            continue
        item = {**c, **row}
        item["tags"]       = tags_map.get(cid, set())
        item["categories"] = cats_map.get(cid, set())   # arketip uyumu için
        enriched.append(item)

    return enriched


# ---------------------------------------------------------------------------
# RULE 1 – Renfri Kuralı
# Renfri destesinde (25 birim hedefi) Special kart önerilmez.
# ---------------------------------------------------------------------------
def rule_renfri(candidates: List[dict], ctx: DeckContext) -> List[dict]:
    if not ctx.has_renfri:
        return candidates
    # Sadece Unit kartlarını kabul et
    return [c for c in candidates if (c.get("type") or "").lower() == "unit"]


# ---------------------------------------------------------------------------
# RULE 2 – Golden Nekker Kuralı
# Nekker destesinde Ciri:Nova ve Golden Nekker dışındaki kartlar 9 prov'u geçemez.
# ---------------------------------------------------------------------------
def rule_golden_nekker(candidates: List[dict], ctx: DeckContext) -> List[dict]:
    if not ctx.has_golden_nekker:
        return candidates

    filtered = []
    for c in candidates:
        name_lower = (c.get("name") or "").lower()
        provision  = c.get("provision") or 0
        # İstisna: Ciri: Nova veya Golden Nekker kendisi
        if "ciri" in name_lower and "nova" in name_lower:
            filtered.append(c)
        elif "golden nekker" in name_lower:
            filtered.append(c)
        elif provision <= 9:
            filtered.append(c)
        # else: discard
    return filtered


# ---------------------------------------------------------------------------
# RULE 3 – Shupe / Radeyah Kuralı
# Bu kartlar destede varsa; destede duplicate (aynı kart x2) bulunmamalıdır.
# Öneri listesinden, destede zaten var olan kartların bronz kopyaları çıkarılır.
# ---------------------------------------------------------------------------
def rule_no_duplicates(candidates: List[dict], ctx: DeckContext) -> List[dict]:
    if not (ctx.has_shupe or ctx.has_radeyah):
        return candidates
    # Zaten destede bulunan kart isimleri
    return [c for c in candidates if (c.get("name") or "").lower() not in ctx.current_card_names]


# ---------------------------------------------------------------------------
# RULE 4 – Dinamik Tag Kotası (Genel Denge)
#
# Her Gwent destesinde belirli rollerdeki kart sayılarının dengeli olması
# gerekir. Bu rule, mevcut destede hangi rolün ne kadar eksik olduğunu
# hesaplar ve o role uyan adayların skorunu eksiklik oranıyla boost eder.
#
# Kota Tablosu:
#   Thinning : min=2, target=3   (consistency şart)
#   Control  : min=2, target=4   (kaybetmemek için)
#   Engine   : min=1, target=3   (puan motoru)
#   Pointslam: min=2, target=5   (anlık puan)
#
# Bir kart birden fazla etikete sahipse (Dual-role), her eksik etikete
# katkı sağlar → multi-tag kartlar doğal olarak daha güçlü boost alır.
# ---------------------------------------------------------------------------
TAG_QUOTA: Dict[str, Dict[str, int]] = {
    #  tag         min  target
    "Thinning":  {"min": 2, "target": 3},
    "Control":   {"min": 2, "target": 4},
    "Engine":    {"min": 1, "target": 3},
    "Pointslam": {"min": 2, "target": 5},
}

def rule_dynamic_tag_quotas(candidates: List[dict], ctx: DeckContext) -> List[dict]:
    """
    Mevcut destede hangi roller eksik veya hedefin altındaysa,
    o rolleri karşılayan adayların skorunu orantılı olarak artır.
    """
    total_deck_size = len(ctx.current_card_ids)

    # Her tag için boost ihtiyacını hesapla (0.0 = ihtiyaç yok, >0 = eksik)
    tag_boost: Dict[str, float] = {}
    for tag, quota in TAG_QUOTA.items():
        current = ctx.tag_counts.get(tag, 0)
        target  = quota["target"]
        minimum = quota["min"]

        if current >= target:
            # Hedef dolmuş → boost yok
            tag_boost[tag] = 0.0
        elif current < minimum:
            # Minimum bile yok → acil ihtiyaç, güçlü boost
            deficit = minimum - current
            tag_boost[tag] = 1.5 + deficit * 0.75  # minimum'dan ne kadar eksikse o kadar güçlü
        else:
            # Minimum var ama hedefe ulaşılmamış → yumuşak boost
            deficit = target - current
            tag_boost[tag] = deficit * 0.4

    # Her adayın sahip olduğu eksik tag'lerle toplam boost'unu hesapla
    for c in candidates:
        card_tags = c.get("tags", set())
        total_boost = 0.0
        for tag in card_tags:
            total_boost += tag_boost.get(tag, 0.0)

        if total_boost > 0.0:
            c["score"] = c.get("score", 0.0) * (1.0 + total_boost)

    return candidates


# ---------------------------------------------------------------------------
# RULE 5 – Provizyon Bütçe Ağırlıklandırması
# Hedef prov'a daha yakın kartların skoru artırılır.
# ---------------------------------------------------------------------------
def rule_provision_budget(candidates: List[dict], ctx: DeckContext) -> List[dict]:
    target = ctx.target_provision_per_slot
    if target <= 0:
        return candidates

    # Hem provision'ı 0 olan hem de verisi olmayan kartları koru
    for c in candidates:
        provision = c.get("provision") or 0
        if provision <= 0:
            continue
        diff = abs(provision - target)
        # Sigmoid benzeri yumuşak ağırlık: fark 0 ise 1.0, fark büyüdükçe azalır
        weight = 1.0 / (1.0 + diff / max(target, 1))
        c["score"] = c.get("score", 0) * (0.5 + weight)  # minimum 0.5x, maximum 1.5x

    return candidates


# ---------------------------------------------------------------------------
# RULE 6 – Provision Limiti (Hard constraint)
# Kalan provizyon yetmeyecek kartları listeden çıkar.
# ---------------------------------------------------------------------------
def rule_provision_hard_limit(candidates: List[dict], ctx: DeckContext) -> List[dict]:
    remaining = ctx.remaining_provision
    return [c for c in candidates if (c.get("provision") or 0) <= remaining]



# ---------------------------------------------------------------------------
# RULE 5 – Arketip Uyumu (Archetype Cohesion)
#
# Destedeki baskın kart kategorisini (Vampire, Wild Hunt, Soldier vb.) tespit
# eder ve o arketipe ait adayların skorunu artırır. Bu sayede Vampire
# destesi için model başka Vampire kartlarını öne çıkarır.
#
# - İlk 3 baskın arketip alınır (çoklu arketip desteler için)
# - Boost: (kategori frekansı) / (toplam kart sayısı) oranıyla orantılı
# ---------------------------------------------------------------------------
def rule_archetype_cohesion(candidates: List[dict], ctx: DeckContext) -> List[dict]:
    if not ctx.archetype_scores:
        return candidates

    total_cards = max(len(ctx.current_card_ids), 1)

    # En güçlü 3 arketip → her birinin güçlülk oranını hesapla
    top_archetypes = sorted(ctx.archetype_scores.items(), key=lambda x: x[1], reverse=True)[:3]
    archetype_weights: Dict[str, float] = {}
    for arch, freq in top_archetypes:
        strength = freq / total_cards
        if strength >= 0.10:  # en az %10 kart bu arketipten ise önemli say
            archetype_weights[arch] = strength * 1.5

    if not archetype_weights:
        return candidates

    for c in candidates:
        card_cats = c.get("categories", set())
        total_boost = 0.0
        for arch, weight in archetype_weights.items():
            if arch in card_cats:
                total_boost += weight
        if total_boost > 0.0:
            c["score"] = c.get("score", 0.0) * (1.0 + total_boost)

    return candidates


# ---------------------------------------------------------------------------
# Ana giriş noktası: apply_rules
# ---------------------------------------------------------------------------
RULES = [
    rule_provision_hard_limit,   # önce bütçe sınırı (katı)
    rule_renfri,
    rule_golden_nekker,
    rule_no_duplicates,
    rule_dynamic_tag_quotas,     # skor boost: Thinning/Control/Engine/Pointslam dengesi
    rule_archetype_cohesion,     # skor boost: arketip uyumu (Vampire, Wild Hunt vb.)
]

COLOR_WEIGHT = {
    "Gold":   2.0,
    "Silver": 1.3,
    "Bronze": 1.0,
    "Leader": 0.0,   # öneri listesinde çıkmamalı
}

def final_score(candidate: dict, ctx: DeckContext) -> float:
    """
    Nihai öneri skoru:
      transformer_score  (modelin sinerji skoru)
      × color_weight     (Gold > Silver > Bronze)
      × provision_fit    (hedef prov'a yakınlık)
    """
    base      = candidate.get("score", 0.0)
    color     = candidate.get("color") or "Bronze"
    provision = candidate.get("provision") or 0
    target    = ctx.target_provision_per_slot

    cw = COLOR_WEIGHT.get(color, 1.0)

    # Provizyon uyumu: hedeften uzaklaştıkça ceza
    if target > 0:
        diff = abs(provision - target)
        pf   = 1.0 / (1.0 + diff / max(target, 1))
    else:
        pf = 1.0

    return base * cw * pf

def apply_rules(
    candidates: List[dict],
    ctx: DeckContext,
    conn: sqlite3.Connection,
    top_k: int = 5,
    excluded_ids: Optional[Set[int]] = None,
) -> List[dict]:
    """
    Ham adayları zenginleştir, kurallardan geçir, nihai skorla sırala
    ve en iyi top_k tanesini döndür.

    excluded_ids: önceki slotlarda seçilmiş kart id'leri (çeşitlilik için)
    """
    if excluded_ids is None:
        excluded_ids = set()

    # DB verisini adaylara ekle
    enriched = enrich_candidates(candidates, conn)

    # Önceki slotlardan seçilenleri dışla
    enriched = [c for c in enriched if c["card_id"] not in excluded_ids]

    # Kuralları sırayla uygula
    filtered = enriched
    for rule_fn in RULES:
        after = rule_fn(filtered, ctx)
        if after:
            filtered = after
        # Kural listeyi tamamen boşaltıyorsa o kuralı atla

    # Nihai skoru hesapla ve sırala
    for c in filtered:
        c["final_score"] = final_score(c, ctx)

    filtered.sort(key=lambda c: c["final_score"], reverse=True)

    return filtered[:top_k]

