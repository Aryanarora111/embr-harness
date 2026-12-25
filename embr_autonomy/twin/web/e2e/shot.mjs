// Developer helper: node e2e/shot.mjs URL OUT.png [theme] [js-to-run-in-page] [wait ms]
import { chromium } from '@playwright/test';
const [url, out, theme = 'dark', js = '', wait = '2500', size = '1440x900'] = process.argv.slice(2);
const [width, height] = size.split('x').map(Number);
const b = await chromium.launch({ executablePath: process.env.EMBR_CHROMIUM ?? '/opt/pw-browsers/chromium', args: ['--no-sandbox', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
const p = await b.newPage({ viewport: { width, height } });
p.on('console', (m) => ['error', 'warning'].includes(m.type()) && console.log(m.type(), m.text().slice(0, 300)));
p.on('pageerror', (e) => console.log('pageerror', e.message));
await p.goto(url.replace('?', `?theme=${theme}&`).replace(/^([^?]*)$/, (u) => { const [a, h] = u.split('#'); return `${a}?theme=${theme}${h ? `#${h}` : ''}`; }));
if (js) await new Function('p', `return (async () => { ${js} })()`)(p);
await p.waitForTimeout(Number(wait));
await p.screenshot({ path: out });
await b.close();
