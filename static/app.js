// Floworx Smart Trade Pro — Live NSE Market Terminal (Hindi & English)

let appState = {
  snapshot: null,
  portfolio: null,
  alerts: [],
  unreadCount: 0,
  heroMode: "overall", // 'overall' | 'call' | 'put' | 'penny'
  scannerFilter: "all", // 'all' | 'watchlist' | 'top' | 'bull' | 'put' | 'penny'
  optFilter: "all", // 'all' | 'ce' | 'pe'
  myCapital: 10000,
  watchlist: new Set(),
  pinnedList: [],
  publicLiveUrl: "",
  xrayStock: null,
  soundEnabled: true,
  lastAlertId: 0,
  countdown: 5,
  modalStock: null,
};

async function copyPublicLiveUrl() {
  if (!appState.publicLiveUrl) return;
  try {
    await navigator.clipboard.writeText(appState.publicLiveUrl);
    showToast(`Live URL copied: ${appState.publicLiveUrl}`);
  } catch (e) {
    showToast(`Live URL: ${appState.publicLiveUrl}`);
  }
}

async function toggleWatchlist(symbol, ticker = null, name = null) {
  const found = (appState.snapshot?.stocks || []).find((s) => s.symbol === symbol) || appState.pinnedList.find((s) => s.symbol === symbol);
  const tkr = ticker || found?.ticker || symbol.replace(".NS", "");
  const nm = name || found?.name || tkr;
  try {
    const res = await fetch("/api/pinned/toggle", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol, ticker: tkr, name: nm }),
    });
    const data = await res.json();
    if (data.ok) {
      appState.watchlist = new Set((data.pinned_stocks || []).map((x) => x.symbol));
      const pRes = await fetch("/api/pinned");
      const pData = await pRes.json();
      appState.pinnedList = pData.pinned || [];
      showToast(data.pinned ? `${tkr} added to Pinned Watchlist` : `Removed ${tkr} from Watchlist`);
      renderPinnedShares();
      renderFourGems();
      renderHeroCard();
      renderTop6();
      renderScannerTable();
      renderPennyTab();
      updateXrayPinButton();
      onGlobalSearchInput();
    }
  } catch (err) {
    showToast("Pin update karne mein error aaya", true);
  }
}

function updateXrayPinButton() {
  const btn = document.getElementById("xray-pin-btn");
  const s = appState.xrayStock;
  if (!btn || !s) return;
  btn.classList.remove("hidden");
  const isPinned = appState.watchlist.has(s.symbol);
  btn.textContent = isPinned ? "Pinned" : "Pin Stock";
  btn.className = isPinned
    ? "px-3 py-1.5 rounded-lg bg-amber-400 text-slate-950 border border-amber-300 text-xs font-black transition"
    : "px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-400 hover:text-slate-950 border border-amber-400/50 text-xs font-black text-amber-300 transition";
}

function togglePinFromXray() {
  if (!appState.xrayStock) return;
  toggleWatchlist(appState.xrayStock.symbol, appState.xrayStock.ticker, appState.xrayStock.name);
}

function scrollToPinned() {
  switchTab("tab-best");
  const el = document.getElementById("pinned-shares-section");
  if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
}

function onGlobalSearchInput() {
  const input = document.getElementById("global-share-search");
  const dd = document.getElementById("global-search-dropdown");
  if (!input || !dd) return;
  const q = input.value.trim();
  if (!q) {
    dd.classList.add("hidden");
    dd.innerHTML = "";
    return;
  }
  const ql = q.toLowerCase();
  const stocks = appState.snapshot?.stocks || [];
  const matches = stocks
    .filter((s) => s.ticker.toLowerCase().includes(ql) || s.name.toLowerCase().includes(ql) || s.sector.toLowerCase().includes(ql))
    .slice(0, 7);

  let html = matches
    .map((s) => {
      const isBear = s.direction === "BEARISH";
      const isPinned = appState.watchlist.has(s.symbol);
      return `
        <div class="p-2.5 hover:bg-[#171e2e] flex items-center justify-between gap-2 text-xs">
          <div onclick="openXrayModal('${s.symbol}'); document.getElementById('global-search-dropdown').classList.add('hidden');" class="cursor-pointer flex-1 min-w-0">
            <div class="flex items-center gap-2">
              <strong class="text-white font-extrabold">${s.ticker}</strong>
              <span class="px-1.5 py-0.5 rounded text-[10px] font-bold ${isBear ? "bg-[#f23645]/20 text-[#f23645]" : "bg-[#00c087]/20 text-[#00c087]"}">${isBear ? "PUT/SELL" : "BUY"}</span>
              <span class="text-amber-300 font-bold num-mono">${s.score}%</span>
            </div>
            <div class="text-[11px] text-slate-400 truncate">${s.name} • Buy ${fmtINR(s.buy_price)} → Target ${fmtINR(s.target_price)}</div>
          </div>
          <div class="flex items-center gap-1.5 shrink-0 num-mono">
            <strong class="text-white">${fmtINR(s.price)}</strong>
            <button onclick="event.stopPropagation(); toggleWatchlist('${s.symbol}', '${s.ticker}', '${s.name.replace(/'/g, "")}')"
              class="px-2 py-1 rounded ${isPinned ? "bg-amber-400 text-slate-950" : "bg-slate-800 text-amber-300 hover:bg-amber-400 hover:text-slate-950"} text-[10px] font-black font-sans">
              ${isPinned ? "Pinned" : "Pin"}
            </button>
          </div>
        </div>
      `;
    })
    .join("");

  const cleanQ = q.toUpperCase().replace(".NS", "");
  html += `
    <div onclick="submitGlobalSearch()" class="cursor-pointer p-2.5 bg-[#111622] hover:bg-[#1b2336] text-xs font-bold text-[#00c087] flex items-center justify-between">
      <span>Live NSE Search: "${cleanQ}" (Chart, Audit &amp; Option Chain)</span>
      <span class="text-slate-400">Enter ↵</span>
    </div>
  `;

  dd.innerHTML = html;
  dd.classList.remove("hidden");
}

function submitGlobalSearch() {
  const input = document.getElementById("global-share-search");
  const dd = document.getElementById("global-search-dropdown");
  if (!input) return;
  const q = input.value.trim();
  if (!q) return;
  if (dd) dd.classList.add("hidden");

  const ql = q.toLowerCase();
  const stocks = appState.snapshot?.stocks || [];
  const exact = stocks.find((s) => s.ticker.toLowerCase() === ql || s.symbol.toLowerCase() === ql);
  const starts = stocks.find((s) => s.ticker.toLowerCase().startsWith(ql));
  const byName = stocks.find((s) => s.name.toLowerCase().includes(ql));
  const targetSym = exact ? exact.symbol : (starts ? starts.symbol : (byName ? byName.symbol : q));
  openXrayModal(targetSym);
}

document.addEventListener("click", (e) => {
  const dd = document.getElementById("global-search-dropdown");
  const inp = document.getElementById("global-share-search");
  if (dd && inp && !dd.contains(e.target) && e.target !== inp) {
    dd.classList.add("hidden");
  }
});

function computeCapitalSizing(stock) {
  const cap = Math.max(500, Number(appState.myCapital || 10000));
  const riskPerShare = Math.max(0.05, Math.abs(stock.buy_price - stock.stop_loss));
  const maxRiskAllowed = cap * 0.01; // STRICT 1% max capital risk per trade (Loss Protection Shield)
  const qtyByRisk = Math.max(1, Math.floor(maxRiskAllowed / riskPerShare));
  const qtyByCap = Math.max(0, Math.floor(cap / Math.max(0.05, stock.buy_price)));
  const qty = Math.min(qtyByRisk, qtyByCap);
  const estProfit = qty * Math.abs(stock.target_price - stock.buy_price);
  const estLoss = qty * riskPerShare;
  const trail50 = stock.direction === "BEARISH"
    ? (stock.buy_price - (stock.buy_price - stock.target_price) * 0.5).toFixed(2)
    : (stock.buy_price + (stock.target_price - stock.buy_price) * 0.5).toFixed(2);
  return { cap, qty, estProfit, estLoss, trail50 };
}

function copyBrokerPlan(symbol) {
  const s = (appState.snapshot?.stocks || []).find((x) => x.symbol === symbol);
  if (!s) return;
  const sz = computeCapitalSizing(s);
  const side = s.direction === "BEARISH" ? "SELL / PUT" : "BUY";
  const strikeTxt = s.option_rec ? ` | Option: ${s.option_rec.label}` : "";
  const plan =
    `${s.ticker} (NSE) — ${side}${strikeTxt}\n` +
    `Entry: ₹${s.buy_price} | Target (GTT): ₹${s.target_price} (+${s.target_pct}%) | Strict SL: ₹${s.stop_loss} (-${s.sl_pct}%)\n` +
    `Capital ₹${sz.cap.toLocaleString("en-IN")} -> Qty: ${sz.qty} | Est Profit: +₹${sz.estProfit.toFixed(0)} | Max Risk: -₹${sz.estLoss.toFixed(0)}\n` +
    `Trailing Rule: ₹${sz.trail50} hit hote hi SL ko Entry (₹${s.buy_price}) par shift karein.`;

  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(plan).then(() => {
      showToast(`Broker trade plan copied: ${s.ticker}`);
    }).catch(() => {
      showToast(`Plan ready: ${s.ticker} @ ₹${s.buy_price} | TGT ₹${s.target_price} | SL ₹${s.stop_loss}`);
    });
  } else {
    showToast(`Plan: ${s.ticker} @ ₹${s.buy_price} | TGT ₹${s.target_price} | SL ₹${s.stop_loss}`);
  }
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

function fmtINR(num) {
  if (num === null || num === undefined || Number.isNaN(Number(num))) return "₹0.00";
  return "₹" + Number(num).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmtSignedINR(num) {
  const n = Number(num || 0);
  const sign = n > 0 ? "+" : (n < 0 ? "-" : "");
  return `${sign}₹${Math.abs(n).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function showToast(msg, isError = false) {
  const el = document.getElementById("ui-toast");
  el.textContent = msg;
  el.className = `fixed bottom-5 right-5 z-50 max-w-sm rounded-xl px-4 py-3 text-xs sm:text-sm font-bold shadow-2xl border ${
    isError ? "bg-rose-600 text-white border-rose-400/50" : "bg-[#00c087] text-slate-950 border-emerald-300/60"
  }`;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 4000);
}

function playAlertChime() {
  if (!appState.soundEnabled) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(660, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(990, ctx.currentTime + 0.14);
    gain.gain.setValueAtTime(0.15, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.35);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.36);
  } catch (e) {}
}

function toggleSound() {
  appState.soundEnabled = !appState.soundEnabled;
  document.getElementById("btn-sound-toggle").textContent = appState.soundEnabled ? "Sound: ON" : "Sound: OFF";
  if (appState.soundEnabled) playAlertChime();
}

function requestBrowserNotifications() {
  if (!("Notification" in window)) {
    showToast("Browser notifications supported nahi hain — Windows Toast active hai.", true);
    return;
  }
  Notification.requestPermission().then((perm) => {
    const btn = document.getElementById("btn-push-perm");
    if (perm === "granted") {
      btn.textContent = "Alerts: ON";
      showToast("Browser + Windows Desktop Alerts Enabled!");
      new Notification("Floworx Smart Trade Pro", {
        body: "Live 85%+ Top Pick Alerts ab aapko turant milenge!",
        icon: "/static/icon-192.png",
      });
    } else {
      showToast("Notification permission denied — Windows Toast phir bhi chalega.", true);
    }
  });
}

function switchTab(tabId) {
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
  document.getElementById(tabId).classList.remove("hidden");
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabId);
  });
  if (tabId === "tab-best") {
    setTimeout(() => redrawHeroChart(), 50);
  }
}

function setHeroMode(mode) {
  appState.heroMode = mode;
  ["overall", "call", "put", "penny"].forEach((m) => {
    const btn = document.getElementById(`hero-mode-${m}`);
    if (!btn) return;
    btn.className = m === mode
      ? "px-3 py-1 rounded text-xs font-bold bg-[#00c087] text-slate-950"
      : "px-3 py-1 rounded text-xs font-semibold text-slate-300 hover:text-white";
  });
  renderHeroCard();
}

function setScannerFilter(filter) {
  appState.scannerFilter = filter;
  document.querySelectorAll(".filter-pill").forEach((b) => {
    b.className = b.dataset.filter === filter
      ? "filter-pill active px-3 py-1.5 rounded-lg text-xs font-bold bg-[#00c087] text-slate-950"
      : "filter-pill px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#171e2e] text-slate-300";
  });
  renderScannerTable();
}

function setPennyBudget(amount) {
  document.getElementById("penny-budget-input").value = amount;
  renderPennyTab();
}

async function fetchAllData(forceScan = false) {
  try {
    if (forceScan) {
      document.getElementById("scan-spinner").classList.add("animate-ping");
    }
    const [nseRes, paperRes, alertRes, pinnedRes, urlRes] = await Promise.all([
      fetch(forceScan ? "/api/scan-now" : "/api/live-nse", { method: forceScan ? "POST" : "GET" }),
      fetch("/api/paper-trades"),
      fetch("/api/alerts"),
      fetch("/api/pinned"),
      fetch("/api/public-url").catch(() => null),
    ]);

    if (!nseRes.ok) throw new Error("Live NSE API error");
    appState.snapshot = await nseRes.json();
    appState.portfolio = await paperRes.json();
    const alertData = await alertRes.json();
    const pinnedData = await pinnedRes.json();
    appState.pinnedList = pinnedData.pinned || [];
    appState.watchlist = new Set(appState.pinnedList.map((x) => x.symbol));
    if (urlRes && urlRes.ok) {
      const ud = await urlRes.json();
      appState.publicLiveUrl = ud.live_url || "";
    }

    const alerts = alertData.alerts || [];
    if (alerts.length > 0 && alerts[0].id > appState.lastAlertId) {
      if (appState.lastAlertId !== 0) {
        playAlertChime();
        showToast("Signal Alert: " + alerts[0].message);
        if ("Notification" in window && Notification.permission === "granted") {
          new Notification(`Floworx Setup Alert (${alerts[0].score}%)`, {
            body: alerts[0].message,
            icon: "/static/icon-192.png",
          });
        }
      }
      appState.lastAlertId = alerts[0].id;
    }

    appState.alerts = alerts;
    appState.unreadCount = alertData.unread_count || 0;
    renderAll();
  } catch (err) {
    console.error(err);
    showToast("Live data refresh mein dikkat aayi — retry ho raha hai...", true);
  } finally {
    document.getElementById("scan-spinner").classList.remove("animate-ping");
    appState.countdown = 5;
  }
}

function forceScanNow() {
  fetchAllData(true);
}

function renderScoreRingSvg(score, size = 44, stroke = 4) {
  const pct = Math.max(0, Math.min(100, Number(score || 0)));
  const r = (size - stroke) / 2;
  const circ = 2 * Math.PI * r;
  const dashOffset = circ * (1 - pct / 100);
  const color = pct >= 85 ? "#00d293" : pct >= 65 ? "#fbbf24" : "#fb4d6a";
  return `
    <div class="card-3d-pop relative inline-flex items-center justify-center shrink-0" style="width:${size}px;height:${size}px;">
      <svg width="${size}" height="${size}" class="score-ring-svg">
        <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke-width="${stroke}" class="score-ring-track"></circle>
        <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="${stroke}"
          stroke-linecap="round" stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${dashOffset.toFixed(1)}"
          class="score-ring-fill"></circle>
      </svg>
      <span class="absolute text-[10px] font-black num-mono" style="color:${color}">${pct}%</span>
    </div>
  `;
}

let _sparkSeq = 0;
function renderSparklineSvg(prices, isBear = false, height = 34) {
  if (!Array.isArray(prices) || prices.length < 3) return "";
  const w = 180;
  const pad = 4;
  const minV = Math.min(...prices);
  const maxV = Math.max(...prices);
  const span = Math.max(1e-6, maxV - minV);
  const pts = prices.map((v, i) => {
    const x = pad + (i / (prices.length - 1)) * (w - pad * 2);
    const y = pad + (1 - (v - minV) / span) * (height - pad * 2);
    return [Number(x.toFixed(1)), Number(y.toFixed(1))];
  });
  const pathD = pts.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x},${y}`).join(" ");
  const areaD = `${pathD} L${pts[pts.length - 1][0]},${height} L${pts[0][0]},${height} Z`;
  const [lastX, lastY] = pts[pts.length - 1];
  const color = isBear ? "#fb4d6a" : "#00d293";
  const gradId = `spg_${++_sparkSeq}`;
  return `
    <svg viewBox="0 0 ${w} ${height}" preserveAspectRatio="none" class="w-full h-8 overflow-visible">
      <defs>
        <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${color}" stop-opacity="0.28"/>
          <stop offset="100%" stop-color="${color}" stop-opacity="0"/>
        </linearGradient>
      </defs>
      <path d="${areaD}" fill="url(#${gradId})"></path>
      <path d="${pathD}" fill="none" stroke="${color}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" class="sparkline-path" style="filter:drop-shadow(0 0 4px ${color}66)"></path>
      <circle cx="${lastX}" cy="${lastY}" r="2.6" fill="${color}" class="sparkline-dot"></circle>
    </svg>
  `;
}

