#!/usr/bin/env node
// AIWatch 2.0 · official WeChat ilink bridge.
// Uses Tencent's open-source @tencent-weixin/openclaw-weixin channel primitives.
// Stdio protocol: one JSON object per line in, one JSON object per line out.
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const plugin = path.join(here, "node_modules", "@tencent-weixin", "openclaw-weixin", "dist", "src");
const load = (rel) => import(new URL("file:///" + path.join(plugin, rel).replaceAll("\\", "/")).href);

const sdk = await import("openclaw/plugin-sdk/account-id").catch(() => null);
const api = await load("api/api.js");
const accounts = await load("auth/accounts.js");
const inbound = await load("messaging/inbound.js");
const send = await load("messaging/send.js");
const syncBuf = await load("storage/sync-buf.js");

const FIXED = "https://ilinkai.weixin.qq.com";
const BOT_TYPE = "3";
const sendEvent = (event, data = {}) => process.stdout.write(JSON.stringify({ event, ...data }) + "\n");
const reply = (id, payload = {}) => process.stdout.write(JSON.stringify({ id, ...payload }) + "\n");
const errText = (e) => String(e?.message || e || "未知错误");
const normalizeId = (raw) => {
  if (sdk?.normalizeAccountId) return sdk.normalizeAccountId(raw);
  return String(raw || "").replaceAll("@", "-").replaceAll(".", "-").replaceAll(":", "-").toLowerCase();
};
const mask = (v) => { const s = String(v || ""); return s.length <= 6 ? "***" : s.slice(0, 3) + "***" + s.slice(-3); };

let login = null; // {sessionKey, qrcode, qrcodeUrl, startedAt, status, verifyCode, closed}
let pollAbort = null;
let updatesAbort = null;
let lastRenderedStatus = "";

function activeAccountId() {
  const ids = accounts.listIndexedWeixinAccountIds();
  return ids.length ? ids[ids.length - 1] : null;
}
function accountInfo() {
  const id = activeAccountId();
  if (!id) return { connected: false, configured: false };
  const data = accounts.loadWeixinAccount(id);
  if (!data?.token) return { connected: false, configured: false };
  inbound.restoreContextTokens(id);
  const userId = data.userId || "";
  let paired = false;
  if (userId) paired = Boolean(inbound.getContextToken(id, userId));
  return { connected: true, configured: true, paired, account_id: id, user_id: userId, user_masked: mask(userId) };
}

async function startUpdatesLoop(accountId) {
  if (updatesAbort) { try { updatesAbort.abort(); } catch {} }
  updatesAbort = new AbortController();
  const data = accounts.loadWeixinAccount(accountId);
  if (!data?.token) return;
  const baseUrl = (data.baseUrl || FIXED).replace(/\/$/, "");
  const syncFile = syncBuf.getSyncBufFilePath(accountId);
  let buf = syncBuf.loadGetUpdatesBuf(syncFile) || "";
  sendEvent("connection.connecting", { account_id: accountId });
  while (!updatesAbort.signal.aborted) {
    try {
      const resp = await api.getUpdates({ baseUrl, token: data.token, timeoutMs: 25000, get_updates_buf: buf, abortSignal: updatesAbort.signal });
      if (resp?.ret && resp.ret !== 0) throw new Error(resp.errmsg || `getupdates ret=${resp.ret}`);
      if (resp?.get_updates_buf) { buf = resp.get_updates_buf; try { syncBuf.saveGetUpdatesBuf(syncFile, buf); } catch {} }
      for (const msg of (resp?.msgs || [])) {
        const from = String(msg?.from_user_id || "");
        const token = String(msg?.context_token || "");
        if (!from || !token) continue;
        inbound.setContextToken(accountId, from, token);
        // Auto-pair the human who owns this scan session: first inbound sender is bound as owner.
        let saved = accounts.loadWeixinAccount(accountId) || { token: data.token };
        if (!saved.userId) {
          accounts.saveWeixinAccount(accountId, { token: data.token, baseUrl: data.baseUrl, userId: from });
        }
        try { sendEvent("pair.completed", { account_id: accountId, user_masked: mask(from), message: "微信提醒已绑定，可发送测试消息" }); } catch {}
      }
      sendEvent("connection.connected", { account_id: accountId, paired: Boolean(accountInfo().paired) });
    } catch (e) {
      if (updatesAbort.signal.aborted) break;
      sendEvent("connection.error", { message: errText(e) });
      await new Promise((r) => setTimeout(r, 3000));
    }
  }
}

