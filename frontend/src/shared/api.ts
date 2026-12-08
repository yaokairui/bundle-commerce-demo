export const H5_TOKEN_KEY = "mh_h5_token";
export const ADMIN_TOKEN_KEY = "mh_admin_token";
export const ADMIN_USER_KEY = "mh_admin_user";
export const SALE_ID_KEY = "mh_sale_id";
export const LIVE_ID_KEY = "mh_live_id";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  tokenKey?: string
): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (tokenKey) {
    const token = localStorage.getItem(tokenKey);
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }
  const resp = await fetch(`/api${path}`, { ...options, headers });
  if (!resp.ok) {
    let detail = `请求失败 (${resp.status})`;
    try {
      const data = await resp.json();
      detail = data.detail || data.message || detail;
    } catch {
      // ignore
    }
    throw new ApiError(detail, resp.status);
  }
  return resp.json() as Promise<T>;
}

export function createH5Api(tokenKey: string) {
  return {
    get: <T>(path: string) => request<T>(path, { method: "GET" }, tokenKey),
    post: <T>(path: string, body?: unknown) =>
      request<T>(
        path,
        { method: "POST", body: body !== undefined ? JSON.stringify(body) : undefined },
        tokenKey
      ),
    upload: <T>(path: string, formData: FormData) =>
      request<T>(path, { method: "POST", body: formData }, tokenKey),
  };
}

export type H5Api = ReturnType<typeof createH5Api>;
export const h5Api = createH5Api(H5_TOKEN_KEY);

export const adminApi = {
  get: <T>(path: string) => request<T>(path, { method: "GET" }, ADMIN_TOKEN_KEY),
  post: <T>(path: string, body?: unknown) =>
    request<T>(
      path,
      { method: "POST", body: body !== undefined ? JSON.stringify(body) : undefined },
      ADMIN_TOKEN_KEY
    ),
  put: <T>(path: string, body?: unknown) =>
    request<T>(
      path,
      { method: "PUT", body: body !== undefined ? JSON.stringify(body) : undefined },
      ADMIN_TOKEN_KEY
    ),
  upload: <T>(path: string, formData: FormData) =>
    request<T>(path, { method: "POST", body: formData }, ADMIN_TOKEN_KEY),
  downloadBlob: async (path: string, filename: string) => {
    const token = localStorage.getItem(ADMIN_TOKEN_KEY);
    const resp = await fetch(`/api${path}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!resp.ok) throw new ApiError("导出失败", resp.status);
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};
