# GwentAI

**GwentAI**, *GWENT: The Witcher Card Game* için hobi ve öğrenme amacıyla geliştirilmiş yapay zekâ destekli bir deste oluşturma (deckbuilding) asistanıdır.

Projenin basitleştirilmiş mimari ve çalışma açıklaması için [GwentAI_Overview.tex](GwentAI_Overview.tex) dosyasına bakabilirsiniz.

## Özellikler
- **Set Transformer Modeli (`backend/Gwent_Deck_Model.py`):** Kart destesini sırasız bir küme olarak işleyip eksik kart slotları için sinerji tabanlı öneriler üretir.
- **Sezgisel Kural Motoru (`backend/rule_engine.py`):** Modelin ham önerilerini provizyon bütçesi, özel kart kısıtları (Renfri, Golden Nekker, Shupe/Radeyah), rol dengesi (*Thinning, Control, Engine, Pointslam*) ve arketip uyumuna göre filtreler ve sıralar.
- **Web Arayüzü & API (`frontend/`, `backend/main.py`):** React + Vite arayüzü ve FastAPI arka ucu ile canlı deste doğrulama ve kart önerisi.

## Veri Seti Politikası
Modelin eğitim veri seti ve yerel veritabanı dosyaları depoya dahil edilmemiştir. Depoda yalnızca kaynak kodlar ve eğitilmiş model ağırlıkları (`backend/checkpoints/gwent_best.pt`) yer alır.

## Yasal Uyarı & Lisans (CD PROJEKT RED)
**GWENT: The Witcher Card Game** oyununa ait tüm telif hakları, ticari markalar, kart isimleri, yetenekler ve ilgili tüm fikri mülkiyet hakları münhasıran **CD PROJEKT S.A. / CD PROJEKT RED**'e aittir.

Bu proje ticari olmayan bir **hobi çalışmasıdır**; yazar CD PROJEKT RED'e ait hiçbir varlık üzerinde hak iddia etmemekte ve herhangi bir resmi bağlantı beyan etmemektedir. Geliştirme sırasında yalnızca CD PROJEKT RED'in izin verdiği API sınırları çerçevesinde veri çekilmiştir. Ayrıntılar için [LICENSE](LICENSE) dosyasına bakınız.