function init3DBackgroundCanvas() {
  const canvas = document.getElementById("bg-3d-canvas");
  if (!canvas || (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches)) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  let w = 0, h = 0, rafId = 0;
  let mx = 0, my = 0;
  const resize = () => {
    w = canvas.width = window.innerWidth;
    h = canvas.height = window.innerHeight;
  };
  resize();
  window.addEventListener("resize", resize);
  window.addEventListener("mousemove", (e) => {
    mx = (e.clientX / Math.max(1, w) - 0.5) * 2;
    my = (e.clientY / Math.max(1, h) - 0.5) * 2;
  }, { passive: true });

  const nodes = Array.from({ length: 42 }, (_, i) => ({
    x: (Math.random() - 0.5) * 1800,
    y: (Math.random() - 0.5) * 900,
    z: Math.random() * 900 + 120,
    spd: 0.55 + (i % 5) * 0.22,
    hue: i % 3 === 0 ? "0, 210, 147" : i % 3 === 1 ? "56, 189, 248" : "168, 85, 247",
  }));

  let gridOffset = 0;
  const renderFrame = () => {
    ctx.clearRect(0, 0, w, h);
    const cx = w * 0.5 + mx * 36;
    const cy = h * 0.42 + my * 22;
    const fov = 480;

    // 3D perspective wireframe horizon floor
    gridOffset = (gridOffset + 0.45) % 90;
    ctx.lineWidth = 1;
    for (let z = 120; z < 1100; z += 90) {
      const rz = z - gridOffset;
      if (rz <= 30) continue;
      const scale = fov / rz;
      const py = cy + 280 * scale;
      const alpha = Math.max(0, Math.min(0.14, (1100 - rz) / 7000));
      ctx.strokeStyle = `rgba(56, 189, 248, ${alpha.toFixed(3)})`;
      ctx.beginPath();
      ctx.moveTo(cx - 1400 * scale, py);
      ctx.lineTo(cx + 1400 * scale, py);
      ctx.stroke();
    }
    for (let x = -1200; x <= 1200; x += 180) {
      const s1 = fov / 1100;
      const s2 = fov / 90;
      ctx.strokeStyle = "rgba(0, 210, 147, 0.055)";
      ctx.beginPath();
      ctx.moveTo(cx + x * s1, cy + 280 * s1);
      ctx.lineTo(cx + x * s2, cy + 280 * s2);
      ctx.stroke();
    }

    // Volumetric 3D floating data nodes
    for (const n of nodes) {
      n.z -= n.spd;
      if (n.z < 70) n.z = 1000;
      const sc = fov / n.z;
      const px = cx + n.x * sc;
      const py = cy + n.y * sc;
      if (px < -20 || px > w + 20 || py < -20 || py > h + 20) continue;
      const rad = Math.max(0.8, 3.2 * sc);
      const a = Math.max(0.08, Math.min(0.55, (1000 - n.z) / 1400));
      ctx.fillStyle = `rgba(${n.hue}, ${a.toFixed(2)})`;
      ctx.beginPath();
      ctx.arc(px, py, rad, 0, Math.PI * 2);
      ctx.fill();
    }

    rafId = requestAnimationFrame(renderFrame);
  };
  rafId = requestAnimationFrame(renderFrame);
  return () => cancelAnimationFrame(rafId);
}

function renderFundamentalsMini(s) {
  const fm = s?.fundamentals_mini;
  if (!fm && !s?.deep_enriched) return "";
  const pills = [];
  if (fm?.stock_pe != null) pills.push(`<span>P/E <strong class="text-slate-200">${fm.stock_pe}</strong></span>`);
  if (fm?.roe_pct != null) pills.push(`<span>ROE <strong class="text-[#00d293]">${fm.roe_pct}%</strong></span>`);
  if (fm?.delivery_pct != null) pills.push(`<span>Del <strong class="text-sky-300">${fm.delivery_pct}%</strong></span>`);
  const deepTag = `<span class="px-1.5 py-0.5 rounded bg-sky-500/15 border border-sky-400/35 text-sky-300 font-bold text-[9px]">DEEP ${s.deep_score || s.score}%</span>`;
  return `
    <div class="flex flex-wrap items-center justify-between gap-1.5 pt-1.5 border-t border-white/5 text-[10px] text-slate-400 num-mono">
      ${deepTag}
      <div class="flex items-center gap-2">${pills.join("") || "<span>Verified Scan</span>"}</div>
    </div>
  `;
}

function attach3DTilt() {
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  document.querySelectorAll(".card-3d").forEach((card) => {
    if (card.dataset.tiltBound === "1") return;
    card.dataset.tiltBound = "1";
    card.addEventListener("mousemove", (e) => {
      const rect = card.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const x = (e.clientX - rect.left) / rect.width;
      const y = (e.clientY - rect.top) / rect.height;
      const rx = ((0.5 - y) * 7).toFixed(2);
      const ry = ((x - 0.5) * 7).toFixed(2);
      card.style.setProperty("--rx", `${rx}deg`);
      card.style.setProperty("--ry", `${ry}deg`);
      card.style.setProperty("--mx", `${(x * 100).toFixed(1)}%`);
      card.style.setProperty("--my", `${(y * 100).toFixed(1)}%`);
    });
    card.addEventListener("mouseleave", () => {
      card.style.setProperty("--rx", "0deg");
      card.style.setProperty("--ry", "0deg");
    });
  });
}

function setDeepStageUI(step) {
  const s1 = document.getElementById("deep-stage-1");
  const s2 = document.getElementById("deep-stage-2");
  const s3 = document.getElementById("deep-stage-3");
  const b1 = document.getElementById("deep-stage-1-badge");
  const b2 = document.getElementById("deep-stage-2-badge");
  const b3 = document.getElementById("deep-stage-3-badge");
  const doneCls = "flex items-center justify-between px-3.5 py-2.5 rounded-xl bg-emerald-950/50 border border-emerald-400/50 text-emerald-300 font-bold";
  const activeCls = "flex items-center justify-between px-3.5 py-2.5 rounded-xl bg-sky-950/60 border border-sky-400/55 text-sky-200 font-bold";
  const waitCls = "flex items-center justify-between px-3.5 py-2.5 rounded-xl bg-slate-900/50 border border-slate-700/70 text-slate-400 font-semibold";
  if (!s1 || !s2 || !s3) return;
  if (step === 1) {
    s1.className = activeCls; b1.textContent = "Scanning";
    s2.className = waitCls;   b2.textContent = "Waiting";
    s3.className = waitCls;   b3.textContent = "Waiting";
  } else if (step === 2) {
    s1.className = doneCls;   b1.textContent = "120 Done";
    s2.className = activeCls; b2.textContent = "Enriching";
    s3.className = waitCls;   b3.textContent = "Waiting";
  } else if (step === 3) {
    s1.className = doneCls;   b1.textContent = "120 Done";
    s2.className = doneCls;   b2.textContent = "Enriched";
    s3.className = activeCls; b3.textContent = "Ranking";
  } else if (step === 4) {
    s1.className = doneCls;   b1.textContent = "Complete";
    s2.className = doneCls;   b2.textContent = "Verified";
    s3.className = doneCls;   b3.textContent = "Ready";
  }
}

async function runDeepScan() {
  const overlay = document.getElementById("deep-scan-overlay");
  const subEl = document.getElementById("deep-scan-subtitle");
  if (overlay) overlay.classList.remove("hidden");
  setDeepStageUI(1);
  if (subEl) subEl.textContent = "Stage 1: Evaluating multi-timeframe trend, volume & risk filters across 120 NSE equities...";

  const t1 = setTimeout(() => {
    setDeepStageUI(2);
    if (subEl) subEl.textContent = "Stage 2: Retrieving Screener valuation, ROE, delivery % & live option chain metrics...";
  }, 1100);
  const t2 = setTimeout(() => {
    setDeepStageUI(3);
    if (subEl) subEl.textContent = "Stage 3: Computing composite Deep Scores & ranking verified setups...";
  }, 2400);

  try {
    const res = await fetch("/api/scan-now?deep=1", { method: "POST" });
    if (!res.ok) throw new Error("Deep scan error");
    const snap = await res.json();
    appState.snapshot = snap;
    setDeepStageUI(4);
    const meta = snap.deep_scan_meta || {};
    if (subEl) {
      subEl.textContent = `${meta.universe_scanned || 120} NSE scanned • ${meta.deep_enriched_count || 0} Deep-Enriched • ${meta.blocked_traps_count || 0} Traps Filtered (${meta.scan_duration_sec || "-"}s)`;
    }
    renderAll();
    showToast(`Full Deep Scan Complete: ${meta.deep_enriched_count || 0} Setups Verified (${meta.scan_duration_sec || "-"}s)`);
    setTimeout(() => {
      if (overlay) overlay.classList.add("hidden");
    }, 650);
  } catch (err) {
    console.error(err);
    if (overlay) overlay.classList.add("hidden");
    showToast("Deep scan mein temporary error aaya — retry karein.", true);
  } finally {
    clearTimeout(t1);
    clearTimeout(t2);
  }
}

// ============================================================
// INTERACTIVE TRADINGVIEW-STYLE CANDLESTICK CANVAS CHART
// ============================================================
function drawCandlestickChart(canvasId, hudId, stock) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || !stock || !stock.candles || !stock.candles.length) return;

  const candles = stock.candles;
  const parent = canvas.parentElement;
  const width = Math.max(300, parent.clientWidth);
  const height = 275;
  const dpr = window.devicePixelRatio || 1;

  canvas.width = width * dpr;
  canvas.height = height * dpr;
  canvas.style.width = width + "px";
  canvas.style.height = height + "px";

  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);

  const padL = 10;
  const padR = 68;
  const padT = 18;
  const padB = 26;
  const plotW = width - padL - padR;
  const volH = 42;
  const priceH = height - padT - padB - volH - 6;

  // Include Target, Entry, SL in price scale so lines are always visible cleanly
  let minP = Math.min(...candles.map((c) => c.low), stock.stop_loss, stock.vwap || stock.price);
  let maxP = Math.max(...candles.map((c) => c.high), stock.target_price, stock.vwap || stock.price);
  const padRange = Math.max((maxP - minP) * 0.08, stock.price * 0.005);
  minP -= padRange;
  maxP += padRange;
  const maxVol = Math.max(1, ...candles.map((c) => c.volume));

  const yOfPrice = (p) => padT + ((maxP - p) / Math.max(1e-6, maxP - minP)) * priceH;
  const stepX = plotW / candles.length;
  const candleW = Math.max(3, Math.min(11, stepX * 0.65));

  function renderFrame(hoverIdx = -1) {
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = "#090c12";
    ctx.fillRect(0, 0, width, height);

    // Grid lines (4 horizontal)
    ctx.strokeStyle = "rgba(148, 163, 184, 0.09)";
    ctx.lineWidth = 1;
    ctx.font = "10px ui-monospace, monospace";
    ctx.fillStyle = "#64748b";
    for (let i = 0; i <= 4; i++) {
      const p = minP + ((maxP - minP) * i) / 4;
      const y = Math.round(yOfPrice(p)) + 0.5;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(width - padR, y);
      ctx.stroke();
      ctx.fillText(p.toFixed(p < 50 ? 2 : 1), width - padR + 6, y + 3);
    }

    // Horizontal Level Lines (Target, Buy, VWAP, Stop-Loss)
    const levels = [
      { price: stock.target_price, color: "#00c087", label: `TGT ${stock.target_price}` },
      { price: stock.buy_price, color: "#38bdf8", label: `BUY ${stock.buy_price}` },
      { price: stock.vwap, color: "#f59e0b", label: `VWAP ${stock.vwap}` },
      { price: stock.stop_loss, color: "#f23645", label: `SL ${stock.stop_loss}` },
    ];

    levels.forEach((lv) => {
      if (!lv.price) return;
      const y = Math.round(yOfPrice(lv.price)) + 0.5;
      if (y < padT || y > padT + priceH) return;
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = lv.color;
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(width - padR, y);
      ctx.stroke();
      ctx.restore();

      // Right-axis price pill
      ctx.fillStyle = lv.color;
      ctx.fillRect(width - padR + 2, y - 8, padR - 4, 15);
      ctx.fillStyle = "#06090f";
      ctx.font = "bold 9px ui-monospace, monospace";
      ctx.fillText(lv.label.slice(0, 11), width - padR + 4, y + 3);
    });

    // Volume & Candlesticks
    const volBaseY = height - padB;
    candles.forEach((c, idx) => {
      const xCenter = padL + idx * stepX + stepX / 2;
      const isBull = c.close >= c.open;
      const col = isBull ? "#00c087" : "#f23645";

      // Volume bar
      const vh = Math.max(2, (c.volume / maxVol) * volH);
      ctx.fillStyle = isBull ? "rgba(0, 192, 135, 0.30)" : "rgba(242, 54, 69, 0.30)";
      ctx.fillRect(xCenter - candleW / 2, volBaseY - vh, candleW, vh);

      // Wick
      const yH = yOfPrice(c.high);
      const yL = yOfPrice(c.low);
      const yO = yOfPrice(c.open);
      const yC = yOfPrice(c.close);

      ctx.strokeStyle = col;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(xCenter, yH);
      ctx.lineTo(xCenter, yL);
      ctx.stroke();

      // Body
      const bodyTop = Math.min(yO, yC);
      const bodyH = Math.max(1.8, Math.abs(yC - yO));
      ctx.fillStyle = col;
      ctx.fillRect(xCenter - candleW / 2, bodyTop, candleW, bodyH);
    });

    // Bottom Time Labels (IST)
    ctx.fillStyle = "#64748b";
    ctx.font = "10px ui-monospace, monospace";
    const stepLabel = Math.max(1, Math.floor(candles.length / 5));
    for (let i = 0; i < candles.length; i += stepLabel) {
      const d = new Date(candles[i].time * 1000);
      const lbl = d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Kolkata" });
      ctx.fillText(lbl, padL + i * stepX, height - 8);
    }

    // Hover Crosshair
    if (hoverIdx >= 0 && hoverIdx < candles.length) {
      const c = candles[hoverIdx];
      const xc = padL + hoverIdx * stepX + stepX / 2;
      ctx.save();
      ctx.setLineDash([3, 3]);
      ctx.strokeStyle = "rgba(226, 232, 240, 0.45)";
      ctx.beginPath();
      ctx.moveTo(xc, padT);
      ctx.lineTo(xc, volBaseY);
      ctx.stroke();
      ctx.restore();

      const hud = document.getElementById(hudId);
      if (hud) {
        const dtStr = new Date(c.time * 1000).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Kolkata" });
        const cls = c.close >= c.open ? "text-[#00c087]" : "text-[#f23645]";
        hud.innerHTML = `<span class="text-slate-400">${dtStr}</span> • O:<strong class="${cls}">${c.open}</strong> H:<strong class="${cls}">${c.high}</strong> L:<strong class="${cls}">${c.low}</strong> C:<strong class="${cls}">${c.close}</strong> Vol:<strong>${c.volume.toLocaleString("en-IN")}</strong>`;
      }
    }
  }

  renderFrame(-1);

  canvas.onmousemove = (ev) => {
    const rect = canvas.getBoundingClientRect();
    const mx = ev.clientX - rect.left - padL;
    const idx = Math.floor(mx / stepX);
    if (idx >= 0 && idx < candles.length) {
      renderFrame(idx);
    }
  };
  canvas.onmouseleave = () => renderFrame(-1);
}

function getBestCallStock() {
  const snap = appState.snapshot;
  if (!snap) return null;
  const fnoCalls = (snap.options_radar?.stock_options || []).filter((s) => s.direction === "BULLISH");
  const heroSym = snap.hero_pick?.symbol;
  return fnoCalls.find((s) => s.symbol !== heroSym) || fnoCalls[0] || snap.hero_pick;
}

function getBestPennyStock() {
  const snap = appState.snapshot;
  if (!snap) return null;
  const used = new Set([
    snap.hero_pick?.symbol,
    getBestCallStock()?.symbol,
    snap.top_put_pick?.symbol,
  ].filter(Boolean));
  const bullUnder100 = (snap.stocks || []).filter(
    (s) => !s.circuit_locked && s.price <= 100.0 && s.direction === "BULLISH" && !used.has(s.symbol)
  );
  if (bullUnder100.length > 0) return bullUnder100[0];
  const anyUnder100 = (snap.stocks || []).filter(
    (s) => !s.circuit_locked && s.price <= 100.0 && !used.has(s.symbol)
  );
  if (anyUnder100.length > 0) return anyUnder100[0];
  const under250 = (snap.stocks || []).filter(
    (s) => !s.circuit_locked && s.price <= 250.0 && !used.has(s.symbol)
  );
  return under250[0] || snap.top_penny_pick;
}