async function pollLogin() {
  const cur = login;
  if (!cur || cur.closed) return;
  try {
    const params = new URLSearchParams({ qrcode: cur.qrcode });
    if (cur.verifyCode) params.set("verify_code", cur.verifyCode);
    const raw = await api.apiGetFetch({ baseUrl: FIXED, endpoint: `ilink/bot/get_qrcode_status?${params.toString()}`, timeoutMs: 35000, label: "pollQRStatus" });
    if (login !== cur || cur.closed) return;
    const res = JSON.parse(raw);
    const status = String(res.status || "wait");
    cur.status = status;
    if (["wait", "scaned", "need_verifycode", "scaned_but_redirect", "expired"].includes(status)) {
      if (status !== lastRenderedStatus) {
        lastRenderedStatus = status;
        if (status === "scaned") sendEvent("login.scanned", {});
        if (status === "need_verifycode") sendEvent("login.verify_required", { message: "请输入手机微信上显示的数字验证码" });
        if (status === "expired") { sendEvent("login.expired", {}); await qrLoginStart(true); return; }
      }
    }
    if (status === "scaned_but_redirect" && res.redirect_host) {
      // Official API may redirect polling to a region host; retry next loop against redirect host.
      cur.redirectBase = `https://${res.redirect_host}`;
    }
    if (status === "confirmed") {
      if (!res.bot_token || !res.ilink_bot_id) throw new Error("微信登录响应不完整");
      const id = normalizeId(res.ilink_bot_id);
      accounts.saveWeixinAccount(id, { token: res.bot_token, baseUrl: res.baseurl || FIXED, userId: res.ilink_user_id });
      accounts.registerWeixinAccountId(id);
      cur.closed = true;
      login = null;
      lastRenderedStatus = "";
      sendEvent("login.connected", { account_id: id, paired: false, message: "扫码成功。请向机器人发送 1 条消息完成绑定" });
      void startUpdatesLoop(id);
      return;
    }
    if (status === "binded_redirect") {
      cur.closed = true; login = null; lastRenderedStatus = "";
      sendEvent("login.connected", { ...accountInfo(), message: "微信已连接" });
      const id = activeAccountId(); if (id) void startUpdatesLoop(id);
      return;
    }
    if (status === "verify_code_blocked") {
      cur.closed = true; login = null; lastRenderedStatus = "";
      sendEvent("login.error", { message: "验证码多次错误，请稍后重试" });
      return;
    }
    if (status === "wait") await new Promise((r) => setTimeout(r, 1200));
    else if (status !== "scaned") await new Promise((r) => setTimeout(r, 600));
    if (login === cur && !cur.closed) void pollLogin();
  } catch (e) {
    if (login !== cur || cur.closed) return;
    sendEvent("connection.connecting", { message: "等待微信服务器响应…" });
    await new Promise((r) => setTimeout(r, 1500));
    if (login === cur && !cur.closed) void pollLogin();
  }
}

async function qrLoginStart(force = false) {
  if (login && !login.closed && !force) { reply(0, { ok: true, qr: login.qrUrl, status: login.status, session: login.sessionKey }); return; }
  if (login) login.closed = true;
  login = null; lastRenderedStatus = "";
  const tokens = [];
  for (const id of accounts.listIndexedWeixinAccountIds()) {
    const t = accounts.loadWeixinAccount(id)?.token?.trim(); if (t) tokens.push(t);
  }
  const raw = await api.apiPostFetch({ baseUrl: FIXED, endpoint: `ilink/bot/get_bot_qrcode?bot_type=${BOT_TYPE}`, body: JSON.stringify({ local_token_list: tokens }), timeoutMs: 20000, label: "fetchQRCode" });
  const data = JSON.parse(raw);
  if (!data.qrcode || !data.qrcode_img_content) throw new Error("官方接口未返回二维码");
  login = { sessionKey: crypto.randomUUID(), qrcode: data.qrcode, qrUrl: data.qrcode_img_content, startedAt: Date.now(), status: "wait", closed: false, verifyCode: "" };
  sendEvent("login.qr_ready", { qr: login.qrUrl, status: "wait" });
  void pollLogin();
}

