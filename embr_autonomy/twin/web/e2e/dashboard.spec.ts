import { expect, test } from '@playwright/test';
import type { APIRequestContext, Page } from '@playwright/test';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const OUT = process.env.EMBR_E2E_OUT;
const SCREENS = process.env.EMBR_SCREENS;
const measured = (name: string, data: object) => OUT && writeFileSync(join(OUT, `m_${name}.json`), JSON.stringify(data));

interface Probe { frames: () => number[]; calls: () => number; roverMatrix: () => number[] | null; trail: () => number[][]; terrainPosts: () => number | null }
const probe = <T>(page: Page, id: string, f: 'frames' | 'calls' | 'trail' | 'roverMatrix' | 'terrainPosts') =>
  page.evaluate(([i, k]) => ((window as unknown as { __embr: Record<string, Probe> }).__embr[i] as unknown as Record<string, () => unknown>)[k](), [id, f] as const) as Promise<T>;

type State = { t: number; seq: number; robot: { pos_enu: number[]; quat_wxyz: number[] }; supervisor: { estop: boolean; terminal: string | null }; control: { mode: string; source: string };
  values: Record<string, { value: number | null; unit: string }>; tracks: { registered: unknown[] } };
const sid = async (api: APIRequestContext): Promise<string> => (await (await api.get('/api/sessions')).json()).at(-1).session_id;
const state = async (api: APIRequestContext, id: string): Promise<State> => (await api.get(`/api/sessions/${id}/state`)).json();

async function begin(page: Page, o: { scenario?: string; seed?: number; mode?: string; query?: string } = {}): Promise<string> {
  await page.goto(`/?theme=dark${o.query ?? ''}#live`);
  await page.getByTestId('start-scenario').selectOption(o.scenario ?? 'quail-drive');
  await page.getByTestId('start-seed').fill(String(o.seed ?? 2000003));
  await page.getByTestId('start-mode').selectOption(o.mode ?? 'classical');
  await page.getByTestId('start').click();
  await expect(page.getByTestId('mission-state')).toBeVisible({ timeout: 40_000 });
  await expect(page.getByTestId('link')).toHaveText('Simulation');
  return sid(page.request);
}

const problems: string[] = [];
test.beforeEach(({ page }) => {
  problems.length = 0;
  page.on('pageerror', (e) => problems.push(`page error: ${e.message}`));
  page.on('console', (m) => m.type() === 'error' && problems.push(`console: ${m.text()}`));
  page.on('request', (r) => !/^(http|ws):\/\/127\.0\.0\.1|^data:|^blob:/.test(r.url()) && problems.push(`left this computer: ${r.url()}`));
});
test.afterEach(async ({ request }) => {
  for (const s of await (await request.get('/api/sessions')).json()) await request.delete(`/api/sessions/${s.session_id}`);
});

/** Every visible piece of text with a digit in it that is not a labelled value or a marked name. */
const strayNumbers = (page: Page) => page.evaluate(() => {
  const out: string[] = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) {
    const el = w.currentNode.parentElement!;
    const text = w.currentNode.textContent ?? '';
    if (/\d/.test(text) && !el.closest('[data-value], [data-id], option, script, style') && el.checkVisibility()) out.push(text.trim());
  }
  return out;
});
const badValues = (page: Page) => page.evaluate(() => [...document.querySelectorAll<HTMLElement>('[data-value]')].filter((e) => {
  const none = e.dataset.value === 'null';
  return !e.dataset.provenance || none !== (e.textContent === '--') || /NaN|undefined|Infinity/.test(e.textContent ?? '') || !e.title.includes('\n') && e.dataset.provenance !== 'UNAVAILABLE';
}).map((e) => e.outerHTML.slice(0, 200)));

