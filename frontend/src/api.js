export const API_BASE = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";
const API_REQUEST_TIMEOUT_MS = 30000;

function createRequestTimeoutError() {
  const error = new Error(
    "The backend did not respond within 30 seconds. Check that the TravelMind API server is responsive, then retry."
  );
  error.code = "REQUEST_TIMEOUT";
  return error;
}

export async function apiRequest(path, options = {}) {
  const requestUrl = `${API_BASE}${path.startsWith("/") ? "" : "/"}${path}`;

  const controller = new AbortController();
  const externalSignal = options.signal;
  const abortFromExternalSignal = () => controller.abort(externalSignal.reason);
  if (externalSignal?.aborted) {
    controller.abort(externalSignal.reason);
  } else {
    externalSignal?.addEventListener("abort", abortFromExternalSignal, { once: true });
  }
  const timeoutId = setTimeout(() => controller.abort(), API_REQUEST_TIMEOUT_MS);
  let response;
  try {
    try {
      response = await fetch(requestUrl, {
        ...options,
        signal: controller.signal,
        headers: {
          Accept: "application/json",
          ...(options.headers || {}),
        },
      });
    } catch {
      if (externalSignal?.aborted) {
        throw externalSignal.reason || new DOMException("Request aborted.", "AbortError");
      }
      if (controller.signal.aborted) {
        throw createRequestTimeoutError();
      }

      const unreachableError = new Error(
        "Backend is unreachable. Please check that the TravelMind API server is running."
      );
      unreachableError.code = "BACKEND_UNREACHABLE";
      throw unreachableError;
    }

    const contentType = response.headers.get("content-type") || "";
    let payload;

    if (contentType.includes("application/json")) {
      try {
        payload = await response.json();
      } catch {
        if (externalSignal?.aborted) {
          throw externalSignal.reason || new DOMException("Request aborted.", "AbortError");
        }
        if (controller.signal.aborted) {
          throw createRequestTimeoutError();
        }
        payload = null;
      }
    } else {
      try {
        payload = await response.text();
      } catch {
        if (externalSignal?.aborted) {
          throw externalSignal.reason || new DOMException("Request aborted.", "AbortError");
        }
        if (controller.signal.aborted) {
          throw createRequestTimeoutError();
        }
        payload = null;
      }
    }

    if (!response.ok) {
      let message = "The backend returned an error.";

      if (Array.isArray(payload?.detail)) {
        const detailMessage = payload.detail
          .map((item) => {
            const locParts = Array.isArray(item.loc) ? item.loc.filter(Boolean) : [];
            const location = locParts.length > 1 ? locParts.slice(1).join(".") : locParts.join(".");
            const msg = item.msg || "Invalid input";
            return location ? `${location}: ${msg}` : msg;
          })
          .join("; ");
        message = detailMessage || message;
      } else if (typeof payload?.detail === "string") {
        message = payload.detail;
      } else if (typeof payload === "string" && payload.trim()) {
        message = payload.trim();
      }

      const apiError = new Error(message);
      apiError.code = "BACKEND_ERROR";
      apiError.status = response.status;
      throw apiError;
    }

    return payload ?? undefined;
  } finally {
    clearTimeout(timeoutId);
    externalSignal?.removeEventListener("abort", abortFromExternalSignal);
  }
}
