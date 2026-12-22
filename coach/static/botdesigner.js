// The bot designer (#/bot/new, #/bot/<id>): describe a character, let the server write its voice and lines (with pi,
// or from templates without it), edit them, try a greeting and save. The server decides how the bot plays from the
// strength and style, so nothing here touches play numbers. A picture you upload is cropped here (botpicture.js) and
// kept in the page until Save, then sent to /api/bots/<id>/picture once the bot exists.

import { cropper, readPicture } from "./botpicture.js";

const LINES = [
  ["greet", "Greeting"], ["bot_good", "After its good move"], ["bot_blunder", "After its blunder"],
  ["user_blunder", "After your blunder"], ["user_good", "After your good move"], ["check_given", "Giving check"],
  ["check_received", "In check"], ["capture", "Taking a big piece"], ["win", "Winning"], ["loss", "Losing"],
  ["draw", "A draw"], ["resign", "When you resign"], ["idle", "Small talk"], ["chat_fallback", "Replying without a model"],
];

const rows = (text) => text.split("\n").map((x) => x.trim()).filter(Boolean);

export async function designerView($view, parts, X) {
  const { api, post, esc, toast, Bots } = X;
  const editId = parts[0] && parts[0] !== "new" ? decodeURIComponent(parts[0]) : null;
  $view.innerHTML = `<p class="bd-back"><a href="#/play">← Play</a></p><h1>${editId ? "Edit bot" : "Create a bot"}</h1><p class="small">Loading…</p>`;
  let opts, chat, existing = null, listed = [];
  try {
    const list = await api("/api/bots");
    listed = list.bots || [];
    opts = list.designer;
    chat = list.chat || {};
    if (editId) existing = (await api(`/api/bots/${encodeURIComponent(editId)}/export?picture=false`)).bot;
  } catch (e) {
    $view.innerHTML = `<p class="bd-back"><a href="#/play">← Play</a></p><h1>${editId ? "Edit bot" : "Create a bot"}</h1><p class="c-blunder">${esc(e.message)}</p>`;
    return;
  }
  const own = !!existing && existing.id.startsWith("u-"); // editing one of yours; a built-in opens as a copy
  const design = existing?.design || {};
  const keepPlay = !!existing && !design.strength; // imported without design settings: keep its own play numbers
  const st = {
    strength: design.strength || (keepPlay ? "keep" : "casual"),
    style: design.style || "balanced",
    color: existing?.color || opts.palette[0].color,
    portrait: existing?.portrait ?? "",
    draft: existing,
    pending: null, // a new picture: the cropped Blob, not uploaded until Save ("upload:new" while chosen)
    pendingUrl: "",
  };
  const full = !own && opts.count >= opts.max_bots;
  const record = own ? listed.find((b) => b.id === existing.id)?.record : undefined; // your record against it, on its card
  const heading = own ? `Edit ${esc(existing.name)}` : existing ? `A bot based on ${esc(existing.name)}` : "Create a bot";
  const strengthOpts = [...opts.strengths, ...(keepPlay ? [{ id: "keep", label: "As imported", rating: existing.rating }] : [])];
  const pictures = ["", ...opts.emblems.map((e) => `emblems/${e}.svg`)];
  if (st.portrait && !pictures.includes(st.portrait) && !st.portrait.startsWith("upload:")) pictures.push(st.portrait);
  let uploaded = own && st.portrait.startsWith("upload:") ? st.portrait : ""; // the picture it has on the server
  if (st.portrait.startsWith("upload:") && !uploaded) st.portrait = "";
  const choices = () => [...pictures, ...(uploaded ? [uploaded] : []), ...(st.pending ? ["upload:new"] : [])];
  const pictureName = (p) => (p === "upload:new" ? "new picture" : p.startsWith("upload:") ? "your picture"
    : p ? p.replace(/^emblems\//, "").replace(/\.svg$/, "") : "initial");
  const pictureUrl = (p) => (p === "upload:new" ? st.pendingUrl
    : p.startsWith("upload:") ? `/api/bots/${encodeURIComponent(existing.id)}/picture?v=${p.split(":")[2]}` : Bots.portraitSrc({ portrait: p }));

  $view.innerHTML = `<p class="bd-back"><a href="#/play">← Play</a></p>
    <h1>${heading}</h1>
    <p class="sub">Describe a character. Its strength and style decide how it plays; then Second writes how it talks${chat.llm ? ", with the chat model" : ", from templates you can edit"}. You can change every line before you save.${chat.llm ? "" : ` <span class="small">${esc(chat.reason || "")}</span>`}</p>
    ${full ? `<div class="feedback no">You have ${opts.max_bots} bots, the most Second keeps. Delete one from its card in Play › Bots to make room.</div>` : ""}
    ${editId ? "" : `<details class="bd-import"><summary>Got a bot file from a friend? Import it instead</summary>
      <div class="drop"><textarea id="bd-imp" rows="5" spellcheck="false" placeholder="Paste a bot's JSON here"></textarea></div>
      <div class="row bd-imp-row"><button type="button" id="bd-imp-go">Import</button>
        <span class="small">or <label class="link-btn">choose a .json file<input type="file" id="bd-file" accept=".json,application/json" hidden></label></span></div></details>`}
    <div class="bd">
      <form class="bd-main" id="bd-form" novalidate autocomplete="off">
        <section class="bd-step" aria-labelledby="bd-h1">
          <h2 id="bd-h1"><span class="bd-n">1</span>Describe</h2>
          <div class="bd-field"><label for="bd-name">Name</label>
            <input id="bd-name" maxlength="40" placeholder="Captain Barnacle" value="${esc(existing?.name || "")}"></div>
          <div class="bd-field"><label for="bd-desc">Who are they? <span class="small">their personality, how they talk, what they love</span></label>
            <textarea id="bd-desc" maxlength="600" rows="4" placeholder="A grumpy retired sailor who loves gambits and talks in sea metaphors">${esc(design.description ?? existing?.bio ?? "")}</textarea>
            <span class="small bd-count" id="bd-count"></span></div>
          <fieldset class="bd-field"><legend>Strength</legend><div class="bd-seg">${strengthOpts.map((s) => `
            <label class="bd-opt"><input type="radio" name="strength" value="${s.id}"${s.id === st.strength ? " checked" : ""}><span><b>${esc(s.label)}</b><small>about ${s.rating}</small></span></label>`).join("")}</div></fieldset>
          <fieldset class="bd-field"><legend>Style</legend><div class="bd-styles">${opts.styles.map((s) => `
            <label class="bd-opt"><input type="radio" name="style" value="${s.id}"${s.id === st.style ? " checked" : ""}><span><b>${esc(s.label)}</b><small>${esc(s.about[0].toUpperCase() + s.about.slice(1))}.</small></span></label>`).join("")}</div></fieldset>
          <div class="bd-pair">
            <fieldset class="bd-field"><legend>Colour</legend><div class="bd-swatches">${opts.palette.map((p) => `
              <label class="bd-sw" style="--c:${esc(p.color)}" title="${esc(p.name)}"><input type="radio" name="color" value="${esc(p.color)}" aria-label="${esc(p.name)}"${p.color === st.color ? " checked" : ""}><i></i></label>`).join("")}</div></fieldset>
            <fieldset class="bd-field bd-pics"><legend>Picture</legend><div class="bd-avatars" id="bd-avatars"></div>
              <input type="file" id="bd-pic-file" accept="image/png,image/jpeg,image/webp,image/gif" hidden></fieldset>
          </div>
          <div class="bd-pic-row"><p class="small" id="bd-pic-st" aria-live="polite"></p><button type="button" class="ghost" id="bd-pic-rm" hidden>Remove picture</button></div>
          <div class="bd-crop" id="bd-crop" hidden></div>
          <div class="row bd-go"><button type="button" class="primary" id="bd-write">Write its voice</button><span class="small" id="bd-write-st" aria-live="polite"></span></div>
        </section>

        <section class="bd-step" id="bd-step2" aria-labelledby="bd-h2" hidden>
          <h2 id="bd-h2"><span class="bd-n">2</span>Voice and lines</h2>
          <div class="feedback bd-note" id="bd-note" hidden></div>
          <div class="bd-grid2">
            <div class="bd-field"><label for="bd-title">Title</label><input id="bd-title" maxlength="60"></div>
            <div class="bd-field"><label for="bd-tagline">Tagline <span class="small">on its card</span></label><input id="bd-tagline" maxlength="70"></div>
          </div>
          <div class="bd-field"><label for="bd-bio">Bio</label><textarea id="bd-bio" rows="3" maxlength="600"></textarea></div>
          <div class="bd-field"><label for="bd-persona">Persona <span class="small">what the chat model is told about the character</span></label><textarea id="bd-persona" rows="6" maxlength="900"></textarea></div>
          <div class="bd-grid2">
            <div class="bd-field"><label for="bd-rules">Rules <span class="small">one per line</span></label><textarea id="bd-rules" rows="4"></textarea></div>
            <div class="bd-field"><label for="bd-phrases">Catchphrases <span class="small">one per line</span></label><textarea id="bd-phrases" rows="4"></textarea></div>
          </div>
          <div class="bd-field bd-inline"><label for="bd-words">Longest chat line</label><input id="bd-words" type="number" min="10" max="35" step="1"><span class="small">words</span></div>
          <h3>Its own lines</h3>
          <p class="small bd-help">Used when no chat model is available, and as examples of its voice when one is. One line per row, up to 8 in each box.</p>
          <div class="bd-lines">${LINES.map(([k, label]) => `<div class="bd-field"><label for="bd-l-${k}">${label}</label><textarea id="bd-l-${k}" data-line="${k}" rows="4"></textarea></div>`).join("")}</div>
          <h3>Opening book</h3>
          <p class="small bd-help">Openings it plays while a game follows them, picked to suit its style.</p>
          <ol class="bd-book" id="bd-book"></ol>
        </section>
      </form>

      <aside class="bd-side" aria-labelledby="bd-h3">
        <h2 id="bd-h3"><span class="bd-n">3</span>Try it and save</h2>
        <div id="bd-card"></div>
        <section class="bot-chat bd-chat" id="bd-chat" aria-label="Try the bot">
          <header class="bot-chat-head" id="bd-chat-head"></header>
          <div class="bot-msgs" id="bd-msgs" aria-live="polite"><p class="small bot-empty">Write its voice, then say hello.</p></div>
          <div class="bot-input"><button type="button" id="bd-hello" disabled>Say hello</button><span class="small" id="bd-hello-st"></span></div>
        </section>
        <div class="row"><button type="button" class="primary" id="bd-save" disabled>${own ? "Save changes" : "Save bot"}</button><a href="#/play" class="bd-cancel">Cancel</a></div>
        <p class="small" id="bd-save-st" aria-live="polite"></p>
      </aside>
    </div>`;

  const $ = (id) => document.getElementById(id);
  const form = $("bd-form");
  const val = (id) => $(id).value.trim();
  const name = () => val("bd-name").replace(/\s+/g, " ");
  const strengthOf = () => strengthOpts.find((s) => s.id === st.strength) || strengthOpts[0];
  const styleOf = () => opts.styles.find((s) => s.id === st.style) || opts.styles[0];
  Bots.dropBrokenPortraits($("bd-avatars"));
  Bots.dropBrokenPortraits($("bd-card"));
  Bots.dropBrokenPortraits($("bd-chat"));

  // What the card shows: the written title and tagline once there are some, the style's until then.
  function shown() {
    const written = !$("bd-step2").hidden;
    const desc = val("bd-desc");
    const first = desc.split(/(?<=[.!?])\s/)[0];
    const tagline = written ? val("bd-tagline") : first ? (first.length > 70 ? `${first.slice(0, 69).replace(/\s+\S*$/, "")}…` : first) : "Describe your bot and it shows up here.";
    return { id: "preview", name: name() || "Your bot", color: st.color, portrait: st.portrait, portrait_url: pictureUrl(st.portrait), rating: strengthOf().rating,
      title: written ? val("bd-title") : st.strength === "keep" ? existing.title : styleOf().title, tagline, record };
  }

  function renderPreview() {
    const b = shown();
    $("bd-card").innerHTML = Bots.card(b, "preview", esc).replace(/^<button type="button"/, '<div role="group" aria-label="Its card in the picker"')
      .replace(' aria-pressed="true"', "").replace(/<\/button>\s*$/, "</div>");
    const chatBox = $("bd-chat");
    chatBox.style.setProperty("--bot", b.color);
    $("bd-chat-head").innerHTML = `${Bots.avatar(b, esc, 40)}<div><b>${esc(b.name)}</b><span class="small">${esc(b.title)}${b.title ? " · " : ""}about ${b.rating}</span></div>`;
    $("bd-avatars").innerHTML = choices().map((p) => `<label class="bd-av" title="${esc(pictureName(p))}"><input type="radio" name="portrait" value="${esc(p)}" aria-label="Picture: ${esc(pictureName(p))}"${p === st.portrait ? " checked" : ""}>${Bots.avatar({ ...b, portrait: p, portrait_url: pictureUrl(p) }, esc, 40)}</label>`).join("") +
      `<button type="button" class="bd-up" id="bd-up" title="Upload a PNG, JPEG, WebP or GIF (5 MB at most). You can also paste one or drop it on the card."><span aria-hidden="true">↑</span>Upload…</button>`;
    $("bd-crop").hidden = !(st.portrait === "upload:new" && crop.loaded);
    $("bd-crop").style.setProperty("--bot", b.color);
    $("bd-pic-rm").hidden = !st.portrait.startsWith("upload:");
    $("bd-count").textContent = `${$("bd-desc").value.length} / 600`;
    form.querySelectorAll('input[name="style"]').forEach((r) => (r.disabled = st.strength === "keep"));
  }

  function fill(bot) {
    $("bd-title").value = bot.title || "";
    $("bd-tagline").value = bot.tagline || "";
    $("bd-bio").value = bot.bio || "";
    $("bd-persona").value = bot.voice?.persona || "";
    $("bd-rules").value = (bot.voice?.rules || []).join("\n");
    $("bd-phrases").value = (bot.voice?.catchphrases || []).join("\n");
    $("bd-words").value = bot.voice?.max_words || 25;
    for (const [k] of LINES) $(`bd-l-${k}`).value = (bot.lines?.[k] || []).join("\n");
    $("bd-book").innerHTML = (bot.book || []).map((line) => `<li>${line.map((m, i) => (i % 2 ? esc(m) : `${i / 2 + 1}.${esc(m)}`)).join(" ")}</li>`).join("") || `<li class="small">No book: it thinks from the first move.</li>`;
    $("bd-step2").hidden = false;
    $("bd-write").textContent = "Write it again";
    $("bd-write-st").textContent = "Replaces the voice and lines below.";
    $("bd-hello").disabled = false;
    $("bd-save").disabled = full;
    $("bd-msgs").innerHTML = `<p class="small bot-empty">Say hello to hear it.</p>`;
    renderPreview();
  }

  function note(text, kind) {
    const el = $("bd-note");
    el.hidden = !text;
    el.className = `feedback bd-note ${kind}`;
    el.textContent = text || "";
  }

  // ---------------------------------------------------------------- your own picture
  const crop = cropper($("bd-crop"), () => queueRender());
  let renderTimer = 0, rendering = null;
  const picStatus = (text) => ($("bd-pic-st").textContent = text || "");
  // The crop as a Blob for the card, the chat header and the picture tile (a moment after the last move or zoom).
  function queueRender() {
    clearTimeout(renderTimer);
    renderTimer = setTimeout(renderNow, 160);
  }
  function renderNow() {
    clearTimeout(renderTimer);
    rendering = crop.blob().then((blob) => {
      if (!blob || !st.pending) return st.pending;
      if (st.pendingUrl) URL.revokeObjectURL(st.pendingUrl);
      st.pending = blob;
      st.pendingUrl = URL.createObjectURL(blob);
      renderPreview();
      return blob;
    });
    return rendering;
  }
  async function takePicture(file) {
    picStatus("");
    let bmp;
    try { bmp = await readPicture(file); } catch (e) { picStatus(e.message); return; }
    if (!document.body.contains(form)) { bmp.close?.(); return; }
    st.pending = st.pending || new Blob();
    st.portrait = "upload:new";
    crop.load(bmp);
    renderPreview();
    crop.redraw(); // now that the stage is visible and has a size
    await renderNow();
    crop.stage.focus();
  }
  // Back to the initial (or pick an emblem). A picture already on the server goes when you save.
  function removePicture() {
    if (st.portrait === "upload:new") {
      crop.clear();
      if (st.pendingUrl) URL.revokeObjectURL(st.pendingUrl);
      st.pending = null;
      st.pendingUrl = "";
    } else uploaded = "";
    st.portrait = "";
    picStatus("");
    renderPreview();
    form.querySelector('input[name="portrait"][value=""]')?.focus();
  }
  $("bd-avatars").addEventListener("click", (e) => { if (e.target.closest("#bd-up")) $("bd-pic-file").click(); });
  $("bd-pic-file").addEventListener("change", (e) => {
    const f = e.target.files[0];
    e.target.value = "";
    if (f) takePicture(f);
  });
  $("bd-crop").addEventListener("click", (e) => {
    const act = e.target.closest("[data-act]")?.dataset.act;
    if (act === "reset") crop.reset();
    else if (act === "other") $("bd-pic-file").click();
  });
  $("bd-pic-rm").onclick = removePicture;
  // Drop a picture on the card, the picture choices or the cropper; or paste one anywhere in the designer.
  for (const zone of [$("bd-card"), $("bd-avatars").closest("fieldset"), $("bd-crop")]) {
    zone.addEventListener("dragover", (e) => {
      if (![...(e.dataTransfer?.types || [])].includes("Files")) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "copy";
      zone.classList.add("bd-drop-over");
    });
    zone.addEventListener("dragleave", (e) => { if (!zone.contains(e.relatedTarget)) zone.classList.remove("bd-drop-over"); });
    zone.addEventListener("drop", (e) => {
      zone.classList.remove("bd-drop-over");
      const f = e.dataTransfer?.files?.[0];
      if (!f) return;
      e.preventDefault();
      takePicture(f);
    });
  }
  const onPaste = (e) => {
    if (!document.body.contains(form)) { document.removeEventListener("paste", onPaste); return; }
    const file = [...(e.clipboardData?.files || [])].find((f) => f.type.startsWith("image/"));
    if (!file) return;
    const editing = e.target.closest?.("input:not([type]), input[type=text], textarea");
    if (editing && e.clipboardData.getData("text/plain")) return; // pasting text into a field
    e.preventDefault();
    takePicture(file);
  };
  document.addEventListener("paste", onPaste);

  function collect() {
    const lines = Object.fromEntries(LINES.map(([k]) => [k, rows($(`bd-l-${k}`).value).slice(0, 8)]));
    const bot = {
      ...(st.draft || {}), name: name(), color: st.color, portrait: st.portrait, title: val("bd-title"), tagline: val("bd-tagline"),
      bio: val("bd-bio"), species: st.draft?.species || "",
      voice: { persona: val("bd-persona"), rules: rows($("bd-rules").value), catchphrases: rows($("bd-phrases").value), max_words: +$("bd-words").value || 25 },
      lines, book: st.draft?.book || [],
    };
    delete bot.id;
    delete bot.picture; // an export's picture: pictures go to /api/bots/<id>/picture
    if (st.strength === "keep") delete bot.design;
    else bot.design = { strength: st.strength, style: st.style, description: val("bd-desc") };
    return bot;
  }

  // The name and every group of lines are required; mark what's missing and say so.
  function check() {
    form.querySelectorAll("[aria-invalid]").forEach((el) => el.removeAttribute("aria-invalid"));
    const bad = [];
    if (!name()) bad.push([$("bd-name"), "a name"]);
    for (const [k, label] of LINES) if (!rows($(`bd-l-${k}`).value).length) bad.push([$(`bd-l-${k}`), `a line for “${label}”`]);
    bad.forEach(([el]) => el.setAttribute("aria-invalid", "true"));
    if (bad.length) bad[0][0].focus();
    return bad.length ? `It still needs ${bad[0][1]}${bad.length > 1 ? ` (and ${bad.length - 1} more)` : ""}.` : null;
  }

  form.addEventListener("input", (e) => {
    if (e.target.name === "strength") st.strength = e.target.value;
    else if (e.target.name === "style") st.style = e.target.value;
    else if (e.target.name === "color") st.color = e.target.value;
    else if (e.target.name === "portrait") st.portrait = e.target.value;
    if (e.target.getAttribute("aria-invalid") && e.target.value.trim()) e.target.removeAttribute("aria-invalid");
    renderPreview();
    if (e.target.name === "portrait") form.querySelector(`input[name="portrait"][value="${CSS.escape(st.portrait)}"]`)?.focus();
  });
  form.addEventListener("submit", (e) => e.preventDefault());

  $("bd-write").onclick = async () => {
    const btn = $("bd-write"), status = $("bd-write-st");
    if (!name()) {
      $("bd-name").setAttribute("aria-invalid", "true");
      $("bd-name").focus();
      status.textContent = "Give your bot a name first.";
      return;
    }
    btn.disabled = true;
    status.classList.add("bd-busy");
    status.textContent = chat.llm ? `Writing ${name()}'s voice… this can take up to a minute.` : `Writing ${name()}'s voice…`;
    try {
      const r = await post("/api/bots/design", { name: name(), description: val("bd-desc"), strength: st.strength === "keep" ? "casual" : st.strength,
        style: st.style, color: st.color, portrait: st.portrait });
      const keep = st.strength === "keep" ? { play: st.draft.play, rating: st.draft.rating } : {};
      st.draft = { ...r.bot, ...keep };
      fill(st.draft);
      note(r.note, r.source === "llm" ? "ok" : "check");
      $("bd-step2").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
    } catch (e) {
      status.textContent = e.message;
      btn.disabled = false;
      status.classList.remove("bd-busy");
      return;
    }
    btn.disabled = false;
    status.classList.remove("bd-busy");
  };

  $("bd-hello").onclick = async () => {
    const problem = check();
    const status = $("bd-hello-st");
    if (problem) { status.textContent = problem; return; }
    const btn = $("bd-hello");
    btn.disabled = true;
    status.textContent = `${name()} is typing…`;
    try {
      const r = await post("/api/bots/say", { bot: own ? existing.id : "draft", event: "greet", moves: [], user_color: "w", draft: collect() });
      const msgs = $("bd-msgs");
      msgs.querySelector(".bot-empty")?.remove();
      msgs.insertAdjacentHTML("beforeend", `<div class="bot-msg bot">${esc(r.text)}</div>`);
      while (msgs.children.length > 6) msgs.firstElementChild.remove();
      msgs.scrollTop = msgs.scrollHeight;
      status.textContent = r.source === "llm" ? "" : "its own lines";
      status.title = r.note || "";
    } catch (e) { status.textContent = e.message; }
    btn.disabled = false;
  };

  $("bd-save").onclick = async () => {
    const status = $("bd-save-st");
    const problem = check();
    if (problem) { status.textContent = problem; return; }
    const btn = $("bd-save");
    btn.disabled = true;
    status.textContent = "Saving…";
    let picture = null;
    if (st.portrait === "upload:new") {
      picture = await renderNow();
      if (!picture?.size || picture.size > opts.picture.max_bytes) {
        status.textContent = `This picture can't be saved in this browser (${Math.ceil((picture?.size || 0) / 1024)} KB as ${picture?.type || "nothing"}; ${opts.picture.max_bytes / 1024} KB at most). Try another picture.`;
        btn.disabled = false;
        return;
      }
    }
    let r;
    try {
      const body = collect();
      r = own ? await api(`/api/bots/${encodeURIComponent(existing.id)}`, { method: "PUT", body }) : await post("/api/bots", body);
    } catch (e) {
      status.textContent = e.message;
      btn.disabled = false;
      return;
    }
    let note = "Start a game to play it.";
    if (picture) {
      status.textContent = "Saving its picture…";
      try {
        await api(`/api/bots/${encodeURIComponent(r.bot.id)}/picture`, { method: "POST", body: picture, headers: { "Content-Type": picture.type } });
      } catch (e) { note = `Its picture wasn't saved: ${e.message}`; }
    }
    if (st.pendingUrl) URL.revokeObjectURL(st.pendingUrl);
    crop.clear();
    toast(`${r.bot.name} is saved. ${note}`, picture && !note.startsWith("Start") ? 7000 : 3500);
    location.hash = `#/play?bot=${encodeURIComponent(r.bot.id)}`;
  };

  // Import: a file a friend exported, or pasted JSON. The server checks it and gives it a new id if needed.
  const importText = async (text) => {
    try {
      const r = await post("/api/bots/import", { text });
      toast(`Imported ${r.bot.name}.`);
      location.hash = `#/play?bot=${encodeURIComponent(r.bot.id)}`;
    } catch (e) { toast(e.message); }
  };
  if ($("bd-imp-go")) {
    $("bd-imp-go").onclick = () => (val("bd-imp") ? importText($("bd-imp").value) : toast("Paste a bot's JSON or choose a file first."));
    $("bd-file").onchange = async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      if (f.size > 512 * 1024) { toast("That file is too big for a bot (512 KB at most, with its picture)."); return; }
      importText(await f.text());
    };
  }

  renderPreview();
  if (existing) {
    fill(existing);
    if (!own) note(`A copy of ${existing.name}. Saving makes it one of your bots; ${existing.name} stays as it is.`, "check");
  }
  if (!existing) $("bd-name").focus();
}
