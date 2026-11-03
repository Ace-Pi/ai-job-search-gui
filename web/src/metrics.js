const STATUS_LABELS = {
  Drafted: 'Drafted',
  Active: 'Active',
  Interview: 'Interview',
  Offer: 'Offer',
  Hired: 'Hired',
  'Rejected/Closed': 'Rejected/Closed',
};

const STATUS_BUCKET = new Map([
  ['drafted', 'Drafted'],
  ['applied', 'Active'],
  ['interview', 'Interview'],
  ['offer', 'Offer'],
  ['hired', 'Hired'],
  ['rejected', 'Rejected/Closed'],
  ['no_response', 'Rejected/Closed'],
  ['offer_declined', 'Rejected/Closed'],
  ['withdrawn', 'Rejected/Closed'],
]);

const FINAL_STATUSES = new Set(['hired', 'rejected', 'no_response', 'offer_declined', 'withdrawn']);
const STAGE = {
  interview: /phone\s+screen|technical\s+interview|case\s+interview|final\s+round/i,
  offer: /offer\s+received/i,
};

export function normalizeStatus(value) {
  const raw = String(value ?? '').trim();
  const canonical = raw.toLowerCase().replace(/[ -]+/g, '_');
  return {
    raw,
    canonical,
    bucket: STATUS_BUCKET.get(canonical) ?? 'Rejected/Closed',
    known: STATUS_BUCKET.has(canonical),
  };
}

function stagesFor(application) {
  return Array.isArray(application?.outcome?.interview_stages)
    ? application.outcome.interview_stages
    : [];
}

function stageIsReached(application, stage) {
  const status = normalizeStatus(application.application_status).canonical;
  const stages = stagesFor(application);
  if (stage === 'applied') return status !== 'drafted';
  if (stage === 'interview') {
    return ['interview', 'offer', 'offer_declined', 'hired'].includes(status) || stages.some((item) => STAGE.interview.test(item) || STAGE.offer.test(item));
  }
  if (stage === 'offer') {
    return ['offer', 'offer_declined', 'hired'].includes(status) || stages.some((item) => STAGE.offer.test(item));
  }
  if (stage === 'hired') return status === 'hired';
  return false;
}

function parseYear(value) {
  const match = String(value ?? '').trim().match(/^(\d{4})(?:-|$)/);
  return match?.[1] ?? '';
}

export function computeMetrics(applications = [], jobs = []) {
  const currentJobs = jobs.filter((job) => String(job.vacancy_status).toLowerCase() !== 'rejected');
  const buckets = Object.fromEntries(Object.keys(STATUS_LABELS).map((key) => [key, 0]));
  const unknownStatuses = new Map();
  for (const application of applications) {
    const status = normalizeStatus(application.application_status);
    buckets[status.bucket] += 1;
    if (!status.known) {
      const label = status.raw || '(blank)';
      unknownStatuses.set(label, (unknownStatuses.get(label) ?? 0) + 1);
    }
  }

  const submitted = applications.filter((app) => normalizeStatus(app.application_status).canonical !== 'drafted');
  const sectors = new Map();
  const channels = new Map([['portal', 0], ['online', 0], ['referral', 0], ['other', 0]]);
  const years = new Map();
  for (const app of submitted) {
    const sector = String(app.sector ?? '').trim();
    if (sector) sectors.set(sector, (sectors.get(sector) ?? 0) + 1);
    const channel = String(app.channel ?? '').trim().toLowerCase();
    const channelBucket = ['portal', 'online', 'referral'].includes(channel) ? channel : 'other';
    channels.set(channelBucket, channels.get(channelBucket) + 1);
    const year = parseYear(app.date);
    if (year) years.set(year, (years.get(year) ?? 0) + 1);
  }

  const funnel = {
    applied: submitted.filter((app) => stageIsReached(app, 'applied')).length,
    interview: submitted.filter((app) => stageIsReached(app, 'interview')).length,
    offer: submitted.filter((app) => stageIsReached(app, 'offer')).length,
    hired: submitted.filter((app) => stageIsReached(app, 'hired')).length,
  };
  const finalApplications = submitted.filter((app) => FINAL_STATUSES.has(normalizeStatus(app.application_status).canonical));
  const rejected = finalApplications.filter((app) => ['rejected', 'no_response'].includes(normalizeStatus(app.application_status).canonical)).length;

  return {
    jobsDiscovered: currentJobs.length,
    vacanciesRanked: currentJobs.filter((job) => job.rank_score !== null && job.rank_score !== undefined || String(job.vacancy_status).toLowerCase() === 'ranked').length,
    applicationsSent: submitted.length,
    drafts: buckets.Drafted,
    statusBuckets: buckets,
    unknownStatuses: [...unknownStatuses].map(([status, count]) => ({ status, count })),
    sectors: [...sectors].map(([label, count]) => ({ label, count })).sort((a, b) => b.count - a.count || a.label.localeCompare(b.label)),
    channels: [...channels].map(([label, count]) => ({ label, count })),
    years: [...years].map(([label, count]) => ({ label, count })).sort((a, b) => b.label.localeCompare(a.label)),
    funnel,
    interviewConversion: submitted.length ? Math.round((funnel.interview / submitted.length) * 100) : null,
    rejectionRate: finalApplications.length ? Math.round((rejected / finalApplications.length) * 100) : null,
  };
}

export function deadlineCategory(value, today = new Date()) {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return 'none';
  const deadline = new Date(`${value}T00:00:00`);
  if (Number.isNaN(deadline.getTime())) return 'none';
  const current = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const dayDelta = Math.ceil((deadline - current) / 86400000);
  if (dayDelta < 0) return 'overdue';
  if (dayDelta <= 7) return 'soon';
  return 'upcoming';
}
