/**
 * Multilayer cache — Layer 2 (in-memory) + Layer 3 (localStorage)
 *                  + Layer 4 (request deduplication).
 *
 * Read order:  L2 memory → L3 localStorage → L4 dedup → backend API
 * Write order: backend result written to both L2 and L3
 * Invalidation clears L2 and L3; any in-flight request completes normally.
 *
 * getProject is L2 + L4 only — the full dataframe is too large for localStorage.
 * getLogs / getVizList / getMlInfo use all three persistence layers.
 */

import ApiService from "../services/api";

const TTL_MS    = 5 * 60 * 1000;
const LS_PREFIX = "clc_";

// ── Layer 2 — in-memory store ────────────────────────────────────────────────

const _store = {
  project: {},
  vizList: {},
  logs:    {},
  mlInfo:  {},
};

function _valid(entry) {
  return entry && Date.now() - entry.ts < TTL_MS;
}

// ── Layer 3 — localStorage helpers ───────────────────────────────────────────

function _lsKey(type, sessionId) {
  return `${LS_PREFIX}${type}_${sessionId}`;
}

function _lsRead(type, sessionId) {
  try {
    const raw = localStorage.getItem(_lsKey(type, sessionId));
    if (!raw) return null;
    const entry = JSON.parse(raw);
    return _valid(entry) ? entry : null;
  } catch {
    return null;
  }
}

function _lsWrite(type, sessionId, data) {
  try {
    localStorage.setItem(
      _lsKey(type, sessionId),
      JSON.stringify({ data, ts: Date.now() }),
    );
  } catch {
    // quota exceeded or private mode — silently skip
  }
}

function _lsDelete(type, sessionId) {
  try {
    localStorage.removeItem(_lsKey(type, sessionId));
  } catch {
    // ignore
  }
}

// ── Layer 4 — in-flight request deduplication ────────────────────────────────
// Maps a cache key → the pending Promise so concurrent callers share one fetch.

const _inflight = {};

function _dedup(key, fetchFn) {
  if (_inflight[key]) return _inflight[key];
  const promise = fetchFn().finally(() => {
    delete _inflight[key];
  });
  _inflight[key] = promise;
  return promise;
}

// ── Cached fetchers ───────────────────────────────────────────────────────────

// getProject — L2 + L4 (no localStorage; dataframe too large)
export function getProject(sessionId) {
  const mem = _store.project[sessionId];
  if (_valid(mem)) return Promise.resolve(mem.data);

  return _dedup(`project:${sessionId}`, async () => {
    const data = await ApiService.getProject(sessionId);
    _store.project[sessionId] = { data, ts: Date.now() };
    return data;
  });
}

// getVizList — L2 + L3 + L4
export function getVizList(sessionId) {
  const mem = _store.vizList[sessionId];
  if (_valid(mem)) return Promise.resolve(mem.data);

  const ls = _lsRead("vizList", sessionId);
  if (ls) {
    _store.vizList[sessionId] = ls;
    return Promise.resolve(ls.data);
  }

  return _dedup(`vizList:${sessionId}`, async () => {
    const data = await ApiService.listVisualizations(sessionId);
    const entry = { data, ts: Date.now() };
    _store.vizList[sessionId] = entry;
    _lsWrite("vizList", sessionId, data);
    return data;
  });
}

// getLogs — L2 + L3 + L4
export function getLogs(sessionId) {
  const mem = _store.logs[sessionId];
  if (_valid(mem)) return Promise.resolve(mem.data);

  const ls = _lsRead("logs", sessionId);
  if (ls) {
    _store.logs[sessionId] = ls;
    return Promise.resolve(ls.data);
  }

  return _dedup(`logs:${sessionId}`, async () => {
    const data = await ApiService.getPreprocessingLogs(sessionId);
    const entry = { data, ts: Date.now() };
    _store.logs[sessionId] = entry;
    _lsWrite("logs", sessionId, data);
    return data;
  });
}

// getMlInfo — L2 + L3 + L4
export function getMlInfo(sessionId) {
  const mem = _store.mlInfo[sessionId];
  if (_valid(mem)) return Promise.resolve(mem.data);

  const ls = _lsRead("mlInfo", sessionId);
  if (ls) {
    _store.mlInfo[sessionId] = ls;
    return Promise.resolve(ls.data);
  }

  return _dedup(`mlInfo:${sessionId}`, async () => {
    const data = await ApiService.getMLSessionInfo(sessionId);
    const entry = { data, ts: Date.now() };
    _store.mlInfo[sessionId] = entry;
    _lsWrite("mlInfo", sessionId, data);
    return data;
  });
}

// ── Layer 5 — prefetching ────────────────────────────────────────────────────
// Called after the current page's critical data is loaded. Warms the cache for
// the other pages during browser idle time so navigation is instant.

const _idle = window.requestIdleCallback
  ? (fn) => window.requestIdleCallback(fn, { timeout: 2000 })
  : (fn) => setTimeout(fn, 300);

export function prefetch(sessionId) {
  if (!sessionId) return;
  _idle(() => getVizList(sessionId).catch(() => {}));
  _idle(() => getLogs(sessionId).catch(() => {}));
  _idle(() => getMlInfo(sessionId).catch(() => {}));
}

// ── Invalidators — clear L2 and L3 ───────────────────────────────────────────
// In-flight requests are left to complete — their result will be stale but
// the next read after completion will re-fetch since the store was cleared.

export function invalidateProject(sessionId) {
  delete _store.project[sessionId];
}

export function invalidateVizList(sessionId) {
  delete _store.vizList[sessionId];
  _lsDelete("vizList", sessionId);
}

export function invalidateLogs(sessionId) {
  delete _store.logs[sessionId];
  _lsDelete("logs", sessionId);
}

export function invalidateMlInfo(sessionId) {
  delete _store.mlInfo[sessionId];
  _lsDelete("mlInfo", sessionId);
}

export function invalidateAll(sessionId) {
  delete _store.project[sessionId];
  delete _store.vizList[sessionId];
  delete _store.logs[sessionId];
  delete _store.mlInfo[sessionId];
  _lsDelete("vizList", sessionId);
  _lsDelete("logs", sessionId);
  _lsDelete("mlInfo", sessionId);
}
