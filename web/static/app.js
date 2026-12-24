const FURN_SVG = {
  bed: `<svg viewBox="0 0 80 56"><rect x="8" y="24" width="64" height="22" rx="8" fill="#8eb7e6"/><rect x="12" y="14" width="24" height="16" rx="6" fill="#f4f6fb"/><rect x="8" y="42" width="8" height="8" rx="2" fill="#d7b08a"/><rect x="64" y="42" width="8" height="8" rx="2" fill="#d7b08a"/></svg>`,
  sofa: `<svg viewBox="0 0 80 56"><rect x="10" y="22" width="60" height="22" rx="10" fill="#ef8ea0"/><rect x="10" y="14" width="60" height="16" rx="8" fill="#e2768c"/><rect x="8" y="28" width="10" height="18" rx="4" fill="#ef8ea0"/><rect x="62" y="28" width="10" height="18" rx="4" fill="#ef8ea0"/></svg>`,
  table: `<svg viewBox="0 0 80 56"><ellipse cx="40" cy="24" rx="26" ry="10" fill="#c49262"/><rect x="36" y="24" width="8" height="20" rx="2" fill="#a87448"/></svg>`,
  plant: `<svg viewBox="0 0 80 56"><rect x="32" y="34" width="16" height="14" rx="3" fill="#c9845a"/><ellipse cx="40" cy="24" rx="18" ry="16" fill="#6fbf7d"/><ellipse cx="30" cy="28" rx="10" ry="10" fill="#8fd19a"/></svg>`,
  pc: `<svg viewBox="0 0 80 56"><rect x="16" y="10" width="48" height="30" rx="4" fill="#4d5568"/><rect x="20" y="14" width="40" height="22" rx="2" fill="#7fe0c3"/><rect x="34" y="40" width="12" height="8" fill="#6b7280"/></svg>`,
  tank: `<svg viewBox="0 0 80 56"><rect x="14" y="12" width="52" height="34" rx="8" fill="#7ec8de"/><circle cx="34" cy="30" r="6" fill="#f0b45a"/><circle cx="50" cy="26" r="3" fill="#fff" opacity=".7"/></svg>`,
  tv: `<svg viewBox="0 0 80 56"><rect x="10" y="10" width="60" height="34" rx="6" fill="#3b3f4d"/><rect x="16" y="16" width="48" height="22" rx="3" fill="#6aa7e8"/><rect x="34" y="44" width="12" height="6" fill="#6b7280"/></svg>`,
  rug: `<svg viewBox="0 0 80 56"><ellipse cx="40" cy="30" rx="30" ry="14" fill="#e38aa4"/><ellipse cx="40" cy="30" rx="18" ry="8" fill="#f4c2d2"/></svg>`,
  lamp: `<svg viewBox="0 0 80 56"><polygon points="26,22 54,22 48,8 32,8" fill="#f0c96a"/><rect x="38" y="22" width="4" height="24" fill="#b08968"/><ellipse cx="40" cy="48" rx="10" ry="3" fill="#d7b08a"/></svg>`,
  shelf: `<svg viewBox="0 0 80 56"><rect x="18" y="8" width="44" height="40" rx="4" fill="#c49262"/><rect x="18" y="20" width="44" height="3" fill="#8d623c"/><rect x="18" y="34" width="44" height="3" fill="#8d623c"/></svg>`,
  moonbed: `<svg viewBox="0 0 80 56"><rect x="8" y="24" width="64" height="22" rx="8" fill="#7f93d6"/><rect x="12" y="14" width="24" height="16" rx="6" fill="#eef1ff"/><circle cx="58" cy="16" r="7" fill="#f4f7ff"/></svg>`,
  starlamp: `<svg viewBox="0 0 80 56"><polygon points="26,22 54,22 48,8 32,8" fill="#f0d56a"/><rect x="38" y="22" width="4" height="24" fill="#b08968"/><circle cx="40" cy="10" r="4" fill="#fff4b0"/></svg>`,
  nighttree: `<svg viewBox="0 0 80 56"><rect x="36" y="32" width="8" height="16" rx="2" fill="#8a5a3a"/><ellipse cx="40" cy="24" rx="20" ry="16" fill="#e89ab4"/></svg>`,
  canopy: `<svg viewBox="0 0 80 56"><polygon points="10,22 40,6 70,22" fill="#d8c4ee"/><rect x="12" y="24" width="56" height="20" rx="8" fill="#c4a4de"/><rect x="16" y="16" width="22" height="14" rx="6" fill="#f4f0fb"/><rect x="12" y="22" width="4" height="24" fill="#e8d8b0"/><rect x="64" y="22" width="4" height="24" fill="#e8d8b0"/></svg>`,
  loveseat: `<svg viewBox="0 0 80 56"><rect x="16" y="22" width="48" height="20" rx="10" fill="#f0a0b4"/><rect x="16" y="14" width="48" height="14" rx="8" fill="#e4889e"/></svg>`,
  velvet: `<svg viewBox="0 0 80 56"><rect x="10" y="22" width="60" height="22" rx="10" fill="#8a3058"/><rect x="10" y="12" width="60" height="16" rx="8" fill="#6e2446"/><rect x="8" y="28" width="10" height="18" rx="4" fill="#8a3058"/><rect x="62" y="28" width="10" height="18" rx="4" fill="#8a3058"/></svg>`,
  desk: `<svg viewBox="0 0 80 56"><rect x="12" y="20" width="56" height="8" rx="2" fill="#b07a4c"/><rect x="16" y="28" width="6" height="18" fill="#8a5a38"/><rect x="58" y="28" width="6" height="18" fill="#8a5a38"/></svg>`,
  dining: `<svg viewBox="0 0 80 56"><ellipse cx="40" cy="22" rx="30" ry="10" fill="#b88858"/><rect x="18" y="24" width="6" height="20" fill="#8a5a38"/><rect x="56" y="24" width="6" height="20" fill="#8a5a38"/></svg>`,
  marbletable: `<svg viewBox="0 0 80 56"><ellipse cx="40" cy="22" rx="28" ry="10" fill="#e4e4ea"/><ellipse cx="40" cy="22" rx="18" ry="6" fill="#f4f4f8"/><rect x="36" y="24" width="8" height="20" rx="2" fill="#c8c8d0"/></svg>`,
  stool: `<svg viewBox="0 0 80 56"><ellipse cx="40" cy="20" rx="14" ry="7" fill="#c49262"/><rect x="37" y="24" width="6" height="20" fill="#8a5a38"/></svg>`,
  bookshelf: `<svg viewBox="0 0 80 56"><rect x="18" y="6" width="44" height="44" rx="3" fill="#a87448"/><rect x="22" y="10" width="8" height="12" fill="#e38aa4"/><rect x="32" y="10" width="8" height="12" fill="#8eb7e6"/><rect x="42" y="10" width="8" height="12" fill="#f0c96a"/><rect x="18" y="24" width="44" height="3" fill="#8d623c"/><rect x="18" y="38" width="44" height="3" fill="#8d623c"/></svg>`,
  wardrobe: `<svg viewBox="0 0 80 56"><rect x="20" y="6" width="40" height="44" rx="3" fill="#c49262"/><rect x="38" y="8" width="3" height="40" fill="#8d623c"/><circle cx="34" cy="28" r="2" fill="#f0d56a"/><circle cx="46" cy="28" r="2" fill="#f0d56a"/></svg>`,
  goldcabinet: `<svg viewBox="0 0 80 56"><rect x="16" y="8" width="48" height="40" rx="4" fill="#d4b05a"/><rect x="16" y="26" width="48" height="3" fill="#b08938"/><rect x="38" y="8" width="3" height="40" fill="#b08938"/></svg>`,
  vase: `<svg viewBox="0 0 80 56"><ellipse cx="40" cy="18" rx="8" ry="6" fill="#e38aa4"/><path d="M32 24 C32 40 48 40 48 24 Z" fill="#f0c2d0"/><rect x="36" y="40" width="8" height="6" fill="#d7b08a"/></svg>`,
  cushion: `<svg viewBox="0 0 80 56"><ellipse cx="40" cy="30" rx="22" ry="12" fill="#f0a8be"/></svg>`,
  clock: `<svg viewBox="0 0 80 56"><circle cx="40" cy="28" r="16" fill="#f0d8a0" stroke="#8a6a38" stroke-width="3"/><line x1="40" y1="28" x2="40" y2="18" stroke="#5a4630" stroke-width="2"/><line x1="40" y1="28" x2="48" y2="32" stroke="#5a4630" stroke-width="2"/></svg>`,
  painting: `<svg viewBox="0 0 80 56"><rect x="16" y="8" width="48" height="36" rx="2" fill="#8a5a38"/><rect x="22" y="14" width="36" height="24" fill="#7aa4d4"/><circle cx="48" cy="22" r="4" fill="#f0d56a"/></svg>`,
  mirror: `<svg viewBox="0 0 80 56"><ellipse cx="40" cy="26" rx="16" ry="20" fill="#d8e8f0" stroke="#d4b06a" stroke-width="3"/></svg>`,
  candle: `<svg viewBox="0 0 80 56"><rect x="34" y="22" width="12" height="22" rx="2" fill="#f4ead0"/><ellipse cx="40" cy="16" rx="5" ry="8" fill="#f0c96a"/></svg>`,
  floorlamp: `<svg viewBox="0 0 80 56"><polygon points="24,18 56,18 50,6 30,6" fill="#e8c46a"/><rect x="38" y="18" width="4" height="30" fill="#b08968"/><ellipse cx="40" cy="50" rx="12" ry="3" fill="#d7b08a"/></svg>`,
  chandelier: `<svg viewBox="0 0 80 56"><line x1="40" y1="4" x2="40" y2="16" stroke="#e0c878" stroke-width="3"/><ellipse cx="40" cy="22" rx="20" ry="8" fill="none" stroke="#e0c878" stroke-width="3"/><circle cx="24" cy="28" r="4" fill="#fff0b0"/><circle cx="40" cy="30" r="4" fill="#fff0b0"/><circle cx="56" cy="28" r="4" fill="#fff0b0"/></svg>`,
  speaker: `<svg viewBox="0 0 80 56"><rect x="26" y="8" width="28" height="40" rx="4" fill="#4d5568"/><circle cx="40" cy="28" r="8" fill="#2a2e38"/></svg>`,
  fireplace: `<svg viewBox="0 0 80 56"><rect x="14" y="10" width="52" height="38" rx="3" fill="#8a5840"/><rect x="24" y="24" width="32" height="20" fill="#2a1c18"/><polygon points="32,42 40,26 48,42" fill="#f09040"/></svg>`,
  piano: `<svg viewBox="0 0 80 56"><polygon points="10,24 62,16 70,34 16,42" fill="#2a2a30"/><rect x="20" y="30" width="40" height="6" fill="#f0f0f4"/><rect x="16" y="40" width="4" height="10" fill="#1a1a1e"/><rect x="60" y="36" width="4" height="10" fill="#1a1a1e"/></svg>`,
  petbed: `<svg viewBox="0 0 80 56"><ellipse cx="40" cy="32" rx="24" ry="12" fill="#c4a07a"/><ellipse cx="40" cy="30" rx="16" ry="8" fill="#e8d0b0"/></svg>`,
  crystal: `<svg viewBox="0 0 80 56"><rect x="32" y="36" width="16" height="12" rx="2" fill="#c8d8e0"/><polygon points="40,6 54,28 26,28" fill="#b8e4f0"/><polygon points="40,14 48,30 32,30" fill="#e8f8fc"/></svg>`,
};