test('live view draws the rover where the simulation has it', async ({ page }) => {
  const id = await begin(page);
  await expect.poll(async () => (await state(page.request, id)).t, { timeout: 30_000 }).toBeGreaterThan(9);
  await page.getByLabel('Pause').first().click();
  await page.waitForTimeout(800);
  const s = await state(page.request, id);
  const m = (await probe<number[]>(page, 'live', 'roverMatrix'))!;
  const [x, y, z] = s.robot.pos_enu;
  expect(Math.hypot(m[12] - x, m[13] - z, m[14] + y)).toBeLessThan(1e-6);
  const [w, a, b, c] = s.robot.quat_wxyz;
  const yaw = Math.atan2(2 * (w * c + a * b), 1 - 2 * (b * b + c * c));
  expect(Math.abs(Math.atan2(-m[2], m[0]) - yaw)).toBeLessThan(0.0018);
  const g = await (await page.request.get(`/api/terrain/session-${id}/manifest`)).json();
  expect(await probe<number>(page, 'live', 'terrainPosts')).toBe(g.grid.nrow * g.grid.ncol);
  expect(problems).toEqual([]);
});

test('a displayed reading equals the backend', async ({ page }) => {
  const id = await begin(page);
  await expect.poll(async () => (await state(page.request, id)).t, { timeout: 30_000 }).toBeGreaterThan(8);
  await page.getByLabel('Pause').first().click();
  await page.waitForTimeout(800);
  const v = (await state(page.request, id)).values;
  const shown = (label: string) => page.locator('.readout', { hasText: label }).first().locator('[data-value]').first();
  for (const [label, key] of [['Heading', 'heading'], ['Position ±', 'position_sigma'], ['Distance to goal', 'distance_to_goal'], ['Driven', 'distance_driven'], ['Nearest obstacle', 'lidar_min']]) {
    const e = v[key];
    expect(e, `backend has ${key}: ${Object.keys(v)}`).toBeDefined();
    expect(Number(await shown(label).getAttribute('data-value')), label).toBe(e.value);
    expect(Math.abs(parseFloat((await shown(label).innerText()).replace(/[^\d.-]/g, '')) - e.value!), label).toBeLessThan(0.51);
  }
  await expect(shown('Battery')).toHaveText('--');
  await expect(page.locator('.readout', { hasText: 'Battery' }).locator('.badge')).toHaveText('UNKNOWN');
  expect(problems).toEqual([]);
});

test('every number on every tab says where it comes from', async ({ page }) => {
  await page.request.post('/api/replays', { data: { scenario: 'quail-drive', seed: 2000003, controller: 'classical' } });
  await begin(page, { scenario: 'quail-search', seed: 11 });
  await page.waitForTimeout(6000);
  await expect.poll(async () => (await (await page.request.get('/api/replays')).json()).length, { timeout: 90_000 }).toBeGreaterThan(0);
  const counts: Record<string, number> = {};
  for (const tab of ['live', 'lab', 'forecast', 'trail', 'replay', 'data']) {
    await page.getByTestId(`tab-${tab}`).click();
    await page.waitForTimeout(2500);
    expect(await strayNumbers(page), tab).toEqual([]);
    expect(await badValues(page), tab).toEqual([]);
    counts[tab] = await page.locator('[data-value]').count();
  }
  expect(counts.live).toBeGreaterThan(25);
  expect(counts.data).toBeGreaterThan(50);
  // the scan can fail
  await page.evaluate(() => document.querySelector('main')!.append('battery 87 %'));
  expect(await strayNumbers(page)).toEqual(['battery 87 %']);
  measured('scan', { labelled_values: counts });
  expect(problems).toEqual([]);
});

test('without a backend the page never shows sample data', async ({ page }) => {
  await page.route('**/api/**', (r) => r.abort());
  await page.goto('/#live');
  await expect(page.getByTestId('offline')).toContainText('No backend');
  await expect(page.getByTestId('link')).toHaveText('No backend');
  expect(await page.locator('[data-value]').count()).toBe(0);
  await page.unroute('**/api/**');
  await expect(page.getByTestId('start')).toBeVisible({ timeout: 10_000 }); // comes back by itself
});

