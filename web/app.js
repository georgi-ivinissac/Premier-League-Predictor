const pages = [
  { id: "browse", title: "League and season browsing", description: "Browse competitions, seasons and scheduled fixtures.", fields: ["competition", "season", "club", "dateRange", "manager", "managerTenure", "condition"], route: (v) => query("/api/fixtures", { competition_id: v.competition_id, season_id: v.season_id, club_id: v.club_id, from: v.from, to: v.to, manager_id: v.manager_id, tenure_id: v.tenure_id, condition: v.condition }) },
  { id: "upcoming", title: "Upcoming predictions", description: "Review upcoming fixtures and saved forecasts where available.", fields: ["competition", "season", "club", "dateRange", "manager", "managerTenure", "condition"], route: (v) => query("/api/fixtures", { competition_id: v.competition_id, season_id: v.season_id, status: "upcoming", club_id: v.club_id, from: v.from, to: v.to, manager_id: v.manager_id, tenure_id: v.tenure_id, condition: v.condition }) },
  { id: "results", title: "Historical results", description: "Explore completed fixtures and settled match scores.", fields: ["competition", "season", "club", "dateRange", "manager", "managerTenure", "condition"], route: (v) => query("/api/fixtures", { competition_id: v.competition_id, season_id: v.season_id, status: "historical", club_id: v.club_id, from: v.from, to: v.to, manager_id: v.manager_id, tenure_id: v.tenure_id, condition: v.condition }) },
  { id: "club-history", title: "Club history", description: "Follow a club across its recorded divisions, seasons and results.", fields: ["club", "date"], route: (v) => `/api/clubs/${encodeURIComponent(v.club_id)}/history${queryString({ as_of: v.as_of })}` },
  { id: "squad", title: "Club squad and ratings", description: "Inspect the dated squad and evidence-backed player and team averages.", fields: ["club", "date"], route: (v) => `/api/clubs/${encodeURIComponent(v.club_id)}/squad${queryString({ as_of: v.as_of })}` },
  { id: "manager-history", title: "Club manager and style history", description: "Review dated manager tenures and supported style profiles.", fields: ["club", "date"], route: (v) => `/api/clubs/${encodeURIComponent(v.club_id)}/manager-history${queryString({ as_of: v.as_of })}` },
  { id: "conditions", title: "Club condition statistics", description: "Compare historical results with recorded condition observations.", fields: ["club", "date"], route: (v) => `/api/clubs/${encodeURIComponent(v.club_id)}/conditions${queryString({ as_of: v.as_of })}` },
  { id: "tactical", title: "Club tactical matchup", description: "Compare supported team style attributes for two clubs.", fields: ["club", "opponent", "date"], route: (v) => `/api/clubs/${encodeURIComponent(v.club_id)}/tactical-matchup${queryString({ opponent_id: v.opponent_id, as_of: v.as_of })}` },
  { id: "transfers", title: "Club transfer suggestions", description: "Inspect manager-fit and transfer feasibility for an explicit or reviewed candidate pool.", fields: ["club", "manager", "candidates", "date"], route: (v) => `/api/clubs/${encodeURIComponent(v.club_id)}/transfers${queryString({ manager_id: v.manager_id, candidate_ids: v.candidate_ids, as_of: v.as_of })}` },
  { id: "player-profile", title: "Player role and style", description: "Inspect a player's supported attributes, role estimates and evidence.", fields: ["player", "date"], route: (v) => `/api/players/${encodeURIComponent(v.player_id)}/profile${queryString({ as_of: v.as_of })}` },
  { id: "player-ratings", title: "Player rating history", description: "Review dated sporting ratings, methods and confidence.", fields: ["player", "date"], route: (v) => `/api/players/${encodeURIComponent(v.player_id)}/ratings${queryString({ as_of: v.as_of })}` },
  { id: "player-suitability", title: "Player manager suitability", description: "Review fit by role against a manager's dated requirements and available evidence.", fields: ["player", "managerRequired", "date"], route: (v) => `/api/players/${encodeURIComponent(v.player_id)}/suitability${queryString({ manager_id: v.manager_id, as_of: v.as_of })}` },
  { id: "player-history", title: "Player club history", description: "Inspect dated registrations and recorded transfers through the selected date.", fields: ["player", "date"], route: (v) => `/api/players/${encodeURIComponent(v.player_id)}/history${queryString({ as_of: v.as_of })}` },
  { id: "player-valuations", title: "Player valuations", description: "Compare dated published values, model estimates, and expected fees with confidence and evidence gaps.", fields: ["player", "date"], route: (v) => `/api/players/${encodeURIComponent(v.player_id)}/valuations${queryString({ as_of: v.as_of })}` },
];