const KIND_SVG = {
  bed: "bed", sofa: "sofa", table: "table", stool: "stool", shelf: "shelf", plant: "plant",
  cushion: "cushion", clock: "clock", painting: "painting", mirror: "mirror", rug: "rug",
  candle: "candle", lamp: "lamp", chandelier: "chandelier", screen: "pc", speaker: "speaker",
  tank: "tank", fireplace: "fireplace", piano: "piano",
};

function furnitureSvg(id) {
  if (FURN_SVG[id]) return FURN_SVG[id];
  const kind = state.boot?.items?.[id]?.kind;
  return FURN_SVG[KIND_SVG[kind] || "plant"] || "";
}

const ACCESSORY_SVG = {
  ribbon: `<svg viewBox="0 0 80 56"><ellipse cx="28" cy="24" rx="12" ry="8" fill="#ec7096"/><ellipse cx="52" cy="24" rx="12" ry="8" fill="#ec7096"/><rect x="36" y="20" width="8" height="8" rx="2" fill="#c44876"/><rect x="37" y="28" width="6" height="16" fill="#ec7096"/></svg>`,
  flower: `<svg viewBox="0 0 80 56"><circle cx="40" cy="18" r="7" fill="#ffa8c4"/><circle cx="30" cy="26" r="7" fill="#ffa8c4"/><circle cx="50" cy="26" r="7" fill="#ffa8c4"/><circle cx="40" cy="26" r="5" fill="#ffdc60"/><rect x="38" y="32" width="4" height="12" fill="#5ca860"/></svg>`,
  glasses: `<svg viewBox="0 0 80 56"><rect x="12" y="18" width="22" height="18" rx="4" fill="#2a2434"/><rect x="46" y="18" width="22" height="18" rx="4" fill="#2a2434"/><rect x="16" y="22" width="14" height="10" fill="#b0d6e8"/><rect x="50" y="22" width="14" height="10" fill="#b0d6e8"/><rect x="34" y="25" width="12" height="4" fill="#2a2434"/></svg>`,
  monocle: `<svg viewBox="0 0 80 56"><circle cx="40" cy="24" r="14" fill="#dcb848"/><circle cx="40" cy="24" r="9" fill="#c4e2f0"/><rect x="50" y="34" width="4" height="14" fill="#dcb848"/></svg>`,
  bell: `<svg viewBox="0 0 80 56"><rect x="28" y="16" width="24" height="8" rx="3" fill="#c44848"/><circle cx="40" cy="32" r="10" fill="#ecc440"/><rect x="38" y="38" width="4" height="4" fill="#b08424"/></svg>`,
  bowtie: `<svg viewBox="0 0 80 56"><polygon points="16,18 36,28 16,38" fill="#384e8c"/><polygon points="64,18 44,28 64,38" fill="#384e8c"/><rect x="34" y="22" width="12" height="12" rx="2" fill="#243260"/></svg>`,
  brooch: `<svg viewBox="0 0 80 56"><polygon points="40,10 46,24 62,24 50,34 54,48 40,40 26,48 30,34 18,24 34,24" fill="#f0d050"/></svg>`,
  cape: `<svg viewBox="0 0 80 56"><path d="M18 16 H62 L70 46 H10 Z" fill="#6c348a"/><rect x="18" y="16" width="44" height="5" fill="#e4be4e"/><circle cx="40" cy="24" r="4" fill="#e4be4e"/></svg>`,
  crown: `<svg viewBox="0 0 80 56"><polygon points="14,36 14,20 26,30 40,12 54,30 66,20 66,36" fill="#e8c448"/><rect x="14" y="36" width="52" height="8" fill="#b88c28"/><circle cx="40" cy="28" r="3" fill="#78c4ff"/></svg>`,
  tiara: `<svg viewBox="0 0 80 56"><path d="M16 34 Q40 18 64 34" fill="none" stroke="#dce4f5" stroke-width="4"/><circle cx="40" cy="20" r="7" fill="#f4ecb4"/><circle cx="40" cy="20" r="3" fill="#a8d6ff"/></svg>`,
};