test('keyboard takes over, drives, and stops on release @manual', async ({ page }) => {
  const id = await begin(page);
  await expect.poll(async () => (await state(page.request, id)).values.speed.value, { timeout: 30_000 }).toBeGreaterThan(0.15);
  // The page shows who drives only once the server confirms it, so wait for that instead of expecting it at once.
  await page.getByRole('radio', { name: 'Manual' }).click();
  await expect(page.getByRole('radio', { name: 'Manual' })).toBeChecked({ timeout: 10_000 });
  await expect(page.getByTestId('drive-pad')).toBeVisible();
  const a = await state(page.request, id);
  await page.keyboard.down('KeyS');
  await page.waitForTimeout(4000);
  const b = await state(page.request, id);
  expect(b.control.source).toBe('manual');
  await page.keyboard.up('KeyS');
  await page.waitForTimeout(1500);
  const c = await state(page.request, id);
  expect(Math.hypot(b.robot.pos_enu[0] - a.robot.pos_enu[0], b.robot.pos_enu[1] - a.robot.pos_enu[1])).toBeGreaterThan(0.2);
  expect(Math.abs(c.values.speed.value!)).toBeLessThan(0.05);
  expect(c.control.source).toBe('hold');
  expect(problems).toEqual([]);
});

test('the space bar stops a moving rover and only a reset releases it @manual', async ({ page }) => {
  const id = await begin(page);
  await expect.poll(async () => (await state(page.request, id)).values.speed.value, { timeout: 30_000 }).toBeGreaterThan(0.15);
  const latched = page.evaluate(() => new Promise<number>((done) => {
    let t0 = 0;
    window.addEventListener('keydown', (e) => { if (e.code === 'Space') t0 = performance.now(); }, { capture: true, once: true });
    const look = () => (document.querySelector('[data-testid="estop-reset"]') ? done(performance.now() - t0) : setTimeout(look, 4));
    look();
  }));
  await page.waitForTimeout(100);
  await page.keyboard.press('Space');
  const ms = await latched;
  expect((await state(page.request, id)).supervisor.estop).toBe(true);
  await page.waitForTimeout(600); // the rover coasts to a stand
  const a = await state(page.request, id);
  await expect(page.getByRole('radio', { name: 'Classical' })).toBeDisabled();
  await page.keyboard.down('KeyW');
  await page.waitForTimeout(1500);
  await page.keyboard.up('KeyW');
  const b = await state(page.request, id);
  const moved = Math.hypot(b.robot.pos_enu[0] - a.robot.pos_enu[0], b.robot.pos_enu[1] - a.robot.pos_enu[1]);
  expect(moved).toBeLessThan(0.1);
  measured('estop', { key_to_latched_ms: ms, moved_after_stop_m: moved });
  await page.getByTestId('estop-reset').first().click();
  await expect(page.getByTestId('estop').first()).toBeVisible();
  expect((await state(page.request, id)).control.mode).toBe('hold');
  expect(problems).toEqual([]);
});

test('learned policies are off and say why', async ({ page }) => {
  await begin(page, { mode: 'hold' });
  const all: { name: string; available: boolean; gate: string | null }[] = await (await page.request.get(`/api/sessions/${await sid(page.request)}/controllers`)).json();
  const off = all.filter((c) => c.gate && !c.available);
  expect(all.filter((c) => c.gate)).toHaveLength(3);
  for (const c of off) {
    const row = page.getByTestId(`mode-${c.name}`);
    await expect(row.locator('input')).toBeDisabled();
    await expect(row).toContainText(`${c.gate} not verified`);
  }
  for (const c of all.filter((q) => q.gate && q.available)) await expect(page.getByRole('radio', { name: c.name })).toBeEnabled();
});

test('ground truth is hidden until asked for, and labelled', async ({ page }) => {
  await begin(page, { scenario: 'quail-search', seed: 11 });
  await expect(page.getByTestId('truth-banner')).toHaveCount(0);
  expect(await page.locator('.tag.truth').count()).toBe(0);
  await page.getByTestId('layers').click();
  await expect(page.getByTestId('truth-toggle')).not.toBeChecked();
  await page.getByTestId('truth-toggle').check();
  await expect(page.getByTestId('truth-banner')).toContainText(/ground truth \(debug\)/i);
  await expect(page.locator('.tag.truth')).toHaveCount(3);
  await page.getByTestId('truth-toggle').uncheck();
  await expect(page.getByTestId('truth-banner')).toHaveCount(0);
});