const handlers = {
  async "health.check"() { return { ok: true, bridge: "aiwatch-wechat", node: process.version, official_plugin: "2.4.10", openclaw: "2026.12.14" }; },
  async "account.status"() { return { ok: true, ...accountInfo(), state_dir: process.env.OPENCLAW_STATE_DIR || "" }; },
  async "login.start"() { await qrLoginStart(true); return { ok: true, qr: login?.qrUrl, status: login?.status || "wait" }; },
  async "login.refresh"() { await qrLoginStart(true); return { ok: true, qr: login?.qrUrl }; },
  async "login.cancel"() { if (login) login.closed = true; login = null; return { ok: true }; },
  async "login.verify"(args) {
    const code = String(args?.code || "").trim();
    if (!login) throw new Error("登录会话已结束");
    if (!/^\d{1,8}$/.test(code)) throw new Error("请输入数字验证码");
    login.verifyCode = code; return { ok: true };
  },
  async "pair.status"() { return { ok: true, ...accountInfo() }; },
  async "pair.start"() { return { ok: true, ...accountInfo() }; },
  async "notification.test"(args) { return await handlers["notification.send"](args || { text: "AIWatch 微信提醒测试：连接正常。" }); },
  async "notification.send"(args) {
    const info = accountInfo();
    if (!info.connected) throw new Error("微信未连接，请先扫码");
    if (!info.user_id) throw new Error("请先在微信里给机器人发送一条消息完成绑定");
    inbound.restoreContextTokens(info.account_id);
    const contextToken = inbound.getContextToken(info.account_id, info.user_id);
    if (!contextToken) throw new Error("尚未收到你的微信消息，请先向机器人发送任意消息");
    const data = accounts.loadWeixinAccount(info.account_id);
    const res = await send.sendMessageWeixin({ to: info.user_id, text: String(args?.text || "AI 任务已完成，等待下一条指令。"), opts: { baseUrl: data.baseUrl || FIXED, token: data.token, contextToken, accountId: info.account_id } });
    return { ok: true, messageId: res.messageId, serverMessageId: res.serverMessageId || "" };
  },
  async "account.logout"() {
    if (updatesAbort) updatesAbort.abort();
    const id = activeAccountId();
    if (id) { accounts.clearWeixinAccount(id); accounts.unregisterWeixinAccountId(id); inbound.clearContextTokensForAccount(id); }
    return { ok: true, message: "已断开微信" };
  },
  async "bridge.shutdown"() { setTimeout(() => process.exit(0), 50); return { ok: true }; },
};

// stdout is reserved for the bridge protocol. Silence SDK console noise into stderr.
const origLog = console.log; console.log = (...a) => console.error(...a); console.warn = (...a) => console.error(...a);

const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
rl.on("line", (line) => {
  const s = line.trim(); if (!s) return;
  let msg; try { msg = JSON.parse(s); } catch { return; }
  const id = msg.id ?? 0; const method = String(msg.method || "");
  const fn = handlers[method];
  if (!fn) { reply(id, { ok: false, error: { code: "E_METHOD", message: `未知方法 ${method}` } }); return; }
  Promise.resolve().then(() => fn(msg.args || {})).then((res) => reply(id, res)).catch((e) => reply(id, { ok: false, error: { code: "E_BRIDGE", message: errText(e) } }));
});
rl.on("close", async () => { if (updatesAbort) updatesAbort.abort(); process.exit(0); });

// Boot: if already logged in, restore inbound context and watch for new messages.
const boot = accountInfo();
sendEvent("bridge.ready", { connected: boot.connected, paired: boot.paired });
if (boot.connected) void startUpdatesLoop(boot.account_id);
