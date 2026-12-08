// =======================
// API Configuration
// =======================

// Same-origin /api in production (Vercel) and via Vite proxy in local dev.
// Never falls back to localhost in production.
const API_BASE = (import.meta.env.VITE_API_URL || "/api").replace(/\/+$/, "");

// Aligned with Vercel's 60s function limit so backend controlled 504/503 responses arrive cleanly.
const REQUEST_TIMEOUT = 60000;

let unauthorizedHandler = null;

export function setUnauthorizedHandler(handler) {
    unauthorizedHandler = handler;
}

// =======================
// Generic Request Helper
// =======================

async function request(endpoint, options = {}) {
    const controller = new AbortController();

    const timeout = setTimeout(() => {
        controller.abort();
    }, REQUEST_TIMEOUT);

    const token = localStorage.getItem("token");
    const headers = {
        ...options.headers,
    };
    if (token) {
        headers["Authorization"] = `Bearer ${token}`;
    }

    try {
        const response = await fetch(`${API_BASE}${endpoint}`, {
            ...options,
            headers,
            signal: controller.signal,
        });

        clearTimeout(timeout);

        let data = {};
        try {
            data = await response.json();
        } catch {
            // Ignore empty or non-JSON body
        }

        if (response.status === 401 && !endpoint.startsWith("/auth/login") && !endpoint.startsWith("/auth/register")) {
            localStorage.removeItem("token");
            if (typeof unauthorizedHandler === "function") {
                unauthorizedHandler();
            }
        }

        if (!response.ok) {
            let message = data.error || `Request failed (${response.status})`;
            if (response.status === 429) {
                const retryAfterHeader = response.headers.get("Retry-After");
                const retrySeconds = Number(data.retry_after || retryAfterHeader || 0);
                if (retrySeconds > 0 && !String(message).includes("second")) {
                    message = `${message} (Retry in ${retrySeconds}s)`;
                }
            }
            const err = new Error(message);
            err.status = response.status;
            throw err;
        }

        return data;
    } catch (err) {
        clearTimeout(timeout);

        if (err.name === "AbortError") {
            throw new Error("Request timed out. Please try again.");
        }

        throw err;
    }
}

// =======================
// Auth Services
// =======================

export async function loginUser(email, password) {
    return request("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
    });
}

export async function registerUser(email, password) {
    return request("/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
    });
}

export async function getCurrentUser() {
    return request("/auth/me");
}

// =======================
// Chat
// =======================

export async function sendMessage(question, actionId = null) {
    return request("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            question,
            action_id: actionId,
        }),
    });
}

export async function getHistory() {
    return request("/history");
}

// =======================
// Signed Direct-to-Storage PDF Upload & Indexing
// =======================

export async function initUpload(file) {
    return request("/upload/init", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            filename: file.name,
            file_size: file.size,
            mime_type: file.type || "application/pdf",
        }),
    });
}

export async function uploadFileToSignedUrl(signedUrl, file) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT);

    try {
        const response = await fetch(signedUrl, {
            method: "PUT",
            headers: {
                "Content-Type": "application/pdf",
            },
            body: file,
            signal: controller.signal,
        });

        clearTimeout(timeout);

        if (!response.ok) {
            let errMsg = `Direct storage upload failed (${response.status}).`;
            try {
                const errData = await response.json();
                errMsg = errData.message || errData.error || errMsg;
            } catch {
                // Ignore non-JSON error
            }
            throw new Error(errMsg);
        }
    } catch (err) {
        clearTimeout(timeout);
        if (err.name === "AbortError") {
            throw new Error("PDF upload timed out. Please try again.");
        }
        throw err;
    }
}

export async function completeUpload(filename) {
    return request("/upload/complete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename }),
    });
}

export async function abortUpload(filename) {
    return request("/upload/abort", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename }),
    });
}

export async function indexDocumentBatch(filename) {
    return request(`/documents/${encodeURIComponent(filename)}/index`, {
        method: "POST",
    });
}

// =======================
// Documents
// =======================

export async function getDocuments() {
    return request("/documents");
}

export async function deleteDocument(filename) {
    return request(`/documents/${encodeURIComponent(filename)}`, {
        method: "DELETE",
    });
}

// =======================
// Reset Conversation
// =======================

export async function resetChat() {
    return request("/reset", {
        method: "POST",
    });
}

// =======================
// Health Check
// =======================

export async function healthCheck() {
    return request("/health");
}