const today = new Date().toISOString().slice(0, 10);
const state = {
  page: pages[0], competitions: [], competitionCoverage: [], enabledCompetitions: null,
  seasons: [], clubs: [], players: [], managers: [], managerTenures: [], refreshTimer: null,
  refreshSeconds: 0, loading: false,
};
const nav = document.querySelector("#navigation");
const form = document.querySelector("#filters");
const notice = document.querySelector("#notice");
const results = document.querySelector("#results");
const settingsDialog = document.querySelector("#settings-dialog");

function setLoading(active, message = "Loading…") {
  state.loading = active;
  form.setAttribute("aria-busy", String(active));
  results.setAttribute("aria-busy", String(active));
  const submit = form.querySelector("button[type='submit']");
  if (submit) submit.disabled = active;
  if (active) {
    notice.className = "notice loading";
    notice.setAttribute("role", "status");
    notice.textContent = message;
  } else if (notice.classList.contains("loading")) {
    notice.className = "notice";
    notice.textContent = "";
  }
}

function queryString(values) {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => { if (value) params.set(key, value); });
  const encoded = params.toString();
  return encoded ? `?${encoded}` : "";
}

function query(path, values) { return `${path}${queryString(values)}`; }

async function request(path) {
  let response;
  try {
    response = await fetch(path, { headers: { Accept: "application/json" } });
  } catch {
    throw new Error("The local service could not be reached. Check that it is running, then retry.");
  }
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error("The service returned an unreadable response. Retry, or inspect the service log.");
  }
  if (!response.ok) throw new Error(payload.error?.message || `Request failed (${response.status})`);
  return payload.data;
}

function optionList(items, valueKey = "id") {
  return items.map((item) => ({ value: item[valueKey], label: item.name || item.label || item[valueKey] }));
}

function enabledCompetitionList() {
  return state.competitions.filter((item) => !state.enabledCompetitions
    || state.enabledCompetitions.includes(item.id));
}

function renderCompetitionSettings() {
  const container = document.querySelector("#competition-settings");
  container.replaceChildren();
  state.competitions.forEach((competition) => {
    const coverage = state.competitionCoverage.find((row) => row.competition_id === competition.id);
    const label = document.createElement("label");
    label.className = "setting-row";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.name = "enabled_competition";
    checkbox.value = competition.id;
    checkbox.checked = !state.enabledCompetitions
      || state.enabledCompetitions.includes(competition.id);
    const description = document.createElement("span");
    description.className = "setting-description";
    const name = document.createElement("strong");
    name.textContent = competition.name;
    const limits = document.createElement("small");
    limits.textContent = coverage?.first_season_start != null
      ? `Observed seasons ${coverage.first_season_start}–${coverage.last_season_start}; ${coverage.fixture_count} fixtures`
      : "No fixture coverage is currently recorded";
    description.append(name, limits);
    label.append(checkbox, description);
    container.append(label);
  });
  const dated = state.competitionCoverage.filter((item) => item.first_fixture_date && item.last_fixture_date);
  const rangeFrom = document.querySelector("#range-from");
  const rangeTo = document.querySelector("#range-to");
  const rangeText = document.querySelector("#range-coverage");
  const minDate = dated.map((item) => item.first_fixture_date).sort()[0] || "";
  const maxDate = dated.map((item) => item.last_fixture_date).sort().at(-1) || "";
  rangeFrom.min = minDate;
  rangeFrom.max = maxDate;
  rangeTo.min = minDate;
  rangeTo.max = maxDate;
  const preferences = readPreferences();
  rangeFrom.value = preferences.historicalRange?.from || minDate;
  rangeTo.value = preferences.historicalRange?.to || maxDate;
  rangeText.textContent = minDate
    ? `Observed canonical fixtures span ${minDate} through ${maxDate}; selected dates cannot extend that range.`
    : "No dated fixtures are available to define a historical range.";
  document.querySelector("#refresh-interval").value = String(readPreferences().refreshSeconds || 0);
}

