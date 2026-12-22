const base = import.meta.env.VITE_API_BASE || "/api";
export async function request(path, body, signal, method = body === undefined ? "GET" : "POST") {
  const res = await fetch(base + path, {
    method,
    headers: body === undefined ? undefined : {"Content-Type": "application/json"},
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
  let data;
  try { data = await res.json(); } catch { throw new Error("The backend returned an invalid response."); }
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request failed. Please try again.");
  return data;
}