test('a scenario can be changed, saved and started', async ({ page }) => {
  await page.goto('/#lab');
  await page.getByTestId('scenario-list').getByText('Drive to a point', { exact: true }).click();
  await page.getByTestId('scenario-id').fill('Bad Id');
  await expect(page.getByTestId('validation')).not.toHaveText('Valid');
  await page.getByTestId('scenario-id').fill('e2e-drive');
  await page.getByTestId('scenario-title').fill('Drive past a rock');
  const area = (await page.locator('.map svg').first().boundingBox())!;
  await page.locator('.map svg').first().click({ position: { x: 0.5 * area.width, y: 0.6 * area.height } });
  await page.getByRole('button', { name: 'Rock', exact: true }).click();
  await page.locator('.map svg').nth(1).click({ position: { x: 430, y: 380 } });
  await expect(page.getByTestId('validation')).toHaveText('Valid');
  await page.getByTestId('scenario-save').click();
  await expect(page.getByTestId('scenario-list')).toContainText('Drive past a rock');
  const s = await (await page.request.get('/api/scenarios/e2e-drive')).json();
  expect(s.obstacles).toHaveLength(1);
  await page.getByRole('button', { name: 'Start', exact: true }).click();
  await expect(page.getByTestId('mission-state')).toBeVisible({ timeout: 40_000 });
  const w = await (await page.request.get(`/api/sessions/${await sid(page.request)}/world`)).json();
  const o = s.obstacles[0];
  expect(w.rocks.some((r: { x: number; y: number }) => Math.hypot(r.x - o.x, r.y - o.y) < 0.02)).toBe(true);
});

test('a campaign shows counts, an interval and its conditions', async ({ page }) => {
  await page.goto('/#forecast');
  await page.getByLabel('Worlds').fill('2');
  await page.getByRole('button', { name: 'Run campaign' }).click();
  await expect(page.getByTestId('campaign-state')).toHaveText('Done', { timeout: 140_000 });
  const c = (await (await page.request.get('/api/campaigns')).json())[0];
  const k = c.results[0].success.count.value;
  await expect(page.getByTestId('campaign').locator('.head').first()).toContainText(`${k} of 2 finished. 95% interval`);
  await expect(page.getByTestId('conditioning').first()).toContainText('conditional on the uncalibrated model');
  await expect(page.getByTestId('paired')).toContainText('Worlds driven by both');
});

test('two recordings of one world play side by side and replay exactly', async ({ page }) => {
  await page.goto('/#replay');
  await page.getByTestId('record-scenario').selectOption('quail-drive');
  await page.getByTestId('record-seed').fill('2000001');
  await page.getByTestId('record-driver').selectOption('both');
  await page.getByTestId('record').click();
  await expect(page.getByTestId('same-world')).toContainText('Same world', { timeout: 140_000 });
  await expect(page.getByTestId('recording-label')).toHaveText(['Recording', 'Recording']);
  const pose = async (v: string) => {
    await page.getByTestId('scrub').fill(v);
    await page.waitForTimeout(700);
    return (await probe<number[]>(page, 'replayA', 'roverMatrix'))!;
  };
  const [a, b] = [await pose('2'), await pose('12')];
  expect(Math.hypot(a[12] - b[12], a[14] - b[14])).toBeGreaterThan(0.5);
  await page.getByTestId('verify').click();
  await expect(page.getByTestId('verify-result')).toContainText('Exact', { timeout: 90_000 });
});