function accessorySvg(id) {
  return ACCESSORY_SVG[id] || ACCESSORY_SVG.ribbon;
}

const state = {
  page: "home",
  boot: null,
  room: null,
  visit: null,
  pair: null,
  community: [],
  draft: [],
  shopCat: "all",
  visitQuery: "",
  petShop: false,
};

const app = document.getElementById("app");
const dock = document.getElementById("dock");
const banner = document.getElementById("banner");
const userbox = document.getElementById("userbox");
const toastEl = document.getElementById("toast");

function syncDockSpace() {
  const space = dock.hidden ? 24 : Math.ceil(dock.getBoundingClientRect().height + 28);
  document.documentElement.style.setProperty("--dock-space", `${space}px`);
}

function toast(message) {
  toastEl.hidden = false;
  toastEl.textContent = message;
  clearTimeout(toastEl._t);
  toastEl._t = setTimeout(() => { toastEl.hidden = true; }, 2200);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    ...options,
  });
  const data = await res.json().catch(() => ({ ok: false, error: "読み込みに失敗しました。" }));
  if (!res.ok && !data.error) data.error = "うまくいきませんでした。";
  return data;
}

function furnitureNode(item, editable) {
  const el = document.createElement("div");
  el.className = "furn";
  el.style.left = `${item.x}%`;
  el.style.top = `${item.y}%`;
  el.dataset.slot = item.slot || "";
  el.dataset.item = item.item_id;
  el.innerHTML = `${furnitureSvg(item.item_id)}<span>${state.boot.items[item.item_id]?.name || item.item_id}</span>`;
  if (editable) enableDrag(el);
  return el;
}