function updateRefreshTimer() {
  if (state.refreshTimer) clearInterval(state.refreshTimer);
  state.refreshTimer = null;
  if (state.page.id !== "upcoming" || !state.refreshSeconds) return;
  state.refreshTimer = setInterval(() => {
    if (!state.loading) form.requestSubmit();
  }, state.refreshSeconds * 1000);
}

function readPreferences() {
  try {
    return JSON.parse(localStorage.getItem("football-predictor.preferences") || "{}");
  } catch {
    return {};
  }
}

function addField(key, label, options = null, placeholder = "") {
  const wrap = document.createElement("div");
  wrap.className = "field";
  const caption = document.createElement("label");
  caption.htmlFor = `filter-${key}`;
  caption.textContent = label;
  let input;
  if (options) {
    input = document.createElement("select");
    input.append(new Option(`All ${label.toLowerCase()}`, ""));
    options.forEach((item) => input.append(new Option(item.label, item.value)));
  } else {
    input = document.createElement("input");
    input.placeholder = placeholder;
    if (key === "as_of") {
      input.type = "date";
      input.value = today;
    }
  }
  input.id = `filter-${key}`;
  input.name = key;
  wrap.append(caption, input);
  form.append(wrap);
  return input;
}

function renderForm() {
  form.replaceChildren();
  const page = state.page;
  const selectors = {
    competition: () => {
      const input = addField("competition_id", "Competition", optionList(enabledCompetitionList()));
      input.addEventListener("change", async () => {
        try {
          state.seasons = await request(query("/api/seasons", { competition_id: input.value }));
          const season = form.elements.namedItem("season_id");
          if (season) updateSeasonOptions(season);
        } catch (error) { showError(error, () => form.requestSubmit()); }
      });
    },
    season: () => addField("season_id", "Season", optionList(state.seasons, "id")),
    club: () => addField("club_id", "Club", optionList(state.clubs)),
    opponent: () => addField("opponent_id", "Opponent", optionList(state.clubs)),
    player: () => addField("player_id", "Player", optionList(state.players)),
    manager: () => {
      const input = addField("manager_id", "Manager (optional)", optionList(state.managers));
      input.addEventListener("change", async () => {
        try {
          state.managerTenures = await request(query("/api/manager-tenures", { manager_id: input.value }));
          const tenure = form.elements.namedItem("tenure_id");
          if (tenure) updateTenureOptions(tenure);
        } catch (error) { showError(error); }
      });
    },
    managerRequired: () => addField("manager_id", "Manager", optionList(state.managers)),
    managerTenure: () => addField("tenure_id", "Manager tenure (optional)", optionList(
      state.managerTenures.map((item) => ({
        id: item.id, label: `${item.effective_from} – ${item.effective_to || "current"} (${item.club_id})`,
      })))),
    condition: () => addField("condition", "Observed condition", [
      { value: "travel", label: "Travel" },
      { value: "weather", label: "Weather" },
      { value: "pitch", label: "Pitch" },
    ]),
    candidates: () => addField("candidate_ids", "Candidate IDs (optional)", null, "Comma-separated canonical player IDs"),
    date: () => addField("as_of", "As of", null),
    dateRange: () => {
      const from = addField("from", "From", null);
      const to = addField("to", "To", null);
      const range = readPreferences().historicalRange || {};
      from.type = "date";
      from.value = range.from || "";
      to.type = "date";
      to.value = range.to || "";
    },
  };
  page.fields.forEach((field) => selectors[field]());
  const submit = document.createElement("button");
  submit.type = "submit";
  submit.textContent = "Load view";
  form.append(submit);
  form.onsubmit = async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form).entries());
    const route = page.route(values);
    results.replaceChildren();
    setLoading(true);
    try {
      let data;
      if (page.id === "browse" && values.competition_id && values.season_id) {
        const seasonStart = values.season_id.split(":").at(-1);
        const [fixtures, standings] = await Promise.all([
          request(route),
          request(query("/api/standings", {
            competition_id: values.competition_id,
            season_start: seasonStart,
            as_of: today,
          })),
        ]);
        data = { standings, fixtures };
      } else {
        data = await request(route);
      }
      renderData(data, page.title);
    } catch (error) { showError(error); }
    finally { setLoading(false); }
  };
}