type Line = [number, number][];
/** Distance from a point to a line of points. */
const offLine = (p: number[], line: Line) => Math.min(...line.slice(1).map((b, i) => {
  const a = line[i];
  const d = [b[0] - a[0], b[1] - a[1]];
  const t = Math.min(1, Math.max(0, ((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]) / Math.max(d[0] ** 2 + d[1] ** 2, 1e-12)));
  return Math.hypot(a[0] + t * d[0] - p[0], a[1] + t * d[1] - p[1]);
}));

test('Pine Trail is drawn where the physics has it, and on the small map', async ({ page }) => {
  const id = await begin(page, { scenario: 'quail-trail', mode: 'hold' });
  const [trails, manifest, world, s] = await Promise.all(['/api/trails/quail_ridge', `/api/terrain/session-${id}/manifest`, `/api/sessions/${id}/world`, `/api/sessions/${id}/state`].map(async (u) => (await page.request.get(u)).json()));
  const mapped: Line = trails.routes.find((r: { name: string }) => r.name === 'pine_trail').xy;
  const { E0, N0 } = manifest.frame;
  let drawn: number[][] = [];
  await expect.poll(async () => (drawn = await probe<number[][]>(page, 'live', 'trail')).length).toBeGreaterThan(50);
  const enu = drawn.map(([x, y, z]) => [x, -z, y]); // three.js to east, north, up, written out independently
  expect(Math.max(...enu.map(([x, y]) => offLine([x + E0, y + N0], mapped)))).toBeLessThan(0.02);
  // The scenario puts the start and the goal on the mapped trail: the rover and the drawn line have to agree about both.
  const flat = enu.map(([x, y]) => [x, y] as [number, number]);
  expect(offLine(s.robot.pos_enu, flat)).toBeLessThan(0.4);
  expect(offLine(world.goal, flat)).toBeLessThan(0.3);
  await expect(page.getByTestId('trail-credit')).toContainText('OpenStreetMap');
  const here = page.getByTestId('minimap-rover');
  expect(Math.abs(Number(await here.getAttribute('data-e')) - (s.robot.pos_enu[0] + E0))).toBeLessThan(0.1);
  expect(Math.abs(Number(await here.getAttribute('data-n')) - (s.robot.pos_enu[1] + N0))).toBeLessThan(0.1);
  await page.getByTestId('minimap-zoom').click();
  await expect(page.getByTestId('minimap')).toContainText('20 m bar');
  await page.getByTestId('layers').click();
  await page.getByLabel('Pine Trail and other ways').uncheck();
  await expect.poll(async () => (await probe<number[][]>(page, 'live', 'trail')).length).toBe(0);
  await expect(page.getByTestId('trail-credit')).toHaveCount(0);
  expect(problems).toEqual([]);
});

test('the ground can be coloured by slope and by forecast risk, with a legend', async ({ page }) => {
  const id = await begin(page, { scenario: 'quail-trail', mode: 'hold' });
  await page.getByTestId('layers').click();
  await page.getByTestId('shade-slope').click();
  const shown = Number(await page.getByTestId('slope-here').locator('[data-value]').getAttribute('data-value'));
  // the same slope worked out here from the heights the physics has: one metre to each side of the rover
  const m = await (await page.request.get(`/api/terrain/session-${id}/manifest`)).json();
  const h = new Float32Array(new Uint8Array(await (await page.request.get(`/api/terrain/session-${id}/heights`)).body()).buffer);
  const [x, y] = (await state(page.request, id)).robot.pos_enu;
  const c = Math.round(x / m.grid.dx + (m.grid.ncol - 1) / 2);
  const r = Math.round((m.grid.nrow - 1) / 2 - y / m.grid.dy);
  const n = Math.round(1 / m.grid.dx);
  const at = (i: number, j: number) => h[i * m.grid.ncol + j];
  const run = 2 * n * m.grid.dx;
  expect(Math.abs(shown - (Math.atan(Math.hypot(at(r, c + n) - at(r, c - n), at(r + n, c) - at(r - n, c)) / run) * 180) / Math.PI)).toBeLessThan(0.01);
  await page.getByTestId('shade-risk').click();
  await expect(page.getByTestId('risk-here')).toContainText('drives failed');
  await expect(page.getByTestId('risk-legend')).toContainText('not the risk for the real rover');
  expect(await strayNumbers(page)).toEqual([]);
  expect(await badValues(page)).toEqual([]);
  await page.getByTestId('shade-height').click();
  await expect(page.getByTestId('risk-legend')).toHaveCount(0);
  expect(problems).toEqual([]);
});