function enableDrag(el) {
  let dragging = false;
  const stage = () => el.parentElement;
  const move = (event) => {
    if (!dragging) return;
    const box = stage().getBoundingClientRect();
    const point = event.touches ? event.touches[0] : event;
    const x = ((point.clientX - box.left) / box.width) * 100;
    const y = ((point.clientY - box.top) / box.height) * 100;
    el.style.left = `${Math.min(92, Math.max(8, x))}%`;
    el.style.top = `${Math.min(90, Math.max(28, y))}%`;
  };
  const stop = () => {
    if (!dragging) return;
    dragging = false;
    const slot = el.dataset.slot;
    const found = state.draft.find((item) => item.slot === slot && item.item_id === el.dataset.item);
    if (found) {
      found.x = parseFloat(el.style.left);
      found.y = parseFloat(el.style.top);
    }
  };
  el.addEventListener("pointerdown", (event) => {
    dragging = true;
    el.setPointerCapture(event.pointerId);
  });
  el.addEventListener("pointermove", move);
  el.addEventListener("pointerup", stop);
  el.addEventListener("dblclick", () => {
    const slot = el.dataset.slot;
    const found = state.draft.find((row) => row.slot === slot);
    if (!found) return;
    state.draft = state.draft.filter((row) => row.slot !== slot);
    state.room.inventory[found.item_id] = (state.room.inventory[found.item_id] || 0) + 1;
    renderEditorKeepDraft();
  });
}

function renderRoomStage(room, editable) {
  const wrap = document.createElement("div");
  wrap.className = "room-shell";
  wrap.innerHTML = `<div class="room-head"><strong>${room.name}</strong><span>${room.wallpaper_name || ""} / ${room.floor_name || room.theme_name || ""}</span></div>`;
  const stage = document.createElement("div");
  stage.className = `room-stage wall-${room.wallpaper || "cream"} floor-${room.floor || "wood"}`;
  const items = editable ? state.draft : (room.placed || []);
  items.forEach((item) => stage.appendChild(furnitureNode(item, editable)));
  if (room.pet) {
    const pet = document.createElement("img");
    pet.className = "pet-on-room";
    pet.src = room.pet.image;
    pet.alt = room.pet.name;
    stage.appendChild(pet);
  }
  wrap.appendChild(stage);
  if (editable) {
    const help = document.createElement("p");
    help.className = "help";
    help.textContent = "家具をドラッグして置けます。しまうときは家具をダブルクリックします。";
    wrap.appendChild(help);
  }
  return wrap;
}

function renderLogin() {
  app.innerHTML = `
    <section class="hero">
      <h2>おかえりなさい</h2>
      <p>月明かりの下で、自分の部屋を飾れます。サーバーの人は、パネルのリンクから入れます。コインはVC接続で貯まります。</p>
      <div class="actions">
        ${state.boot.preview ? '<button class="btn secondary" id="previewBtn">プレビューで見る</button>' : ""}
      </div>
      <p class="help">パスワードは不要です。Discordのパネルで「ログインする」を押すと、自分の部屋に入れるボタンが出ます。</p>
    </section>`;
  const preview = document.getElementById("previewBtn");
  if (preview) {
    preview.onclick = async () => {
      await api("/auth/preview", { method: "POST", body: "{}" });
      await load();
    };
  }
}

function renderHome() {
  const room = state.room;
  app.innerHTML = "";
  const hero = document.createElement("section");
  hero.className = "hero";
  hero.innerHTML = `<h2>${room.name}</h2><p>夜のサーバーで、パネルでもホームページでも同じ部屋を飾れます。</p>`;
  app.appendChild(hero);
  const stats = document.createElement("div");
  stats.className = "stats";
  stats.innerHTML = `
    <div class="stat"><b>${room.visits}</b><span>訪問</span></div>
    <div class="stat"><b>${room.likes}</b><span>いいね</span></div>
    <div class="stat"><b>${room.coins}</b><span>コイン</span></div>`;
  app.appendChild(stats);
  app.appendChild(renderRoomStage(room, false));
}

function renderShop() {
  app.innerHTML = `<section class="hero"><h2>家具ショップ</h2><p>所持コイン ${state.room.coins} 。VCにいると1分ごとに ${state.boot.coins_per_minute} コイン増えます。安い家具から高級家具まであります。</p></section>`;
  const cats = document.createElement("div");
  cats.className = "chips";
  const catEntries = [["all", "すべて"], ...Object.entries(state.boot.categories || {}), ["petacc", "ペット装飾"]];
  if (state.shopCat === "petacc") {
    renderAccessoryShop();
    return;
  }
  cats.innerHTML = catEntries.map(([id, label]) => `<button class="chip ${state.shopCat===id?"active":""}" data-cat="${id}">${label}</button>`).join("");
  cats.querySelectorAll("button").forEach((btn) => {
    btn.onclick = () => { state.shopCat = btn.dataset.cat; renderShop(); };
  });
  app.appendChild(cats);
  const grid = document.createElement("div");
  grid.className = "grid";
  Object.entries(state.boot.shop_items || state.boot.items).forEach(([id, item]) => {
    if (state.shopCat !== "all" && item.category !== state.shopCat) return;
    const card = document.createElement("article");
    card.className = "card";
    card.innerHTML = `${furnitureSvg(id)}<div class="rarity">${item.rarity}</div><h3>${item.name}</h3><p>${item.price} コイン</p>`;
    const btn = document.createElement("button");
    btn.className = "btn";
    btn.textContent = "購入";
    btn.onclick = async () => {
      const data = await api("/api/buy", { method: "POST", body: JSON.stringify({ item_id: id }) });
      toast(data.message || data.error);
      if (data.room) { state.room = data.room; render(); }
    };
    card.appendChild(btn);
    grid.appendChild(card);
  });
  app.appendChild(grid);
}

