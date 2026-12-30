/**
 * Centralized, user-safe error handling.
 *
 * Technical failure details — backend URLs, HTTP status text, transport/DNS
 * errors, raw response bodies and stack traces — must never be shown to users.
 * Only a generic, friendly message is surfaced. The full technical cause is
 * preserved on `error.details` / `error.payload` for developers and is logged
 * only when debug logging is enabled.
 *
 * The API clients (api.js, career.js, careerAgentService.js) normalize every
 * error they throw through `userError()`, so `error.message` is already safe to
 * render. `toUserMessage()` is a defensive wrapper for the UI: it collapses any
 * residual technical error to a generic message while preserving intentional
 * backend copy (validation / business errors such as "Invalid credentials").
 */

/** Single generic message for server faults and any non-specific failure. */
export const GENERIC_ERROR = 'Something went wrong. Please try again.';

/** Generic message for transport-level failures (offline, DNS, unreachable). */
export const GENERIC_NETWORK_ERROR =
  "We couldn't reach the server. Please check your connection and try again.";

// Transport-level failures surfaced by fetch (DNS, offline, CORS, refused).
const NETWORK_MESSAGE_RE =
  /failed to fetch|network ?error|load failed|networkerror|err_(name_not_resolved|connection|internet|timed_out|address_unreachable|reset|refused|certificate)|dns/i;

// Messages that look like raw/technical strings from older code paths and must
// never be rendered verbatim.
const TECHNICAL_MESSAGE_RE =
  /^(http \d{3}|request failed|download failed|server (error|returned)|\w*error \(\d{3}\)|failed to fetch|cannot (connect|reach)|unexpected token|<)/i;

/** True when the error is a transport/network failure rather than an HTTP reply. */
export function isNetworkError(error) {
  if (!error) return false;
  if (error.code === 'NETWORK_ERROR') return true;
  // fetch() rejects with a TypeError when the request never completes.
  if (error instanceof TypeError) return true;
  return NETWORK_MESSAGE_RE.test(String(error.message || ''));
}

/**
 * Build an Error whose `message` is safe to show to users. The technical cause
 * is kept on `details` / `payload` (never rendered) and an optional
 * machine-readable `code` / `status` is attached for retry & session logic.
 */
export function userError(message, { code, status, details, payload } = {}) {
  const error = new Error(message || GENERIC_ERROR);
  if (code) error.code = code;
  if (status != null) error.status = status;
  if (details !== undefined) error.details = details;
  if (payload !== undefined) error.payload = payload;
  // Marks the message as already vetted for display.
  error.userSafe = true;
  return error;
}

/**
 * Resolve the single message that should be shown for any error. Never leaks
 * internal details: technical failures collapse to a generic message while
 * intentional backend copy (4xx validation / business errors) is preserved.
 */
export function toUserMessage(error, fallback = GENERIC_ERROR) {
  if (!error) return fallback;
  if (isNetworkError(error)) return GENERIC_NETWORK_ERROR;

  const status = Number(error.status);
  const hasStatus = Number.isFinite(status);

  // Errors produced by the normalized API clients are already safe.
  if (error.userSafe) return error.message || fallback;

  const message = String(error.message || '').trim();
  if (!message) return fallback;

  // Backstop for un-normalized errors: hide anything that looks technical.
  if (TECHNICAL_MESSAGE_RE.test(message)) {
    return hasStatus && status >= 400 ? GENERIC_ERROR : fallback;
  }

  // Otherwise treat the message as intentional product copy.
  return message;
}

export default {
  GENERIC_ERROR,
  GENERIC_NETWORK_ERROR,
  isNetworkError,
  userError,
  toUserMessage,
};