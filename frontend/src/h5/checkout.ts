import {
  ApiError,
  H5Api,
  H5_TOKEN_KEY,
  LIVE_ID_KEY,
  SALE_ID_KEY,
  createH5Api,
  h5Api,
} from "../shared/api";

type PayMode = "qrcode" | "wechat_v3" | "mock";
type H5Path = "/customer-buy" | "/orders";

export interface CheckoutConfig {
  pay_mode: PayMode;
  payment_qr_url: string;
  payment_qr_alipay_url?: string | null;
  payment_tip: string;
  company_name: string;
}

interface H5Profile {
  openid: string;
  first_sale_id?: string | null;
  last_receiver_name?: string | null;
  last_receiver_phone?: string | null;
  last_receiver_region?: string | null;
  last_receiver_address?: string | null;
}

export interface H5Session {
  api: H5Api;
  profile: H5Profile;
}

const QR_TOKEN_KEY = "mh_h5_qr_token";
const QR_DEVICE_KEY = "mh_h5_qr_device";
const qrApi = createH5Api(QR_TOKEN_KEY);

export const getCheckoutConfig = () => h5Api.get<CheckoutConfig>("/public/config");

function getAttribution(params: URLSearchParams) {
  const urlSaleId = params.get("saleId");
  const urlLiveId = params.get("liveId");
  if (urlSaleId) localStorage.setItem(SALE_ID_KEY, urlSaleId);
  if (urlLiveId) localStorage.setItem(LIVE_ID_KEY, urlLiveId);
  return {
    saleId: urlSaleId || localStorage.getItem(SALE_ID_KEY) || undefined,
    liveId: urlLiveId || localStorage.getItem(LIVE_ID_KEY) || undefined,
    scene: params.get("scene") || undefined,
  };
}

export function checkoutRoute(path: H5Path, params: URLSearchParams, result?: "paid" | "claimed") {
  const query = new URLSearchParams();
  for (const key of ["saleId", "liveId", "scene"]) {
    const value = params.get(key);
    if (value) query.set(key, value);
  }
  if (result) query.set(result, "1");
  const search = query.toString();
  return search ? `${path}?${search}` : path;
}

function acceptOauthCallback() {
  const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
  if (!token) return;
  localStorage.setItem(H5_TOKEN_KEY, token);
  window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
}

function getQrDevice(): string {
  const saved = localStorage.getItem(QR_DEVICE_KEY);
  if (saved) return saved;

  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  const device = `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  localStorage.setItem(QR_DEVICE_KEY, device);
  return device;
}

async function currentProfile(api: H5Api, tokenKey: string) {
  if (!localStorage.getItem(tokenKey)) return null;
  try {
    return await api.get<H5Profile>("/h5/me");
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) throw error;
    return null;
  }
}

const authRequests = new Map<string, Promise<H5Session | null>>();

function resolveSession(
  mode: PayMode,
  path: H5Path,
  attribution: ReturnType<typeof getAttribution>,
  allowRedirect: boolean,
) {
  const requestKey = JSON.stringify([mode, path, attribution, allowRedirect]);
  const pending = authRequests.get(requestKey);
  if (pending) return pending;

  const request = (async (): Promise<H5Session | null> => {
    if (mode === "qrcode") {
      const profile = await currentProfile(qrApi, QR_TOKEN_KEY);
      if (profile && (profile.first_sale_id || !attribution.saleId)) {
        return { api: qrApi, profile };
      }
      const { token } = await qrApi.post<{ token: string }>("/h5/auth/anonymous", {
        device_id: getQrDevice(),
        ...attribution,
      });
      localStorage.setItem(QR_TOKEN_KEY, token);
      return { api: qrApi, profile: await qrApi.get<H5Profile>("/h5/me") };
    }

    const profile = await currentProfile(h5Api, H5_TOKEN_KEY);
    if (profile && !profile.openid.startsWith("qr_")
      && profile.openid.startsWith("mock_") === (mode === "mock")) {
      return { api: h5Api, profile };
    }
    if (!allowRedirect) return null;

    const query = new URLSearchParams({ path });
    if (attribution.saleId) query.set("saleId", attribution.saleId);
    if (attribution.liveId) query.set("liveId", attribution.liveId);
    const oauth = await h5Api.get<{ mock: boolean; token?: string; auth_url: string }>(
      `/wechat/oauth/url?${query}`,
    );
    if (oauth.mock && oauth.token) {
      localStorage.setItem(H5_TOKEN_KEY, oauth.token);
      return { api: h5Api, profile: await h5Api.get<H5Profile>("/h5/me") };
    }

    window.location.assign(oauth.auth_url);
    return null;
  })().finally(() => authRequests.delete(requestKey));

  authRequests.set(requestKey, request);
  return request;
}

export function getH5Session(config: CheckoutConfig, path: H5Path, params: URLSearchParams) {
  acceptOauthCallback();
  return resolveSession(config.pay_mode, path, getAttribution(params), true);
}

export async function getOrderSessions(config: CheckoutConfig, params: URLSearchParams) {
  if (config.pay_mode === "qrcode" || !localStorage.getItem(QR_DEVICE_KEY)) {
    const session = await getH5Session(config, "/orders", params);
    return session ? [session] : [];
  }

  acceptOauthCallback();
  const attribution = getAttribution(params);
  const [qr, current] = await Promise.allSettled([
    resolveSession("qrcode", "/orders", attribution, false),
    resolveSession(config.pay_mode, "/orders", attribution, false),
  ]);
  const sessions = [qr, current].flatMap((result) =>
    result.status === "fulfilled" && result.value ? [result.value] : [],
  );
  if (sessions.length) return sessions;
  if (qr.status === "rejected" && !(qr.reason instanceof ApiError && qr.reason.status === 404)) {
    throw qr.reason;
  }
  const session = await getH5Session(config, "/orders", params);
  return session ? [session] : [];
}