function renderAccessoryShop() {
  app.innerHTML = `<section class="hero"><h2>ペット装飾ショップ</h2><p>所持コイン ${state.room.coins} 。ペットの装飾品は家具より少し高めです。買ったあとはペット画面でつけられます。</p></section>`;
  const cats = document.createElement("div");
  cats.className = "chips";
  const catEntries = [["all", "すべて"], ...Object.entries(state.boot.categories || {}), ["petacc", "ペット装飾"]];
  cats.innerHTML = catEntries.map(([id, label]) => `<button class="chip ${state.shopCat===id?"active":""}" data-cat="${id}">${label}</button>`).join("");
  cats.querySelectorAll("button").forEach((btn) => {
    btn.onclick = () => { state.shopCat = btn.dataset.cat; renderShop(); };
  });
  app.appendChild(cats);
  if (!state.room.pet_owned) {
    const empty = document.createElement("article");
    empty.className = "card";
    empty.innerHTML = `<h3>先にペットを迎えてください</h3><p>Discordのペットパネルから迎えられます。</p>`;
    app.appendChild(empty);
    return;
  }
  const owned = state.room.accessories || {};
  const grid = document.createElement("div");
  grid.className = "grid";
  Object.entries(state.boot.accessories || {}).forEach(([id, item]) => {
    const card = document.createElement("article");
    card.className = "card";
    const slot = state.boot.accessory_slots?.[item.slot] || item.slot;
    card.innerHTML = `${accessorySvg(id)}<div class="rarity">${item.rarity}</div><h3>${item.name}</h3><p>${item.price} コイン / ${slot}</p>`;
    const btn = document.createElement("button");
    btn.className = "btn";
    btn.textContent = owned[id] ? "所持済み" : "購入";
    btn.disabled = Boolean(owned[id]);
    btn.onclick = async () => {
      const data = await api("/api/pet/accessory/buy", { method: "POST", body: JSON.stringify({ item_id: id }) });
      toast(data.message || data.error);
      if (data.room) { state.room = data.room; render(); }
    };
    card.appendChild(btn);
    grid.appendChild(card);
  });
  app.appendChild(grid);
}

function renderGacha() {
  app.innerHTML = `<section class="hero"><h2>家具ガチャ</h2><p>所持コイン ${state.room.coins} 。1回 ${state.boot.gacha_cost} コイン、10回 ${state.boot.gacha_cost_10} コインです。SSRはガチャだけで手に入ります。</p>
    <div class="actions"><button class="btn" id="gacha1">1回まわす</button><button class="btn secondary" id="gacha10">10回まわす</button></div>
    <p class="help">N 70%　R 22%　SR 7%　SSR 1%</p></section>`;
  const pull = async (count) => {
    const data = await api("/api/gacha", { method: "POST", body: JSON.stringify({ count }) });
    toast(data.message || data.error);
    if (data.room) { state.room = data.room; renderGacha(); }
  };
  document.getElementById("gacha1").onclick = () => pull(1);
  document.getElementById("gacha10").onclick = () => pull(10);
}

function renderInventory() {
  const bag = state.room.inventory || {};
  app.innerHTML = `<section class="hero"><h2>もちもの</h2><p>持っている家具をマイルームへ置けます。</p></section>`;
  const grid = document.createElement("div");
  grid.className = "grid";
  const entries = Object.entries(bag);
  if (!entries.length) {
    grid.innerHTML = `<article class="card"><h3>からっぽ</h3><p>ショップで家具を買えます。</p></article>`;
  }
  entries.forEach(([id, qty]) => {
    const card = document.createElement("article");
    card.className = "card";
    card.innerHTML = `${furnitureSvg(id)}<h3>${state.boot.items[id]?.name || id}</h3><p>${qty} こ</p>`;
    grid.appendChild(card);
  });
  Object.entries(state.room.accessories || {}).forEach(([id, qty]) => {
    if (qty <= 0) return;
    const card = document.createElement("article");
    card.className = "card";
    card.innerHTML = `${accessorySvg(id)}<h3>${state.boot.accessories?.[id]?.name || id}</h3><p>ペットの装飾品</p>`;
    grid.appendChild(card);
  });
  app.appendChild(grid);
}

function renderEditor(keepDraft = false) {
  if (!keepDraft) {
    state.draft = (state.room.placed || []).map((item) => ({ ...item }));
  }
  app.innerHTML = "";
  const hero = document.createElement("section");
  hero.className = "hero";
  hero.innerHTML = `<h2>模様替え</h2><p>置ける家具は ${state.room.slot_limit} 個までです。レイアウトを選ぶと、持っている家具で並べ替えます。</p>`;
  app.appendChild(hero);
  const looks = document.createElement("div");
  looks.className = "looks";
  looks.innerHTML = `
    <label>壁紙<select id="wallSelect">${Object.entries(state.boot.wallpapers || {}).map(([k,v]) => `<option value="${k}" ${k===state.room.wallpaper?"selected":""}>${v.name}${v.luxury?"（高級）":""}</option>`).join("")}</select></label>
    <label>床<select id="floorSelect">${Object.entries(state.boot.floors || {}).map(([k,v]) => `<option value="${k}" ${k===state.room.floor?"selected":""}>${v.name}${v.luxury?"（高級）":""}</option>`).join("")}</select></label>
    <button class="btn secondary" id="saveLook">内装を保存</button>`;
  app.appendChild(looks);
  const presets = document.createElement("div");
  presets.className = "chips";
  presets.innerHTML = Object.entries(state.boot.layouts || {}).map(([id, info]) => `<button class="chip" data-layout="${id}">${info.name}</button>`).join("");
  app.appendChild(presets);
  app.appendChild(renderRoomStage(state.room, true));
  const tray = document.createElement("div");
  tray.className = "tray";
  Object.entries(state.room.inventory || {}).forEach(([id, qty]) => {
    if (qty <= 0) return;
    const btn = document.createElement("button");
    btn.innerHTML = `${furnitureSvg(id)}<div>${state.boot.items[id]?.name || id}</div>`;
    btn.onclick = () => {
      if (state.draft.length >= state.room.slot_limit) {
        toast("いま置ける家具はいっぱいです。");
        return;
      }
      const n = state.draft.length;
      state.draft.push({
        slot: `draft-${Date.now()}`,
        item_id: id,
        x: 32 + (n % 3) * 18,
        y: 60 + Math.floor(n / 3) * 12,
      });
      state.room.inventory[id] -= 1;
      renderEditor(true);
    };
    tray.appendChild(btn);
  });
  app.appendChild(tray);
  const save = document.createElement("button");
  save.className = "btn";
  save.textContent = "この配置で保存";
  save.onclick = async () => {
    const data = await api("/api/layout", { method: "POST", body: JSON.stringify({ items: state.draft }) });
    toast(data.message || data.error);
    if (data.room) { state.room = data.room; render(); }
  };
  app.appendChild(save);
  document.getElementById("saveLook").onclick = async () => {
    const data = await api("/api/look", { method: "POST", body: JSON.stringify({
      wallpaper: document.getElementById("wallSelect").value,
      floor: document.getElementById("floorSelect").value,
    }) });
    toast(data.ok ? "内装を変えました。" : data.error);
    if (data.room) { state.room = data.room; renderEditor(true); }
  };
  presets.querySelectorAll("button").forEach((btn) => {
    btn.onclick = async () => {
      const data = await api("/api/preset", { method: "POST", body: JSON.stringify({ layout: btn.dataset.layout }) });
      toast(data.message || data.error);
      if (data.room) { state.room = data.room; renderEditor(false); }
    };
  });
}

