# Unofficial Gwent Deck Assistant (GwentAI)

[English](#english) | [Türkçe](#türkçe)

---

## English

**GwentAI** is an unofficial, AI-powered deckbuilding assistant developed as a personal hobby and learning project for *GWENT: The Witcher Card Game*.

### Project Overview (PDF & LaTeX)
- **English:** [GwentAI_Overview_EN.pdf](GwentAI_Overview_EN.pdf) (viewable directly on GitHub) | [LaTeX Source](GwentAI_Overview_EN.tex)
- **Türkçe:** [GwentAI_Overview.pdf](GwentAI_Overview.pdf) (GitHub üzerinde doğrudan görüntülenebilir) | [LaTeX Kaynağı](GwentAI_Overview.tex)

### Features
- **Set Transformer Model (`backend/Gwent_Deck_Model.py`):** Treats a deck as an unordered set (no positional encoding) and predicts high-synergy replacement cards for missing slots using PyTorch.
- **Heuristic Rule Engine (`backend/rule_engine.py`):** Filters and re-ranks raw model candidates based on provision budget, special card constraints (*Renfri*, *Golden Nekker*, *Shupe / Radeyah*), dynamic role quotas (*Thinning, Control, Engine, Pointslam*), and archetype cohesion.
- **Web Interface & REST API (`frontend/`, `backend/main.py`):** React + Vite frontend and FastAPI backend providing live deck validation and AI card recommendations.

### Dataset Policy
The raw training dataset and local SQLite database are **not** included in this repository. Only the original source code and the trained model weights (`backend/checkpoints/gwent_best.pt`) are shared.

### Legal Disclaimer & License (CD PROJEKT RED)
All intellectual property rights, trademarks, card names, abilities, game mechanics, and related assets of **GWENT: The Witcher Card Game** belong exclusively to **CD PROJEKT S.A. / CD PROJEKT RED**.

This is an unofficial, non-commercial **hobby project** developed solely for educational and personal purposes. The author makes no claim of ownership, endorsement, or affiliation with CD PROJEKT RED. Card/game data used during development was accessed only within the limits permitted by publicly available endpoints/APIs. Original author-written source code is provided under the MIT License — see [LICENSE](LICENSE) for full details.

---

## Türkçe

**GwentAI**, *GWENT: The Witcher Card Game* için hobi ve öğrenme amacıyla geliştirilmiş gayriresmî, yapay zekâ destekli bir deste oluşturma (deckbuilding) asistanıdır.

### Proje Özeti (PDF ve LaTeX)
- **Türkçe:** [GwentAI_Overview.pdf](GwentAI_Overview.pdf) (GitHub üzerinde doğrudan görüntülenebilir) | [LaTeX Kaynağı](GwentAI_Overview.tex)
- **English:** [GwentAI_Overview_EN.pdf](GwentAI_Overview_EN.pdf) (viewable directly on GitHub) | [LaTeX Source](GwentAI_Overview_EN.tex)

### Özellikler
- **Set Transformer Modeli (`backend/Gwent_Deck_Model.py`):** Kart destesini sırasız bir küme olarak işleyip eksik kart slotları için sinerji tabanlı öneriler üretir.
- **Sezgisel Kural Motoru (`backend/rule_engine.py`):** Modelin ham önerilerini provizyon bütçesi, özel kart kısıtları (*Renfri*, *Golden Nekker*, *Shupe / Radeyah*), rol dengesi (*Thinning, Control, Engine, Pointslam*) ve arketip uyumuna göre filtreler ve sıralar.
- **Web Arayüzü & API (`frontend/`, `backend/main.py`):** React + Vite arayüzü ve FastAPI arka ucu ile canlı deste doğrulama ve kart önerisi.

### Veri Seti Politikası
Modelin eğitim veri seti ve yerel veritabanı dosyaları depoya **dahil edilmemiştir**. Depoda yalnızca kaynak kodlar ve eğitilmiş model ağırlıkları (`backend/checkpoints/gwent_best.pt`) yer alır.

### Yasal Uyarı & Lisans (CD PROJEKT RED)
**GWENT: The Witcher Card Game** oyununa ait tüm telif hakları, ticari markalar, kart isimleri, yetenekler ve ilgili tüm fikri mülkiyet hakları münhasıran **CD PROJEKT S.A. / CD PROJEKT RED**'e aittir.

Bu proje ticari olmayan bir **hobi çalışmasıdır**; yazar CD PROJEKT RED'e ait hiçbir varlık üzerinde hak iddia etmemekte ve herhangi bir resmi bağlantı beyan etmemektedir. Geliştirme sırasında yalnızca CD PROJEKT RED'in izin verdiği API sınırları çerçevesinde veri çekilmiştir. Ayrıntılar için [LICENSE](LICENSE) dosyasına bakınız.
