import fs from 'node:fs';
import path from 'node:path';
import { chromium } from '@playwright/test';

const ROOT = path.resolve(process.cwd());
const PARCOURS_FILE = path.join(ROOT, 'generator', 'parcours.json');
const CONTEXT_DIR = path.join(ROOT, 'context');

const WEB_URL = process.env.WEB_URL ?? 'http://localhost:3000';
const ADMIN_URL = process.env.ADMIN_URL ?? 'http://localhost:3001';
const API_URL = process.env.API_URL ?? 'http://127.0.0.1:4000/api';

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'admin@randzmedical.com';
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? 'Admin@RZ2024!';
const CLIENT_EMAIL = process.env.E2E_CLIENT_EMAIL ?? 'client.e2e@rzmedical.test';
const CLIENT_PASSWORD = process.env.E2E_CLIENT_PASSWORD ?? 'Client@RZ2024!';

function parseArgs(argv) {
  const args = { ids: [], url: null, app: null, auth: 'none', out: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--ids' && argv[i + 1]) {
      args.ids = argv[++i].split(',').map((s) => s.trim()).filter(Boolean);
    } else if (a === '--url' && argv[i + 1]) {
      args.url = argv[++i];
    } else if (a === '--app' && argv[i + 1]) {
      args.app = argv[++i];
    } else if (a === '--auth' && argv[i + 1]) {
      args.auth = argv[++i];
    } else if (a === '--out' && argv[i + 1]) {
      args.out = argv[++i];
    }
  }
  return args;
}

async function loginApi(endpoint, payload) {
  const res = await fetch(`${API_URL}${endpoint}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`Échec login ${endpoint} (${res.status}): ${text}`);
  }
  return res.json();
}

async function extractPage(browser, { id, app, route, auth }, authCache) {
  const baseURL = app === 'admin' ? ADMIN_URL : WEB_URL;
  const targetUrl = route.startsWith('http') ? route : `${baseURL}${route}`;
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });

  if (auth === 'admin') {
    if (!authCache.admin) {
      authCache.admin = await loginApi('/auth/login', {
        email: ADMIN_EMAIL,
        password: ADMIN_PASSWORD,
      });
    }
    const { token, user } = authCache.admin;
    await context.addInitScript(
      ({ t, u }) => {
        localStorage.setItem('rzm_token', t);
        localStorage.setItem('rzm_user', JSON.stringify(u));
      },
      { t: token, u: user }
    );
  } else if (auth === 'client') {
    if (!authCache.client) {
      authCache.client = await loginApi('/client-auth/login', {
        email: CLIENT_EMAIL,
        motDePasse: CLIENT_PASSWORD,
      });
    }
    const { token, user } = authCache.client;
    await context.addInitScript(
      ({ t, u }) => {
        localStorage.setItem('rz_token', t);
        localStorage.setItem('rz_user', JSON.stringify(u));
      },
      { t: token, u: user }
    );
  }

  const page = await context.newPage();
  try {
    const response = await page.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 25_000 });
    await page.waitForLoadState('networkidle', { timeout: 8_000 }).catch(() => {});

    const ariaSnapshot = await page.locator('body').ariaSnapshot().catch(() => '');
    const interactive = await page.evaluate(() => {
      const elements = [];
      const selector = 'a, button, input, select, textarea, h1, h2, h3';
      for (const el of document.querySelectorAll(selector)) {
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 && rect.height === 0) continue;
        const text = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim();
        elements.push({
          tag: el.tagName.toLowerCase(),
          role: el.getAttribute('role') || undefined,
          type: el.getAttribute('type') || undefined,
          name: text.slice(0, 80) || undefined,
          placeholder: el.getAttribute('placeholder') || undefined,
          href: el.getAttribute('href') || undefined,
          required: el.hasAttribute('required') || undefined,
          testId: el.getAttribute('data-testid') || undefined,
        });
        if (elements.length >= 60) break;
      }
      return elements;
    });

    return {
      id,
      app,
      requestedUrl: targetUrl,
      finalUrl: page.url(),
      httpStatus: response ? response.status() : null,
      title: await page.title(),
      auth,
      extractedAt: new Date().toISOString(),
      ariaSnapshot: ariaSnapshot.slice(0, 12000),
      interactiveElements: interactive,
    };
  } finally {
    await context.close();
  }
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const browser = await chromium.launch({ headless: true });
  const authCache = {};

  try {
    if (args.url) {
      const result = await extractPage(
        browser,
        {
          id: 'adhoc',
          app: args.app ?? 'web',
          route: args.url,
          auth: args.auth,
        },
        authCache
      );
      if (args.out) {
        fs.mkdirSync(path.dirname(args.out), { recursive: true });
        fs.writeFileSync(args.out, JSON.stringify(result, null, 2), 'utf-8');
      } else {
        console.log(JSON.stringify(result, null, 2));
      }
      return;
    }

    const allParcours = JSON.parse(fs.readFileSync(PARCOURS_FILE, 'utf-8'));
    const targets = args.ids.length
      ? allParcours.filter((p) => args.ids.includes(p.id))
      : allParcours;

    for (const p of targets) {
      const outDir = path.join(CONTEXT_DIR, p.app);
      fs.mkdirSync(outDir, { recursive: true });
      const outFile = path.join(outDir, `${p.id}.json`);
      try {
        const data = await extractPage(browser, p, authCache);
        fs.writeFileSync(outFile, JSON.stringify(data, null, 2), 'utf-8');
        console.log(`✅ Contexte extrait : ${p.id} -> ${path.relative(ROOT, outFile)} (${data.httpStatus})`);
      } catch (err) {
        console.error(`❌ Échec extraction ${p.id} (${p.route}): ${err.message}`);
      }
    }
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