function renderEditorKeepDraft() {
  renderEditor(true);
}

function renderPet() {
  const pet = state.room.pet_owned;
  app.innerHTML = `<section class="hero"><h2>ペット</h2><p>${pet ? `${pet.name} / Lv.${pet.level} ${pet.form}` : "まだペットがいません。Discordのペットパネルから迎えられます。"}</p></section>`;
  if (!pet) return;
  const card = document.createElement("article");
  card.className = "card pet-card";
  const worn = (pet.equipped || []).map((id) => state.boot.accessories?.[id]?.name || id);
  card.innerHTML = `<img class="pet-preview" src="${pet.image}" alt="${pet.name}"><h3>${pet.name}</h3><p>${pet.species_name}</p><p>かざり: ${worn.length ? worn.join("、") : "なし"}</p>`;
  const btn = document.createElement("button");
  btn.className = "btn";
  btn.textContent = state.room.pet_placed ? "部屋から戻す" : "部屋に置く";
  btn.onclick = async () => {
    const data = await api("/api/pet", { method: "POST", body: JSON.stringify({ placed: !state.room.pet_placed }) });
    toast(data.error || "ペットの配置を変えました。");
    if (data.room) { state.room = data.room; render(); }
  };
  card.appendChild(btn);
  app.appendChild(card);

  const shopHead = document.createElement("section");
  shopHead.className = "hero";
  shopHead.innerHTML = `<h2>装飾ショップ</h2><p>所持コイン ${state.room.coins} 。同じ場所には1つだけつけられます。</p>`;
  app.appendChild(shopHead);
  const owned = state.room.accessories || {};
  const grid = document.createElement("div");
  grid.className = "grid";
  Object.entries(state.boot.accessories || {}).forEach(([id, item]) => {
    const itemCard = document.createElement("article");
    itemCard.className = "card";
    const slot = state.boot.accessory_slots?.[item.slot] || item.slot;
    const wearing = (pet.equipped || []).includes(id);
    itemCard.innerHTML = `${accessorySvg(id)}<div class="rarity">${item.rarity}</div><h3>${item.name}</h3><p>${owned[id] ? (wearing ? "つけています" : "持っています") : `${item.price} コイン`} / ${slot}</p>`;
    const action = document.createElement("button");
    action.className = "btn";
    if (!owned[id]) {
      action.textContent = "購入";
      action.onclick = async () => {
        const data = await api("/api/pet/accessory/buy", { method: "POST", body: JSON.stringify({ item_id: id }) });
        toast(data.message || data.error);
        if (data.room) { state.room = data.room; render(); }
      };
    } else {
      action.textContent = wearing ? "外す" : "つける";
      action.onclick = async () => {
        const data = await api("/api/pet/accessory/equip", { method: "POST", body: JSON.stringify({ item_id: id }) });
        toast(data.message || data.error);
        if (data.room) { state.room = data.room; render(); }
      };
    }
    itemCard.appendChild(action);
    grid.appendChild(itemCard);
  });
  app.appendChild(grid);
}

function renderCommunity() {
  app.innerHTML = `<section class="hero"><h2>おさんぽ</h2><p>部屋の名前で探して、指定した人の部屋に遊びに行けます。</p>
    <input class="field" id="visitSearch" maxlength="20" placeholder="部屋の名前で探す" value="${state.visitQuery || ""}"></section>`;
  const grid = document.createElement("div");
  grid.className = "grid";
  const query = (state.visitQuery || "").trim();
  const rooms = state.community.filter((room) => !query || String(room.name).includes(query));
  if (!rooms.length) {
    grid.innerHTML = `<article class="card"><h3>まだ訪問できる部屋がありません</h3></article>`;
  }
  rooms.forEach((room) => {
    const card = document.createElement("article");
    card.className = "card";
    card.innerHTML = `<h3>${room.name}</h3><p>Lv.${room.level} / いいね ${room.likes}</p>`;
    const btn = document.createElement("button");
    btn.className = "btn secondary";
    btn.textContent = "遊びに行く";
    btn.onclick = async () => {
      const data = await api(`/api/visit/${room.user_id}`);
      if (!data.ok) { toast(data.error); return; }
      state.visit = data.room;
      state.page = "visit";
      render();
    };
    card.appendChild(btn);
    grid.appendChild(card);
  });
  app.appendChild(grid);
  document.getElementById("visitSearch").oninput = (event) => {
    state.visitQuery = event.target.value;
    renderCommunity();
    const field = document.getElementById("visitSearch");
    if (field) {
      field.focus();
      field.setSelectionRange(field.value.length, field.value.length);
    }
  };
}