function updateSeasonOptions(select) {
  const selected = select.value;
  select.replaceChildren(new Option("All seasons", ""));
  state.seasons.forEach((season) => select.append(new Option(season.label || season.start_year, season.id)));
  select.value = selected;
}

function updateTenureOptions(select) {
  const selected = select.value;
  select.replaceChildren(new Option("All manager tenures", ""));
  state.managerTenures.forEach((tenure) => select.append(new Option(
    `${tenure.effective_from} – ${tenure.effective_to || "current"} (${tenure.club_id})`,
    tenure.id,
  )));
  select.value = selected;
}

function renderNavigation() {
  nav.replaceChildren();
  pages.forEach((page) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = page.title;
    if (page.id === state.page.id) button.setAttribute("aria-current", "page");
    button.addEventListener("click", () => {
      state.page = page;
      document.querySelector("#page-title").textContent = page.title;
      document.querySelector("#page-description").textContent = page.description;
      notice.textContent = "";
      results.replaceChildren();
      renderNavigation();
      renderForm();
      updateRefreshTimer();
    });
    nav.append(button);
  });
}

function displayLabel(key) {
  return ({
    forecast: "Saved forecast",
    result: "Observed result",
    candidates: "Transfer recommendations",
    expected_fee: "Expected-fee estimate",
    estimated_market: "Model-estimated market value",
    published: "Published valuation",
    flags: "Evidence and coverage flags",
  })[key] || key.replaceAll("_", " ");
}

function cellText(value, key = "") {
  if (value === null || value === undefined) return "—";
  if (typeof value !== "object") return String(value);
  if (key === "forecast") {
    return `Saved forecast — home ${value.home_probability}, draw ${value.draw_probability}, away ${value.away_probability}`;
  }
  if (key === "result") {
    return `Observed result — ${value.regular_home_goals}–${value.regular_away_goals}`;
  }
  if (["published", "estimated_market", "expected_fee"].includes(key)) {
    const valuation = value.data || value;
    const label = displayLabel(key);
    const range = valuation.low_amount == null || valuation.high_amount == null
      ? "value unavailable"
      : `${valuation.currency || ""} ${valuation.low_amount}–${valuation.high_amount}`;
    const confidence = valuation.confidence == null ? "confidence unavailable" : `confidence ${valuation.confidence}`;
    return `${label} (${valuation.status || "unknown"}): ${range}; ${confidence}`;
  }
  if (Array.isArray(value.sources) && value.coverage) {
    const sources = value.sources.map((source) => [
      source.provider, source.source,
      source.retrieved_at || source.observed_at,
    ].filter(Boolean).join(" / ")).join("; ");
    const confidence = value.confidence?.value == null
      ? "confidence unavailable"
      : `confidence ${value.confidence.value} (${value.confidence.semantics})`;
    const flags = value.coverage.flags?.length
      ? `coverage ${value.coverage.status}: ${value.coverage.flags.join(", ")}`
      : `coverage ${value.coverage.status}`;
    return [`sources: ${sources || "unavailable"}`, confidence, flags].join(" | ");
  }
  if (value.kickoff?.status === "date_only") {
    return `Date only: ${value.kickoff.date} (kickoff time unavailable)`;
  }
  if (value.kickoff?.status === "unknown") {
    return value.kickoff.date
      ? `Date recorded: ${value.kickoff.date} (kickoff time not verified)`
      : "Kickoff date and time unavailable";
  }
  if (value.kickoff?.status === "known") {
    const formatted = new Intl.DateTimeFormat(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      timeZoneName: "short",
    }).format(new Date(value.kickoff.instant_utc));
    const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return `${formatted} (${timeZone})`;
  }
  if (value.scheduled_utc || value.actual_utc) {
    const instant = value.scheduled_utc || value.actual_utc;
    const formatted = new Intl.DateTimeFormat(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      timeZoneName: "short",
    }).format(new Date(instant));
    const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return `${formatted} (${timeZone})`;
  }
  for (const key of ["name", "label", "club", "player_id", "manager_id", "value", "status", "effective_date", "scheduled_date", "actual_date"]) {
    if (value[key] !== undefined && (typeof value[key] !== "object" || value[key] === null)) return String(value[key]);
  }
  return JSON.stringify(value);
}

