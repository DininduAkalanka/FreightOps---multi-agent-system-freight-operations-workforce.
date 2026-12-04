import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");

function collectFiles(dir, exts) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      out.push(...collectFiles(full, exts));
    } else if (exts.some((ext) => entry.name.endsWith(ext))) {
      out.push(full);
    }
  }
  return out;
}

test("TC-31: rendered Next.js index.html satisfies WCAG landmark, heading, and table semantics", () => {
  const htmlPath = path.join(webRoot, ".next", "server", "app", "index.html");
  assert.ok(
    fs.existsSync(htmlPath),
    "Expected .next/server/app/index.html (run pnpm run build before pnpm run test)",
  );
  const html = fs.readFileSync(htmlPath, "utf8");

  assert.match(html, /<html[^>]+lang="en"/i, "Missing lang='en' attribute on <html>");
  assert.match(html, /href="#main-content"/i, "Missing skip-to-main-content link");
  assert.match(html, /<main[^>]+id="main-content"/i, "Missing <main id='main-content'> landmark");
  assert.match(
    html,
    /<aside[^>]+aria-label="Primary workspace navigation"/i,
    "Missing labeled sidebar landmark",
  );
  assert.match(html, /<nav\b/i, "Missing <nav> landmark");

  const h1Matches = html.match(/<h1\b/gi) ?? [];
  assert.equal(h1Matches.length, 1, `Expected exactly 1 <h1>, found ${h1Matches.length}`);

  assert.match(html, /<th[^>]+scope="col"/i, "Tables must declare <th scope='col'> headers");
  assert.doesNotMatch(html, /tabindex=["'][1-9]/i, "Positive tabindex values break keyboard order");
});

test("TC-31/TC-35: frontend TSX components avoid clickable divs, untyped buttons, and WebStorage tokens", () => {
  const srcFiles = collectFiles(path.join(webRoot, "src"), [".ts", ".tsx"]);
  assert.ok(srcFiles.length >= 5, "Expected frontend TypeScript files under src/");

  for (const filePath of srcFiles) {
    const content = fs.readFileSync(filePath, "utf8");
    const rel = path.relative(webRoot, filePath);
    assert.doesNotMatch(
      content,
      /<div[^>]*onClick=/i,
      `${rel}: clickable <div> breaks keyboard accessibility; use <button type="button">`,
    );
    assert.doesNotMatch(
      content,
      /<button(?![^>]*type=)/i,
      `${rel}: <button> missing explicit type= attribute`,
    );
    assert.doesNotMatch(
      content,
      /\b(?:localStorage|sessionStorage)\.(?:getItem|setItem|removeItem|clear)\b/,
      `${rel}: browser WebStorage access forbidden for session tokens (SEC-01)`,
    );
    if (content.includes("overflow-x-auto")) {
      assert.match(
        content,
        /tabIndex=\{0\}/,
        `${rel}: scrollable overflow-x-auto container must include tabIndex={0} for keyboard access (WCAG 2.1.1)`,
      );
    }
  }
});

test("TC-35: Next.js config sets defensive security and CSP headers", () => {
  const cfgPath = path.join(webRoot, "next.config.ts");
  const cfg = fs.readFileSync(cfgPath, "utf8");
  assert.match(cfg, /poweredByHeader:\s*false/);
  assert.match(cfg, /X-Content-Type-Options.*nosniff/);
  assert.match(cfg, /X-Frame-Options.*DENY/);
  assert.match(cfg, /Content-Security-Policy/);
  assert.match(cfg, /frame-ancestors 'none'/);
});
