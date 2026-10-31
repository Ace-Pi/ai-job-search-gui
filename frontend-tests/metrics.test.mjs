import test from 'node:test';
import assert from 'node:assert/strict';
import { computeMetrics, deadlineCategory, normalizeStatus } from '../web/src/metrics.js';

test('report buckets keep drafted separate and normalize legacy space spellings', () => {
  const metrics = computeMetrics([
    { application_status: 'drafted' },
    { application_status: 'applied', sector: 'Technology', channel: 'portal', date: '2026-10-01' },
    { application_status: 'no response', sector: 'Technology', channel: 'online', date: '2026' },
    { application_status: 'offer declined', sector: 'Healthcare', channel: 'referral', date: '2025-12-01' },
    { application_status: 'mystery_state', sector: 'Other', channel: 'email', date: '2025' },
  ], [{ vacancy_status: 'ranked', rank_score: 72 }, { vacancy_status: 'new', rank_score: null }]);

  assert.equal(metrics.drafts, 1);
  assert.equal(metrics.applicationsSent, 4);
  assert.deepEqual(metrics.statusBuckets, {
    Drafted: 1, Active: 1, Interview: 0, Offer: 0, Hired: 0, 'Rejected/Closed': 3,
  });
  assert.deepEqual(metrics.unknownStatuses, [{ status: 'mystery_state', count: 1 }]);
  assert.equal(metrics.rejectionRate, 50);
  assert.deepEqual(metrics.sectors, [
    { label: 'Technology', count: 2 }, { label: 'Healthcare', count: 1 }, { label: 'Other', count: 1 },
  ]);
  assert.equal(metrics.vacanciesRanked, 1);
  assert.equal(normalizeStatus('No Response').bucket, 'Rejected/Closed');
});

test('funnel uses outcome stage history even after a rejection and excludes drafts', () => {
  const metrics = computeMetrics([
    { application_status: 'rejected', outcome: { interview_stages: ['Phone screen', 'Technical interview'] } },
    { application_status: 'offer_declined', outcome: { interview_stages: ['Offer received'] } },
    { application_status: 'hired', outcome: { interview_stages: [] } },
    { application_status: 'drafted', outcome: { interview_stages: ['Technical interview'] } },
  ]);
  assert.deepEqual(metrics.funnel, { applied: 3, interview: 3, offer: 2, hired: 1 });
  assert.equal(metrics.interviewConversion, 100);
  assert.equal(metrics.rejectionRate, 33);
});

test('empty denominators remain unavailable and deadlines use explicit dates only', () => {
  const metrics = computeMetrics([{ application_status: 'drafted', date: '2026-10-31' }]);
  assert.equal(metrics.interviewConversion, null);
  assert.equal(metrics.rejectionRate, null);
  assert.equal(deadlineCategory('', new Date('2026-10-31T12:00:00')), 'none');
  assert.equal(deadlineCategory('2026-11-07', new Date('2026-10-31T12:00:00')), 'soon');
  assert.equal(deadlineCategory('2026-10-30', new Date('2026-10-31T12:00:00')), 'overdue');
});
