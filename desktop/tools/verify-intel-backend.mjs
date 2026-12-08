// Live check of the intel backend (capsuleers.app, read-only; network required):
//   node tools/verify-intel-backend.mjs
const { localIntel, intelFor, characterDetail, pilotFeed } = await import("../src/intel.mjs");
const { apiFamily } = await import("../src/capsuleers-api.mjs");

let fail = 0;
const ok = (cond, msg) => { console.log(`${cond ? "✓" : "✗"} ${msg}`); if (!cond) fail++; };
const UA = { "User-Agent": "Capsuleers.IA verify (+https://capsuleers.app)" };

// A real Local: victims of the latest killmails on the site's archive, names via ESI.
const rows = (await (await fetch("https://capsuleers.app/api/killboard/search", {
  method: "POST", headers: { ...UA, "content-type": "application/json" }, body: JSON.stringify({ limit: 80 }),
})).json()).rows;
const ids = [...new Set(rows.map((r) => r.victim?.character_id).filter(Boolean))].slice(0, 60);
const names = (await (await fetch("https://esi.evetech.net/latest/universe/names/", {
  method: "POST", headers: { ...UA, "content-type": "application/json" }, body: JSON.stringify(ids),
})).json()).map((x) => x.name);
names.push("Nessuno Con Questo Nome Xq", names[0].toUpperCase());   // unknown + a case duplicate

const t0 = Date.now();
const res = await localIntel(names, { cap: 100 });
const ms = Date.now() - t0;
const found = res.rows.filter((r) => r.found);
ok(res.source === "capsuleers", `Local: sorgente ${res.source} (${ms} ms, ${names.length} nomi)`);
ok(res.total === names.length - 1, `Local: il duplicato per maiuscole conta una volta (${res.total})`);
ok(found.length >= names.length - 3, `Local: ${found.length} piloti risolti`);
ok(res.rows.some((r) => r.name === "Nessuno Con Questo Nome Xq" && !r.found), "Local: il nome inesistente resta non trovato");
ok(found.some((r) => r.corpTicker), "Local: ticker di corporazione presenti");
ok(found.every((r) => r.window === 90 && r.eff == null), "Local: numeri a 90 giorni, nessuna efficienza ISK spacciata");
ok(found.some((r) => r.kills > 0) && found.some((r) => r.flags.length), "Local: kill e flag dall'intel del sito");

const p = await intelFor("TremalJack", { kills: true, losses: true });
ok(p && p.card?.kind === "pilot", "chi è pilota: scheda pilota costruita");
ok(p && /capsuleers\.app/.test(p.source?.url || ""), `chi è pilota: fonte ${p?.source?.url}`);
ok(p && p.card.stats.kills > 1000, `chi è pilota: totali di sempre (${p?.card?.stats?.kills} kill)`);
ok(p && p.kills.length > 0 && p.kills.every((k) => k.shipName && k.system), `chi è pilota: ${p?.kills?.length} schede kill/perdite con nave e sistema`);

const a = await intelFor("Goonswarm Federation", { battles: true });
ok(a && /Alleanza/.test(a.text) && /Top membri/.test(a.text), "chi è alleanza: totali e membri");
ok(a && /Ultime battaglie/.test(a.text), "chi è alleanza: battaglie");

// "CONDI" is both a pilot's name (ESI finds it) and an alliance ticker (only the site's
// suggestions find that): both must reach the disambiguation, as before the switch.
const tk = await intelFor("CONDI");
const kinds = tk?.ambiguous ? tk.candidates.map((c) => c.type) : [];
ok(kinds.includes("character") && kinds.some((k) => k !== "character"), `ticker ambiguo: CONDI propone ${kinds.join(" + ") || JSON.stringify(tk?.text?.slice(0, 60))}`);

const dj = await intelFor("Pandemic Legion", { losses: true });
ok(dj && (dj.ambiguous || /Corporazione|Alleanza/.test(dj.text)), "chi è: nome parziale/corporazione risolto dalle suggestion del sito");
{
  const { suggestEntities } = await import("../src/capsuleers-api.mjs");
  const sg = await suggestEntities("Goonswarm");
  ok(sg.some((h) => /^alliance_\d+$/.test(h.id) && h.name), "suggest: forma {id:'alliance_N', name}");
}
// Live killmail stream of the site: same protocol as the old one ({action:"subscribe"}, frames {channel:"killmails", data}).
{
  const frame = await new Promise((resolve) => {
    const ws = new WebSocket("wss://capsuleers.app/api/killboard/live/ws");
    const t = setTimeout(() => { try { ws.close(); } catch {} resolve(null); }, 60000);
    ws.onopen = () => ws.send(JSON.stringify({ action: "subscribe", topics: ["all"] }));
    ws.onmessage = (m) => { try { const f = JSON.parse(m.data); if (f.channel === "killmails") { clearTimeout(t); ws.close(); resolve(f); } } catch {} };
    ws.onerror = () => { clearTimeout(t); resolve(null); };
  });
  ok(frame && frame.data, "WebSocket live del sito: frame killmails ricevuto");
}

const d = await characterDetail({ name: "TremalJack" });
ok(d && d.kills > 1000 && d.play && d.partners.length, "dettaglio pilota: totali, stile e compagni");
ok(d.w90 && d.w90.kills > 0 && d.groups.length && d.targets.length && d.shipsLost.length && d.gangPct != null, "dettaglio pilota: 90 giorni, gruppi, bersagli, navi perse");
const f1 = await pilotFeed({ id: d.id, page: 1 }), f2 = await pilotFeed({ id: d.id, page: 2, side: "victim" });
ok(f1 && f1.rows.length === 25 && !f1.last && f1.rows.every((r) => r.id && r.ship), "feed: prima pagina piena, righe normalizzate");
ok(f2 && f2.rows.length && f2.rows.every((r) => r.loss), "feed: side=victim con page restituisce solo perdite");

// Which API family answered: "v1" once the site ships /api/v1, "legacy" before
// (detected from the missing X-Capsuleers-Api header), "unknown" if the site was down.
console.log(`famiglia API del sito: ${apiFamily()}`);
process.exit(fail ? 1 : 0);
