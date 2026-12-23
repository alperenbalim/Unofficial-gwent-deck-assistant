import React, { useState, useEffect } from 'react';

function App() {
  const [activeTab, setActiveTab] = useState('builder'); // 'builder' | 'meta'
  
  // Card Library States
  const [cards, setCards] = useState([]);
  const [loading, setLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedFaction, setSelectedFaction] = useState('All');
  const [selectedType, setSelectedType] = useState('All');
  const [selectedColor, setSelectedColor] = useState('All');
  const [selectedRarity, setSelectedRarity] = useState('All');
  const [selectedCategory, setSelectedCategory] = useState('All');
  const [page, setPage] = useState(0);
  const [hasMore, setHasMore] = useState(true);
  
  // Constants fetched on load
  const [factions, setFactions] = useState([]);
  const [categories, setCategories] = useState([]);
  const [allLeaders, setAllLeaders] = useState([]);
  const [allStratagems, setAllStratagems] = useState([]);
  const [metaDecks, setMetaDecks] = useState([]);
  
  // Active Deck States
  const [selectedLeader, setSelectedLeader] = useState(null);
  const [selectedStratagem, setSelectedStratagem] = useState(null);
  const [deckCards, setDeckCards] = useState([]); // List of Card Objects
  
  // Modals
  const [leaderModalOpen, setLeaderModalOpen] = useState(false);
  const [stratagemModalOpen, setStratagemModalOpen] = useState(false);
  
  // Validation Results
  const [validation, setValidation] = useState({
    is_valid: false,
    errors: ["Select a Leader Ability to start."],
    stats: {
      total_cards: 0,
      unit_count: 0,
      provisions_used: 0,
      provision_limit: 150,
      gold_count: 0,
      bronze_count: 0
    }
  });
  const [importUrl, setImportUrl] = useState('');
  const [isImporting, setIsImporting] = useState(false);
  
  // Google Sheets Sync States
  const [syncSheetUrl, setSyncSheetUrl] = useState('https://docs.google.com/spreadsheets/d/1h4m0zhPOiW2Tyaj26kGIvPdSXgtmgerR5uu7vBHM-BM/edit?gid=198175469#gid=198175469');
  const [syncStatus, setSyncStatus] = useState(null);
  const [isSyncing, setIsSyncing] = useState(false);

  // AI Synergy States
  const [aiRecommendations, setAiRecommendations] = useState([]);
  const [isAiLoading, setIsAiLoading] = useState(false);
  const [selectedAiModel, setSelectedAiModel] = useState("roberta-v1");

  // Poll function
  const pollSyncStatus = () => {
    fetch('/api/meta-decks/sync-status')
      .then(res => res.json())
      .then(data => {
        setSyncStatus(data);
        if (data.status === 'running') {
          setIsSyncing(true);
          setTimeout(pollSyncStatus, 2500);
        } else {
          setIsSyncing(false);
          if (data.status === 'completed') {
            fetch('/api/meta-decks')
              .then(resDecks => resDecks.json())
              .then(decks => setMetaDecks(decks))
              .catch(err => console.error("Error refetching meta decks:", err));
          }
        }
      })
      .catch(err => {
        console.error("Error polling sync status:", err);
        setIsSyncing(false);
      });
  };

  const startSheetsSync = () => {
    if (isSyncing) return;
    setIsSyncing(true);
    setSyncStatus({ status: 'running', progress: 0, total: 0, message: 'Initiating connection...' });
    
    fetch('/api/meta-decks/sync', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sheet_url: syncSheetUrl })
    })
      .then(res => {
        if (!res.ok) {
          return res.json().then(err => { throw new Error(err.detail || 'Sync failed') });
        }
        return res.json();
      })
      .then(() => {
        setTimeout(pollSyncStatus, 1500);
      })
      .catch(err => {
        alert(`Error starting sync: ${err.message}`);
        setIsSyncing(false);
        setSyncStatus(null);
      });
  };

  // 1. Fetch initial dropdown data, leaders, stratagems, and meta decks
  useEffect(() => {
    fetch('/api/factions')
      .then(res => res.json())
      .then(data => setFactions(data))
      .catch(err => console.error("Error fetching factions:", err));
      
    fetch('/api/categories')
      .then(res => res.json())
      .then(data => setCategories(data))
      .catch(err => console.error("Error fetching categories:", err));

    fetch('/api/leaders')
      .then(res => res.json())
      .then(data => setAllLeaders(data))
      .catch(err => console.error("Error fetching leaders:", err));

    fetch('/api/stratagems')
      .then(res => res.json())
      .then(data => setAllStratagems(data))
      .catch(err => console.error("Error fetching stratagems:", err));
      
    fetch('/api/meta-decks')
      .then(res => res.json())
      .then(data => setMetaDecks(data))
      .catch(err => console.error("Error fetching meta decks:", err));

    // Check for active sync running on start
    fetch('/api/meta-decks/sync-status')
      .then(res => res.json())
      .then(data => {
        if (data.status === 'running') {
          setSyncStatus(data);
          setIsSyncing(true);
          setTimeout(pollSyncStatus, 1000);
        }
      })
      .catch(err => console.error("Error checking initial sync status:", err));
  }, []);

  // 2. Fetch Card Library whenever search/filters change
  useEffect(() => {
    setLoading(true);
    let url = `/api/cards?limit=40&offset=${page * 40}`;
    
    if (searchQuery) url += `&search=${encodeURIComponent(searchQuery)}`;
    if (selectedFaction !== 'All') url += `&faction=${encodeURIComponent(selectedFaction)}`;
    if (selectedType !== 'All') url += `&type=${encodeURIComponent(selectedType)}`;
    if (selectedColor !== 'All') url += `&color=${encodeURIComponent(selectedColor)}`;
    if (selectedRarity !== 'All') url += `&rarity=${encodeURIComponent(selectedRarity)}`;
    if (selectedCategory !== 'All') url += `&category=${encodeURIComponent(selectedCategory)}`;

    fetch(url)
      .then(res => res.json())
      .then(data => {
        if (page === 0) {
          setCards(data);
        } else {
          setCards(prev => [...prev, ...data]);
        }
        setHasMore(data.length === 40);
        setLoading(false);
      })
      .catch(err => {
        console.error("Error fetching cards:", err);
        setLoading(false);
      });
  }, [searchQuery, selectedFaction, selectedType, selectedColor, selectedRarity, selectedCategory, page]);

  // Reset pagination on filter changes
  const resetFilters = () => {
    setSearchQuery('');
    setSelectedFaction('All');
    setSelectedType('All');
    setSelectedColor('All');
    setSelectedRarity('All');
    setSelectedCategory('All');
    setPage(0);
  };

  const handleFilterChange = (setter) => (e) => {
    setter(e.target.value);
    setPage(0);
  };

  const handleFactionSelect = (fac) => {
    setSelectedFaction(fac);
    setPage(0);
  };

  // 3. Auto-adjust filters when a Leader is selected (to only show leader's faction + Neutrals)
  useEffect(() => {
    if (selectedLeader) {
      // If selected faction is not the leader's faction and not Neutral/All, reset it to Leader's faction
      if (selectedFaction !== 'All' && selectedFaction !== 'Neutral' && selectedFaction !== selectedLeader.faction) {
        setSelectedFaction(selectedLeader.faction);
        setPage(0);
      }
    }
  }, [selectedLeader]);

  // 4. Trigger Real-time Deck Validation via API
  useEffect(() => {
    const deckData = {
      leader_id: selectedLeader ? selectedLeader.id : null,
      stratagem_id: selectedStratagem ? selectedStratagem.id : null,
      card_ids: deckCards.map(c => c.id)
    };

    fetch('/api/validate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(deckData)
    })
      .then(res => res.json())
      .then(data => setValidation(data))
      .catch(err => console.error("Error validating deck:", err));
  }, [selectedLeader, selectedStratagem, deckCards]);

  // 5. Deck Modification Logic
  const addCardToDeck = (card) => {
    // If no leader selected, warn the user
    if (!selectedLeader) {
      alert("Please select a Leader Ability first to start building your deck.");
      return;
    }

    // Faction check
    if (card.faction !== 'Neutral' && card.faction !== selectedLeader.faction && card.faction_secondary !== selectedLeader.faction) {
      alert(`Cannot add ${card.name} (${card.faction}) to a ${selectedLeader.faction} deck.`);
      return;
    }

    // Check count limits
    const currentCount = deckCards.filter(c => c.id === card.id).length;
    if (card.color === 'Gold' && currentCount >= 1) {
      alert(`You can only include 1 copy of Gold card "${card.name}" in your deck.`);
      return;
    }
    if (card.color === 'Bronze' && currentCount >= 2) {
      alert(`You can only include up to 2 copies of Bronze card "${card.name}" in your deck.`);
      return;
    }

    setDeckCards(prev => [...prev, card]);
  };

  const removeCardFromDeck = (cardId) => {
    setDeckCards(prev => {
      const index = prev.findIndex(c => c.id === cardId);
      if (index > -1) {
        const newDeck = [...prev];
        newDeck.splice(index, 1);
        return newDeck;
      }
      return prev;
    });
  };

  const clearDeck = () => {
    if (window.confirm("Are you sure you want to clear your current deck?")) {
      setSelectedLeader(null);
      setSelectedStratagem(null);
      setDeckCards([]);
    }
  };

  // Import a pre-made meta deck
  const importMetaDeck = (metaDeck) => {
    // 1. Set Leader
    const leaderCard = allLeaders.find(l => l.id === metaDeck.leader_id);
    setSelectedLeader(leaderCard || null);

    // 2. Set Stratagem
    const stratagemCard = allStratagems.find(s => s.id === metaDeck.stratagem_id);
    setSelectedStratagem(stratagemCard || null);

    // 3. Set deck cards directly from resolved cards returned by backend
    if (metaDeck.cards && metaDeck.cards.length > 0) {
      setDeckCards(metaDeck.cards);
    } else {
      setDeckCards([]);
    }
    setActiveTab('builder');
  };

  const importDeckFromUrl = (url) => {
    if (!url) return;
    setIsImporting(true);
    fetch('/api/import-url', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url })
    })
      .then(res => {
        if (!res.ok) {
          return res.json().then(err => { throw new Error(err.detail || 'Failed to import') });
        }
        return res.json();
      })
      .then(data => {
        if (data.success) {
          setSelectedLeader(data.leader);
          setSelectedStratagem(data.stratagem);
          setDeckCards(data.cards);
          setImportUrl('');
          setActiveTab('builder');
          alert("Deck imported successfully from PlayGwent!");
        } else {
          alert("Failed to import deck.");
        }
        setIsImporting(false);
      })
      .catch(err => {
        console.error("Error importing deck:", err);
        alert(`Error importing deck: ${err.message}`);
        setIsImporting(false);
      });
  };

  const getAiRecommendations = () => {
    if (!selectedLeader) {
      alert("Please select a Leader Ability first.");
      return;
    }
    
    const missingCount = 25 - deckCards.length;
    if (missingCount <= 0) {
      alert("Your deck already has 25 or more cards.");
      return;
    }
    
    setIsAiLoading(true);
    fetch('/api/recommend', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        leader_id: selectedLeader.id,
        faction: selectedLeader.faction,
        current_deck: deckCards.map(c => c.id),
        missing_count: missingCount
      })
    })
      .then(res => {
        if (!res.ok) return res.json().then(err => { throw new Error(err.detail || "Server error") });
        return res.json();
      })
      .then(data => {
        setAiRecommendations(data.recommendations || []);
        setIsAiLoading(false);
      })
      .catch(err => {
        alert("Error fetching AI recommendations: " + err.message);
        setIsAiLoading(false);
      });
  };

  // Group and sort deck list for display
  const getGroupedDeckCards = () => {
    const counts = {};
    const cardMap = {};
    
    deckCards.forEach(card => {
      counts[card.id] = (counts[card.id] || 0) + 1;
      cardMap[card.id] = card;
    });

    return Object.keys(counts)
      .map(id => ({
        card: cardMap[id],
        count: counts[id]
      }))
      .sort((a, b) => {
        // Sort Gold first, then by provision cost descending, then by name
        if (a.card.color !== b.card.color) {
          return a.card.color === 'Gold' ? -1 : 1;
        }
        if (b.card.provision !== a.card.provision) {
          return b.card.provision - a.card.provision;
        }
        return a.card.name.localeCompare(b.card.name);
      });
  };

  const loadMoreCards = () => {
    if (hasMore && !loading) {
      setPage(prev => prev + 1);
    }
  };

  const getFactionColor = (fac) => {
    switch(fac) {
      case 'Monster': return 'var(--fac-monster)';
      case 'Nilfgaard': return 'var(--fac-nilfgaard)';
      case 'Northern Realms': return 'var(--fac-nr)';
      case 'Scoiatael': return 'var(--fac-scoiatael)';
      case 'Skellige': return 'var(--fac-skellige)';
      case 'Syndicate': return 'var(--fac-syndicate)';
      default: return 'var(--fac-neutral)';
    }
  };

  return (
    <div className="app-container">
      {/* 1. SIDEBAR (Deck list & validation rules) */}
      <aside className="sidebar">
        <div className="sidebar-header">
          <h1 className="title-font">Gwent AI</h1>
          <div className="subtitle">Deck Builder</div>
        </div>
        
        <div className="sidebar-content">
          {/* Leader and Stratagem Slots */}
          <div className="slot-container">
            {/* Leader Slot */}
            <div 
              className={`deck-slot ${selectedLeader ? 'active' : ''}`}
              onClick={() => setLeaderModalOpen(true)}
            >
              <div className="slot-title">Leader Ability</div>
              {selectedLeader ? (
                <>
                  <div className="slot-value">{selectedLeader.name}</div>
                  <div className="slot-bonus">+{selectedLeader.provision} Prov</div>
                </>
              ) : (
                <div className="slot-value" style={{ color: 'var(--text-muted)' }}>+ Select Leader</div>
              )}
            </div>
            
            {/* Stratagem Slot */}
            <div 
              className={`deck-slot stratagem ${selectedStratagem ? 'active' : ''}`}
              onClick={() => setStratagemModalOpen(true)}
            >
              <div className="slot-title">Stratagem</div>
              {selectedStratagem ? (
                <div className="slot-value">{selectedStratagem.name}</div>
              ) : (
                <div className="slot-value" style={{ color: 'var(--text-muted)' }}>+ Select Stratagem</div>
              )}
            </div>
          </div>
          
          {/* Deck Stats counters */}
          <div className="deck-stats">
            <div className="stat-row">
              <span className="stat-label">Total Cards:</span>
              <span className={`stat-value ${validation.stats.total_cards < 25 ? 'danger' : 'success'}`}>
                {validation.stats.total_cards} / 25
              </span>
            </div>
            
            <div className="stat-row">
              <span className="stat-label">Unit Cards:</span>
              <span className={`stat-value ${validation.stats.unit_count < 13 ? 'danger' : 'success'}`}>
                {validation.stats.unit_count} / 13
              </span>
            </div>
            
            <div className="stat-row">
              <span className="stat-label">Provisions Used:</span>
              <span className={`stat-value ${validation.stats.provisions_used > validation.stats.provision_limit ? 'danger' : ''}`}>
                {validation.stats.provisions_used} / {validation.stats.provision_limit}
              </span>
            </div>
            <div className="progress-bar-container">
              <div 
                className={`progress-bar ${validation.stats.provisions_used > validation.stats.provision_limit ? 'danger' : ''}`}
                style={{ width: `${Math.min(100, (validation.stats.provisions_used / validation.stats.provision_limit) * 100)}%` }}
              ></div>
            </div>
          </div>
          
          {/* Deck Cards List view */}
          <div className="deck-list-title">
            <span>Deck Cards</span>
            {deckCards.length > 0 && (
              <span style={{ cursor: 'pointer', color: 'var(--danger)' }} onClick={clearDeck}>
                Clear All
              </span>
            )}
          </div>
          
          <div className="deck-list-cards">
            {deckCards.length === 0 ? (
              <div style={{ textAlign: 'center', padding: '30px 10px', color: 'var(--text-muted)', fontSize: '0.8rem' }}>
                Your deck is empty.<br />Click cards from the library to add them.
              </div>
            ) : (
              getGroupedDeckCards().map(({ card, count }) => (
                <div key={card.id} className={`deck-item ${card.color.toLowerCase()}`} style={{ borderLeftColor: getFactionColor(card.faction) }}>
                  <div className="deck-item-left">
                    <span className="deck-item-prov">{card.provision}</span>
                    <span className="deck-item-name">
                      {card.name} 
                      {count > 1 && <span className="deck-item-count">x{count}</span>}
                    </span>
                  </div>
                  <button className="deck-item-remove" onClick={() => removeCardFromDeck(card.id)}>×</button>
                </div>
              ))
            )}
          </div>
        </div>
        
        {/* Footer with validation errors */}
        <div className="sidebar-footer">
          <div className={`validation-box ${validation.is_valid ? 'valid' : ''}`}>
            <div className="validation-title">
              {validation.is_valid ? 'Deck Valid' : 'Deck Issues'}
            </div>
            {validation.is_valid ? (
              <p>Your deck is ready for battle! Provisions and card limits are satisfied.</p>
            ) : (
              <ul className="validation-errors">
                {validation.errors.map((err, i) => (
                  <li key={i}>{err}</li>
                ))}
              </ul>
            )}
          </div>
          
          <button 
            className="action-btn"
            disabled={!validation.is_valid}
            onClick={() => alert("Deck building complete! AI analysis phase will be implemented in Phase 2 using match datasets.")}
            style={{ opacity: validation.is_valid ? 1 : 0.6, cursor: validation.is_valid ? 'pointer' : 'not-allowed' }}
          >
            Deploy Deck
          </button>
        </div>
      </aside>
      
      {/* 2. MAIN WORKSPACE */}
      <main className="main-content">
        {/* Navigation Tabs */}
        <nav className="tabs">
          <button 
            className={`tab-btn ${activeTab === 'builder' ? 'active' : ''}`}
            onClick={() => setActiveTab('builder')}
          >
            Library & Builder
          </button>
          <button 
            className={`tab-btn ${activeTab === 'meta' ? 'active' : ''}`}
            onClick={() => setActiveTab('meta')}
          >
            Meta Decks
          </button>
          <button 
            className={`tab-btn ${activeTab === 'ai' ? 'active' : ''}`}
            onClick={() => setActiveTab('ai')}
          >
            AI Synergy
          </button>
        </nav>
        
        {activeTab === 'builder' ? (
          <>
            {/* Filtering toolbar */}
            <div className="toolbar">
              <div className="search-row">
                <input 
                  type="text" 
                  className="search-input" 
                  placeholder="Search card name, ability, or keywords..."
                  value={searchQuery}
                  onChange={(e) => { setSearchQuery(e.target.value); setPage(0); }}
                />
                <button className="filter-btn" onClick={resetFilters}>Reset</button>
              </div>
              
              {/* Faction selector (Custom horizontal tags) */}
              <div className="faction-filters">
                <button 
                  className={`filter-btn ${selectedFaction === 'All' ? 'active' : ''}`}
                  onClick={() => handleFactionSelect('All')}
                >
                  All Factions
                </button>
                {factions.map(fac => {
                  // Disable non-compatible factions if leader is selected
                  const isDisabled = selectedLeader && fac !== 'Neutral' && fac !== selectedLeader.faction;
                  return (
                    <button 
                      key={fac}
                      className={`filter-btn ${selectedFaction === fac ? 'active' : ''} ${fac}`}
                      onClick={() => !isDisabled && handleFactionSelect(fac)}
                      style={{ opacity: isDisabled ? 0.25 : 1, cursor: isDisabled ? 'not-allowed' : 'pointer' }}
                      title={isDisabled ? `Compatible only with ${selectedLeader.faction} deck` : ''}
                    >
                      {fac}
                    </button>
                  );
                })}
              </div>
              
              {/* Dropdown Filters row */}
              <div className="filter-row">
                <select className="select-filter" value={selectedType} onChange={handleFilterChange(setSelectedType)}>
                  <option value="All">All Types</option>
                  <option value="Unit">Unit</option>
                  <option value="Special">Special</option>
                  <option value="Artifact">Artifact</option>
                </select>
                
                <select className="select-filter" value={selectedColor} onChange={handleFilterChange(setSelectedColor)}>
                  <option value="All">All Colors</option>
                  <option value="Gold">Gold (Gold Borders)</option>
                  <option value="Bronze">Bronze (Bronze Borders)</option>
                </select>
                
                <select className="select-filter" value={selectedRarity} onChange={handleFilterChange(setSelectedRarity)}>
                  <option value="All">All Rarities</option>
                  <option value="Legendary">Legendary</option>
                  <option value="Epic">Epic</option>
                  <option value="Rare">Rare</option>
                  <option value="Common">Common</option>
                </select>
                
                <select className="select-filter" value={selectedCategory} onChange={handleFilterChange(setSelectedCategory)}>
                  <option value="All">All Categories</option>
                  {categories.slice(0, 40).map(cat => (
                    <option key={cat} value={cat}>{cat}</option>
                  ))}
                </select>
              </div>
            </div>
            
            {/* Card display grid */}
            <div className="grid-container">
              {cards.length === 0 && !loading && (
                <div className="empty-state">
                  <h3>No Cards Found</h3>
                  <p style={{ marginTop: '10px' }}>Try resetting your filters or modifying your search query.</p>
                </div>
              )}
              
              {cards.map(card => (
                <div key={card.id} className="card-wrapper" onClick={() => addCardToDeck(card)}>
                  <div className={`gwent-card ${card.color.toLowerCase()}`}>
                    {/* Card artwork from Gwent.one */}
                    <div 
                      className="card-art-frame"
                      style={{ backgroundImage: `url(https://gwent.one/image/gwent/assets/card/art/low/${card.art_id}.jpg)` }}
                    >
                      <div className="card-overlay"></div>
                      
                      {/* Power badge if card is Unit */}
                      {card.type === 'Unit' && (
                        <div className="card-badge power">{card.power}</div>
                      )}
                      
                      {/* Provision badge */}
                      <div className="card-badge prov">{card.provision}</div>
                      
                      {/* Faction color indicator dot */}
                      <div 
                        className="card-faction-indicator" 
                        style={{ backgroundColor: getFactionColor(card.faction) }}
                      ></div>
                    </div>
                    
                    <div className="card-info">
                      <div>
                        <div className="card-name">{card.name}</div>
                        <div className="card-category">{card.categories.join(', ')}</div>
                      </div>
                      <div className="card-footer-stats">
                        <span>{card.rarity}</span>
                        <span>{card.type}</span>
                      </div>
                    </div>
                  </div>
                  
                  {/* Tooltip detail on hover */}
                  <div className="card-tooltip">
                    <div className="tooltip-header">
                      <span className="tooltip-name">{card.name}</span>
                      <span className="tooltip-type">{card.rarity} {card.type}</span>
                    </div>
                    <div 
                      className="tooltip-ability"
                      dangerouslySetInnerHTML={{ __html: card.ability_html || card.ability || 'No ability.' }}
                    ></div>
                    {card.flavor && (
                      <div className="tooltip-flavor">{card.flavor}</div>
                    )}
                  </div>
                </div>
              ))}
              
              {loading && (
                <div className="loading-state">
                  <div className="loading-spinner"></div>
                  <span>Loading cards...</span>
                </div>
              )}
              
              {hasMore && !loading && cards.length > 0 && (
                <button 
                  className="filter-btn" 
                  onClick={loadMoreCards}
                  style={{ gridColumn: '1 / -1', margin: '20px auto', display: 'block', width: '200px' }}
                >
                  Load More Cards
                </button>
              )}
            </div>
          </>
        ) : activeTab === 'meta' ? (
          /* Meta Decks View */
          <div className="meta-decks-container">
            <h2 style={{ marginBottom: '5px' }}>Popular Meta Decks</h2>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem', marginBottom: '20px' }}>
              Load a community deck list to test constraints, view card structures, and analyze synergies.
            </p>

            {/* Widgets Panel Grid */}
            <div className="widgets-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '20px', marginBottom: '30px' }}>
              
              {/* PlayGwent URL Import Widget */}
              <div className="meta-deck-card" style={{ border: '1.5px solid rgba(255,255,255,0.1)', padding: '20px', margin: 0 }}>
                <h3 style={{ color: 'var(--gold)', marginBottom: '8px' }}>Import PlayGwent Deck URL</h3>
                <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', marginBottom: '15px' }}>
                  Paste any deck or guide URL from playgwent.com (e.g., /decks/guides/...) to load all of its cards, leader ability, and stratagem automatically.
                </p>
                <div style={{ display: 'flex', gap: '10px' }}>
                  <input 
                    type="text" 
                    className="search-input" 
                    placeholder="https://www.playgwent.com/en/decks/ede96e063499a3cfbdf9ba03a832c651"
                    value={importUrl}
                    onChange={(e) => setImportUrl(e.target.value)}
                    style={{ flex: 1 }}
                  />
                  <button 
                    className="filter-btn active" 
                    onClick={() => importDeckFromUrl(importUrl)}
                    disabled={isImporting || !importUrl}
                    style={{ opacity: (isImporting || !importUrl) ? 0.6 : 1 }}
                  >
                    {isImporting ? 'Importing...' : 'Import'}
                  </button>
                </div>
              </div>

              {/* Google Sheets Sync Widget */}
              <div className="meta-deck-card" style={{ border: '1.5px solid var(--gold)', padding: '20px', margin: 0 }}>
                <h3 style={{ color: 'var(--gold)', marginBottom: '8px' }}>Sync Decks from Google Sheets</h3>
                <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', marginBottom: '15px' }}>
                  Sync the popular meta decks directly from the collaborative Google Sheet containing playgwent.com deck links.
                </p>
                <div style={{ display: 'flex', gap: '10px', marginBottom: '10px' }}>
                  <input 
                    type="text" 
                    className="search-input" 
                    placeholder="Google Spreadsheet URL..."
                    value={syncSheetUrl}
                    onChange={(e) => setSyncSheetUrl(e.target.value)}
                    style={{ flex: 1 }}
                    disabled={isSyncing}
                  />
                  <button 
                    className="filter-btn active" 
                    onClick={startSheetsSync}
                    disabled={isSyncing || !syncSheetUrl}
                    style={{ opacity: (isSyncing || !syncSheetUrl) ? 0.6 : 1 }}
                  >
                    {isSyncing ? 'Syncing...' : 'Sync'}
                  </button>
                </div>
                
                {/* Sync status / progress display */}
                {syncStatus && (
                  <div className="sync-status-box" style={{ 
                    marginTop: '10px', 
                    padding: '8px 12px', 
                    borderRadius: '4px', 
                    fontSize: '0.75rem',
                    backgroundColor: 'rgba(255, 255, 255, 0.05)',
                    borderLeft: `3px solid ${syncStatus.status === 'completed' ? 'var(--success, #4caf50)' : syncStatus.status === 'failed' ? 'var(--danger, #f44336)' : 'var(--gold, #ffb74d)'}`
                  }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontWeight: 'bold', marginBottom: '4px' }}>
                      <span style={{ textTransform: 'capitalize' }}>Status: {syncStatus.status}</span>
                      {syncStatus.status === 'running' && syncStatus.total > 0 && (
                        <span>{syncStatus.progress} / {syncStatus.total}</span>
                      )}
                    </div>
                    <div style={{ color: 'var(--text-muted)' }}>{syncStatus.message}</div>
                    
                    {/* Progress Bar */}
                    {syncStatus.status === 'running' && syncStatus.total > 0 && (
                      <div style={{ width: '100%', height: '4px', backgroundColor: 'rgba(255,255,255,0.1)', marginTop: '6px', borderRadius: '2px', overflow: 'hidden' }}>
                        <div style={{ 
                          height: '100%', 
                          backgroundColor: 'var(--gold)', 
                          width: `${(syncStatus.progress / syncStatus.total) * 100}%`,
                          transition: 'width 0.4s ease'
                        }}></div>
                      </div>
                    )}
                  </div>
                )}
              </div>

            </div>
            
            {metaDecks.map((meta, index) => (
              <div key={index} className="meta-deck-card">
                <div className="meta-deck-header">
                  <h3 className="meta-deck-name">{meta.name}</h3>
                  <button className="filter-btn active" onClick={() => importMetaDeck(meta)}>
                    Load Deck
                  </button>
                </div>
                <p className="meta-deck-desc">{meta.description}</p>
                <div className="meta-deck-stats-row">
                  <span><strong>Faction:</strong> {meta.faction}</span>
                  <span><strong>Total Cards:</strong> {meta.card_ids.length}</span>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="ai-synergy-view">
              <h2>AI Synergy Lab</h2>
              <p style={{ color: 'var(--text-muted)', marginBottom: '20px' }}>
                Use our trained Deep Learning model to find the best cards for your deck based on your leader and current synergy.
              </p>
              
              <div className="ai-controls">
                <div className="form-group" style={{ maxWidth: '300px' }}>
                  <label>AI Model</label>
                  <select 
                    value={selectedAiModel} 
                    onChange={e => setSelectedAiModel(e.target.value)}
                    className="form-control"
                  >
                    <option value="roberta-v1">RoBERTa Set-Transformer (v1)</option>
                  </select>
                </div>
                
                <div className="ai-status">
                  <div className="stat-row">
                    <span className="stat-label">Current Deck Size:</span>
                    <span className="stat-value">{deckCards.length} / 25</span>
                  </div>
                  <div className="stat-row">
                    <span className="stat-label">Missing Cards:</span>
                    <span className="stat-value" style={{ color: deckCards.length < 25 ? 'var(--warning)' : 'var(--success)' }}>
                      {Math.max(0, 25 - deckCards.length)}
                    </span>
                  </div>
                </div>
                
                <button 
                  className="action-btn"
                  onClick={getAiRecommendations}
                  disabled={deckCards.length >= 25 || !selectedLeader || isAiLoading}
                  style={{ marginTop: '20px', width: '100%', maxWidth: '300px' }}
                >
                  {isAiLoading ? 'Analyzing Synergy...' : 'Get AI Recommendations'}
                </button>
              </div>

              {aiRecommendations.length > 0 && (() => {
                // Calculate target provision per slot for display
                const usedProv = deckCards.reduce((sum, c) => sum + (c.provision || 0), 0);
                const maxProv = 150 + (selectedLeader?.provision || 0);
                const remaining = maxProv - usedProv;
                const missingCount = Math.max(0, 25 - deckCards.length);
                const targetPerSlot = missingCount > 0 ? Math.round(remaining / missingCount) : 0;

                return (
                  <div className="ai-results">
                    <div className="ai-results-header">
                      <h3>AI Suggested Replacements</h3>
                      <div className="ai-budget-badge">
                        Provision Budget: <strong>{remaining}</strong> remaining 
                        &nbsp;·&nbsp;Target per slot: <strong>{targetPerSlot}</strong>
                      </div>
                    </div>
                    <div className="ai-slots-grid">
                      {aiRecommendations.map((slotData, index) => (
                        <div key={index} className="ai-slot">
                          <div className="ai-slot-title">Missing Slot {index + 1}</div>
                          <div className="ai-slot-options">
                            {slotData.cards.map((rec, cIdx) => {
                              const color = (rec.full_card.color || 'bronze').toLowerCase();
                              const isBestPick = cIdx === 0;
                              const colorLabel = rec.full_card.color || 'Bronze';
                              const colorStyle = color === 'gold' 
                                ? { borderTop: '3px solid #f0c040', background: 'rgba(240,192,64,0.06)' }
                                : color === 'silver'
                                ? { borderTop: '3px solid #b0c4de', background: 'rgba(176,196,222,0.06)' }
                                : { borderTop: `3px solid ${getFactionColor(rec.full_card.faction)}` };

                              return (
                                <div
                                  key={cIdx}
                                  className={`card ai-rec-card ${color} ${isBestPick ? 'ai-best-pick' : ''}`}
                                  style={colorStyle}
                                  onClick={() => addCardToDeck(rec.full_card)}
                                  title={`Click to add to deck`}
                                >
                                  {isBestPick && (
                                    <div className="ai-best-badge">✦ Best Pick</div>
                                  )}
                                  <div className="card-header">
                                    <span className="card-provision">{rec.full_card.provision}</span>
                                    <span className="card-power">{rec.full_card.power || ''}</span>
                                  </div>
                                  <div className="card-name">{rec.full_card.name}</div>
                                  <div className="ai-card-meta">
                                    <span className={`ai-color-dot ${color}`}></span>
                                    {colorLabel} · {rec.full_card.type}
                                  </div>
                                  <div className="ai-confidence">
                                    #{cIdx + 1} Choice
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })()}
            </div>

        )}
      </main>
      
      {/* 3. MODAL SELECTORS */}
      {/* Leader Modal Selector */}
      {leaderModalOpen && (
        <div className="modal-overlay" onClick={() => setLeaderModalOpen(false)}>
          <div className="modal-content" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h2>Select Leader Ability</h2>
              <button className="modal-close" onClick={() => setLeaderModalOpen(false)}>×</button>
            </div>
            
            <div className="modal-body">
              {allLeaders
                // If a faction filter is set (not All/Neutral), only show leaders of that faction
                .filter(l => selectedFaction === 'All' || selectedFaction === 'Neutral' || l.faction === selectedFaction)
                .map(leader => (
                  <div 
                    key={leader.id} 
                    className="modal-item-card"
                    onClick={() => {
                      setSelectedLeader(leader);
                      // Clear deck cards that aren't compatible with this leader
                      setDeckCards(prev => prev.filter(c => c.faction === 'Neutral' || c.faction === leader.faction || c.faction_secondary === leader.faction));
                      setLeaderModalOpen(false);
                    }}
                  >
                    <div>
                      <div className="modal-item-name">{leader.name}</div>
                      <div 
                        className="modal-item-desc"
                        dangerouslySetInnerHTML={{ __html: leader.ability_html || leader.ability }}
                      ></div>
                    </div>
                    
                    <div className="modal-item-footer">
                      <span style={{ color: getFactionColor(leader.faction), fontWeight: 'bold' }}>
                        {leader.faction}
                      </span>
                      <span className="modal-item-bonus">
                        +{leader.provision} Provisions
                      </span>
                    </div>
                  </div>
                ))}
            </div>
          </div>
        </div>
      )}
      
      {/* Stratagem Modal Selector */}
      {stratagemModalOpen && (
        <div className="modal-overlay" onClick={() => setStratagemModalOpen(false)}>
          <div className="modal-content" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h2>Select Stratagem</h2>
              <button className="modal-close" onClick={() => setStratagemModalOpen(false)}>×</button>
            </div>
            
            <div className="modal-body">
              {allStratagems.map(stratagem => (
                <div 
                  key={stratagem.id} 
                  className="modal-item-card"
                  onClick={() => {
                    setSelectedStratagem(stratagem);
                    setStratagemModalOpen(false);
                  }}
                >
                  <div>
                    <div className="modal-item-name">{stratagem.name}</div>
                    <div 
                      className="modal-item-desc"
                      dangerouslySetInnerHTML={{ __html: stratagem.ability_html || stratagem.ability }}
                    ></div>
                  </div>
                  
                  <div className="modal-item-footer">
                    <span style={{ color: 'var(--text-muted)' }}>Tactical Card</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
