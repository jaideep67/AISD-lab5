import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  ALL_CLASSES,
  ATTACK_CLASSES,
  ATTACK_META,
  SEVERITY_META,
  STATUS_META,
  getAttackMeta,
} from '../src/lib/types.js';
import { getAnalyticsAssetUrl } from '../src/lib/api.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SRC_DIR = path.resolve(__dirname, '../src');

test('ATTACK_CLASSES and ALL_CLASSES match 7-class CyberSentinel v5 model', () => {
  assert.equal(ALL_CLASSES.length, 7);
  assert.equal(ATTACK_CLASSES.length, 6);
  assert.ok(ALL_CLASSES.includes('normal'));
  for (const cls of ['bruteforce', 'scan', 'slowloris', 'synflood', 'udpflood', 'webattack']) {
    assert.ok(ATTACK_CLASSES.includes(cls));
    assert.ok(ATTACK_META[cls]);
  }
  assert.ok(SEVERITY_META.high && SEVERITY_META.medium && SEVERITY_META.low);
  assert.ok(STATUS_META.connected && STATUS_META.running && STATUS_META.paused);
  assert.equal(getAttackMeta('unknown_cls').shortLabel, 'UNKNOWN_CLS');
});

test('getAnalyticsAssetUrl encodes filename safely', () => {
  assert.equal(
    getAnalyticsAssetUrl('confusion_unseen.png'),
    '/api/analytics/assets/confusion_unseen.png'
  );
  assert.equal(
    getAnalyticsAssetUrl('../secret.txt'),
    '/api/analytics/assets/..%2Fsecret.txt'
  );
});

test('all 4 primary pages and required components exist and have default exports', () => {
  const requiredFiles = [
    'pages/LivePage.jsx',
    'pages/SimulationPage.jsx',
    'pages/AnalyticsPage.jsx',
    'pages/TriagePage.jsx',
    'components/Navbar.jsx',
    'components/TerminalPanel.jsx',
    'components/AlertFeed.jsx',
    'components/IncidentTable.jsx',
    'components/ModelComparisonChart.jsx',
    'components/ConfusionMatrixCard.jsx',
    'components/HonestLimitsPanel.jsx',
    'components/TriageCard.jsx',
    'components/AuditLogTable.jsx',
  ];
  for (const rel of requiredFiles) {
    const full = path.join(SRC_DIR, rel);
    assert.ok(fs.existsSync(full), `Missing ${rel}`);
    const content = fs.readFileSync(full, 'utf8');
    assert.match(content, /export default/, `${rel} must export default`);
  }
});

test('AnalyticsPage does not present model_comparison.csv as real performance', () => {
  const modelChart = fs.readFileSync(
    path.join(SRC_DIR, 'components/ModelComparisonChart.jsx'),
    'utf8'
  );
  assert.match(modelChart, /trap_comparison/);
  assert.match(modelChart, /trap/i);
});

test('LivePage VM stream tab renders independently of prior simulated_live state', () => {
  const livePage = fs.readFileSync(path.join(SRC_DIR, 'pages/LivePage.jsx'), 'utf8');
  assert.ok(
    !livePage.includes("selectedTab === 'simulated_live' || liveStatus.source === 'simulated_live'"),
    'VM stream banner must remain accessible even after a simulated_live run'
  );
});
