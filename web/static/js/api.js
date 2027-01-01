// Talks to the server. Every failure becomes an ApiError with a message that
// can be shown to the student as it is.

export class ApiError extends Error {
  constructor(message, status, body = {}) {
    super(message);
    this.status = status;
    this.fields = body.fields || {};      // { field_name: "what is wrong" }
    this.problems = body.problems || [];  // scheduling conflicts the student can accept
    this.body = body;
  }
}

let profileId;
export function bindProfile(id) { profileId = id; }

async function request(method, path, body, signal) {
  const options = { method, headers: {}, signal };
  if (profileId) options.headers["X-Semesterly-Account"] = profileId;
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(`/api${path}`, options);
  } catch {
    throw new ApiError("Could not reach Semesterly, so nothing was saved. Check that it is still running, then try again.", 0);
  }
  if (response.status === 401 && !path.startsWith("/account")) location.reload();
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(data.error || "Something went wrong. Try again.", response.status, data);
  return data;
}

export const get = (path) => request("GET", path);
export const post = (path, body = {}, signal) => request("POST", path, body, signal);
export const put = (path, body) => request("PUT", path, body);
export const patch = (path, body) => request("PATCH", path, body);
export const del = (path) => request("DELETE", path);

// A form gets one id when it opens. Pressing Save twice sends the same id, and
// the server keeps a single copy.
export const newId = () => crypto.randomUUID();