function getActiveHeroPick() {
  const snap = appState.snapshot;
  if (!snap) return null;
  if (appState.heroMode === "call") return getBestCallStock();
  if (appState.heroMode === "penny") return getBestPennyStock();
  if (appState.heroMode === "put") return snap.top_put_pick || snap.hero_pick;
  return snap.hero_pick;
}

function redrawHeroChart() {
  const pick = getActiveHeroPick();
  if (pick) drawCandlestickChart("hero-candle-canvas", "hero-ohlc-hud", pick);
}

window.addEventListener("resize", () => {
  redrawHeroChart();
});

// ============================================================
// RENDERING
// ============================================================
function renderAll() {
  const splash = document.getElementById("floworx-boot-splash");
  if (splash) splash.remove();
  if (!appState.snapshot) return;
  const capEl = document.getElementById("global-capital-input");
  if (capEl && Number(capEl.value) !== appState.myCapital) {
    capEl.value = appState.myCapital;
  }
  renderTickerTape();
  renderHeaderAndBreadth();
  renderPinnedShares();
  renderLiveLoopBanner();
  renderFiveLoopsTab();
  renderWorldAndSectors();
  renderFourGems();
  renderIntradayPicks();
  renderTrapsRadar();
  renderHeroCard();
  renderOptionsRadar();
  renderOptionsTab();
  renderTop6();
  renderScannerTable();
  renderPennyTab();
  renderPaperTab();
  renderAlerts();
  attach3DTilt();
}

function renderTickerTape() {
  const wm = appState.snapshot.world_market;
  const stocks = (appState.snapshot.stocks || []).slice(0, 14);
  const items = [];

  (wm.quotes || []).forEach((q) => {
    if (!q.ok) return;
    const up = q.change_pct >= 0;
    const val = q.unit === "$" ? `$${q.price}` : q.price.toLocaleString("en-IN");
    items.push(
      `<span class="inline-flex items-center gap-1.5"><strong class="text-slate-300">${q.short}</strong> <span class="text-white font-bold">${val}</span> <span class="${up ? "text-[#00c087]" : "text-[#f23645]"} font-bold">${up ? "▲" : "▼"}${q.change_pct >= 0 ? "+" : ""}${q.change_pct}%</span></span>`
    );
  });

  stocks.forEach((s) => {
    const up = s.day_change_pct >= 0;
    items.push(
      `<span class="inline-flex items-center gap-1.5 cursor-pointer hover:underline" onclick="openXrayModal('${s.symbol}')"><strong class="text-sky-300">${s.ticker}</strong> <span class="text-white font-bold">₹${s.price}</span> <span class="${up ? "text-[#00c087]" : "text-[#f23645]"} font-bold">${up ? "▲" : "▼"}${s.day_change_pct >= 0 ? "+" : ""}${s.day_change_pct}%</span></span>`
    );
  });

  const html = items.join(`<span class="text-slate-700">|</span>`);
  document.getElementById("live-ticker-tape").innerHTML = html + `<span class="text-slate-700 px-3">|</span>` + html;
}

function renderHeaderAndBreadth() {
  const s = appState.snapshot.session;
  const nowStr = new Date().toLocaleString("en-IN", {
    day: "2-digit", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: true, timeZone: "Asia/Kolkata"
  });
  document.getElementById("header-ist-time").textContent = `${nowStr} IST • ${s.hindi_status}`;
  document.getElementById("session-label").textContent = s.label;
  const dot = document.getElementById("session-dot");
  dot.className = `pulse-dot ${s.is_open || s.is_us_live ? "bg-[#00c087]" : s.is_preopen ? "bg-amber-400" : "bg-sky-400"}`;

  const noteEl = document.getElementById("hero-session-note");
  if (noteEl) {
    noteEl.textContent = s.is_open
      ? "NSE Abhi LIVE Hai — Har 5s Real-Time Live Price & Candlestick Update"
      : "Next NSE Session (9:15 AM IST) Ke Liye #1 Ready Pick • Global/US & Crude Oil Abhi LIVE Ticking Hain";
  }

  const st = appState.snapshot.stats;
  const syncEl = document.getElementById("live-sync-stamp");
  const dMeta = appState.snapshot.deep_scan_meta;
  if (syncEl) {
    syncEl.textContent = dMeta
      ? `Live Synced: ${s.last_scan_ist || nowStr} • ${dMeta.universe_scanned} NSE Scanned`
      : `Live Synced: ${s.last_scan_ist || nowStr}`;
  }
  const gift = (appState.snapshot.world_market?.quotes || []).find((q) => q.symbol === "GIFTNIFTY");
  const giftPxEl = document.getElementById("header-gift-price");
  const giftChgEl = document.getElementById("header-gift-chg");
  if (gift && giftPxEl && giftChgEl) {
    if (gift.ok) {
      const gUp = gift.change_pct >= 0;
      giftPxEl.textContent = gift.price.toLocaleString("en-IN");
      giftChgEl.className = `font-bold ${gUp ? "text-[#00c087]" : "text-[#f23645]"}`;
      giftChgEl.textContent = `${gUp ? "▲+" : "▼"}${gift.change_pct}%`;
    } else {
      giftPxEl.textContent = "Unavailable";
      giftChgEl.textContent = "";
    }
  }
  const pubBtn = document.getElementById("public-url-btn");
  if (pubBtn) {
    pubBtn.classList.toggle("hidden", !appState.publicLiveUrl);
  }
  const adv = st.advances || 0;
  const dec = st.declines || 0;
  const total = Math.max(1, adv + dec);
  document.getElementById("breadth-adv").textContent = `${adv} ▲`;
  document.getElementById("breadth-dec").textContent = `${dec} ▼`;
  document.getElementById("breadth-bar").style.width = `${Math.round((adv / total) * 100)}%`;

  if ("Notification" in window && Notification.permission === "granted") {
    document.getElementById("btn-push-perm").textContent = "Alerts: ON";
  }
}

function renderWorldAndSectors() {
  const wm = appState.snapshot.world_market;
  const badge = document.getElementById("world-bias-badge");
  const box = document.getElementById("world-verdict-box");

  let badgeClass = "bg-amber-500/15 text-amber-300 border-amber-500/40";
  let boxClass = "border-amber-500/30 bg-amber-950/15";
  if (wm.bias === "BULLISH") {
    badgeClass = "bg-[#00c087]/15 text-[#00c087] border-[#00c087]/40";
    boxClass = "border-[#00c087]/35 bg-emerald-950/20";
  } else if (wm.bias === "BEARISH") {
    badgeClass = "bg-[#f23645]/15 text-[#f23645] border-[#f23645]/40";
    boxClass = "border-[#f23645]/35 bg-rose-950/20";
  }
  badge.className = `px-3 py-1 rounded text-xs font-extrabold border num-mono ${badgeClass}`;
  badge.textContent = `${wm.badge} • MOOD ${wm.mood_score}/100`;

  box.className = `rounded-lg px-4 py-2.5 border flex flex-wrap items-center justify-between gap-2 ${boxClass}`;
  document.getElementById("world-hindi-verdict").textContent = wm.hindi_verdict;
  document.getElementById("world-english-verdict").textContent = wm.english_verdict;
  document.getElementById("world-vix-note").textContent = wm.vix_note;

  document.getElementById("world-tickers-grid").innerHTML = (wm.quotes || [])
    .map((q) => {
      const up = q.change_pct >= 0;
      const color = up ? "text-[#00c087]" : "text-[#f23645]";
      const val = !q.ok ? "N/A" : (q.unit === "$" ? `$${q.price.toLocaleString("en-US")}` : q.price.toLocaleString("en-IN"));
      const isGift = q.symbol === "GIFTNIFTY";
      return `
        <div class="rounded-lg p-2 bg-[#0b0e14] border ${isGift ? "border-amber-500/45" : "border-slate-800/90"} num-mono">
          <div class="flex items-center justify-between text-[10px] ${isGift ? "text-amber-300" : "text-slate-400"} font-semibold">
            <span>${q.short}</span><span>${q.region}</span>
          </div>
          <div class="text-xs sm:text-sm font-extrabold text-white mt-0.5">${val}</div>
          <div class="text-[11px] font-bold ${color}">${q.ok ? `${up ? "▲" : "▼"} ${q.change_pct >= 0 ? "+" : ""}${q.change_pct}%` : "Feed Offline"}</div>
        </div>
      `;
    })
    .join("");

  const sectors = appState.snapshot.sectors || [];
  document.getElementById("sector-strip-grid").innerHTML = sectors
    .map((sec) => {
      const up = sec.change_pct >= 0;
      return `
        <div class="rounded-lg px-2.5 py-1.5 bg-[#0b0e14] border ${sec.rank <= 2 ? "border-[#00c087]/45" : "border-slate-800/90"} text-xs num-mono">
          <div class="flex items-center justify-between text-[10px] text-slate-400">
            <span>#${sec.rank}</span>
            <span class="${up ? "text-[#00c087]" : "text-[#f23645]"} font-bold">${sec.change_pct >= 0 ? "+" : ""}${sec.change_pct}%</span>
          </div>
          <div class="font-bold text-white truncate font-sans text-[11px] mt-0.5">${sec.sector_key}</div>
        </div>
      `;
    })
    .join("");
}