test('the robot camera is marked unavailable', async ({ page }) => {
  await begin(page, { mode: 'hold' });
  await expect(page.getByTestId('camera')).toContainText('Unavailable');
  await expect(page.getByTestId('camera').locator('.badge')).toHaveText('NO DATA');
  expect(await page.getByTestId('camera').locator('img, canvas, video').count()).toBe(0);
});

test('a finished run can be downloaded', async ({ page }) => {
  const { job_id } = await (await page.request.post('/api/replays', { data: { scenario: 'quail-drive', seed: 2000003, controller: 'classical' } })).json();
  await expect.poll(async () => (await (await page.request.get(`/api/jobs/${job_id}`)).json()).state, { timeout: 90_000 }).toBe('done');
  await page.goto('/#replay');
  for (const [name, first] of [['all files', 'PK'], ['CSV', 't (s; SIM_STATE)'], ['JSON', '{"simulation_only":true']]) {
    const [d] = await Promise.all([page.waitForEvent('download'), page.getByTestId('download').first().getByRole('link', { name }).click()]);
    const body = readFileSync(await d.path());
    expect(body.subarray(0, first.length).toString('latin1')).toBe(first);
    expect(d.suggestedFilename()).toMatch(/^quail-drive-.*\.(zip|csv|json)$/);
  }
});

test('finished studies show where drives failed', async ({ page }) => {
  await page.goto('/#forecast');
  await page.getByTestId('study').filter({ hasText: 'trail v1' }).click();
  const map = page.getByTestId('risk-map');
  const risk = await (await page.request.get('/api/forecasts/quail_ridge_trail_v1/risk?scenario=nominal')).json();
  await expect(map.locator('.cell')).toHaveCount(risk.cells.length);
  const k = risk.cells.findIndex((c: { share: number | null }) => c.share !== null);
  await map.locator('.cell').nth(k).focus();
  await expect(page.getByTestId('risk-cell')).toContainText(`${risk.cells[k].failed} of ${risk.cells[k].drives} drives failed`);
  await page.getByTestId('risk-map-scenario').selectOption('slippery');
  const wet = await (await page.request.get('/api/forecasts/quail_ridge_trail_v1/risk?scenario=slippery')).json();
  await expect(map.locator('.cell')).toHaveCount(wet.cells.length);
  expect(await strayNumbers(page)).toEqual([]);
  expect(await badValues(page)).toEqual([]);
  expect(problems).toEqual([]);
});

test('finished studies compare routes', async ({ page }) => {
  await page.goto('/#forecast');
  await page.getByTestId('study').filter({ hasText: 'routes v1' }).click();
  const got = await (await page.request.get('/api/forecasts/quail_ridge_routes_v1/routes')).json();
  await expect(page.getByTestId('route-table').locator('tbody tr')).toHaveCount(got.routes.length * 3); // the ways, then each kind of weather
  expect(await strayNumbers(page)).toEqual([]);
  expect(await badValues(page)).toEqual([]);
  expect(problems).toEqual([]);
});

