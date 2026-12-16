const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

async function main() {
  const requestPath = process.argv[2];
  const outputDir = process.argv[3];
  if (!requestPath || !outputDir) throw new Error('usage: browser_worker.cjs REQUEST OUTPUT_DIR');
  const workflow = JSON.parse(fs.readFileSync(requestPath, 'utf8'));
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH || (fs.existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
    headless: process.env.BROWSER_HEADED !== '1',
    args: ['--no-sandbox'],
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const extracted = {};
  const allowed = new Set(workflow.allowed_hosts);
  function allowedNavigation(url) {
    try {
      const parsed = new URL(url);
      return !parsed.username && !parsed.password && allowed.has(parsed.hostname.toLowerCase()) &&
        (parsed.protocol === 'https:' || (parsed.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(parsed.hostname)));
    } catch { return false; }
  }
  await page.context().route('**/*', async route => {
    const request = route.request();
    if (request.isNavigationRequest() && !allowedNavigation(request.url())) {
      await route.abort('blockedbyclient');
    } else await route.continue();
  });
  function resumePath(name) {
    if (!process.env.AGENT_RESUME_DIR) throw new Error('AGENT_RESUME_DIR is required for uploads');
    if (!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.(pdf|docx)$/i.test(name)) throw new Error('invalid resume filename');
    const root = fs.realpathSync(process.env.AGENT_RESUME_DIR);
    const target = fs.realpathSync(path.join(root, name));
    if (path.dirname(target) !== root || !/\.(pdf|docx)$/i.test(target)) throw new Error('resume escaped configured directory');
    const stat = fs.statSync(target);
    if (!stat.isFile() || stat.size === 0 || stat.size > 10 * 1024 * 1024) throw new Error('invalid resume file size or type');
    return target;
  }
  try {
    for (let index = 0; index < workflow.steps.length; index += 1) {
      const step = workflow.steps[index];
      if (step.action !== 'goto' && !allowedNavigation(page.url())) throw new Error('current page is outside approved hosts');
      if (['fill', 'select', 'check', 'click', 'logout', 'upload'].includes(step.action)) {
        const challenge = await page.locator('iframe[src*="captcha"], [class*="captcha" i], [id*="captcha" i]').count();
        if (challenge) {
          fs.writeFileSync(path.join(outputDir, 'human-action-required.json'), JSON.stringify({status: 'human_action_required', instruction: 'Human verification required before continuing.'}));
          process.exitCode = 20;
          return;
        }
      }
      if (step.action === 'goto') {
        if (!allowedNavigation(step.value)) throw new Error('navigation not approved');
        await page.goto(step.value, { waitUntil: 'domcontentloaded', timeout: 30000 });
      } else if (step.action === 'fill') {
        const value = step.secret_env ? process.env[step.secret_env] : step.value;
        if (value === undefined) throw new Error(`missing secret environment variable: ${step.secret_env}`);
        await page.locator(step.selector).fill(value);
      } else if (step.action === 'upload') {
        await page.locator(step.selector).setInputFiles(resumePath(step.value));
      } else if (step.action === 'inspect') {
        extracted[step.label || 'fields'] = await page.locator('input:not([type=hidden]), select, textarea, button').evaluateAll(elements =>
          elements.filter(el => el.getClientRects().length > 0 || el.type === 'file').slice(0, 100).map(el => ({
            tag: el.tagName.toLowerCase(), type: el.type || '', id: el.id || '', name: el.name || '',
            label: (el.getAttribute('aria-label') || Array.from(el.labels || []).map(x => x.innerText).join(' ') || (el.tagName === 'BUTTON' ? el.innerText : '') || '').slice(0, 200),
            required: Boolean(el.required), options: el.tagName === 'SELECT' ? Array.from(el.options).slice(0, 50).map(x => ({label: x.text.slice(0, 200), value: x.value.slice(0, 200)})) : undefined
          })));
      } else if (step.action === 'select') {
        const value = step.secret_env ? process.env[step.secret_env] : step.value;
        if (value === undefined) throw new Error(`missing value: ${step.secret_env}`);
        await page.locator(step.selector).selectOption(value);
      } else if (step.action === 'click' || step.action === 'logout') {
        await page.locator(step.selector).click();
      } else if (step.action === 'check') {
        await page.locator(step.selector).check();
      } else if (step.action === 'wait_for') {
        await page.locator(step.selector).waitFor({ state: 'visible', timeout: 30000 });
      } else if (step.action === 'extract') {
        extracted[step.label || `step_${index + 1}`] = await page.locator(step.selector).innerText();
      } else if (step.action === 'screenshot') {
        const destination = path.resolve(outputDir, step.value);
        const root = path.resolve(outputDir) + path.sep;
        if (!destination.startsWith(root)) throw new Error('screenshot escaped output directory');
        fs.mkdirSync(path.dirname(destination), { recursive: true });
        await page.screenshot({ path: destination, fullPage: true });
      } else if (step.action === 'human_challenge') {
        const challenge = await page.locator('iframe[src*="captcha"], [class*="captcha" i], [id*="captcha" i]').count();
        if (challenge || process.env.BROWSER_HEADED !== '1') {
          fs.writeFileSync(path.join(outputDir, 'human-action-required.json'), JSON.stringify({
            status: 'human_action_required',
            instruction: step.value || 'Complete the visible human-verification challenge, then resume.',
            url: page.url(),
          }, null, 2));
          process.exitCode = 20;
          return;
        }
      }
    }
    fs.writeFileSync(path.join(outputDir, 'result.json'), JSON.stringify({ status: 'completed', extracted, url: page.url() }, null, 2));
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
