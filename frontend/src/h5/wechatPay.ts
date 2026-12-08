export interface JsapiPayParams {
  qrcode?: false;
  mock?: false;
  appId?: string;
  timeStamp: string;
  nonceStr: string;
  package: string;
  signType: string;
  paySign: string;
}

export type PayParams = JsapiPayParams
  | { qrcode: true; mock?: false; orderNo: string; amountFen: number }
  | { qrcode?: false; mock: true; description?: string };

declare global {
  interface Window {
    WeixinJSBridge?: {
      invoke: (
        api: string,
        params: Record<string, unknown>,
        cb: (res: { err_msg: string }) => void
      ) => void;
    };
  }
}

export function invokeWechatJsapiPay(params: JsapiPayParams): Promise<"ok" | "cancel" | "fail"> {
  return new Promise((resolve) => {
    const trigger = () => {
      if (!window.WeixinJSBridge) {
        resolve("fail");
        return;
      }
      window.WeixinJSBridge.invoke(
        "getBrandWCPayRequest",
        {
          appId: params.appId,
          timeStamp: params.timeStamp,
          nonceStr: params.nonceStr,
          package: params.package,
          signType: params.signType || "RSA",
          paySign: params.paySign,
        },
        (res) => {
          if (res.err_msg === "get_brand_wcpay_request:ok") {
            resolve("ok");
          } else if (res.err_msg === "get_brand_wcpay_request:cancel") {
            resolve("cancel");
          } else {
            resolve("fail");
          }
        }
      );
    };

    if (typeof window.WeixinJSBridge === "undefined") {
      const onReady = () => {
        document.removeEventListener("WeixinJSBridgeReady", onReady);
        trigger();
      };
      document.addEventListener("WeixinJSBridgeReady", onReady, false);
      setTimeout(() => {
        if (typeof window.WeixinJSBridge === "undefined") {
          resolve("fail");
        }
      }, 3000);
    } else {
      trigger();
    }
  });
}