function renderArray(items, label, parent) {
  const card = document.createElement("article");
  card.className = "result-card";
  const heading = document.createElement("h2");
  heading.textContent = `${displayLabel(label)} (${items.length})`;
  card.append(heading);
  if (!items.length) {
    const empty = document.createElement("p");
    empty.className = "empty-inline";
    empty.textContent = "No records are available for this selection.";
    card.append(empty);
    parent.append(card);
    return;
  }
  if (items.every((item) => item?.fixture && item.kickoff)) {
    const list = document.createElement("div");
    list.className = "fixture-list";
    items.forEach((item) => {
      const fixture = item.fixture;
      const match = document.createElement("article");
      match.className = "fixture-card";
      const title = document.createElement("h3");
      title.textContent = `${item.home?.name || fixture.home_club_id} vs ${item.away?.name || fixture.away_club_id}`;
      const context = document.createElement("p");
      context.className = "fixture-context";
      context.textContent = [item.competition?.name, item.season?.label].filter(Boolean).join(" · ");
      const kickoff = document.createElement("p");
      kickoff.className = "fixture-kickoff";
      kickoff.textContent = cellText({ kickoff: item.kickoff });
      match.append(title, context, kickoff);
      const details = document.createElement("dl");
      details.className = "fixture-details";
      const values = [
        ["Observed result", item.result ? cellText(item.result, "result") : "No saved result"],
        ["Saved forecast", item.forecast ? cellText(item.forecast, "forecast") : "No saved forecast"],
        ["Evidence", item.evidence ? cellText(item.evidence) : "Source metadata unavailable"],
      ];
      values.forEach(([labelText, value]) => {
        const wrapper = document.createElement("div");
        const term = document.createElement("dt");
        term.textContent = labelText;
        const description = document.createElement("dd");
        description.textContent = value;
        wrapper.append(term, description);
        details.append(wrapper);
      });
      match.append(details);
      list.append(match);
    });
    card.append(list);
    parent.append(card);
    return;
  }
  if (items.length && items.every((item) => item && typeof item === "object" && !Array.isArray(item))) {
    const columns = [...new Set(items.flatMap((item) => Object.keys(item)))];
    const table = document.createElement("table");
    table.className = "data-table";
    const head = document.createElement("thead");
    const headerRow = document.createElement("tr");
    columns.forEach((key) => {
      const th = document.createElement("th");
      th.scope = "col";
      th.textContent = displayLabel(key);
      headerRow.append(th);
    });
    head.append(headerRow);
    const body = document.createElement("tbody");
    items.forEach((item) => {
      const row = document.createElement("tr");
      columns.forEach((key) => {
        const cell = document.createElement("td");
        cell.textContent = cellText(item[key], key);
        row.append(cell);
      });
      body.append(row);
    });
    table.append(head, body);
    card.append(table);
  } else {
    const pre = document.createElement("pre");
    pre.textContent = JSON.stringify(items, null, 2);
    card.append(pre);
  }
  parent.append(card);
}