function renderVisit() {
  const room = state.visit;
  app.innerHTML = "";
  app.appendChild(renderRoomStage(room, false));
  const box = document.createElement("section");
  box.className = "hero";
  box.innerHTML = `<div class="actions"><button class="btn" id="likeBtn">いいね</button></div>
    <div class="stack" style="margin-top:12px"><textarea id="commentBody" rows="2" maxlength="80" placeholder="コメントを書く"></textarea><button class="btn secondary" id="commentBtn">コメントする</button></div>
    <div class="stack" style="margin-top:12px"><label>家具をプレゼント<select id="giftItem"></select></label><button class="btn" id="giftBtn">プレゼントする</button></div>`;
  (room.comments || []).forEach((comment) => {
    const p = document.createElement("div");
    p.className = "comment";
    p.textContent = comment.body;
    box.appendChild(p);
  });
  app.appendChild(box);
  document.getElementById("likeBtn").onclick = async () => {
    const data = await api(`/api/like/${room.user_id}`, { method: "POST", body: "{}" });
    toast(data.message || data.error);
  };
  document.getElementById("commentBtn").onclick = async () => {
    const body = document.getElementById("commentBody").value;
    const data = await api(`/api/comment/${room.user_id}`, { method: "POST", body: JSON.stringify({ body }) });
    if (data.room) { state.visit = data.room; render(); }
    toast(data.ok ? "コメントを残しました。" : data.error);
  };
  const giftSelect = document.getElementById("giftItem");
  const owned = Object.entries(state.room.inventory || {}).filter(([, qty]) => qty > 0);
  giftSelect.innerHTML = owned.length
    ? owned.map(([id, qty]) => `<option value="${id}">${state.boot.items[id]?.name || id} ×${qty}</option>`).join("")
    : `<option value="">しまっている家具がありません</option>`;
  document.getElementById("giftBtn").onclick = async () => {
    const itemId = giftSelect.value;
    if (!itemId) { toast("プレゼントできる家具がありません。"); return; }
    const data = await api("/api/gift", { method: "POST", body: JSON.stringify({ user_id: room.user_id, item_id: itemId }) });
    toast(data.message || data.error);
    if (data.room) state.room = data.room;
    if (data.target) state.visit = data.target;
    if (data.ok) render();
  };
}

function renderPair() {
  if (!state.pair) {
    app.innerHTML = `<section class="hero"><h2>ペアルーム</h2><p>ペアになると、ふたりの共同ルームが使えます。</p></section>`;
    return;
  }
  const room = {
    name: state.pair.name,
    theme: state.pair.theme,
    wallpaper: state.pair.wallpaper || "floral",
    floor: state.pair.floor || "carpet",
    wallpaper_name: "花柄",
    floor_name: "カーペット",
    theme_name: "ペア",
    placed: state.pair.placed,
    pet: state.pair.pet,
  };
  app.innerHTML = `<section class="hero"><h2>${state.pair.name}</h2><p>家具を押すとペアルームに置けます。</p></section>`;
  const tray = document.createElement("div");
  tray.className = "tray";
  Object.entries(state.pair.inventory || {}).forEach(([id, qty]) => {
    if (qty <= 0) return;
    const btn = document.createElement("button");
    btn.innerHTML = `${furnitureSvg(id)}<div>${state.boot.items[id]?.name || id}</div>`;
    btn.onclick = async () => {
      const data = await api("/api/pair/place", { method: "POST", body: JSON.stringify({ item_id: id, x: 50, y: 68 }) });
      toast(data.message || data.error);
      await loadPair();
      render();
    };
    tray.appendChild(btn);
  });
  app.appendChild(tray);
  app.appendChild(renderRoomStage(room, false));
}

function renderProfile() {
  const room = state.room;
  app.innerHTML = `
    <section class="hero stack">
      <h2>プロフィール</h2>
      <label>部屋の名前<input class="field" id="roomName" maxlength="20" value="${room.name}"></label>
      <label>テーマ<select id="themeSelect">${Object.entries(state.boot.themes).map(([k,v]) => `<option value="${k}" ${k===room.theme?"selected":""}>${v}</option>`).join("")}</select></label>
      <label>壁紙<select id="wallSelect">${Object.entries(state.boot.wallpapers || {}).map(([k,v]) => `<option value="${k}" ${k===room.wallpaper?"selected":""}>${v.name}${v.luxury?"（高級）":""}</option>`).join("")}</select></label>
      <label>床<select id="floorSelect">${Object.entries(state.boot.floors || {}).map(([k,v]) => `<option value="${k}" ${k===room.floor?"selected":""}>${v.name}${v.luxury?"（高級）":""}</option>`).join("")}</select></label>
      <label>公開範囲<select id="visSelect">${Object.entries(state.boot.visibility).map(([k,v]) => `<option value="${k}" ${k===room.visibility?"selected":""}>${v}</option>`).join("")}</select></label>
      <button class="btn" id="saveProfile">保存する</button>
      <p class="help">部屋レベル Lv.${room.level} / コインはVC接続で貯まります。</p>
    </section>`;
  document.getElementById("saveProfile").onclick = async () => {
    await api("/api/name", { method: "POST", body: JSON.stringify({ name: document.getElementById("roomName").value }) });
    const themeValue = document.getElementById("themeSelect").value;
    let look = { ok: true };
    let theme = { ok: true };
    if (themeValue !== room.theme) {
      theme = await api("/api/theme", { method: "POST", body: JSON.stringify({ theme: themeValue }) });
      if (!theme.ok) toast(theme.error);
    } else {
      look = await api("/api/look", { method: "POST", body: JSON.stringify({
        wallpaper: document.getElementById("wallSelect").value,
        floor: document.getElementById("floorSelect").value,
      }) });
      if (!look.ok) toast(look.error);
    }
    const vis = await api("/api/visibility", { method: "POST", body: JSON.stringify({ visibility: document.getElementById("visSelect").value }) });
    if (vis.room) state.room = vis.room;
    else if (look.room) state.room = look.room;
    else if (theme.room) state.room = theme.room;
    toast("保存しました。");
    render();
  };
}

