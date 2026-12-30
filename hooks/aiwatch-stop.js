#!/usr/bin/env node
/*
 * AIWatch 的 ZCode Stop 钩子。
 *
 * 职责：ZCode 结束一轮（Stop 事件）时，把「任务完成、等你下一条指令」这件事
 * 通过本机 HTTP 接口告诉 AIWatch，由 AIWatch 负责收起娱乐窗口、分屏、语音和 QQ 通知。
 *
 * 设计约束：
 * - 永远不能让 ZCode 卡住：所有异常都吞掉，5 秒内退出，退出码 0；
 * - 不依赖第三方包，只用 Node 内置模块；
 * - 从 AIWatch 的 config.json 里读 token 和端口，AIWatch 改了配置也不用重装钩子；
 * - 支持环境变量覆盖：AIWATCH_HOME、AIWATCH_URL、AIWATCH_TOKEN。
 */

'use strict';

const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');

function readStdin() {
  return new Promise((resolve) => {
    let data = '';
    let done = false;
    const finish = () => {
      if (!done) {
        done = true;
        resolve(data);
      }
    };
    try {
      process.stdin.setEncoding('utf8');
      process.stdin.on('data', (chunk) => {
        data += chunk;
        if (data.length > 1024 * 1024) {
          finish();
        }
      });
      process.stdin.on('end', finish);
      process.stdin.on('error', finish);
      setTimeout(finish, 1200);
    } catch (err) {
      finish();
    }
  });
}

function appHomes() {
  const homes = [];
  for (const key of ['AIWATCH2_HOME', 'AIWATCH_HOME']) {
    if (process.env[key]) {
      homes.push(process.env[key]);
    }
  }
  // 脚本通常位于 <数据目录>/hooks/aiwatch-stop.js（便携版数据在 exe 旁边、
  // 安装版在 %LOCALAPPDATA%\\Programs\\AIWatch\\data）。先认自己所在的数据目录，
  // 避免同一台机器上多个数据目录/多个 token 时读错配置。
  homes.push(path.join(__dirname, '..'));
  const local = process.env.LOCALAPPDATA || process.env.APPDATA || os.homedir();
  homes.push(path.join(local, 'AIWatch2'));
  homes.push(path.join(local, 'AIWatch'));
  return homes;
}

function readConfig() {
  const candidates = [];
  for (const home of appHomes()) {
    candidates.push(path.join(home, 'config.json'));
    candidates.push(path.join(home, 'aiwatch.json'));
  }
  for (const file of candidates) {
    try {
      return JSON.parse(fs.readFileSync(file, 'utf8'));
    } catch (err) {
      /* 没装/没配置就跳过 */
    }
  }
  return null;
}

function sessionIdOf(payload) {
  const candidates = [
    payload.session_id,
    payload.sessionId,
    payload.session && payload.session.id,
    payload.conversation_id,
    payload.transcript_path,
  ];
  for (const value of candidates) {
    if (typeof value === 'string' && value.trim()) {
      return path.basename(value.trim()).slice(0, 64);
    }
  }
  return 'zcode';
}

function summarize(payload) {
  const candidates = [payload.summary, payload.message, payload.last_assistant_message, payload.text];
  for (const value of candidates) {
    if (typeof value === 'string' && value.trim()) {
      return value.trim().slice(0, 120);
    }
  }
  return '';
}

function postEvent(url, token, body) {
  return new Promise((resolve) => {
    let target;
    try {
      target = new URL(url);
    } catch (err) {
      resolve(false);
      return;
    }
    const data = Buffer.from(JSON.stringify(body), 'utf8');
    const request = http.request(
      {
        host: target.hostname,
        port: target.port || 80,
        path: target.pathname,
        method: 'POST',
        timeout: 3000,
        headers: {
          'Content-Type': 'application/json',
          'Content-Length': data.length,
          Authorization: `Bearer ${token}`,
        },
      },
      (response) => {
        response.resume();
        resolve(response.statusCode >= 200 && response.statusCode < 300);
      },
    );
    request.on('timeout', () => {
      request.destroy();
      resolve(false);
    });
    request.on('error', () => resolve(false));
    request.end(data);
  });
}

async function main() {
  const raw = await readStdin();
  let hookPayload = {};
  try {
    hookPayload = raw.trim() ? JSON.parse(raw) : {};
  } catch (err) {
    hookPayload = {};
  }
  if (!hookPayload || typeof hookPayload !== 'object') {
    hookPayload = {};
  }

  const config = readConfig() || {};
  const signal = config.signal || {};
  const token = process.env.AIWATCH_TOKEN || signal.token || '';
  if (!token) {
    return;
  }
  let url = process.env.AIWATCH_URL || '';
  if (!url) {
    const port = Number(signal.port) || 17870;
    url = `http://127.0.0.1:${port}/event`;
  }

  const body = {
    source: 'hook',
    agent_id: 'zcode',
    kind: 'done',
    session_id: sessionIdOf(hookPayload),
    summary: summarize(hookPayload) || 'ZCode 已完成本轮',
  };
  await postEvent(url, token, body);
}

main()
  .catch(() => {})
  .finally(() => {
    // 不阻断 ZCode：立刻以 0 退出，不等待未完成的 socket
    setTimeout(() => process.exit(0), 10);
  });