function renderObject(value, label, parent, depth = 0) {
  if (value === null || value === undefined) return;
  if (Array.isArray(value)) {
    renderArray(value, label, parent);
    return;
  }
  if (typeof value !== "object") {
    const p = document.createElement("p");
    p.textContent = `${label}: ${String(value)}`;
    parent.append(p);
    return;
  }
  const card = document.createElement("article");
  card.className = "result-card";
  const heading = document.createElement("h2");
  heading.textContent = label;
  card.append(heading);
  if (Array.isArray(value.flags) && value.flags.length) {
    const flags = document.createElement("ul");
    flags.className = "data-flags";
    value.flags.forEach((flag) => {
      const item = document.createElement("li");
      item.textContent = flag.replaceAll("_", " ");
      flags.append(item);
    });
    card.append(flags);
  }
  const fields = document.createElement("dl");
  fields.className = "data-list";
  const children = [];
  Object.entries(value).forEach(([key, child]) => {
    if (key === "flags") return;
    if (child && typeof child === "object") {
      children.push([key, child]);
      return;
    }
    const wrapper = document.createElement("div");
    const term = document.createElement("dt");
    term.textContent = displayLabel(key);
    const detail = document.createElement("dd");
    detail.textContent = cellText(child, key);
    wrapper.append(term, detail);
    fields.append(wrapper);
  });
  if (fields.childElementCount) card.append(fields);
  parent.append(card);
  if (depth < 3) children.forEach(([key, child]) => renderObject(child, key.replaceAll("_", " "), parent, depth + 1));
}

function renderData(data, title) {
  if (!data || (Array.isArray(data) && data.length === 0)) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "No records are available for this selection. Try widening the filters or selecting another competition.";
    results.append(empty);
    return;
  }
  const heading = state.page.id === "transfers"
    ? "Transfer recommendations (model suggestions; not transfer reports)"
    : title;
  renderObject(data, heading, results);
}

function showError(error, retry) {
  notice.className = "notice error";
  notice.setAttribute("role", "alert");
  notice.textContent = error.message || "The request could not be completed.";
  results.replaceChildren();
  const panel = document.createElement("div");
  panel.className = "request-error";
  const message = document.createElement("p");
  message.textContent = "No results were shown because this request failed.";
  panel.append(message);
  if (retry) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Retry";
    button.addEventListener("click", retry);
    panel.append(button);
  }
  results.append(panel);
}

async function initialize() {
  setLoading(true, "Loading competitions and available records…");
  try {
    const catalog = await request("/api/browser-catalog");
    const { competitions, competition_coverage: competitionCoverage, clubs, players, managers } = catalog;
    state.competitions = competitions;
    state.competitionCoverage = competitionCoverage;
    const saved = localStorage.getItem("football-predictor.preferences");
    if (saved) {
      const preferences = JSON.parse(saved);
      state.enabledCompetitions = Array.isArray(preferences.enabledCompetitions)
        ? preferences.enabledCompetitions.filter((id) => competitions.some((item) => item.id === id))
        : null;
      state.refreshSeconds = [0, 30, 300, 900].includes(preferences.refreshSeconds)
        ? preferences.refreshSeconds : 0;
    }
    state.clubs = clubs;
    state.players = players;
    state.managers = managers;
    renderCompetitionSettings();
    renderNavigation();
    renderForm();
  } catch (error) {
    showError(error, initialize);
  } finally {
    setLoading(false);
  }
}

document.querySelector("#open-settings").addEventListener("click", () => settingsDialog.showModal());
document.querySelectorAll(".dialog-close").forEach((button) => {
  button.addEventListener("click", () => settingsDialog.close());
});
document.querySelector("#settings-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const selected = [...document.querySelectorAll(
    "#competition-settings input[name='enabled_competition']:checked")].map((input) => input.value);
  const from = document.querySelector("#range-from").value;
  const to = document.querySelector("#range-to").value;
  const minimum = document.querySelector("#range-from").min;
  const maximum = document.querySelector("#range-from").max;
  if ((from && to && from > to) || (from && (from < minimum || from > maximum))
      || (to && (to < minimum || to > maximum))) {
    showError(new Error("Choose a historical range within observed fixture coverage."));
    return;
  }
  state.enabledCompetitions = selected.length === state.competitions.length
    ? null : selected;
  const previous = readPreferences();
  const refreshSeconds = Number(document.querySelector("#refresh-interval").value);
  localStorage.setItem("football-predictor.preferences", JSON.stringify({
    ...previous, enabledCompetitions: selected, historicalRange: { from, to }, refreshSeconds,
  }));
  state.refreshSeconds = refreshSeconds;
  renderForm();
  updateRefreshTimer();
  settingsDialog.close();
});

initialize();