function renderDock() {
  const items = [
    ["home", "ホーム"],
    ["room", "マイルーム"],
    ["shop", "ショップ"],
    ["gacha", "ガチャ"],
    ["inventory", "もちもの"],
    ["pet", "ペット"],
    ["community", "おさんぽ"],
    ["pair", "ペア"],
    ["profile", "設定"],
  ];
  dock.hidden = false;
  dock.innerHTML = items.map(([id, label]) => `<button class="navbtn ${state.page===id?"active":""}" data-page="${id}">${label}</button>`).join("");
  dock.querySelectorAll("button").forEach((btn) => {
    btn.onclick = async () => {
      state.page = btn.dataset.page;
      render();
      try {
        if (state.page === "community") {
          const data = await api("/api/community");
          state.community = data.rooms || [];
          if (state.page === "community") render();
        }
        if (state.page === "pair") {
          await loadPair();
          if (state.page === "pair") render();
        }
      } catch (error) {
        toast("読み込みに失敗しました。");
      }
    };
  });
  syncDockSpace();
}

function renderUser() {
  const user = state.boot.user;
  if (!user) {
    userbox.innerHTML = "";
    return;
  }
  userbox.innerHTML = `${user.avatar ? `<img class="avatar" src="${user.avatar}" alt="">` : `<span class="avatar"></span>`}<span>${user.name}</span><button class="pill" id="logoutBtn">ログアウト</button>`;
  document.getElementById("logoutBtn").onclick = async () => {
    await api("/auth/logout", { method: "POST", body: "{}" });
    location.href = "/";
  };
}

function render() {
  renderUser();
  if (!state.boot.user) {
    dock.hidden = true;
    if (banner) banner.hidden = false;
    renderLogin();
    syncDockSpace();
    return;
  }
  if (banner) banner.hidden = state.page !== "home";
  renderDock();
  if (state.page === "home") renderHome();
  else if (state.page === "room") renderEditor(false);
  else if (state.page === "shop") renderShop();
  else if (state.page === "gacha") renderGacha();
  else if (state.page === "inventory") renderInventory();
  else if (state.page === "pet") renderPet();
  else if (state.page === "community") renderCommunity();
  else if (state.page === "visit") renderVisit();
  else if (state.page === "pair") renderPair();
  else renderProfile();
  syncDockSpace();
}

async function loadPair() {
  const data = await api("/api/pair");
  state.pair = data.ok ? data.pair : null;
}

async function load() {
  state.boot = await api("/api/bootstrap");
  state.room = state.boot.room || null;
  render();
}

function initSiteBgm() {
  const audio = document.getElementById("siteBgm");
  const toggleBtn = document.getElementById("bgmToggle");
  const trackSel = document.getElementById("bgmTrack");
  const volSlider = document.getElementById("bgmVol");
  if (!audio || !toggleBtn || !trackSel || !volSlider) return;

  const allTracks = [...trackSel.options]
    .map((o) => o.value)
    .filter((v) => v && v !== "__random__");

  const savedTrack = localStorage.getItem("myroom_bgm_track") || "__random__";
  const savedVol = Number(localStorage.getItem("myroom_bgm_vol") ?? "35");
  const mutedPref = localStorage.getItem("myroom_bgm_muted") === "1";

  if ([...trackSel.options].some((o) => o.value === savedTrack)) {
    trackSel.value = savedTrack;
  } else {
    trackSel.value = "__random__";
  }

  let currentFile = "";
  let userMuted = mutedPref;

  function pickRandomTrack(exclude) {
    const pool = allTracks.length > 1 ? allTracks.filter((f) => f !== exclude) : allTracks;
    return pool[Math.floor(Math.random() * pool.length)] || "server_bgm.mp3";
  }

  function loadTrack(forceNext = false) {
    if (trackSel.value === "__random__") {
      audio.loop = false;
      if (!currentFile || forceNext) {
        currentFile = pickRandomTrack(currentFile);
      }
    } else {
      audio.loop = true;
      currentFile = trackSel.value;
    }
    audio.src = `/bgm/${currentFile}`;
  }

  const clampedVol = Number.isFinite(savedVol) ? Math.max(0, Math.min(100, savedVol)) : 35;
  volSlider.value = String(clampedVol);
  audio.volume = clampedVol / 100;
  loadTrack(true);

  function syncUi() {
    const playing = !audio.paused && !userMuted && audio.volume > 0;
    toggleBtn.textContent = playing ? "🔊 BGM ON" : "🔇 BGM OFF";
    toggleBtn.classList.toggle("active", playing);
  }

  async function tryPlay() {
    if (userMuted) {
      syncUi();
      return;
    }
    try {
      await audio.play();
    } catch (_err) {
      // ブラウザの自動再生制限時は初回タップ/クリックで自動開始
    }
    syncUi();
  }

  audio.addEventListener("ended", async () => {
    if (trackSel.value === "__random__" && !userMuted) {
      loadTrack(true);
      await tryPlay();
    }
  });

  toggleBtn.addEventListener("click", async (e) => {
    e.stopPropagation();
    if (audio.paused || userMuted) {
      userMuted = false;
      localStorage.setItem("myroom_bgm_muted", "0");
      if (audio.volume === 0) {
        audio.volume = 0.35;
        volSlider.value = "35";
        localStorage.setItem("myroom_bgm_vol", "35");
      }
      await tryPlay();
    } else {
      userMuted = true;
      localStorage.setItem("myroom_bgm_muted", "1");
      audio.pause();
      syncUi();
    }
  });

  trackSel.addEventListener("change", async () => {
    localStorage.setItem("myroom_bgm_track", trackSel.value);
    loadTrack(true);
    if (!userMuted) {
      await tryPlay();
    }
  });

  volSlider.addEventListener("input", () => {
    const v = Math.max(0, Math.min(100, Number(volSlider.value)));
    audio.volume = v / 100;
    localStorage.setItem("myroom_bgm_vol", String(v));
    syncUi();
  });

  const unlockOnce = async () => {
    if (!userMuted && audio.paused) {
      await tryPlay();
    }
    window.removeEventListener("pointerdown", unlockOnce);
    window.removeEventListener("keydown", unlockOnce);
  };
  window.addEventListener("pointerdown", unlockOnce, { passive: true });
  window.addEventListener("keydown", unlockOnce, { passive: true });

  tryPlay();
}

window.addEventListener("resize", syncDockSpace);
initSiteBgm();
load();