test('a drive along the whole trail plays back where it happened', async ({ page }) => {
  await page.goto('/#trail');
  await page.getByTestId('trip-pick').first().click();
  const b = (await (await page.request.get('/api/corridors')).json())[0];
  const d = await (await page.request.get(`/api/corridors/${b.set}/${b.scenario}/${b.day}`)).json();
  await expect(page.locator('.tripmaps figure').first().locator('.help')).toHaveCount(d.help_places.length);
  const t = Math.round(d.duration.value / 2);
  await page.getByTestId('trip-scrub').fill(String(t));
  const i = d.track.t.findLastIndex((q: number) => q <= t);
  const rover = page.getByTestId('trip-rover');
  await expect.poll(async () => [Number(await rover.getAttribute('data-e')), Number(await rover.getAttribute('data-n'))]).toEqual([d.track.E[i], d.track.N[i]]);
  await page.getByTestId('trip-play').click();
  await expect.poll(async () => Number(await rover.getAttribute('data-n'))).not.toBe(d.track.N[i]);
  await page.getByTestId('trip-play').click();
  expect(await strayNumbers(page)).toEqual([]);
  expect(await badValues(page)).toEqual([]);
  expect(problems).toEqual([]);
});

test('frame times of the live view while a mission runs', async ({ page }) => {
  await begin(page, { scenario: 'quail-search', seed: 11 });
  await page.waitForTimeout(3000);
  await probe(page, 'live', 'frames');
  await page.waitForTimeout(8000);
  const t = await probe<number[]>(page, 'live', 'frames');
  const dt = t.slice(1).map((v, i) => v - t[i]).sort((x, y) => x - y);
  const renderer = await page.evaluate(() => {
    const gl = document.createElement('canvas').getContext('webgl2')!;
    return String(gl.getParameter(gl.getExtension('WEBGL_debug_renderer_info')!.UNMASKED_RENDERER_WEBGL));
  });
  const q = (p: number) => 1000 / dt[Math.floor(p * (dt.length - 1))];
  measured('fps', { fps_p50: q(0.5), fps_p05: q(0.95), frames: t.length, draw_calls: await probe(page, 'live', 'calls'), renderer, viewport: page.viewportSize(), quality: 'automatic for software rendering: no shadows or antialiasing, simplified rover mesh, 0.75 pixel density',
    note: 'headless browser with software rendering on a shared machine; not the frame rate of a Mac M2' });
  expect(t.length).toBeGreaterThan(20);
  expect(await probe<number>(page, 'live', 'calls')).toBeLessThan(1000);
});

test('screens of every tab in light and dark', async ({ page }) => {
  test.setTimeout(900_000);
  test.skip(!SCREENS, 'EMBR_SCREENS is not set');
  mkdirSync(SCREENS!, { recursive: true });
  for (const controller of ['classical', 'baseline']) await page.request.post('/api/replays', { data: { scenario: 'quail-drive', seed: 2000003, controller } });
  await page.request.post('/api/campaigns', { data: { scenario: 'quail-drive', n: 6, controllers: ['classical', 'baseline'], seed_base: 2000000 } });
  await expect.poll(async () => (await (await page.request.get('/api/campaigns')).json())[0].state, { timeout: 600_000, intervals: [2000] }).toBe('done');
  const id = await begin(page, { scenario: 'quail-search', seed: 11, query: '&quality=high' });
  await page.request.post(`/api/sessions/${id}/speed?speed=4`);
  await expect.poll(async () => (await state(page.request, id)).tracks.registered.length, { timeout: 90_000, intervals: [500] }).toBeGreaterThan(1);
  for (const theme of ['dark', 'light']) {
    for (const tab of ['live', 'lab', 'forecast', 'trail', 'replay', 'data']) {
      await page.goto('about:blank');
      await page.goto(`/?theme=${theme}&quality=high#${tab}`);
      await page.waitForTimeout(3500);
      if (tab === 'replay') {
        const all: { id: string }[] = await (await page.request.get('/api/replays')).json();
        const of = (c: string) => all.find((r) => r.id.startsWith(`quail-drive-2000003-${c}`))!.id;
        await page.getByTestId('pick-a').selectOption(of('classical'));
        await page.getByTestId('pick-b').selectOption(of('baseline'));
        await page.waitForTimeout(3000);
        await page.getByTestId('scrub').fill('20');
        await page.waitForTimeout(1500);
      }
      await page.screenshot({ path: join(SCREENS!, `${tab}-${theme}.png`) });
      expect(existsSync(join(SCREENS!, `${tab}-${theme}.png`))).toBe(true);
    }
  }
});