function renderPinnedShares() {
  const list = appState.pinnedList || [];
  const grid = document.getElementById("pinned-shares-grid");
  const hdrCnt = document.getElementById("header-pinned-count");
  const noteEl = document.getElementById("pinned-count-note");
  if (hdrCnt) hdrCnt.textContent = String(list.length);
  if (noteEl) {
    noteEl.textContent = list.length
      ? `${list.length} Security${list.length > 1 ? "s" : ""} Pinned • Live NSE Quotes, Target & Stop-Loss`
      : "0 Securities Pinned • Search any NSE stock or click Pin on any setup card";
  }
  if (!grid) return;

  if (!list.length) {
    grid.innerHTML = `
      <div class="col-span-full rounded-xl p-3 bg-[#0b0e14] border border-dashed border-slate-700 text-xs text-slate-400 flex flex-wrap items-center justify-between gap-2">
        <span>No securities pinned yet. Use the top search bar or click <strong>Pin</strong> on any equity card to monitor it here.</span>
        <button onclick="document.getElementById('global-share-search').focus()" class="px-3 py-1 rounded-lg bg-amber-400 text-slate-950 font-black text-[11px]">Search &amp; Pin</button>
      </div>
    `;
    return;
  }

  grid.innerHTML = list
    .map((s) => {
      if (s.unavailable) {
        return `
          <div class="rounded-xl p-3 bg-[#0b0e14] border border-slate-800 flex items-center justify-between">
            <div>
              <strong class="text-white text-sm">${s.ticker}</strong>
              <div class="text-[11px] text-slate-400">Loading live data...</div>
            </div>
            <button onclick="toggleWatchlist('${s.symbol}')" class="px-2 py-1 rounded bg-slate-800 text-rose-300 text-xs font-bold">Remove</button>
          </div>
        `;
      }
      const isBear = s.direction === "BEARISH";
      const chgCls = s.day_change_pct >= 0 ? "text-[#00c087]" : "text-[#f23645]";
      return `
        <div onclick="openXrayModal('${s.symbol}')" class="cursor-pointer rounded-xl p-3 bg-[#0b0e14] border border-amber-500/40 hover:bg-[#171e2e] transition space-y-2">
          <div class="flex items-start justify-between gap-2">
            <div>
              <div class="flex items-center gap-1.5">
                <strong class="text-sm font-black text-white">${s.ticker}</strong>
                <span class="px-1.5 py-0.5 rounded text-[10px] font-bold ${isBear ? "bg-[#f23645]/20 text-[#f23645]" : "bg-[#00c087]/20 text-[#00c087]"}">${isBear ? "PUT/SELL" : "BUY"}</span>
              </div>
              <div class="text-[10px] text-slate-400 truncate max-w-[150px]">${s.name} • Score ${s.score}%</div>
            </div>
            <div class="text-right num-mono">
              <div class="text-sm font-black text-white">${fmtINR(s.price)}</div>
              <div class="text-[10px] font-bold ${chgCls}">${s.day_change_pct >= 0 ? "+" : ""}${s.day_change_pct}%</div>
            </div>
          </div>

          <div class="grid grid-cols-3 gap-1 text-[10px] num-mono pt-1.5 border-t border-slate-800/80">
            <div><span class="text-slate-500 block font-sans">Buy</span><strong class="text-white">${fmtINR(s.buy_price)}</strong></div>
            <div><span class="text-slate-500 block font-sans">Target</span><strong class="text-[#00c087]">${fmtINR(s.target_price)}</strong></div>
            <div><span class="text-slate-500 block font-sans">SL</span><strong class="text-[#f23645]">${fmtINR(s.stop_loss)}</strong></div>
          </div>

          <div class="flex items-center justify-between gap-1.5 pt-1">
            <button onclick="event.stopPropagation(); openTradeModalBySymbol('${s.symbol}')"
              class="flex-1 py-1 rounded bg-[#00c087]/20 hover:bg-[#00c087] text-[#00c087] hover:text-slate-950 text-[11px] font-bold transition">
              + Track
            </button>
            <button onclick="event.stopPropagation(); toggleWatchlist('${s.symbol}')"
              class="px-2.5 py-1 rounded bg-slate-800 hover:bg-rose-600 text-amber-300 hover:text-white text-[11px] font-bold transition" title="Unpin Share">
              Unpin
            </button>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderFourGems() {
  const snap = appState.snapshot;
  const grid = document.getElementById("four-gems-grid");
  if (!snap || !grid) return;

  const bestShare = snap.hero_pick;
  const bestCall = getBestCallStock();
  const bestPut = snap.top_put_pick;
  const bestPenny = getBestPennyStock();

  const shareIsBear = bestShare?.direction === "BEARISH";
  const pennyIsBear = bestPenny?.direction === "BEARISH";
  const cards = [
    {
      mode: "overall",
      title: "#1 Equity Setup",
      buyWhat: !bestShare ? "-" : shareIsBear ? `SELL / PUT: ${bestShare.ticker}` : `BUY EQUITY: ${bestShare.ticker}`,
      sub: shareIsBear ? "NSE Market • Bearish Bias" : "NSE Market Leader",
      item: bestShare,
      accent: shareIsBear ? "border-[#fb4d6a]/55" : "border-[#00c087]/55",
      badgeCls: shareIsBear ? "bg-[#fb4d6a]/20 text-[#fb4d6a]" : "bg-[#00c087]/20 text-[#00c087]",
    },
    {
      mode: "call",
      title: "Best CALL Option (CE)",
      buyWhat: bestCall?.option_rec?.label ? `${bestCall.option_rec.label}` : (bestCall ? `CALL: ${bestCall.ticker}` : "-"),
      sub: bestCall ? `Spot ${fmtINR(bestCall.price)} • F&O Bullish` : "F&O Bullish",
      item: bestCall,
      accent: "border-purple-500/45",
      badgeCls: "bg-purple-500/20 text-purple-200",
    },
    {
      mode: "put",
      title: "Best PUT Option (PE)",
      buyWhat: bestPut?.option_rec?.label ? `${bestPut.option_rec.label}` : (bestPut ? `PUT / SELL: ${bestPut.ticker}` : "-"),
      sub: bestPut ? `Spot ${fmtINR(bestPut.price)} • Bearish` : "Bearish Setup",
      item: bestPut,
      accent: "border-[#f23645]/45",
      badgeCls: "bg-[#f23645]/20 text-[#f23645]",
    },
    {
      mode: "penny",
      title: "Low-Price Setup (≤₹100)",
      buyWhat: !bestPenny ? "-" : pennyIsBear ? `SELL SETUP: ${bestPenny.ticker}` : `BUY EQUITY: ${bestPenny.ticker}`,
      sub: pennyIsBear ? "Sub-₹100 Bearish Setup" : "Sub-₹100 Top Pick",
      item: bestPenny,
      accent: "border-amber-500/45",
      badgeCls: "bg-amber-500/20 text-amber-300",
    },
  ];

  grid.innerHTML = cards
    .map((c, idx) => {
      if (!c.item) return "";
      const s = c.item;
      const isBear = s.direction === "BEARISH";
      const activeBorder = appState.heroMode === c.mode ? "ring-2 ring-amber-400/75" : "";
      const isSafe = s.safe_to_trade !== false;
      const displayScore = s.deep_score || s.score;
      const cardTone = c.mode === "put" || isBear ? "card-3d-bear" : c.mode === "penny" ? "card-3d-gold" : c.mode === "call" ? "card-3d-sky" : "card-3d-bull";
      const actionVerb = c.mode === "put" || c.mode === "call" ? "Strike" : isBear ? "Bias" : "Setup";
      const entryLbl = isBear && c.mode !== "put" ? "Short Entry" : "Entry";
      const targetLbl = isBear && c.mode !== "put" ? `Target (+${s.target_pct}%)` : `Target (+${s.target_pct}%)`;
      const actionBox = isSafe
        ? `<div class="px-2.5 py-1.5 rounded-lg text-[11px] leading-snug font-black ${c.badgeCls}">${actionVerb}: ${c.buyWhat}</div>`
        : `<div class="px-2.5 py-1.5 rounded-lg text-[11px] leading-snug font-black bg-amber-500/20 text-amber-300 border border-amber-500/40">WAIT: ${s.safety_block_reason || s.signal}</div>`;
      return `
        <div onclick="setHeroMode('${c.mode}')" class="card-3d ${idx === 0 ? "card-holo" : ""} ${cardTone} fade-up fade-up-d${idx + 1} cursor-pointer rounded-2xl p-4 bg-slate-950/70 border ${c.accent} ${activeBorder} space-y-2.5">
          <div class="flex items-center justify-between gap-2 text-[11px]">
            <span class="font-extrabold text-slate-100">${c.title}</span>
            ${renderScoreRingSvg(displayScore, 42, 4)}
          </div>
          <div>
            ${actionBox}
            <div class="flex items-baseline justify-between mt-2">
              <span class="text-[11px] text-slate-400 truncate">${c.sub}</span>
              <span class="text-sm font-black num-mono text-white">${fmtINR(s.price)}</span>
            </div>
          </div>
          ${renderSparklineSvg(s.sparkline, isBear, 30)}
          <div class="grid grid-cols-3 gap-1.5 text-[10px] num-mono pt-2 border-t border-white/10">
            <div><span class="text-slate-500 block font-sans">${entryLbl}</span><strong class="text-white">${fmtINR(s.buy_price)}</strong></div>
            <div><span class="text-slate-500 block font-sans">${targetLbl}</span><strong class="text-[#00d293]">${fmtINR(s.target_price)}</strong></div>
            <div><span class="text-slate-500 block font-sans">Stop-Loss</span><strong class="text-[#fb4d6a]">${fmtINR(s.stop_loss)}</strong></div>
          </div>
          <div class="flex items-center justify-between text-[10px] text-slate-400 num-mono">
            <span>Verdict: <strong class="${s.verdict === "STRONG SETUP" ? "text-[#00d293]" : "text-amber-300"} font-sans">${s.verdict || "CONDITIONAL"}</strong></span>
            <span class="${isBear ? "text-[#fb4d6a]" : "text-[#00d293]"} font-bold">R:R 1:${s.rr_ratio} • +${s.target_pct}%</span>
          </div>
          ${renderFundamentalsMini(s)}
        </div>
      `;
    })
    .join("");
}

function openIntradayTradeModal(symbol) {
  const s = (appState.snapshot?.intraday_picks || appState.snapshot?.stocks || []).find((x) => x.symbol === symbol);
  if (!s) return;
  const ip = s.intraday_plan || {};
  const clone = {
    ...s,
    buy_price: ip.entry || s.buy_price,
    target_price: ip.target || s.target_price,
    stop_loss: ip.stop_loss || s.stop_loss,
    primary_strategy: ip.action || "Intraday (MIS) Momentum",
  };
  openTradeModal(clone);
}

function renderIntradayPicks() {
  const grid = document.getElementById("intraday-picks-grid");
  const picks = (appState.snapshot?.intraday_picks || []).slice(0, 4);
  if (!grid) return;
  if (!picks.length) {
    grid.innerHTML = `<div class="col-span-full py-4 text-center text-xs text-slate-400">Abhi koi high-momentum safe Intraday stock scan ho raha hai...</div>`;
    return;
  }

  grid.innerHTML = picks
    .map((s, idx) => {
      const ip = s.intraday_plan || {};
      const entry = ip.entry || s.buy_price;
      const tgt = ip.target || s.target_price;
      const sl = ip.stop_loss || s.stop_loss;
      const tgtPct = ip.target_pct || s.target_pct;
      const slPct = ip.sl_pct || s.sl_pct;
      const isBear = s.direction === "BEARISH";
      const isSafe = s.safe_to_trade !== false;
      const isPinned = appState.watchlist.has(s.symbol);
      const cardTone = isBear ? "card-3d-bear" : "card-3d-sky";

      const actBadge = !isSafe
        ? `<div class="px-2.5 py-1.5 rounded-lg text-[11px] font-black bg-amber-500/20 text-amber-300 border border-amber-500/40">WAIT: ${s.safety_block_reason || s.signal}</div>`
        : `<div class="px-2.5 py-1.5 rounded-lg text-[11px] font-black ${isBear ? "bg-[#fb4d6a]/20 text-[#fb4d6a]" : "bg-sky-500/20 text-sky-200"}">${isBear ? `SHORT MIS: ${s.ticker}` : `LONG MIS: ${s.ticker}`}</div>`;

      return `
        <div onclick="openXrayModal('${s.symbol}')" class="card-3d ${cardTone} fade-up fade-up-d${idx + 1} cursor-pointer rounded-2xl p-4 bg-slate-950/65 border ${isBear ? "border-[#fb4d6a]/35" : "border-sky-400/35"} space-y-2.5">
          <div class="flex items-center justify-between gap-2 text-[11px]">
            <span class="font-extrabold text-sky-300">Intraday MIS</span>
            <div class="flex items-center gap-1.5">
              <button onclick="event.stopPropagation(); toggleWatchlist('${s.symbol}', '${s.ticker}', '${s.name.replace(/'/g, "")}')" class="px-1.5 py-0.5 rounded-md ${isPinned ? "bg-amber-400 text-slate-950 font-black" : "bg-slate-800/90 text-amber-300"} text-[10px]" title="Pin Stock">${isPinned ? "PINNED" : "PIN"}</button>
              ${renderScoreRingSvg(s.intraday_score || s.deep_score || s.score, 40, 3.5)}
            </div>
          </div>

          <div>
            ${actBadge}
            <div class="flex items-baseline justify-between mt-2">
              <span class="text-[11px] text-slate-400">Vol ${s.vol_ratio}x • ADX ${s.adx14}</span>
              <span class="text-sm font-black num-mono text-white">${fmtINR(s.price)} <span class="text-[11px] ${s.day_change_pct >= 0 ? "text-[#00d293]" : "text-[#fb4d6a]"}">(${s.day_change_pct >= 0 ? "+" : ""}${s.day_change_pct}%)</span></span>
            </div>
          </div>

          <div class="grid grid-cols-3 gap-1.5 text-[10px] num-mono pt-2 border-t border-white/10">
            <div><span class="text-slate-500 block font-sans">Intraday Entry</span><strong class="text-white">${fmtINR(entry)}</strong></div>
            <div><span class="text-slate-500 block font-sans">Target (+${tgtPct}%)</span><strong class="text-[#00d293]">${fmtINR(tgt)}</strong></div>
            <div><span class="text-slate-500 block font-sans">Tight SL (-${slPct}%)</span><strong class="text-[#fb4d6a]">${fmtINR(sl)}</strong></div>
          </div>

          <div class="flex items-center justify-between gap-2 text-[10px] num-mono pt-1">
            <span class="text-slate-300">Exit &lt;3:15 PM • <strong class="${isSafe ? "text-[#00d293]" : "text-amber-300"}">${s.verdict || "CHECK SL"}</strong></span>
            <button onclick="event.stopPropagation(); openIntradayTradeModal('${s.symbol}')"
              class="px-2.5 py-1 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-sans font-black text-[11px] transition">
              + Track MIS
            </button>
          </div>
          ${renderFundamentalsMini(s)}
        </div>
      `;
    })
    .join("");
}

function renderLiveLoopBanner() {
  const ml = appState.snapshot?.market_loops;
  const clk = document.getElementById("loop-banner-clock");
  const statusEl = document.getElementById("loop-banner-status");
  const highEl = document.getElementById("loop-banner-highlights");
  if (clk) {
    clk.textContent = new Date().toLocaleTimeString("en-IN", {
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: true, timeZone: "Asia/Kolkata"
    }) + " IST";
  }
  if (!ml || !statusEl || !highEl) return;

  const openCards = (ml.cards || []).filter((c) => c.is_window_open);
  const highlights = ml.banner_highlights || [];

  if (highlights.length > 0) {
    statusEl.textContent = `${highlights[0].badge} • ${ml.total_matched} Stocks Triggered`;
    highEl.textContent = highlights.slice(0, 2).map((h) => `${h.ticker} (₹${h.price}): ${h.reason}`).join("  |  ");
  } else if (openCards.length > 0) {
    statusEl.textContent = `${openCards[0].title} — ACTIVE WINDOW`;
    highEl.textContent = "Continuous 15s scan active — matching equities appear in Institutional Loops.";
  } else {
    statusEl.textContent = `${ml.total_matched} Loop Setups Ready • 9 Loops (5 Core + 4 Secret Windows Active During NSE)`;
    highEl.textContent = "Abhi NSE After-Hours hai — sabhi 9 Loops (5 Core + 4 Secret) ke last-session matched shares Tab 2 mein ready hain.";
  }
}

function renderLoopCardHtml(card) {
  const isSecret = card.part === "SECRET";
  const winBadge = card.is_window_open
    ? `<span class="px-3 py-1 rounded-full text-xs font-black bg-[#00c087]/20 text-[#00c087] border border-[#00c087]/50">WINDOW OPEN</span>`
    : `<span class="px-3 py-1 rounded-full text-xs font-bold bg-amber-500/15 text-amber-300 border border-amber-500/35">Timing: ${card.timing_label}</span>`;

  const rowsHtml = card.matched_stocks.length
    ? card.matched_stocks
        .slice(0, 12)
        .map((m) => `
          <tr onclick="${m.is_index ? "" : `openXrayModal('${m.symbol}')`}" class="${m.is_index ? "" : "cursor-pointer hover:bg-[#171e2e]"} transition">
            <td class="py-2.5 px-3">
              <div class="font-extrabold text-white">${m.ticker}</div>
              <div class="text-[11px] text-slate-400">${m.side} • Score ${m.score}%</div>
            </td>
            <td class="py-2.5 px-3 text-right num-mono font-bold text-white">${fmtINR(m.buy_price)}</td>
            <td class="py-2.5 px-3 text-right num-mono font-bold text-[#00c087]">${fmtINR(m.target_price)}</td>
            <td class="py-2.5 px-3 text-right num-mono font-bold text-[#f23645]">${fmtINR(m.stop_loss)}</td>
            <td class="py-2.5 px-3 text-right num-mono font-bold text-amber-300">${m.vol_ratio}x</td>
            <td class="py-2.5 px-3 text-xs text-slate-300 max-w-xs">${m.reason}</td>
            <td class="py-2.5 px-3 text-right whitespace-nowrap">
              ${m.is_index ? `<span class="text-[11px] text-purple-300 font-bold">Index Radar</span>` : `
                <button onclick="event.stopPropagation(); openTradeModalBySymbol('${m.symbol}')"
                  class="px-3 py-1.5 rounded-lg bg-[#00c087] hover:bg-emerald-400 text-slate-950 text-xs font-black transition">
                  Is Loop Par Track Karein →
                </button>
              `}
            </td>
          </tr>
        `)
        .join("")
    : `<tr><td colspan="7" class="py-6 text-center text-xs text-slate-400">Abhi is Loop mein koi NSE stock match nahi hua hai — Live market window (${card.timing_label}) mein automatic scan hota hai.</td></tr>`;

  const badgeCls = isSecret
    ? "bg-purple-500/25 text-purple-200 border-purple-400/50"
    : "bg-blue-500/20 text-blue-200 border-blue-400/40";
  const badgeText = isSecret ? `SECRET LOOP #${card.loop_id}` : `LOOP #${card.loop_id}`;

  return `
    <div class="glass-card rounded-2xl p-5 border ${card.is_window_open ? "border-[#00c087]/50" : isSecret ? "border-purple-500/30" : "border-slate-800"} space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2.5 flex-wrap">
          <span class="px-2.5 py-1 rounded-lg border text-xs font-black ${badgeCls}">${badgeText}</span>
          <h3 class="text-base sm:text-lg font-black text-white">${card.title}</h3>
        </div>
        <div class="flex items-center gap-2">
          ${winBadge}
          <span class="px-2.5 py-1 rounded-lg bg-slate-800 text-slate-200 text-xs font-bold num-mono">${card.matched_count} Match</span>
        </div>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
        <div class="rounded-xl p-3.5 bg-[#0b0e14] border border-slate-800">
          <div class="font-extrabold text-amber-300 mb-1">Institutional Trap Mechanics</div>
          <p class="text-slate-300 leading-relaxed">${card.why_trapped_hindi}</p>
        </div>
        <div class="rounded-xl p-3.5 bg-[#0b0e14] border border-slate-800">
          <div class="font-extrabold text-[#00c087] mb-1">Entry &amp; Stop-Loss Discipline</div>
          <p class="text-slate-300 leading-relaxed">${card.entry_sl_hindi}</p>
        </div>
      </div>

      <div class="overflow-x-auto rounded-xl border border-slate-800">
        <table class="w-full text-left text-xs">
          <thead class="bg-[#0b0e14] text-slate-400 uppercase text-[10px]">
            <tr>
              <th class="py-2 px-3">Matched Share</th>
              <th class="py-2 px-3 text-right">Buy Price</th>
              <th class="py-2 px-3 text-right">Sell Target</th>
              <th class="py-2 px-3 text-right">Stop-Loss</th>
              <th class="py-2 px-3 text-right">Vol Ratio</th>
              <th class="py-2 px-3">Trigger Proof</th>
              <th class="py-2 px-3 text-right">Action</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-slate-800/70">${rowsHtml}</tbody>
        </table>
      </div>
    </div>
  `;
}

function renderFiveLoopsTab() {
  const ml = appState.snapshot?.market_loops;
  const coreEl = document.getElementById("five-loops-core");
  const secretEl = document.getElementById("four-loops-secret");
  if (!ml || !coreEl) return;

  const openEl = document.getElementById("loops-open-count");
  const totEl = document.getElementById("loops-matched-total");
  if (openEl) openEl.textContent = `${ml.open_windows_count} Window${ml.open_windows_count === 1 ? "" : "s"} Open`;
  if (totEl) totEl.textContent = `${ml.total_matched} Matched Stocks`;

  const cards = ml.cards || [];
  const coreCards = cards.filter((c) => c.part !== "SECRET");
  const secretCards = cards.filter((c) => c.part === "SECRET");

  coreEl.innerHTML = coreCards.map(renderLoopCardHtml).join("");
  if (secretEl) {
    secretEl.innerHTML = secretCards.map(renderLoopCardHtml).join("");
  }
}

function renderTrapsRadar() {
  const traps = appState.snapshot?.traps_radar || [];
  const grid = document.getElementById("traps-radar-grid");
  const badge = document.getElementById("traps-radar-badge");
  if (!grid) return;

  if (badge) badge.textContent = `${traps.length} Active Edge${traps.length === 1 ? "" : "s"}`;

  if (!traps.length) {
    grid.innerHTML = `<div class="col-span-full rounded-xl p-4 bg-[#0b0e14] border border-slate-800 text-xs text-slate-400 text-center">Abhi koi naya Gamma Squeeze / SL Hunt / Morning Gap Trap / NR7 active nahi hai (Live market open hone par 9:15 AM, 2:15 PM, aur 3:15 PM windows par auto-detect hota hai).</div>`;
    return;
  }

  grid.innerHTML = traps
    .slice(0, 8)
    .map((t) => {
      const isBear = t.side.includes("PUT") || t.side.includes("SELL");
      const cls = isBear ? "border-[#f23645]/40 text-[#f23645]" : t.code === "NR7_COILED_SPRING" ? "border-amber-500/45 text-amber-300" : "border-purple-500/45 text-purple-300";
      const clickAttr = t.symbol.startsWith("^") ? "" : `onclick="openXrayModal('${t.symbol}')"`;
      return `
        <div ${clickAttr} class="${t.symbol.startsWith("^") ? "" : "cursor-pointer hover:bg-[#171e2e]"} rounded-xl p-3.5 bg-[#0b0e14] border ${cls.split(" ")[0]} transition space-y-1.5">
          <div class="flex items-center justify-between gap-2">
            <span class="text-[10px] font-black ${cls.split(" ")[1]}">${t.badge}</span>
            <span class="text-[10px] font-bold text-slate-400 num-mono">${t.score}%</span>
          </div>
          <div class="flex items-baseline justify-between">
            <strong class="text-sm font-black text-white">${t.ticker}</strong>
            <span class="text-xs font-bold text-slate-200 num-mono">₹${Number(t.price).toLocaleString("en-IN")}</span>
          </div>
          <p class="text-[11px] text-slate-300 leading-snug line-clamp-2">${t.reason}</p>
        </div>
      `;
    })
    .join("");
}

function renderHeroCard() {
  const pick = getActiveHeroPick();
  const wrapper = document.getElementById("hero-card-wrapper");
  const container = document.getElementById("hero-content");
  if (!pick) {
    container.innerHTML = `<div class="text-center py-8 text-slate-400">Abhi koi valid setup available nahi hai.</div>`;
    return;
  }

  const isBear = pick.direction === "BEARISH";
  const sz = computeCapitalSizing(pick);
  const isStarred = appState.watchlist.has(pick.symbol);
  wrapper.className = `glass-card rounded-2xl p-4 sm:p-5 ${isBear ? "hero-glow-bear" : "hero-glow-bull"}`;

  const actionTag = isBear ? "PUT / SELL SETUP ↓" : "BUY SHARE SETUP ↑";
  const tagClass = isBear
    ? "bg-[#f23645]/20 text-[#f23645] border-[#f23645]/40"
    : "bg-[#00c087]/20 text-[#00c087] border-[#00c087]/40";

  const buyInstruction = pick.option_rec?.label
    ? `Equity: ${pick.ticker} | Option: ${pick.option_rec.label}`
    : isBear
    ? `Setup: ${pick.ticker} SHORT / PUT`
    : `Setup: ${pick.ticker} LONG EQUITY`;

  const optionBadge = pick.option_rec
    ? `<span class="px-2.5 py-0.5 rounded text-[11px] font-bold bg-purple-500/20 text-purple-200 border border-purple-500/40">${pick.option_rec.label}</span>`
    : `<span class="px-2.5 py-0.5 rounded text-[11px] font-bold bg-slate-800 text-slate-300">EQUITY SETUP</span>`;

  const checklistHtml = (pick.twelve_checks || [])
    .map((c) => {
      const st = c.status || (c.passed ? "PASS" : "FAIL");
      const borderCls = st === "PASS" ? "bg-emerald-950/15 border-[#00c087]/30 text-slate-200" : st === "WARN" ? "bg-amber-950/15 border-amber-500/35 text-slate-200" : "bg-[#0b0e14] border-rose-500/25 text-slate-400";
      const iconCls = st === "PASS" ? "text-[#00c087]" : st === "WARN" ? "text-amber-300" : "text-[#f23645]";
      const icon = st === "PASS" ? "PASS" : st === "WARN" ? "WARN" : "FAIL";
      return `
        <div class="flex items-start gap-2 text-[11px] p-2 rounded-lg border ${borderCls}">
          <span class="font-black whitespace-nowrap ${iconCls}">${icon}</span>
          <div>
            <div class="font-bold text-white">${c.id}. ${c.title}</div>
            <div class="opacity-85 leading-snug">${c.detail}</div>
          </div>
        </div>
      `;
    })
    .join("");

  container.innerHTML = `
    <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
      <div>
        <div class="flex flex-wrap items-center gap-2">
          <h3 class="text-2xl sm:text-3xl font-black tracking-tight text-white">${pick.ticker}</h3>
          <span class="text-sm font-semibold text-slate-400">${pick.name}</span>
          <span class="px-2.5 py-0.5 rounded text-xs font-extrabold border ${tagClass}">${actionTag}</span>
          ${optionBadge}
          <span class="px-2.5 py-0.5 rounded text-xs font-extrabold bg-amber-400/15 text-amber-300 border border-amber-400/35">${buyInstruction}</span>
        </div>
        <div class="text-xs text-slate-400 mt-1 num-mono">
          LTP: <strong class="text-white">${fmtINR(pick.price)}</strong>
          <span class="${pick.day_change_pct >= 0 ? "text-[#00c087]" : "text-[#f23645]"} font-bold">(${pick.day_change_pct >= 0 ? "+" : ""}${pick.day_change_pct}%)</span>
          • Candle: <strong class="text-amber-300 font-sans">${pick.candle_15m.pattern}</strong>
          • RSI: <strong>${pick.rsi14}</strong> • ADX: <strong>${pick.adx14}</strong> • Vol: <strong>${pick.vol_ratio}x</strong>
        </div>
      </div>

      <div class="flex items-center gap-3.5">
        <button onclick="toggleWatchlist('${pick.symbol}', '${pick.ticker}', '${pick.name.replace(/'/g, "")}')" class="px-3 py-1.5 rounded-xl border text-xs font-black transition ${isStarred ? "bg-amber-400 text-slate-950 border-amber-300" : "bg-slate-900/75 border-slate-700 text-amber-300 hover:bg-slate-800"}">
          ${isStarred ? "Pinned" : "Pin Stock"}
        </button>
        ${renderScoreRingSvg(pick.deep_score || pick.score, 58, 5)}
        <div class="text-right num-mono">
          <div class="text-[10px] uppercase tracking-wider text-slate-400 font-bold">${pick.deep_enriched ? "Composite Deep Score" : "Multi-Factor Match"}</div>
          <div class="text-2xl font-black ${pick.score >= 85 ? "text-[#00d293]" : "text-amber-300"}">${pick.deep_score || pick.score}% <span class="text-xs text-slate-400">(${pick.passed_checks}/12 Tech)</span></div>
          ${pick.fundamentals_mini ? `<div class="text-[10px] text-sky-300">P/E ${pick.fundamentals_mini.stock_pe ?? "-"} • ROE ${pick.fundamentals_mini.roe_pct ?? "-"}% • Del ${pick.fundamentals_mini.delivery_pct ?? "-"}%</div>` : ""}
        </div>
      </div>
    </div>

    <!-- TERMINAL SPLIT: CANDLESTICK CHART (LEFT) + ORDER EXECUTION PANEL (RIGHT) -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 mb-5">
      <!-- Live 15m Candlestick Chart -->
      <div class="lg:col-span-8 rounded-xl bg-[#090c12] border border-slate-800 p-3">
        <div class="flex flex-wrap items-center justify-between gap-2 mb-2 text-[11px] num-mono">
          <span class="font-bold text-slate-300">NSE:${pick.ticker} • 15m Live Candles &amp; Volume</span>
          <span id="hero-ohlc-hud" class="text-slate-400">Hover chart for OHLCV • Dashed lines = Target / Buy / VWAP / SL</span>
        </div>
        <div class="w-full overflow-hidden">
          <canvas id="hero-candle-canvas"></canvas>
        </div>
      </div>

      <!-- Order Execution & Risk-Reward Ticket -->
      <div class="lg:col-span-4 rounded-xl bg-[#0b0e14] border border-slate-800 p-4 flex flex-col justify-between gap-3">
        <div class="space-y-2.5 num-mono">
          <div class="text-[11px] font-bold uppercase tracking-wider text-slate-400 font-sans">Trade Execution Levels</div>

          <div class="p-3 rounded-lg bg-[#111622] border border-sky-500/40 flex items-center justify-between">
            <div>
              <div class="text-[10px] font-bold text-sky-400 font-sans">1. YAHA KHARIDEIN (BUY / ENTRY)</div>
              <div class="text-[11px] text-slate-400 font-sans">Verdict: <strong class="text-amber-300">${pick.verdict || "CONDITIONAL"}</strong> • R:R 1:${pick.rr_ratio}</div>
            </div>
            <div class="text-xl font-black text-white">${fmtINR(pick.buy_price)}</div>
          </div>

          <div class="p-3 rounded-lg bg-emerald-950/25 border border-[#00c087]/50 flex items-center justify-between">
            <div>
              <div class="text-[10px] font-bold text-[#00c087] font-sans">2. YAHA BECH DEIN (GTT TARGET)</div>
              <div class="text-[11px] text-[#00c087] font-sans">Target Gain: <strong>+${pick.target_pct}%</strong></div>
            </div>
            <div class="text-xl font-black text-[#00c087]">${fmtINR(pick.target_price)}</div>
          </div>

          <div class="p-3 rounded-lg bg-rose-950/25 border border-[#f23645]/50 flex items-center justify-between">
            <div>
              <div class="text-[10px] font-bold text-[#f23645] font-sans">3. STRICT STOP-LOSS (1% Risk Cap)</div>
              <div class="text-[11px] text-[#f23645] font-sans">SL Risk: <strong>-${pick.sl_pct}%</strong></div>
            </div>
            <div class="text-xl font-black text-[#f23645]">${fmtINR(pick.stop_loss)}</div>
          </div>

          <div class="px-3 py-2 rounded-lg bg-amber-950/20 border border-amber-500/30 text-[11px] text-amber-200 font-sans">
            <strong>Trailing Rule:</strong> Move stop-loss to entry (${fmtINR(pick.buy_price)}) once ${fmtINR(sz.trail50)} is reached.
          </div>
        </div>

        <div class="space-y-2">
          <button onclick="copyBrokerPlan('${pick.symbol}')"
            class="w-full py-2.5 px-4 rounded-xl bg-amber-400 hover:bg-amber-300 text-slate-950 font-black text-xs shadow transition">
            Copy Broker Order Plan (GTT + SL)
          </button>
          <button onclick='openTradeModal(${JSON.stringify({ ...pick, candles: undefined }).replace(/'/g, "&#39;")}, ${sz.qty})'
            class="w-full py-2.5 px-4 rounded-xl ${isBear ? "bg-[#f23645] hover:bg-rose-500 text-white" : "bg-[#00c087] hover:bg-emerald-400 text-slate-950"} font-black text-xs shadow-lg transition">
            ${isBear ? "Log SHORT / PUT Trade" : "Log LONG Trade"}
          </button>
          <button onclick="openXrayModal('${pick.symbol}')"
            class="w-full py-2 px-4 rounded-xl bg-[#171e2e] hover:bg-slate-800 border border-slate-700 text-slate-200 font-bold text-xs transition">
            Full Multi-Factor Audit &amp; Option Chain
          </button>
        </div>
      </div>
    </div>

    <div>
      <div class="text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-2">Multi-Factor Technical &amp; Risk Breakdown</div>
      <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">${checklistHtml}</div>
    </div>
  `;

  requestAnimationFrame(() => redrawHeroChart());
}

function renderOptionsRadar() {
  const radar = appState.snapshot.options_radar;
  const items = [radar.nifty, radar.banknifty].filter(Boolean);
  document.getElementById("options-radar-grid").innerHTML = items
    .map((opt) => {
      const isCall = opt.action.includes("CALL");
      const isPut = opt.action.includes("PUT");
      const badgeCls = isCall
        ? "bg-[#00c087]/20 text-[#00c087] border-[#00c087]/40"
        : isPut
        ? "bg-[#f23645]/20 text-[#f23645] border-[#f23645]/40"
        : "bg-amber-500/20 text-amber-300 border-amber-500/40";
      const oc = opt.option_chain || {};
      const hasLiveOi = Boolean(oc.is_live_oi && (oc.total_pe_oi > 0 || oc.total_ce_oi > 0));
      const putShare = hasLiveOi ? Math.round((oc.total_pe_oi / (oc.total_pe_oi + oc.total_ce_oi)) * 100) : 50;
      const oiBlock = hasLiveOi
        ? `
          <div class="space-y-1.5 bg-[#111622] p-2.5 rounded-lg border border-slate-800 text-[11px] num-mono">
            <div class="flex justify-between">
              <span class="text-[#00c087] font-bold">Put Support OI (${oc.highest_put_oi_strike ?? "N/A"})</span>
              <span class="text-white font-bold">PCR ${oc.pcr ?? "N/A"} • Max Pain ${oc.max_pain ?? "N/A"}</span>
              <span class="text-[#f23645] font-bold">Call Res OI (${oc.highest_call_oi_strike ?? "N/A"})</span>
            </div>
            <div class="w-full h-2 rounded-full bg-[#f23645]/70 overflow-hidden">
              <div class="h-full bg-[#00c087]" style="width: ${putShare}%"></div>
            </div>
          </div>
        `
        : `<div class="bg-[#111622] p-2.5 rounded-lg border border-slate-800 text-[11px] text-slate-400">${oc.source || "Live NSE Option Chain Unavailable"}</div>`;

      const clearBuyBox = isCall || isPut
        ? `<div class="rounded-lg px-3 py-2 bg-${isCall ? "[#00c087]" : "[#f23645]"}/15 border border-${isCall ? "[#00c087]" : "[#f23645]"}/45 text-xs font-black text-white">
             Recommended Strike: <span class="text-amber-300">${opt.strike_label}</span> (${opt.strike_type})
           </div>`
        : `<div class="rounded-lg px-3 py-2 bg-amber-500/10 border border-amber-500/35 text-xs font-bold text-amber-200">
             Sideways / Consolidation Regime — Review individual stock F&amp;O setups below.
           </div>`;

      return `
        <div class="rounded-xl p-4 bg-[#0b0e14] border border-slate-800 space-y-3">
          <div class="flex items-center justify-between gap-2">
            <div>
              <div class="text-sm font-extrabold text-white num-mono">${opt.name} <span class="text-slate-400">SPOT ${opt.spot.toLocaleString("en-IN")}</span></div>
              <div class="text-xs ${opt.day_change_pct >= 0 ? "text-[#00c087]" : "text-[#f23645]"} font-bold num-mono">
                ${opt.day_change >= 0 ? "+" : ""}${opt.day_change} (${opt.day_change_pct >= 0 ? "+" : ""}${opt.day_change_pct}%) • RSI ${opt.rsi14} • ADX ${opt.adx14}
              </div>
            </div>
            <span class="px-2.5 py-1 rounded text-xs font-extrabold border ${badgeCls}">${opt.action}</span>
          </div>

          ${clearBuyBox}

          <div class="grid grid-cols-3 gap-2 text-xs num-mono">
            <div class="rounded-lg p-2.5 bg-[#111622] border border-slate-800">
              <div class="text-[10px] text-slate-400 font-sans">Strike (${opt.strike_type})</div>
              <div class="font-extrabold text-purple-300 mt-0.5">${opt.strike_label}</div>
            </div>
            <div class="rounded-lg p-2.5 bg-[#111622] border border-slate-800">
              <div class="text-[10px] text-slate-400 font-sans">Spot Target</div>
              <div class="font-extrabold text-[#00c087] mt-0.5">${opt.spot_target.toLocaleString("en-IN")}</div>
            </div>
            <div class="rounded-lg p-2.5 bg-[#111622] border border-slate-800">
              <div class="text-[10px] text-slate-400 font-sans">Spot Stop-Loss</div>
              <div class="font-extrabold text-[#f23645] mt-0.5">${opt.spot_sl.toLocaleString("en-IN")}</div>
            </div>
          </div>

          <!-- Sensibull-style OI Tug-of-War Bar -->
          ${oiBlock}

          <p class="text-xs text-slate-300">${opt.hindi_tip} <span class="text-[10px] text-slate-500">(${oc.source || ""})</span></p>
        </div>
      `;
    })
    .join("");

  const homeCePe = document.getElementById("home-fno-cepe-grid");
  if (homeCePe) {
    const fnoReady = (radar.stock_options || []).slice(0, 4);
    homeCePe.innerHTML = fnoReady
      .map((s) => {
        const isCall = s.direction === "BULLISH";
        const rec = s.option_rec || {};
        return `
          <div onclick="openXrayModal('${s.symbol}')" class="cursor-pointer rounded-xl p-3 bg-[#0b0e14] border ${isCall ? "border-[#00c087]/40" : "border-[#f23645]/40"} hover:bg-[#171e2e] transition space-y-2">
            <div class="flex items-center justify-between text-xs">
              <span class="px-2 py-0.5 rounded font-black ${isCall ? "bg-[#00c087]/20 text-[#00c087]" : "bg-[#f23645]/20 text-[#f23645]"}">${isCall ? "CALL (CE) ↑" : "PUT (PE) ↓"}</span>
              <span class="text-amber-300 font-bold num-mono">${s.score}%</span>
            </div>
            <div class="text-sm font-black text-white truncate">${rec.label || s.ticker}</div>
            <div class="grid grid-cols-3 gap-1 text-[10px] num-mono pt-1 border-t border-slate-800">
              <div><span class="text-slate-500 block font-sans">Spot Buy</span><strong class="text-white">${fmtINR(s.buy_price)}</strong></div>
              <div><span class="text-slate-500 block font-sans">Target</span><strong class="text-[#00c087]">${fmtINR(s.target_price)}</strong></div>
              <div><span class="text-slate-500 block font-sans">SL</span><strong class="text-[#f23645]">${fmtINR(s.stop_loss)}</strong></div>
            </div>
          </div>
        `;
      })
      .join("");
  }
}

function setOptFilter(filter) {
  appState.optFilter = filter;
  document.querySelectorAll(".opt-pill").forEach((b) => {
    b.className = b.dataset.optfilter === filter
      ? "opt-pill active px-3 py-1.5 rounded-lg text-xs font-bold bg-[#00c087] text-slate-950"
      : "opt-pill px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#171e2e] text-slate-300";
  });
  renderOptionsTab();
}

function renderOptionsTab() {
  const radar = appState.snapshot?.options_radar;
  if (!radar) return;

  const idxGrid = document.getElementById("options-tab-index-grid");
  if (idxGrid) {
    idxGrid.innerHTML = document.getElementById("options-radar-grid").innerHTML;
  }

  const allStockOpts = radar.stock_options || [];
  const filtered = allStockOpts.filter((s) => {
    if (appState.optFilter === "ce") return s.direction === "BULLISH";
    if (appState.optFilter === "pe") return s.direction === "BEARISH";
    return true;
  });

  const cntEl = document.getElementById("opt-stock-count");
  if (cntEl) cntEl.textContent = `${filtered.length} Live F&O Setups`;

  const tbody = document.getElementById("options-tab-tbody");
  if (!tbody) return;
  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="py-8 text-center text-slate-400">Abhi is filter mein koi F&O setup nahi hai.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((s) => {
      const isCall = s.direction === "BULLISH";
      const rec = s.option_rec || {};
      const strikeCls = isCall
        ? "bg-[#00c087]/20 text-[#00c087] border-[#00c087]/40"
        : "bg-[#f23645]/20 text-[#f23645] border-[#f23645]/40";

      return `
        <tr onclick="openXrayModal('${s.symbol}')" class="cursor-pointer hover:bg-[#171e2e] transition">
          <td class="py-2.5 px-3">
            <div class="font-bold text-white">${s.ticker}</div>
            <div class="text-[11px] text-slate-400">${s.sector} (#${s.sector_rank})</div>
          </td>
          <td class="py-2.5 px-3">
            <span class="inline-block px-2.5 py-1 rounded border text-xs font-extrabold num-mono ${strikeCls}">${rec.label || "-"}</span>
            <div class="text-[10px] text-slate-400 mt-0.5">${rec.rule || ""}</div>
          </td>
          <td class="py-2.5 px-3 text-right num-mono">
            <div class="font-bold text-white">${fmtINR(s.price)}</div>
            <div class="text-[11px] font-bold ${s.day_change_pct >= 0 ? "text-[#00c087]" : "text-[#f23645]"}">${s.day_change_pct >= 0 ? "+" : ""}${s.day_change_pct}%</div>
          </td>
          <td class="py-2.5 px-3 text-xs">
            <div class="text-amber-200 font-semibold">${s.candle_15m.pattern}</div>
            <div class="text-[11px] text-slate-400 num-mono">RSI ${s.rsi14} • ADX ${s.adx14} • Vol ${s.vol_ratio}x</div>
          </td>
          <td class="py-2.5 px-3 text-center num-mono">
            <span class="font-black ${s.score >= 85 ? "text-[#00c087]" : "text-amber-300"}">${s.score}%</span>
            <div class="text-[10px] text-slate-400">${s.passed_checks}/12</div>
          </td>
          <td class="py-2.5 px-3 text-xs num-mono">
            <div class="text-white">Entry: ${fmtINR(s.buy_price)}</div>
            <div class="text-[#00c087]">Target: ${fmtINR(s.target_price)}</div>
            <div class="text-[#f23645]">SL: ${fmtINR(s.stop_loss)}</div>
          </td>
          <td class="py-2.5 px-3 text-right whitespace-nowrap">
            <button onclick="event.stopPropagation(); openXrayModal('${s.symbol}')"
              class="px-2 py-1 rounded bg-sky-500/20 hover:bg-sky-500 hover:text-slate-950 text-[11px] font-bold text-sky-300 mr-1">
              OI + Chart
            </button>
            <button onclick="event.stopPropagation(); openTradeModalBySymbol('${s.symbol}')"
              class="px-2 py-1 rounded ${isCall ? "bg-[#00c087]/20 text-[#00c087] hover:bg-[#00c087]" : "bg-[#f23645]/20 text-[#f23645] hover:bg-[#f23645]"} hover:text-slate-950 text-[11px] font-bold">
              ${isCall ? "CALL" : "PUT"}
            </button>
          </td>
        </tr>
      `;
    })
    .join("");
}

function renderTop6() {
  const top6 = appState.snapshot.top_6 || [];
  document.getElementById("total-scanned-badge").textContent = appState.snapshot.stats.total_scanned;
  document.getElementById("top6-grid").innerHTML = top6
    .map((s, idx) => {
      const isBear = s.direction === "BEARISH";
      const sigCls = isBear
        ? "bg-[#f23645]/20 text-[#f23645] border-[#f23645]/40"
        : s.score >= 85
        ? "bg-[#00c087]/20 text-[#00c087] border-[#00c087]/40"
        : "bg-amber-500/20 text-amber-300 border-amber-500/40";

      const isSafe = s.safe_to_trade !== false;
      const topSigLabel = !isSafe ? "WAIT (RISK GATE)" : isBear ? "PUT / SELL" : "BUY EQUITY";
      const topSubLabel = !isSafe ? (s.safety_block_reason || "Loss Shield: Wait for confirmation") : `${isBear ? `SELL / PUT ${s.ticker}` : `BUY ${s.ticker}`}${s.option_rec?.label ? ` • ${s.option_rec.label}` : ""}`;
      const cardTone = !isSafe ? "card-3d-gold" : isBear ? "card-3d-bear" : "card-3d-bull";
      return `
        <div onclick="openXrayModal('${s.symbol}')" class="card-3d ${idx === 0 ? "card-holo" : ""} ${cardTone} fade-up cursor-pointer glass-card rounded-2xl p-4 flex flex-col justify-between gap-3">
          <div>
            <div class="flex items-start justify-between gap-2">
              <div>
                <div class="flex items-center gap-2">
                  <span class="text-xs font-black text-slate-500 num-mono">#${idx + 1}</span>
                  <h4 class="text-base font-extrabold text-white">${s.ticker}</h4>
                  <span class="px-2 py-0.5 rounded-md text-[10px] font-bold border ${!isSafe ? "bg-amber-500/20 text-amber-300 border-amber-500/40" : sigCls}">${topSigLabel}</span>
                </div>
                <p class="text-xs text-slate-400 truncate max-w-[240px] mt-0.5">${topSubLabel}</p>
              </div>
              <div class="flex items-center gap-2 num-mono">
                <div class="text-right">
                  <div class="text-xs font-bold text-white">${fmtINR(s.price)}</div>
                  <div class="text-[11px] font-bold ${s.day_change_pct >= 0 ? "text-[#00d293]" : "text-[#fb4d6a]"}">${s.day_change_pct >= 0 ? "+" : ""}${s.day_change_pct}%</div>
                </div>
                ${renderScoreRingSvg(s.deep_score || s.score, 42, 4)}
              </div>
            </div>

            <div class="mt-2">${renderSparklineSvg(s.sparkline, isBear, 28)}</div>

            <div class="grid grid-cols-3 gap-2 mt-2.5 text-xs num-mono">
              <div class="p-2 rounded-xl bg-slate-950/75 border border-white/10">
                <div class="text-[10px] text-slate-400 font-sans">Buy Price</div>
                <div class="font-bold text-white">${fmtINR(s.buy_price)}</div>
              </div>
              <div class="p-2 rounded-xl bg-slate-950/75 border border-white/10">
                <div class="text-[10px] text-[#00d293] font-sans">Sell (+${s.target_pct}%)</div>
                <div class="font-bold text-[#00d293]">${fmtINR(s.target_price)}</div>
              </div>
              <div class="p-2 rounded-xl bg-slate-950/75 border border-white/10">
                <div class="text-[10px] text-[#fb4d6a] font-sans">Stop-Loss</div>
                <div class="font-bold text-[#fb4d6a]">${fmtINR(s.stop_loss)}</div>
              </div>
            </div>
          </div>

          <div class="space-y-2">
            ${renderFundamentalsMini(s)}
            <div class="flex items-center justify-between gap-2 pt-2 border-t border-white/10 text-[11px] text-slate-400 num-mono">
              <span class="truncate font-sans">${s.candle_15m.pattern} • ${s.passed_checks}/12</span>
              <button onclick="event.stopPropagation(); openTradeModalBySymbol('${s.symbol}')"
                class="px-3 py-1 rounded-lg bg-[#00d293]/20 hover:bg-[#00d293] text-[#00d293] hover:text-slate-950 font-sans font-bold transition whitespace-nowrap">
                + Track Trade
              </button>
            </div>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderScannerTable() {
  const snap = appState.snapshot;
  if (!snap) return;
  document.getElementById("scanner-title-count").textContent = snap.stats.total_scanned;
  document.getElementById("stat-pass80").textContent = snap.stats.top_85_plus;
  document.getElementById("stat-puts").textContent = snap.stats.put_setups;
  const stTraps = document.getElementById("stat-traps");
  if (stTraps) stTraps.textContent = snap.stats.traps_count || 0;
  const stNr7 = document.getElementById("stat-nr7");
  if (stNr7) stNr7.textContent = snap.stats.nr7_count || 0;

  const q = (document.getElementById("scanner-search").value || "").trim().toLowerCase();
  const f = appState.scannerFilter;

  const filtered = (snap.stocks || []).filter((s) => {
    if (q && !s.ticker.toLowerCase().includes(q) && !s.name.toLowerCase().includes(q) && !s.sector.toLowerCase().includes(q)) return false;
    if (f === "intraday") return Boolean(s.is_intraday_ready || (s.safe_to_trade && s.adx14 >= 20));
    if (f === "watchlist") return appState.watchlist.has(s.symbol);
    if (f === "top") return s.score >= 85 && !s.trap_detected;
    if (f === "bull") return s.direction === "BULLISH" && s.score >= 70 && !s.circuit_locked;
    if (f === "put") return s.direction === "BEARISH" && s.score >= 60;
    if (f === "penny") return s.price <= 100;
    return true;
  });

  const tbody = document.getElementById("scanner-tbody");
  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="py-8 text-center text-slate-400">Is filter mein koi stock match nahi hua.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((s) => {
      const chgCls = s.day_change_pct >= 0 ? "text-[#00c087]" : "text-[#f23645]";
      const scoreColor = s.score >= 85 ? "bg-[#00c087]" : s.score >= 70 ? "bg-sky-400" : s.score >= 55 ? "bg-amber-400" : "bg-[#f23645]";
      const sigBadge = s.circuit_locked
        ? `<span class="px-2 py-0.5 rounded bg-rose-500/20 text-[#f23645] text-[10px] font-bold">CIRCUIT BLOCKED</span>`
        : s.trap_detected
        ? `<span class="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px] font-bold">TRAP FILTERED</span>`
        : s.signal === "WAIT (SHIELD)"
        ? `<span class="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px] font-bold">WAIT (RISK GATE)</span>`
        : s.score >= 85 && s.direction === "BULLISH" && s.safe_to_trade
        ? `<span class="px-2 py-0.5 rounded bg-[#00c087]/20 text-[#00c087] text-[10px] font-bold">STRONG BUY</span>`
        : s.direction === "BEARISH" && s.score >= 68 && s.safe_to_trade
        ? `<span class="px-2 py-0.5 rounded bg-[#f23645]/20 text-[#f23645] text-[10px] font-bold">SELL / PUT</span>`
        : s.score >= 70 && s.safe_to_trade
        ? `<span class="px-2 py-0.5 rounded bg-sky-500/20 text-sky-300 text-[10px] font-bold">BUY PASS</span>`
        : `<span class="px-2 py-0.5 rounded bg-slate-800 text-slate-400 text-[10px] font-bold">${s.signal}</span>`;

      return `
        <tr onclick="openXrayModal('${s.symbol}')" class="cursor-pointer hover:bg-[#171e2e] transition">
          <td class="py-2.5 px-3">
            <div class="flex items-center gap-1.5">
              <button onclick="event.stopPropagation(); toggleWatchlist('${s.symbol}', '${s.ticker}', '${s.name.replace(/'/g, "")}')" class="text-[10px] px-1.5 py-0.5 rounded ${appState.watchlist.has(s.symbol) ? "bg-amber-400 text-slate-950 font-black" : "bg-slate-800 text-slate-300 hover:text-amber-300"}" title="Pin / Unpin Stock">
                ${appState.watchlist.has(s.symbol) ? "PINNED" : "PIN"}
              </button>
              <div>
                <div class="font-bold text-white">${s.ticker} ${s.fno ? '<span class="text-[9px] px-1 rounded bg-purple-500/20 text-purple-300">F&O</span>' : ""}</div>
                <div class="text-[11px] text-slate-400">${s.sector} (#${s.sector_rank})</div>
              </div>
            </div>
          </td>
          <td class="py-2.5 px-3 text-right num-mono">
            <div class="font-bold text-white">${fmtINR(s.price)}</div>
            <div class="text-[11px] font-bold ${chgCls}">${s.day_change_pct >= 0 ? "+" : ""}${s.day_change_pct}%</div>
          </td>
          <td class="py-2.5 px-3 text-xs text-amber-200 max-w-[160px] truncate">${s.candle_15m.pattern}</td>
          <td class="py-2.5 px-3 text-right text-xs num-mono">
            <div class="font-semibold text-slate-200">${s.rsi14}</div>
            <div class="text-[11px] ${s.adx14 > 22 ? "text-[#00c087]" : "text-slate-400"}">ADX ${s.adx14}</div>
          </td>
          <td class="py-2.5 px-3 text-right font-bold num-mono ${s.vol_ratio >= 1.8 ? "text-[#00c087]" : "text-slate-300"}">${s.vol_ratio}x</td>
          <td class="py-2.5 px-3 num-mono">
            <div class="flex flex-col items-center gap-1">
              <span class="font-black text-white">${s.score}%</span>
              <div class="w-14 h-1.5 bg-slate-800 rounded-full overflow-hidden">
                <div class="h-full ${scoreColor}" style="width: ${s.score}%"></div>
              </div>
              <span class="text-[10px] text-slate-400">${s.passed_checks}/12</span>
            </div>
          </td>
          <td class="py-2.5 px-3 text-xs num-mono">
            <div class="text-white font-semibold">B: ${fmtINR(s.buy_price)}</div>
            <div class="text-[#00c087]">T: ${fmtINR(s.target_price)}</div>
            <div class="text-[#f23645]">SL: ${fmtINR(s.stop_loss)}</div>
          </td>
          <td class="py-2.5 px-3 max-w-xs">
            <div>${sigBadge}</div>
            <div class="text-[10px] text-slate-400 mt-0.5 truncate">${s.option_rec?.label ? `${s.option_rec.label}` : (s.direction === "BEARISH" ? "SELL / PUT Setup" : "BUY Equity Setup")}</div>
          </td>
          <td class="py-2.5 px-3 text-right whitespace-nowrap">
            <button onclick="event.stopPropagation(); openXrayModal('${s.symbol}')"
              class="px-2 py-1 rounded bg-sky-500/20 hover:bg-sky-500 hover:text-slate-950 text-[11px] font-bold text-sky-300 mr-1">
              Chart
            </button>
            <button onclick="event.stopPropagation(); openTradeModalBySymbol('${s.symbol}')"
              class="px-2 py-1 rounded bg-[#00c087]/20 hover:bg-[#00c087] hover:text-slate-950 text-[11px] font-bold text-[#00c087]">
              Buy
            </button>
          </td>
        </tr>
      `;
    })
    .join("");
}

function renderPennyTab() {
  const snap = appState.snapshot;
  if (!snap) return;
  const budget = Math.max(100, Number(document.getElementById("penny-budget-input").value || 2000));
  const pennies = (snap.stocks || []).filter((s) => s.price <= 250);

  document.getElementById("penny-cards-grid").innerHTML = pennies
    .map((s) => {
      const shares = Math.max(0, Math.floor(budget / s.price));
      const invested = shares * s.price;
      const estProfit = shares * Math.abs(s.target_price - s.buy_price);
      const estLoss = shares * Math.abs(s.buy_price - s.stop_loss);

      return `
        <div onclick="openXrayModal('${s.symbol}')" class="cursor-pointer glass-card rounded-xl p-4 space-y-3 hover:border-amber-500/40 transition ${s.circuit_locked ? "opacity-65 border-rose-500/30" : ""}">
          <div class="flex items-start justify-between">
            <div>
              <div class="flex items-center gap-2">
                <h4 class="font-extrabold text-white text-base">${s.ticker}</h4>
                <span class="px-2 py-0.5 rounded text-[10px] font-bold ${s.price <= 100 ? "bg-amber-500/20 text-amber-300" : "bg-sky-500/20 text-sky-300"}">
                  ${s.price <= 100 ? "Penny ≤₹100" : "Mid ≤₹250"}
                </span>
              </div>
              <p class="text-xs text-slate-400">${s.candle_15m.pattern} • ${s.passed_checks}/12 Checks</p>
            </div>
            <div class="text-right num-mono">
              <div class="font-black text-white">${fmtINR(s.price)}</div>
              <div class="text-xs font-bold ${s.score >= 75 ? "text-[#00c087]" : "text-amber-300"}">${s.score}%</div>
            </div>
          </div>

          <div class="rounded-lg p-3 bg-[#0b0e14] border border-slate-800 space-y-1.5 text-xs num-mono">
            <div class="flex justify-between">
              <span class="text-slate-400 font-sans">₹${budget.toLocaleString("en-IN")} mein Qty:</span>
              <strong class="text-amber-300 text-sm">${shares} Shares</strong>
            </div>
            <div class="flex justify-between">
              <span class="text-slate-400 font-sans">Invested:</span>
              <strong class="text-white">${fmtINR(invested)}</strong>
            </div>
            <div class="flex justify-between">
              <span class="text-slate-400 font-sans">Target Profit:</span>
              <strong class="text-[#00c087] text-sm">+${fmtINR(estProfit)}</strong>
            </div>
            <div class="flex justify-between">
              <span class="text-slate-400 font-sans">SL Max Loss:</span>
              <strong class="text-[#f23645]">-${fmtINR(estLoss)}</strong>
            </div>
          </div>

          <div class="flex items-center justify-between gap-2">
            <span class="text-[11px] text-slate-400 truncate">${s.circuit_locked ? "Circuit Blocked" : s.primary_strategy}</span>
            <button ${shares < 1 || s.circuit_locked ? "disabled" : ""}
              onclick="event.stopPropagation(); openTradeModalBySymbol('${s.symbol}', ${shares})"
              class="px-3 py-1.5 rounded-lg bg-[#00c087] hover:bg-emerald-400 disabled:bg-slate-800 disabled:text-slate-500 text-slate-950 text-xs font-extrabold transition">
              Buy ${shares}
            </button>
          </div>
        </div>
      `;
    })
    .join("");
}

async function openXrayModal(symbol) {
  const modal = document.getElementById("xray-modal");
  const body = document.getElementById("xray-body");
  modal.classList.remove("hidden");
  document.getElementById("xray-title").textContent = `Loading Terminal Chart & Audit: ${symbol}...`;
  body.innerHTML = `<div class="py-12 text-center text-slate-400">Fetching 15m Candlestick Chart, Multi-Factor Audit, Fundamentals &amp; Live Option Chain...</div>`;

  try {
    const res = await fetch(`/api/stock-xray/${encodeURIComponent(symbol)}`);
    const data = await res.json();
    if (!data.ok) throw new Error(data.error);
    const s = data.stock;
    const oc = data.option_chain;
    const f = data.fundamentals || {};
    appState.xrayStock = s;
    updateXrayPinButton();

    document.getElementById("xray-title").textContent = `${s.ticker} (${s.name}) — ${s.deep_score || s.score}% Audit Score (${s.passed_checks}/12 Tech Checks)`;
    document.getElementById("xray-subtitle").textContent = `${s.verdict || s.signal} • ${s.primary_strategy} • Sector: ${s.sector} (#${s.sector_rank}) • LTP: ${fmtINR(s.price)}`;

    const checksHtml = (s.twelve_checks || [])
      .map((c) => {
        const st = c.status || (c.passed ? "PASS" : "FAIL");
        const borderCls = st === "PASS" ? "bg-emerald-950/15 border-[#00c087]/30" : st === "WARN" ? "bg-amber-950/15 border-amber-500/35" : "bg-[#0b0e14] border-rose-500/25";
        const iconCls = st === "PASS" ? "text-[#00c087]" : st === "WARN" ? "text-amber-300" : "text-[#f23645]";
        const icon = st === "PASS" ? "PASS" : st === "WARN" ? "WARN" : "FAIL";
        return `
          <div class="rounded-lg p-2.5 border ${borderCls} flex items-start gap-2 text-xs">
            <span class="text-[11px] font-black whitespace-nowrap ${iconCls}">${icon}</span>
            <div>
              <div class="font-bold text-white">${c.id}. ${c.title}</div>
              <div class="text-slate-300 mt-0.5">${c.detail}</div>
            </div>
          </div>
        `;
      })
      .join("");

    let ocHtml = "";
    if (oc && oc.is_live_oi && (oc.ladder || []).length > 0) {
      const maxCeOi = Math.max(1, ...oc.ladder.map((r) => r.ce_oi));
      const maxPeOi = Math.max(1, ...oc.ladder.map((r) => r.pe_oi));
      const rows = oc.ladder
        .map((r) => {
          const cePct = Math.round((r.ce_oi / maxCeOi) * 100);
          const pePct = Math.round((r.pe_oi / maxPeOi) * 100);
          return `
            <tr class="${r.is_atm ? "bg-purple-500/15 font-bold" : ""}">
              <td class="py-1.5 px-2 w-28">
                <div class="flex items-center justify-end gap-1.5">
                  <span class="text-[#f23645]">${r.ce_oi.toLocaleString("en-IN")}</span>
                  <div class="w-12 h-2 bg-slate-800 rounded overflow-hidden"><div class="h-full bg-[#f23645] ml-auto" style="width:${cePct}%"></div></div>
                </div>
              </td>
              <td class="py-1.5 px-2 text-right text-slate-300">${r.ce_ltp}</td>
              <td class="py-1.5 px-2 text-center font-black text-white">${r.strike} ${r.is_atm ? "ATM" : ""}</td>
              <td class="py-1.5 px-2 text-right text-slate-300">${r.pe_ltp}</td>
              <td class="py-1.5 px-2 w-28">
                <div class="flex items-center gap-1.5">
                  <div class="w-12 h-2 bg-slate-800 rounded overflow-hidden"><div class="h-full bg-[#00c087]" style="width:${pePct}%"></div></div>
                  <span class="text-[#00c087]">${r.pe_oi.toLocaleString("en-IN")}</span>
                </div>
              </td>
            </tr>
          `;
        })
        .join("");

      ocHtml = `
        <div class="rounded-xl p-4 bg-[#0b0e14] border border-purple-500/30 space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h4 class="font-bold text-purple-300 text-sm">Option Chain &amp; OI Walls (${oc.expiry})</h4>
            <span class="text-[11px] text-slate-400">${oc.source}</span>
          </div>
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs num-mono">
            <div class="p-2 rounded bg-[#111622]">PCR: <strong>${oc.pcr ?? "N/A"}</strong></div>
            <div class="p-2 rounded bg-[#111622]">Max Pain: <strong>${oc.max_pain ?? "N/A"}</strong></div>
            <div class="p-2 rounded bg-[#111622]">Put Support: <strong class="text-[#00c087]">${oc.highest_put_oi_strike ?? "N/A"}</strong></div>
            <div class="p-2 rounded bg-[#111622]">Call Resistance: <strong class="text-[#f23645]">${oc.highest_call_oi_strike ?? "N/A"}</strong></div>
          </div>
          <table class="w-full text-xs border border-slate-800 rounded-lg overflow-hidden num-mono">
            <thead class="bg-[#111622] text-slate-400">
              <tr><th class="py-1.5 px-2 text-right">Call OI (Res)</th><th class="py-1.5 px-2 text-right">CE LTP</th><th class="py-1.5 px-2 text-center">Strike</th><th class="py-1.5 px-2 text-right">PE LTP</th><th class="py-1.5 px-2 text-left">Put OI (Sup)</th></tr>
            </thead>
            <tbody class="divide-y divide-slate-800">${rows}</tbody>
          </table>
        </div>
      `;
    } else if (oc) {
      ocHtml = `<div class="rounded-xl p-3 bg-[#0b0e14] border border-slate-800 text-xs text-slate-400">Live NSE Option Chain: ${oc.source || "Unavailable right now"}</div>`;
    }

    const bs = s.both_sides_plan || {};
    const buyV = bs.buy_view || { status: "BUY View", trigger: s.buy_price, target_1: s.pivots.r1, target_2: s.pivots.r2, stop_loss: s.pivots.s1, strike: s.ticker };
    const sellV = bs.sell_view || { status: "PUT / SELL View", trigger: s.buy_price, target_1: s.pivots.s1, target_2: s.pivots.s2, stop_loss: s.pivots.r1, strike: s.ticker };

    const verdictCls = s.verdict === "STRONG SETUP" ? "bg-[#00c087]/20 text-[#00c087] border-[#00c087]/45" : s.verdict === "CONDITIONAL" ? "bg-amber-500/20 text-amber-300 border-amber-500/45" : "bg-[#f23645]/20 text-[#f23645] border-[#f23645]/45";
    const warningsList = (s.key_warnings || []).map((w) => `<li class="text-xs text-amber-200 leading-snug">• ${w}</li>`).join("");
    const fundHtml = `
      <div class="rounded-xl p-4 bg-[#111622] border border-amber-500/35 space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h4 class="font-black text-amber-300 text-sm">FUNDAMENTAL &amp; CORPORATE SNAPSHOT (Valuation, Health &amp; Events)</h4>
          <span class="text-[10px] text-slate-400">${f.source || "Screener.in"}</span>
        </div>
        <div class="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-5 gap-2 text-xs num-mono">
          <div class="p-2.5 rounded-lg bg-[#0b0e14] border border-slate-800">
            <span class="text-[10px] text-slate-400 font-sans block">Stock P/E vs Sector P/E</span>
            <strong class="text-white">${f.stock_pe !== null && f.stock_pe !== undefined ? `${f.stock_pe}x` : "N/A"}</strong>
            <span class="block text-[10px] text-sky-300">Sector: ${f.sector_pe !== null && f.sector_pe !== undefined ? `${f.sector_pe}x` : "N/A"}</span>
          </div>
          <div class="p-2.5 rounded-lg bg-[#0b0e14] border border-slate-800">
            <span class="text-[10px] text-slate-400 font-sans block">Book Value / P/B</span>
            <strong class="text-white">${f.book_value ? `₹${f.book_value}` : "N/A"}</strong>
            <span class="block text-[10px] text-amber-300">P/B: ${f.pb_ratio !== null && f.pb_ratio !== undefined ? `${f.pb_ratio}x` : "N/A"}</span>
          </div>
          <div class="p-2.5 rounded-lg bg-[#0b0e14] border border-slate-800">
            <span class="text-[10px] text-slate-400 font-sans block">ROE / ROCE</span>
            <strong class="text-[#00c087]">ROE ${f.roe_pct !== null && f.roe_pct !== undefined ? `${f.roe_pct}%` : "N/A"}</strong>
            <span class="block text-[10px] text-slate-300">ROCE: ${f.roce_pct !== null && f.roce_pct !== undefined ? `${f.roce_pct}%` : "N/A"}</span>
          </div>
          <div class="p-2.5 rounded-lg bg-[#0b0e14] border border-slate-800">
            <span class="text-[10px] text-slate-400 font-sans block">Debt / Equity &amp; MCap</span>
            <strong class="${f.debt_to_equity !== null && f.debt_to_equity > 1.5 ? "text-[#f23645]" : "text-white"}">${f.debt_to_equity !== null && f.debt_to_equity !== undefined ? `${f.debt_to_equity}x` : "N/A"}</strong>
            <span class="block text-[10px] text-slate-400 font-sans truncate">${f.market_cap || "-"}</span>
          </div>
          <div class="p-2.5 rounded-lg bg-[#0b0e14] border border-slate-800">
            <span class="text-[10px] text-slate-400 font-sans block">Latest Qtr (${f.latest_quarter || "Qtr"})</span>
            <strong class="text-sky-300">Sales: ${f.q_sales || "N/A"} (${f.q_sales_yoy || "-"})</strong>
            <span class="block text-[10px] text-[#00c087]">Profit: ${f.q_profit || "N/A"}</span>
          </div>
        </div>
        <div class="text-[11px] text-slate-300 bg-[#0b0e14] p-2.5 rounded-lg border border-slate-800 space-y-1">
          <div><strong class="text-amber-300">Valuation &amp; Health Flags:</strong> ${(f.health_flags || [f.valuation_note || "Checked"]).join(" • ")}</div>
          <div><strong class="text-sky-300">Corporate, Delivery &amp; Circuit Info:</strong> Delivery: <strong>${f.delivery_pct ? `${f.delivery_pct}%` : "N/A"}</strong> • Band: <strong>${f.price_band || "Normal"}</strong> • Status: <strong>${f.symbol_status || "NM"}</strong> • Div Yield: ${f.dividend_yield_pct !== null && f.dividend_yield_pct !== undefined ? `${f.dividend_yield_pct}%` : "N/A"}</div>
        </div>
      </div>
    `;

    body.innerHTML = `
      <!-- 1. VERDICT & 360° SHARE REPORT -->
      <div class="rounded-xl p-4 bg-[#111622] border border-sky-500/35 space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2 flex-wrap">
            <span class="px-2.5 py-1 rounded-lg border text-xs font-black ${verdictCls}">VERDICT: ${s.verdict || "CONDITIONAL"}</span>
            <span class="px-2.5 py-1 rounded-lg bg-slate-800 text-amber-300 text-xs font-extrabold">${bs.trend_label || s.signal}</span>
          </div>
          <span class="text-xs font-bold text-slate-300 num-mono">Score: ${s.score}% (${s.passed_checks}/12) • ${s.fno ? "F&O + Equity" : "Cash Equity"}</span>
        </div>

        <p class="text-xs sm:text-sm font-bold text-white leading-relaxed bg-[#0b0e14] p-3 rounded-lg border border-slate-800">
          ${bs.hindi_summary || s.audit_reason}
        </p>

        <div class="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2 text-xs num-mono">
          <div class="p-2.5 rounded-lg bg-[#0b0e14] border border-slate-800">
            <span class="text-[10px] text-slate-400 font-sans block">Live Price (LTP)</span>
            <strong class="text-white">${fmtINR(s.price)}</strong>
            <span class="block text-[10px] ${s.day_change_pct >= 0 ? "text-[#00c087]" : "text-[#f23645]"}">${s.day_change_pct >= 0 ? "+" : ""}${s.day_change_pct}% aaj</span>
          </div>
          <div class="p-2.5 rounded-lg bg-[#0b0e14] border border-slate-800">
            <span class="text-[10px] text-slate-400 font-sans block">Open / Prev Close</span>
            <strong class="text-slate-200">${fmtINR(s.day_open || s.price)}</strong>
            <span class="block text-[10px] text-slate-400">Prev: ${fmtINR(s.prev_close)}</span>
          </div>
          <div class="p-2.5 rounded-lg bg-[#0b0e14] border border-slate-800">
            <span class="text-[10px] text-slate-400 font-sans block">Aaj High / Low</span>
            <strong class="text-[#00c087]">H: ${fmtINR(s.day_high)}</strong>
            <span class="block text-[10px] text-[#f23645]">L: ${fmtINR(s.day_low)}</span>
          </div>
          <div class="p-2.5 rounded-lg bg-[#0b0e14] border border-slate-800">
            <span class="text-[10px] text-slate-400 font-sans block">52-Week High / Low</span>
            <strong class="text-white">${fmtINR(s.week52_high || s.day_high)}</strong>
            <span class="block text-[10px] text-slate-400">Low: ${fmtINR(s.week52_low || s.day_low)}</span>
          </div>
          <div class="p-2.5 rounded-lg bg-[#0b0e14] border border-slate-800">
            <span class="text-[10px] text-slate-400 font-sans block">Volume Surge</span>
            <strong class="text-amber-300">${s.vol_ratio}x Avg</strong>
            <span class="block text-[10px] text-slate-400">${Number(s.volume || 0).toLocaleString("en-IN")}</span>
          </div>
          <div class="p-2.5 rounded-lg bg-[#0b0e14] border border-slate-800">
            <span class="text-[10px] text-slate-400 font-sans block">RSI &amp; Trend (ADX)</span>
            <strong class="text-white">RSI ${s.rsi14}</strong>
            <span class="block text-[10px] ${s.adx14 >= 22 ? "text-[#00c087]" : "text-amber-300"}">ADX ${s.adx14}</span>
          </div>
        </div>

        <!-- DONO SIDE KA CLEAR PLAN: BUY / CALL vs PUT / SELL -->
        <div class="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
          <div class="rounded-xl p-3.5 bg-emerald-950/20 border border-[#00c087]/40 space-y-2">
            <div class="flex items-center justify-between gap-2">
              <span class="font-black text-[#00c087]">BULLISH / CALL (CE) SCENARIO</span>
              <span class="text-[10px] font-bold px-2 py-0.5 rounded bg-[#00c087]/15 text-[#00c087]">${buyV.strike}</span>
            </div>
            <div class="text-[11px] font-bold text-white">${buyV.status}</div>
            <div class="grid grid-cols-4 gap-1.5 num-mono text-[11px] pt-1 border-t border-emerald-500/20">
              <div><span class="text-slate-400 block font-sans text-[10px]">Buy Above</span><strong class="text-white">${fmtINR(buyV.trigger)}</strong></div>
              <div><span class="text-slate-400 block font-sans text-[10px]">Target 1</span><strong class="text-[#00c087]">${fmtINR(buyV.target_1)}</strong></div>
              <div><span class="text-slate-400 block font-sans text-[10px]">Target 2</span><strong class="text-[#00c087]">${fmtINR(buyV.target_2)}</strong></div>
              <div><span class="text-slate-400 block font-sans text-[10px]">Stop-Loss</span><strong class="text-[#f23645]">${fmtINR(buyV.stop_loss)}</strong></div>
            </div>
          </div>

          <div class="rounded-xl p-3.5 bg-rose-950/20 border border-[#f23645]/40 space-y-2">
            <div class="flex items-center justify-between gap-2">
              <span class="font-black text-[#f23645]">BEARISH / PUT (PE) SCENARIO</span>
              <span class="text-[10px] font-bold px-2 py-0.5 rounded bg-[#f23645]/15 text-[#f23645]">${sellV.strike}</span>
            </div>
            <div class="text-[11px] font-bold text-white">${sellV.status}</div>
            <div class="grid grid-cols-4 gap-1.5 num-mono text-[11px] pt-1 border-t border-rose-500/20">
              <div><span class="text-slate-400 block font-sans text-[10px]">Sell Below</span><strong class="text-white">${fmtINR(sellV.trigger)}</strong></div>
              <div><span class="text-slate-400 block font-sans text-[10px]">Target 1</span><strong class="text-[#00c087]">${fmtINR(sellV.target_1)}</strong></div>
              <div><span class="text-slate-400 block font-sans text-[10px]">Target 2</span><strong class="text-[#00c087]">${fmtINR(sellV.target_2)}</strong></div>
              <div><span class="text-slate-400 block font-sans text-[10px]">Stop-Loss</span><strong class="text-[#f23645]">${fmtINR(sellV.stop_loss)}</strong></div>
            </div>
          </div>
        </div>
      </div>

      <div class="rounded-xl bg-[#090c12] border border-slate-800 p-3">
        <div class="flex flex-wrap items-center justify-between gap-2 mb-2 text-[11px] num-mono">
          <span class="font-bold text-slate-300">NSE:${s.ticker} • 15m Live Chart</span>
          <span id="xray-ohlc-hud" class="text-slate-400">Hover chart for OHLCV • Dashed lines = Target / Buy / VWAP / SL</span>
        </div>
        <div class="w-full overflow-hidden"><canvas id="xray-candle-canvas"></canvas></div>
      </div>

      <div class="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs num-mono">
        <div class="p-3 rounded-lg bg-[#0b0e14] border border-slate-800">
          <div class="text-slate-400 font-sans">Active Signal / Intraday</div>
          <div class="font-bold text-white mt-0.5 font-sans">${s.signal} (${s.intraday_plan?.action || "-"})</div>
          <div class="text-sky-300 text-[11px]">MIS: ${fmtINR(s.intraday_plan?.entry || s.buy_price)} → ${fmtINR(s.intraday_plan?.target || s.target_price)} (SL ${fmtINR(s.intraday_plan?.stop_loss || s.stop_loss)})</div>
        </div>
        <div class="p-3 rounded-lg bg-[#0b0e14] border border-slate-800">
          <div class="text-slate-400 font-sans">Multi-TF EMAs</div>
          <div class="text-white mt-0.5">15m: ${fmtINR(s.ema20)} | 1H: ${fmtINR(s.ema20_1h)}</div>
          <div class="text-sky-300">1D 50E: ${fmtINR(s.ema50_1d)} | 200E: ${fmtINR(s.ema200_1d)}</div>
        </div>
        <div class="p-3 rounded-lg bg-[#0b0e14] border border-slate-800">
          <div class="text-slate-400 font-sans">Pivot Levels</div>
          <div class="text-[#00c087] mt-0.5">R1: ${fmtINR(s.pivots.r1)} | R2: ${fmtINR(s.pivots.r2)}</div>
          <div class="text-[#f23645]">S1: ${fmtINR(s.pivots.s1)} | S2: ${fmtINR(s.pivots.s2)}</div>
        </div>
        <div class="p-3 rounded-lg bg-[#0b0e14] border border-slate-800">
          <div class="text-slate-400 font-sans">Candle Psychology</div>
          <div class="font-bold text-amber-300 mt-0.5 font-sans">${s.candle_15m.pattern}</div>
          <div class="text-slate-300 font-sans">Daily: ${s.candle_1d.pattern}</div>
        </div>
      </div>

      ${(s.institutional_edges || []).length ? `
        <div class="rounded-xl p-3 bg-purple-950/20 border border-purple-500/35 space-y-1.5">
          <div class="text-xs font-extrabold text-purple-300">Active Institutional Market Edge</div>
          ${(s.institutional_edges || []).map((e) => `<div class="text-xs text-slate-200"><strong>${e.badge}:</strong> ${e.reason}</div>`).join("")}
        </div>
      ` : ""}
      <div class="grid grid-cols-1 md:grid-cols-2 gap-2">${checksHtml}</div>
      ${fundHtml}
      ${warningsList ? `
        <div class="rounded-xl p-4 bg-rose-950/20 border border-rose-500/35 space-y-1.5">
          <h4 class="font-black text-rose-300 text-xs uppercase tracking-wider">Key Risks &amp; Warnings</h4>
          <ul class="space-y-1">${warningsList}</ul>
        </div>
      ` : ""}
      ${ocHtml}

      <div class="flex justify-end gap-2 pt-2">
        <button onclick="copyBrokerPlan('${s.symbol}')"
          class="px-4 py-2.5 rounded-xl bg-amber-400 hover:bg-amber-300 text-slate-950 font-black text-xs">
          Copy Broker Plan
        </button>
        <button onclick='closeXrayModal(); openTradeModal(${JSON.stringify({ ...s, candles: undefined }).replace(/'/g, "&#39;")})'
          class="px-5 py-2.5 rounded-xl bg-[#00c087] hover:bg-emerald-400 text-slate-950 font-black text-xs">
          Log &amp; Track Trade Live
        </button>
      </div>
    `;

    requestAnimationFrame(() => drawCandlestickChart("xray-candle-canvas", "xray-ohlc-hud", s));
  } catch (err) {
    appState.xrayStock = null;
    const pinBtn = document.getElementById("xray-pin-btn");
    if (pinBtn) pinBtn.classList.add("hidden");
    document.getElementById("xray-title").textContent = `Search Failed: ${symbol}`;
    document.getElementById("xray-subtitle").textContent = "Sahi NSE Ticker ya Company Name daal kar dubara search karein.";
    body.innerHTML = `<div class="py-10 text-center text-[#f23645] font-bold text-sm">${err?.message || "X-Ray load karne mein error aaya."}</div>`;
  }
}

function closeXrayModal() {
  document.getElementById("xray-modal").classList.add("hidden");
}

function renderPaperTab() {
  const p = appState.portfolio;
  if (!p) return;

  const cards = [
    { label: "Saved Invested (Live)", val: fmtINR(p.invested_open), cls: "text-white" },
    { label: "Open Trades", val: `${p.open_count}`, cls: "text-sky-300" },
    { label: "Closed Trades", val: `${p.closed_count}`, cls: "text-slate-200" },
    { label: "Live MTM P&L", val: fmtSignedINR(p.unrealized_pnl), cls: p.unrealized_pnl >= 0 ? "text-[#00c087]" : "text-[#f23645]" },
    { label: "Realized P&L", val: fmtSignedINR(p.realized_pnl), cls: p.realized_pnl >= 0 ? "text-[#00c087]" : "text-[#f23645]" },
    { label: "Win Rate", val: `${p.win_rate}%`, cls: "text-amber-300" },
  ];

  document.getElementById("paper-summary-cards").innerHTML = cards
    .map(
      (c) => `
      <div class="glass-card rounded-xl p-3.5">
        <div class="text-[11px] text-slate-400 font-semibold">${c.label}</div>
        <div class="text-base sm:text-lg font-black mt-1 num-mono ${c.cls}">${c.val}</div>
      </div>
    `
    )
    .join("");

  document.getElementById("paper-loss-guard-banner").classList.toggle("hidden", !p.loss_guard_triggered);

  const openTbody = document.getElementById("paper-open-tbody");
  if (!p.open_trades.length) {
    openTbody.innerHTML = `<tr><td colspan="8" class="py-8 text-center text-slate-400">Abhi koi saved trade nahi hai. Jo share aap apne broker mein lein, uspe "+ Track Trade" dabakar live monitor karein!</td></tr>`;
  } else {
    openTbody.innerHTML = p.open_trades
      .map((t) => {
        const pnlCls = t.unrealized_pnl >= 0 ? "text-[#00c087]" : "text-[#f23645]";
        return `
          <tr class="num-mono">
            <td class="py-3 px-3 font-sans"><div class="font-bold text-white">${t.ticker}</div><div class="text-[11px] text-slate-400">${t.strategy}</div></td>
            <td class="py-3 px-3 font-bold ${t.side.includes("PUT") ? "text-[#f23645]" : "text-[#00c087]"}">${t.side}</td>
            <td class="py-3 px-3 text-right font-bold text-white">${t.qty}</td>
            <td class="py-3 px-3 text-right text-slate-200">${fmtINR(t.entry_price)}</td>
            <td class="py-3 px-3 text-right font-bold text-white">${fmtINR(t.current_price)}</td>
            <td class="py-3 px-3 text-right text-xs"><div class="text-[#00c087]">T: ${fmtINR(t.target_price)}</div><div class="text-[#f23645]">SL: ${fmtINR(t.stop_loss)}</div></td>
            <td class="py-3 px-3 text-right font-black ${pnlCls}">${fmtSignedINR(t.unrealized_pnl)} (${t.pnl_pct >= 0 ? "+" : ""}${t.pnl_pct}%)</td>
            <td class="py-3 px-3 text-right font-sans"><button onclick="closePaperTrade(${t.id}, ${t.current_price})" class="px-3 py-1 rounded bg-[#f23645]/20 hover:bg-[#f23645] text-[#f23645] hover:text-white text-xs font-bold">Exit</button></td>
          </tr>
        `;
      })
      .join("");
  }

  const closedTbody = document.getElementById("paper-closed-tbody");
  if (!p.closed_trades.length) {
    closedTbody.innerHTML = `<tr><td colspan="8" class="py-6 text-center text-slate-500">Abhi tak koi executed trade nahi hai.</td></tr>`;
  } else {
    closedTbody.innerHTML = p.closed_trades
      .map((t) => `
        <tr class="num-mono">
          <td class="py-2.5 px-3 font-bold text-white font-sans">${t.ticker}</td>
          <td class="py-2.5 px-3 text-xs">${t.side}</td>
          <td class="py-2.5 px-3 text-right">${t.qty}</td>
          <td class="py-2.5 px-3 text-right">${fmtINR(t.entry_price)}</td>
          <td class="py-2.5 px-3 text-right">${fmtINR(t.exit_price)}</td>
          <td class="py-2.5 px-3 text-xs font-bold font-sans">${t.status}</td>
          <td class="py-2.5 px-3 text-right font-bold ${t.realized_pnl >= 0 ? "text-[#00c087]" : "text-[#f23645]"}">${fmtSignedINR(t.realized_pnl)}</td>
          <td class="py-2.5 px-3 text-xs text-slate-400">${t.closed_at || ""}</td>
        </tr>
      `)
      .join("");
  }
}

function renderAlerts() {
  const badge = document.getElementById("alert-unread-badge");
  if (appState.unreadCount > 0) {
    badge.textContent = appState.unreadCount;
    badge.classList.remove("hidden");
  } else {
    badge.classList.add("hidden");
  }

  const list = document.getElementById("alert-drawer-list");
  if (!appState.alerts.length) {
    list.innerHTML = `<div class="text-center py-10 text-slate-500 text-xs">Abhi koi 85%+ Signal alert log nahi hua hai.</div>`;
    return;
  }
  list.innerHTML = appState.alerts
    .map(
      (a) => `
      <div class="rounded-xl p-3.5 bg-[#111622] border ${a.is_read ? "border-slate-800" : "border-[#00c087]/50"} space-y-1">
        <div class="flex items-center justify-between text-xs num-mono">
          <span class="font-extrabold ${a.signal.includes("PUT") ? "text-[#f23645]" : "text-[#00c087]"}">${a.ticker} • ${a.score}% Match</span>
          <span class="text-[10px] text-slate-500">${a.created_at}</span>
        </div>
        <p class="text-xs text-slate-200">${a.message}</p>
      </div>
    `
    )
    .join("");
}

function toggleAlertDrawer() {
  const drawer = document.getElementById("alert-drawer");
  const opening = drawer.classList.contains("hidden");
  drawer.classList.toggle("hidden");
  if (opening && appState.unreadCount > 0) {
    fetch("/api/alerts/read", { method: "POST" }).then(() => {
      appState.unreadCount = 0;
      renderAlerts();
    });
  }
}

function openTradeModalBySymbol(symbol, presetQty = null) {
  const s =
    (appState.snapshot?.stocks || []).find((x) => x.symbol === symbol) ||
    (appState.pinnedList || []).find((x) => x.symbol === symbol) ||
    (appState.xrayStock && appState.xrayStock.symbol === symbol ? appState.xrayStock : null);
  if (s) openTradeModal(s, presetQty);
}

function openTradeModal(stock, presetQty = null) {
  appState.modalStock = stock;
  const isBear = stock.direction === "BEARISH";
  const banner = document.getElementById("modal-banner");
  banner.className = `px-5 py-3.5 ${isBear ? "bg-[#f23645] text-white" : "bg-[#00c087] text-slate-950"} flex items-center justify-between`;
  document.getElementById("modal-title").textContent = isBear ? `SELL / PUT ORDER: ${stock.ticker}` : `BUY ORDER: ${stock.ticker}`;
  document.getElementById("modal-stock").textContent = `${stock.ticker} • ${stock.name} (NSE)`;
  document.getElementById("modal-strategy").textContent = `${stock.signal} • ${stock.primary_strategy}`;
  document.getElementById("modal-price").textContent = fmtINR(stock.buy_price);
  document.getElementById("modal-target").textContent = fmtINR(stock.target_price);
  document.getElementById("modal-sl").textContent = fmtINR(stock.stop_loss);
  const defaultQty = presetQty || stock.recommended_qty || Math.max(1, Math.floor(10000 / Math.max(1, stock.buy_price)));
  document.getElementById("modal-qty").value = defaultQty;
  updateModalPreview();
  document.getElementById("trade-modal").classList.remove("hidden");
}

function closeTradeModal() {
  document.getElementById("trade-modal").classList.add("hidden");
  appState.modalStock = null;
}

function updateModalPreview() {
  const s = appState.modalStock;
  if (!s) return;
  const qty = Math.max(1, Number(document.getElementById("modal-qty").value || 1));
  document.getElementById("modal-capital").textContent = fmtINR(qty * s.buy_price);
  document.getElementById("modal-est-profit").textContent = "+" + fmtINR(qty * Math.abs(s.target_price - s.buy_price));
}

async function confirmPaperTrade() {
  const s = appState.modalStock;
  if (!s) return;
  const qty = Math.max(1, Number(document.getElementById("modal-qty").value || 1));
  const side = s.direction === "BEARISH" ? "PUT / SELL" : "BUY";

  const res = await fetch("/api/paper-trades/buy", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      symbol: s.symbol,
      ticker: s.ticker,
      name: s.name,
      side: side,
      qty: qty,
      entry_price: s.buy_price,
      target_price: s.target_price,
      stop_loss: s.stop_loss,
      strategy: s.primary_strategy,
      score: s.score,
      instrument_type: s.is_penny ? "PENNY" : "SHARE",
    }),
  });
  const data = await res.json();
  if (data.ok) {
    closeTradeModal();
    showToast(`Trade Logged Live: ${qty} ${s.ticker} @ ${fmtINR(s.buy_price)}`);
    fetchAllData(false);
    switchTab("tab-paper");
  } else {
    showToast(data.error || "Order failed", true);
  }
}

async function closePaperTrade(tradeId, livePrice) {
  const res = await fetch("/api/paper-trades/close", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ trade_id: tradeId, live_price: livePrice }),
  });
  const data = await res.json();
  if (data.ok) {
    showToast(`Position Closed! Realized P&L: ${fmtSignedINR(data.pnl)}`);
    fetchAllData(false);
  }
}

async function resetPaperWallet() {
  await fetch("/api/paper-trades/reset", { method: "POST" });
  showToast("Trade Tracker Log Reset");
  fetchAllData(false);
}

setInterval(() => {
  appState.countdown -= 1;
  if (appState.countdown <= 0) {
    appState.countdown = 5;
    fetchAllData(false);
  }
  const el = document.getElementById("refresh-countdown");
  if (el) el.textContent = appState.countdown;

  if (appState.snapshot?.session) {
    const nowStr = new Date().toLocaleString("en-IN", {
      day: "2-digit", month: "short", year: "numeric",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: true, timeZone: "Asia/Kolkata"
    });
    const hdr = document.getElementById("header-ist-time");
    if (hdr) hdr.textContent = `${nowStr} IST • ${appState.snapshot.session.hindi_status}`;
    const clk = document.getElementById("loop-banner-clock");
    if (clk) {
      clk.textContent = new Date().toLocaleTimeString("en-IN", {
        hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: true, timeZone: "Asia/Kolkata"
      }) + " IST";
    }
  }
}, 1000);

window.addEventListener("DOMContentLoaded", () => {
  init3DBackgroundCanvas();
  fetchAllData(false).then(() => {
    const params = new URLSearchParams(window.location.search);
    const reqStock = (params.get("stock") || "").trim();
    if (reqStock) {
      openXrayModal(reqStock.endsWith(".NS") ? reqStock : `${reqStock}.NS`);
    }
  });
});
