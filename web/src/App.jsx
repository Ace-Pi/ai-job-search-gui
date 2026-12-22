import React, { useEffect, useMemo, useState } from 'react';
import { computeMetrics, deadlineCategory, normalizeStatus } from './metrics.js';
import { ActionLauncher, ActivityPanel, WorkflowButton } from './workflows.jsx';
import { snapshotMatchesStatus, workspaceDescription } from './mode.js';

const NAV = [
  { id: 'dashboard', label: 'Dashboard', icon: 'grid' },
  { id: 'jobs', label: 'Jobs', icon: 'briefcase' },
  { id: 'applications', label: 'Applications', icon: 'file' },
  { id: 'documents', label: 'Documents', icon: 'folder' },
];

const STATUS_ORDER = ['Drafted', 'Active', 'Interview', 'Offer', 'Hired', 'Rejected/Closed'];
const STATUS_COLORS = {
  Drafted: '#8c94a6',
  Active: '#5478e8',
  Interview: '#e6a73b',
  Offer: '#8b6ed0',
  Hired: '#35a477',
  'Rejected/Closed': '#db6c6c',
};

function Icon({ name, size = 18 }) {
  const common = { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true };
  const paths = {
    grid: <><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/></>,
    briefcase: <><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5.5A1.5 1.5 0 0 1 9.5 4h5A1.5 1.5 0 0 1 16 5.5V7M3 12h18M10 12v2h4v-2"/></>,
    file: <><path d="M6 3.5h8l4 4V20a.5.5 0 0 1-.5.5h-11A.5.5 0 0 1 6 20z"/><path d="M14 3.5V8h4M9 12h6M9 16h6"/></>,
    folder: <><path d="M3.5 7.5A1.5 1.5 0 0 1 5 6h5l2 2h7A1.5 1.5 0 0 1 20.5 9.5v9A1.5 1.5 0 0 1 19 20H5a1.5 1.5 0 0 1-1.5-1.5z"/><path d="M4 10h16"/></>,
    search: <><circle cx="10.8" cy="10.8" r="6.2"/><path d="m15.4 15.4 4.2 4.2"/></>,
    arrow: <><path d="M5 12h14M13 6l6 6-6 6"/></>,
    external: <><path d="M13 5h6v6M19 5l-9 9"/><path d="M18 13v5.5a.5.5 0 0 1-.5.5h-12a.5.5 0 0 1-.5-.5v-12a.5.5 0 0 1 .5-.5H11"/></>,
    close: <><path d="m6 6 12 12M18 6 6 18"/></>,
    spark: <><path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="m19 16 .8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z"/></>,
    calendar: <><rect x="3.5" y="5.5" width="17" height="15" rx="2"/><path d="M7.5 3.5v4M16.5 3.5v4M3.5 10h17M8 14h2M14 14h2M8 17h2"/></>,
    check: <path d="m5 12 4 4L19 6"/>,
  };
  return <svg {...common}>{paths[name] ?? paths.file}</svg>;
}

function formatDate(value) {
  if (!value) return '—';
  const parsed = new Date(`${value.slice(0, 10)}T00:00:00`);
  return Number.isNaN(parsed.getTime()) ? value : new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }).format(parsed);
}

function channelLabel(value) {
  const normalized = String(value ?? '').trim();
  if (!normalized) return 'Other';
  return normalized.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function StatusBadge({ value }) {
  const status = normalizeStatus(value);
  return <span className={`status-badge status-${status.bucket.toLowerCase().replace(/[^a-z]+/g, '-')}`} title={status.raw || 'Unknown status'}>{status.raw || 'Unknown'}</span>;
}

function VacancyBadge({ value }) {
  const raw = value || 'unknown';
  return <span className={`vacancy-badge vacancy-${String(raw).toLowerCase().replace(/[^a-z]+/g, '-')}`}>{String(raw).replaceAll('_', ' ')}</span>;
}

function FitBadge({ value }) {
  if (!value) return <span className="muted">—</span>;
  const fit = String(value).toLowerCase();
  return <span className={`fit-badge fit-${fit}`}>{fit}</span>;
}

function MetricCard({ label, value, detail, icon, tone = 'blue' }) {
  return <article className={`metric-card tone-${tone}`}>
    <div className="metric-card-top"><span>{label}</span><span className="metric-icon"><Icon name={icon} size={17}/></span></div>
    <strong>{value}</strong>
    {detail && <small>{detail}</small>}
  </article>;
}

function Panel({ title, eyebrow, action, children, className = '' }) {
  return <section className={`panel ${className}`}>
    <div className="panel-heading">
      <div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}<h2>{title}</h2></div>
      {action}
    </div>
    {children}
  </section>;
}

function DonutChart({ buckets }) {
  const entries = STATUS_ORDER.map((label) => ({ label, value: buckets[label] ?? 0, color: STATUS_COLORS[label] }));
  const total = entries.reduce((sum, entry) => sum + entry.value, 0);
  const circumference = 2 * Math.PI * 39;
  let offset = 0;
  return <div className="donut-layout">
    <svg className="donut-chart" viewBox="0 0 112 112" role="img" aria-label={`Status breakdown: ${entries.map((item) => `${item.value} ${item.label}`).join(', ')}`}>
      <circle cx="56" cy="56" r="39" fill="none" stroke="#edf0f5" strokeWidth="14"/>
      {entries.filter((entry) => entry.value > 0).map((entry) => {
        const length = total ? (entry.value / total) * circumference : 0;
        const segment = <circle key={entry.label} cx="56" cy="56" r="39" fill="none" stroke={entry.color} strokeWidth="14" strokeDasharray={`${length} ${circumference - length}`} strokeDashoffset={-offset} transform="rotate(-90 56 56)" />;
        offset += length;
        return segment;
      })}
      <text x="56" y="52" textAnchor="middle" className="donut-total">{total}</text>
      <text x="56" y="67" textAnchor="middle" className="donut-caption">applications</text>
    </svg>
    <div className="legend-list">
      {entries.map((entry) => <div className="legend-row" key={entry.label}><span className="legend-dot" style={{ background: entry.color }}/><span>{entry.label}</span><strong>{entry.value}</strong></div>)}
    </div>
  </div>;
}

function BarChart({ items, color = '#647fe4', ariaLabel, emptyLabel = 'No application data yet' }) {
  const rows = items.filter((item) => item.count > 0);
  if (!rows.length) return <div className="chart-empty">{emptyLabel}</div>;
  const width = 540;
  const height = Math.max(rows.length * 35 + 8, 72);
  const labelWidth = 174;
  const barWidth = width - labelWidth - 48;
  const max = Math.max(...rows.map((item) => item.count));
  return <svg className="bar-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={ariaLabel}>
    {rows.map((item, index) => {
      const y = index * 35 + 6;
      const valueWidth = Math.max(3, (item.count / max) * barWidth);
      return <g key={item.label}>
        <text x="0" y={y + 15} className="bar-label">{item.label.length > 25 ? `${item.label.slice(0, 22)}…` : item.label}</text>
        <rect x={labelWidth} y={y} width={barWidth} height="18" rx="7" className="bar-track"/>
        <rect x={labelWidth} y={y} width={valueWidth} height="18" rx="7" fill={color}/>
        <text x={labelWidth + barWidth + 10} y={y + 14} className="bar-value">{item.count}</text>
      </g>;
    })}
  </svg>;
}

function FunnelChart({ funnel }) {
  const items = [
    { label: 'Applied', count: funnel.applied, color: '#7890e6' },
    { label: 'Interview', count: funnel.interview, color: '#e6a73b' },
    { label: 'Offer', count: funnel.offer, color: '#9a7bd8' },
    { label: 'Hired', count: funnel.hired, color: '#35a477' },
  ];
  const max = Math.max(1, ...items.map((item) => item.count));
  return <div className="funnel-chart" role="img" aria-label={`Application funnel: ${items.map((item) => `${item.label} ${item.count}`).join(', ')}`}>
    {items.map((item, index) => <div className="funnel-row" key={item.label}>
      <span className="funnel-step">{String(index + 1).padStart(2, '0')}</span>
      <span className="funnel-label">{item.label}</span>
      <div className="funnel-track"><span style={{ width: `${(item.count / max) * 100}%`, background: item.color }}/></div>
      <strong>{item.count}</strong>
    </div>)}
    <p className="chart-note">Counts include stage history recorded in outcome files.</p>
  </div>;
}

function DeadlineLabel({ value }) {
  const category = deadlineCategory(value);
  if (!value) return <span className="muted">—</span>;
  return <span className={`deadline-value deadline-${category}`}>{category === 'soon' ? '● ' : category === 'overdue' ? '! ' : ''}{formatDate(value)}</span>;
}

function DocumentLink({ document, onOpen }) {
  return <button className="document-link" type="button" onClick={() => onOpen(document)}>
    <span className={`document-type document-type-${document.extension.slice(1)}`}>{document.extension.slice(1).toUpperCase()}</span>
    <span className="document-link-copy"><strong>{document.title}</strong><small>{document.path.split('/').at(-1)}</small></span>
    <Icon name="arrow" size={16}/>
  </button>;
}

function SourceDocumentPreview({ document, instanceId }) {
  const [source, setSource] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setSource('');
    setError('');
    fetch(`/api/documents/${encodeURIComponent(document.id)}/content`, { signal: controller.signal, headers: { 'X-Bridge-Instance': instanceId || '' } })
      .then((response) => { if (!response.ok) throw new Error('This file is no longer available.'); return response.text(); })
      .then((value) => setSource(value))
      .catch((reason) => { if (reason.name !== 'AbortError') setError(reason.message || 'Could not load this source file.'); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [document.id]);

  if (loading) return <div className="source-loading">Loading local source…</div>;
  if (error) return <div className="source-loading source-error">{error}</div>;
  return <pre className="source-preview">{source}</pre>;
}

function DocumentViewer({ document, onClose, instanceId }) {
  if (!document) return null;
  const url = `/api/documents/${encodeURIComponent(document.id)}/content?instance=${encodeURIComponent(instanceId || '')}`;
  return <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
    <section className="document-viewer" role="dialog" aria-modal="true" aria-label={document.title}>
      <header className="viewer-header"><div><div className="eyebrow">{document.extension.slice(1).toUpperCase()} preview</div><h2>{document.title}</h2><span>{document.path}</span></div><button className="icon-button" type="button" onClick={onClose} aria-label="Close document"><Icon name="close"/></button></header>
      {document.extension === '.docx'
        ? <div className="viewer-empty"><p>This file type can’t be previewed in the browser.</p><a className="button secondary" href={url}>Download document</a></div>
        : document.extension === '.pdf'
          ? <iframe key={document.id} title={document.title} src={url} className="document-frame"/>
        : <SourceDocumentPreview document={document} instanceId={instanceId}/>}
    </section>
  </div>;
}

function SearchField({ value, onChange, placeholder = 'Search company, role, location…' }) {
  return <label className="search-field"><Icon name="search" size={18}/><input value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder}/></label>;
}

function SelectFilter({ label, value, onChange, options }) {
  return <label className="filter-select"><span>{label}</span><select value={value} onChange={(event) => onChange(event.target.value)}>{options.map(([optionValue, optionLabel]) => <option key={optionValue} value={optionValue}>{optionLabel}</option>)}</select></label>;
}

function Dashboard({ data, metrics, onNavigate, onSelectJob, onOpenDocument, onLaunchWorkflow, workflowsEnabled }) {
  const recentJobs = data.jobs.filter((job) => job.vacancy_status.toLowerCase() !== 'rejected').sort((a, b) => String(b.posted_date || b.first_seen).localeCompare(String(a.posted_date || a.first_seen))).slice(0, 5);
  const deadlines = data.applications.filter((app) => deadlineCategory(app.deadline) === 'upcoming' || deadlineCategory(app.deadline) === 'soon').sort((a, b) => a.deadline.localeCompare(b.deadline)).slice(0, 5);
  const rankedPct = metrics.jobsDiscovered ? Math.round((metrics.vacanciesRanked / metrics.jobsDiscovered) * 100) : 0;
  return <div className="view-stack">
    <div className="welcome-row"><div><div className="eyebrow">Your workspace</div><h1>Job search overview</h1><p>A clear view of opportunities and application progress.</p></div><div className="welcome-actions"><div className="updated-label"><span className="live-dot"/>Updated {formatDate(data.generated_at.slice(0, 10))}</div><div className="workflow-action-row"><WorkflowButton action="find_jobs" onClick={onLaunchWorkflow} disabled={!workflowsEnabled}/><WorkflowButton action="rank_jobs" onClick={onLaunchWorkflow} disabled={!workflowsEnabled}/></div></div></div>
    <div className="metric-grid">
      <MetricCard label="Jobs discovered" value={metrics.jobsDiscovered} detail="Saved vacancies" icon="briefcase" tone="blue"/>
      <MetricCard label="Vacancies ranked" value={metrics.vacanciesRanked} detail={`${rankedPct}% of saved jobs`} icon="spark" tone="violet"/>
      <MetricCard label="Application drafts" value={metrics.drafts} detail="Not submitted" icon="file" tone="amber"/>
      <MetricCard label="Applications sent" value={metrics.applicationsSent} detail="Drafts excluded" icon="arrow" tone="green"/>
      <MetricCard label="Interview conversion" value={metrics.interviewConversion === null ? '—' : `${metrics.interviewConversion}%`} detail={`${metrics.funnel.interview} reached interview`} icon="check" tone="rose"/>
    </div>
    <div className="chart-grid">
      <Panel title="Application status" eyebrow="Pipeline"><DonutChart buckets={metrics.statusBuckets}/><div className="rate-strip"><span>Rejection rate</span><strong>{metrics.rejectionRate === null ? '—' : `${metrics.rejectionRate}%`}</strong><small>Final outcomes only</small></div>{metrics.unknownStatuses.length > 0 && <div className="unknown-note">Unrecognised status: {metrics.unknownStatuses.map((item) => `${item.status} (${item.count})`).join(', ')}</div>}</Panel>
      <Panel title="Applications by sector" eyebrow="Submitted"><BarChart items={metrics.sectors.map((item) => ({ ...item, label: item.label }))} color="#647fe4" ariaLabel={`Applications by sector: ${metrics.sectors.map((item) => `${item.label} ${item.count}`).join(', ')}`}/></Panel>
      <Panel title="Application channels" eyebrow="Submitted"><BarChart items={metrics.channels.map((item) => ({ ...item, label: channelLabel(item.label) }))} color="#45a990" ariaLabel={`Applications by channel: ${metrics.channels.map((item) => `${item.label} ${item.count}`).join(', ')}`}/></Panel>
      <Panel title="Application funnel" eyebrow="Stage history"><FunnelChart funnel={metrics.funnel}/></Panel>
    </div>
    {metrics.years.length > 0 && <div className="year-strip"><span>Applications by year</span>{metrics.years.map((item) => <span key={item.label} className="year-chip"><strong>{item.label}</strong>{item.count}</span>)}</div>}
    <div className="bottom-grid">
      <Panel title="Recent vacancies" eyebrow="Latest saved" action={<button className="text-button" onClick={() => onNavigate('jobs')}>View all <Icon name="arrow" size={15}/></button>}>
        {recentJobs.length ? <div className="compact-list">{recentJobs.map((job) => <button className="compact-row" key={job.vacancy_id} onClick={() => onSelectJob(job)}><span className="company-mark">{job.company.slice(0, 1).toUpperCase()}</span><span className="compact-copy"><strong>{job.title}</strong><small>{job.company} · {job.location || 'Location not stated'}</small></span><FitBadge value={job.quick_fit}/><Icon name="arrow" size={15}/></button>)}</div> : <EmptyState title="No current vacancies" text="Current jobs will appear here. Rejected jobs remain under All saved jobs."/>}
      </Panel>
      <Panel title="Upcoming deadlines" eyebrow="Applications" action={<Icon name="calendar" size={18}/> }>
        {deadlines.length ? <div className="compact-list">{deadlines.map((app) => <div className="deadline-row" key={app.application_id}><div className="deadline-date-box"><strong>{new Date(`${app.deadline}T00:00:00`).getDate()}</strong><span>{new Date(`${app.deadline}T00:00:00`).toLocaleString('en-GB', { month: 'short' })}</span></div><div className="compact-copy"><strong>{app.company}</strong><small>{app.role}</small></div><DeadlineLabel value={app.deadline}/></div>)}</div> : <EmptyState title="No upcoming deadlines" text="Recorded application deadlines will appear here."/>}
      </Panel>
    </div>
  </div>;
}

function EmptyState({ title, text }) {
  return <div className="empty-state"><span className="empty-icon"><Icon name="folder" size={20}/></span><strong>{title}</strong><p>{text}</p></div>;
}

function JobsView({ data, onSelectJob, onSelectApplication, onSetDisposition, canManageJobs }) {
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('current');
  const [portal, setPortal] = useState('all');
  const [fit, setFit] = useState('all');
  const [deadline, setDeadline] = useState('all');
  const [score, setScore] = useState('all');
  const [sortBy, setSortBy] = useState('posted_date');
  const [descending, setDescending] = useState(true);
  const [actionKey, setActionKey] = useState('');
  const [actionError, setActionError] = useState('');
  const portals = [...new Set(data.jobs.map((job) => job.portal).filter(Boolean))].sort();
  const statuses = [...new Set(data.jobs.map((job) => job.vacancy_status.toLowerCase()))].sort();
  const activeCount = data.jobs.filter((job) => job.vacancy_status.toLowerCase() !== 'rejected').length;
  const rejectedCount = data.jobs.length - activeCount;
  const filtered = useMemo(() => {
    const query = search.trim().toLowerCase();
    return data.jobs.filter((job) => {
      const text = [job.company, job.title, job.location, job.portal].join(' ').toLowerCase();
      const deadlineType = deadlineCategory(job.deadline);
      const vacancyStatus = job.vacancy_status.toLowerCase();
      return (!query || text.includes(query))
        && (status === 'current' ? vacancyStatus !== 'rejected' : status === 'all' || vacancyStatus === status)
        && (portal === 'all' || job.portal === portal)
        && (fit === 'all' || String(job.quick_fit).toLowerCase() === fit)
        && (deadline === 'all' || deadline === 'has' && deadlineType !== 'none' || deadline === deadlineType)
        && (score === 'all' || score === 'scored' && job.rank_score !== null || score === 'unscored' && job.rank_score === null);
    }).sort((a, b) => {
      const left = a[sortBy] ?? '';
      const right = b[sortBy] ?? '';
      const comparison = typeof left === 'number' && typeof right === 'number' ? left - right : String(left).localeCompare(String(right));
      return comparison * (descending ? -1 : 1);
    });
  }, [data.jobs, search, status, portal, fit, deadline, score, sortBy, descending]);
  const changeSort = (field) => { if (sortBy === field) setDescending(!descending); else { setSortBy(field); setDescending(true); } };
  const changeDisposition = async (event, job) => {
    event.stopPropagation();
    const disposition = job.vacancy_status.toLowerCase() === 'rejected' ? 'restore' : 'reject';
    const key = `${job.vacancy_key}:${disposition}`;
    setActionError('');
    setActionKey(key);
    try { await onSetDisposition(job, disposition); }
    catch (reason) { setActionError(reason.message || 'Could not update this saved vacancy.'); }
    finally { setActionKey(''); }
  };
  return <div className="view-stack">
    <div className="welcome-row"><div><div className="eyebrow">Opportunity library</div><h1>Jobs</h1><p>{activeCount} current vacancies{rejectedCount ? ` · ${rejectedCount} rejected` : ''}, with fit and ranking kept distinct.</p></div><div className="view-count"><strong>{filtered.length}</strong><span>shown</span></div></div>
    <Panel title="Saved vacancies" eyebrow="Search and filter" className="table-panel">
      <div className="filter-toolbar"><SearchField value={search} onChange={setSearch}/><SelectFilter label="Vacancy status" value={status} onChange={setStatus} options={ [['current','Current jobs'],['all','All saved jobs'], ...statuses.map((item) => [item,item.replaceAll('_',' ')])] }/><SelectFilter label="Portal" value={portal} onChange={setPortal} options={ [['all','All portals'], ...portals.map((item) => [item,item])] }/><SelectFilter label="Quick fit" value={fit} onChange={setFit} options={ [['all','All labels'],['high','High'],['medium','Medium'],['low','Low']] }/><SelectFilter label="Deadline" value={deadline} onChange={setDeadline} options={ [['all','Any deadline'],['has','Has deadline'],['soon','Due within 7 days'],['overdue','Overdue']] }/><SelectFilter label="Ranking score" value={score} onChange={setScore} options={ [['all','All jobs'],['scored','Score available'],['unscored','No score']] }/></div>
      {actionError && <div className="notice warning-notice job-action-error" role="alert">{actionError}</div>}
      {filtered.length ? <div className="table-scroll"><table><thead><tr><th><button onClick={() => changeSort('company')}>Company / role</button></th><th>Location</th><th>Salary</th><th><button onClick={() => changeSort('posted_date')}>Posted</button></th><th>Deadline</th><th>Portal</th><th>Vacancy status</th><th>Quick fit</th><th><button onClick={() => changeSort('rank_score')}>Rank score</button></th><th>Application</th><th>Action</th></tr></thead><tbody>{filtered.map((job) => {
        const applications = job.application_ids.map((id) => data.applications.find((app) => app.application_id === id)).filter(Boolean);
        const rejected = job.vacancy_status.toLowerCase() === 'rejected';
        const pendingKey = `${job.vacancy_key}:${rejected ? 'restore' : 'reject'}`;
        return <tr key={job.vacancy_key || job.vacancy_id} onClick={() => onSelectJob(job)} className="clickable-row"><td><strong>{job.company}</strong><small>{job.title}</small></td><td>{job.location || '—'}<small>{job.work_arrangement}</small></td><td>{job.salary || '—'}</td><td>{formatDate(job.posted_date)}</td><td><DeadlineLabel value={job.deadline}/></td><td>{job.portal || '—'}</td><td><VacancyBadge value={job.vacancy_status}/></td><td><FitBadge value={job.quick_fit}/></td><td>{job.rank_score === null ? <span className="muted">—</span> : <span className="score-value">{job.rank_score}<small>{job.rank_verdict}</small></span>}</td><td>{applications.length ? applications.map((app) => <button key={app.application_id} className="inline-status" onClick={(event) => { event.stopPropagation(); onSelectApplication(app); }}><StatusBadge value={app.application_status}/></button>) : <span className="muted">No application</span>}</td><td><button type="button" className={`text-button small job-disposition-button ${rejected ? 'restore' : ''}`} disabled={!canManageJobs || !job.vacancy_key || actionKey === pendingKey} onClick={(event) => changeDisposition(event, job)} title={canManageJobs ? (rejected ? 'Restore to current jobs' : 'Remove from current jobs') : 'Vacancy updates are available in Live mode'}>{actionKey === pendingKey ? 'Saving…' : rejected ? 'Restore' : 'Reject'}</button></td></tr>;
      })}</tbody></table></div> : <EmptyState title="No matching jobs" text="Adjust your search or filters. Rejected jobs remain available under All saved jobs."/>}
    </Panel>
  </div>;
}

function ApplicationsView({ data, onOpenApplication, onSelectJob, onOpenDocument }) {
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [sector, setSector] = useState('all');
  const sectors = [...new Set(data.applications.map((app) => app.sector).filter(Boolean))].sort();
  const statuses = [...new Set(data.applications.map((app) => app.application_status).filter(Boolean))].sort();
  const filtered = data.applications.filter((app) => {
    const query = search.trim().toLowerCase();
    return (!query || [app.company, app.role, app.sector, app.channel].join(' ').toLowerCase().includes(query))
      && (status === 'all' || app.application_status.toLowerCase() === status)
      && (sector === 'all' || app.sector === sector);
  });
  return <div className="view-stack">
    <div className="welcome-row"><div><div className="eyebrow">Tracker records</div><h1>Applications</h1><p>Existing tracker entries with their recorded status and fit rating.</p></div><div className="view-count"><strong>{data.applications.length}</strong><span>records</span></div></div>
    <Panel title="Application tracker" eyebrow="Read-only view" className="table-panel">
      <div className="filter-toolbar"><SearchField value={search} onChange={setSearch} placeholder="Search company, role, sector…"/><SelectFilter label="Status" value={status} onChange={setStatus} options={ [['all','All statuses'], ...statuses.map((item) => [item.toLowerCase(),item])] }/><SelectFilter label="Sector" value={sector} onChange={setSector} options={ [['all','All sectors'], ...sectors.map((item) => [item,item])] }/></div>
      {filtered.length ? <div className="table-scroll"><table><thead><tr><th>Company / role</th><th>Application status</th><th>Fit rating</th><th>Applied</th><th>Deadline</th><th>Channel</th><th>Source</th><th>Vacancy</th><th>Documents</th></tr></thead><tbody>{filtered.map((app) => {
        const vacancy = data.jobs.find((job) => job.vacancy_id === app.vacancy_id);
        const cv = app.documents.find((doc) => doc.explicit_tracker_reference && doc.kind.startsWith('cv_'));
        const letter = app.documents.find((doc) => doc.explicit_tracker_reference && doc.kind.startsWith('cover_letter_'));
        return <tr key={app.application_id} className="clickable-row" onClick={() => onOpenApplication(app)}><td><strong>{app.company}</strong><small>{app.role}{app.sector ? ` · ${app.sector}` : ''}</small></td><td><StatusBadge value={app.application_status}/></td><td>{app.fit_rating ? <span className="rating-pill">{app.fit_rating}<small>/ 100</small></span> : '—'}</td><td>{formatDate(app.date)}</td><td><DeadlineLabel value={app.deadline}/></td><td>{channelLabel(app.channel)}</td><td>{app.source && /^https?:\/\//i.test(app.source) ? <a className="source-link" href={app.source} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>Open link <Icon name="external" size={13}/></a> : '—'}</td><td>{vacancy ? <button className="text-button small" onClick={(event) => { event.stopPropagation(); onSelectJob(vacancy); }} title={vacancy.vacancy_id}>{vacancy.vacancy_id}</button> : <span className={app.vacancy_match === 'ambiguous' ? 'warning-text' : 'muted'}>{app.vacancy_match === 'ambiguous' ? 'Ambiguous' : 'Unlinked'}</span>}</td><td><div className="document-cell">{cv && <button title={cv.title} onClick={(event) => { event.stopPropagation(); onOpenDocument(cv); }}>CV</button>}{letter && <button title={letter.title} onClick={(event) => { event.stopPropagation(); onOpenDocument(letter); }}>Letter</button>}{!cv && !letter && <span className="muted">—</span>}</div></td></tr>;
      })}</tbody></table></div> : <EmptyState title="No matching applications" text="Your tracker has no rows matching these filters."/>}
    </Panel>
  </div>;
}

function DocumentsView({ data, onOpenDocument, onOpenApplication }) {
  const [search, setSearch] = useState('');
  const docs = data.documents.filter((doc) => `${doc.title} ${doc.path} ${doc.kind}`.toLowerCase().includes(search.trim().toLowerCase()));
  const groups = data.applications.map((app) => ({ app, docs: docs.filter((doc) => doc.application_ids.includes(app.application_id)) })).filter((group) => group.docs.length);
  const assigned = new Set(groups.flatMap((group) => group.docs.map((doc) => doc.id)));
  const unassigned = docs.filter((doc) => !assigned.has(doc.id));
  return <div className="view-stack">
    <div className="welcome-row"><div><div className="eyebrow">Local files</div><h1>Documents</h1><p>Existing files linked by tracker references or an exact application archive folder.</p></div><div className="view-count"><strong>{data.documents.length}</strong><span>available</span></div></div>
    <Panel title="Document library" eyebrow="Preview PDFs and source files" className="documents-panel">
      <div className="filter-toolbar document-toolbar"><SearchField value={search} onChange={setSearch} placeholder="Search files and applications…"/><span className="read-only-note"><Icon name="check" size={15}/> Read-only browser</span></div>
      {groups.length === 0 && unassigned.length === 0 ? <EmptyState title="No documents found" text="Only existing files are shown. Missing tracker references stay marked in the application record."/> : <div className="document-groups">
        {groups.map(({ app, docs: appDocs }) => <section className="document-group" key={app.application_id}><div className="document-group-heading"><div><span className="eyebrow">{app.application_status}</span><h3>{app.company} <span>·</span> {app.role}</h3></div><button className="text-button" onClick={() => onOpenApplication(app)}>Application details <Icon name="arrow" size={15}/></button></div><div className="document-grid">{appDocs.map((doc) => <DocumentLink document={doc} onOpen={onOpenDocument} key={`${app.application_id}-${doc.id}`}/>)}</div></section>)}
        {unassigned.length > 0 && <section className="document-group"><div className="document-group-heading"><div><span className="eyebrow">Association unavailable</span><h3>Unassigned / legacy files</h3></div></div><p className="group-explanation">These archive files do not have a unique tracker or application-folder match.</p><div className="document-grid">{unassigned.map((doc) => <DocumentLink document={doc} onOpen={onOpenDocument} key={doc.id}/>)}</div></section>}
      </div>}
    </Panel>
  </div>;
}

function DetailModal({ title, eyebrow, onClose, children }) {
  return <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
    <section className="detail-modal" role="dialog" aria-modal="true" aria-label={title}>
      <header className="detail-header"><div><div className="eyebrow">{eyebrow}</div><h2>{title}</h2></div><button className="icon-button" type="button" onClick={onClose} aria-label="Close details"><Icon name="close"/></button></header>
      <div className="detail-content">{children}</div>
    </section>
  </div>;
}

function JobDetails({ job, data, onClose, onSelectApplication, onOpenDocument, onLaunchWorkflow, workflowsEnabled }) {
  const applications = job.application_ids.map((id) => data.applications.find((app) => app.application_id === id)).filter(Boolean);
  const savedDescriptions = data.documents.filter((doc) => job.description_document_ids.includes(doc.id));
  const researchSources = Object.entries(job.research?.sources ?? {});
  const rejected = job.vacancy_status.toLowerCase() === 'rejected';
  return <DetailModal title={job.title} eyebrow={job.company} onClose={onClose}>
    <div className="detail-topline"><VacancyBadge value={job.vacancy_status}/><FitBadge value={job.quick_fit}/><span className="score-pill">{job.rank_score === null ? 'Not ranked' : `${job.rank_score} · ${job.rank_verdict || 'Rank score'}`}</span></div>
    <div className="workflow-action-row detail-workflow-actions"><WorkflowButton action="prepare_application" onClick={(action) => onLaunchWorkflow(action, { job })} disabled={!workflowsEnabled || rejected}/></div>
    {rejected && <div className="notice warning-notice"><strong>This vacancy was rejected.</strong><span>Restore it from All saved jobs before preparing an application.</span></div>}
    <div className="detail-facts"><div><span>Location</span><strong>{job.location || 'Not stated'}</strong></div><div><span>Work arrangement</span><strong>{job.work_arrangement}</strong></div><div><span>Salary</span><strong>{job.salary || 'Not advertised'}</strong></div><div><span>Posted</span><strong>{formatDate(job.posted_date)}</strong></div><div><span>Deadline</span><strong><DeadlineLabel value={job.deadline}/></strong></div><div><span>Portal</span><strong>{job.portal || 'Not recorded'}</strong></div></div>
    {job.url && <a className="button secondary" href={job.url} target="_blank" rel="noreferrer">Open original posting <Icon name="external" size={15}/></a>}
    {job.description && <DetailSection title="Saved description"><pre className="plain-copy">{job.description}</pre></DetailSection>}
    {savedDescriptions.length > 0 && <DetailSection title="Saved job description">{savedDescriptions.map((doc) => <DocumentLink key={doc.id} document={doc} onOpen={onOpenDocument}/>)}</DetailSection>}
    <DetailSection title="Suitability and scoring"><div className="fact-line"><span>Quick-fit label</span><FitBadge value={job.quick_fit}/></div><div className="fact-line"><span>Ranked score</span><strong>{job.rank_score ?? 'Not available'}{job.rank_verdict ? ` · ${job.rank_verdict}` : ''}</strong></div>{job.rank_date && <div className="fact-line"><span>Ranked on</span><strong>{formatDate(job.rank_date)}</strong></div>}{job.location_verdict && <div className="fact-line"><span>Location check</span><strong>{job.location_verdict}</strong></div>}{job.language_gate && <div className="fact-line"><span>Language check</span><strong>{job.language_gate}</strong></div>}{job.eligibility_verdict && <div className="fact-line"><span>Eligibility</span><strong>{job.eligibility_verdict}</strong></div>}</DetailSection>
    {job.strengths.length > 0 && <DetailSection title="Strengths"><ul className="detail-list positive">{job.strengths.map((item, index) => <li key={index}>{item}</li>)}</ul></DetailSection>}
    {job.gaps.length > 0 && <DetailSection title="Gaps"><ul className="detail-list">{job.gaps.map((item, index) => <li key={index}>{item}</li>)}</ul></DetailSection>}
    {job.eligibility_concerns.length > 0 && <DetailSection title="Eligibility concerns"><ul className="detail-list warning">{job.eligibility_concerns.map((item, index) => <li key={index}>{item}</li>)}</ul></DetailSection>}
    {researchSources.length > 0 && <DetailSection title={`Company research${job.research.fetched_date ? ` · ${formatDate(job.research.fetched_date)}` : ''}`}>{researchSources.map(([name, source]) => <div className="research-entry" key={name}><div className="fact-line"><strong>{name.replaceAll('_', ' ')}</strong>{source.url && <a href={source.url} target="_blank" rel="noreferrer" className="source-link">Source <Icon name="external" size={12}/></a>}</div><p>{source.notes || 'No notes recorded.'}</p></div>)}</DetailSection>}
    <DetailSection title="Associated application">{applications.length ? applications.map((app) => <button className="associated-application" key={app.application_id} onClick={() => onSelectApplication(app)}><span>{app.company} · {app.role}</span><StatusBadge value={app.application_status}/></button>) : <p className="muted">No application is linked to this vacancy.</p>}</DetailSection>
    {applications.flatMap((app) => app.documents).length > 0 && <DetailSection title="Linked documents"><div className="document-list">{applications.flatMap((app) => app.documents).map((doc) => <DocumentLink document={doc} onOpen={onOpenDocument} key={doc.id}/>)}</div></DetailSection>}
  </DetailModal>;
}

function DetailSection({ title, children }) {
  return <section className="detail-section"><h3>{title}</h3>{children}</section>;
}

function ApplicationDetails({ app, data, onClose, onSelectJob, onOpenDocument, onLaunchWorkflow, workflowsEnabled }) {
  const vacancy = data.jobs.find((job) => job.vacancy_id === app.vacancy_id);
  return <DetailModal title={app.role} eyebrow={app.company} onClose={onClose}>
    <div className="detail-topline"><StatusBadge value={app.application_status}/><span className="rating-pill">{app.fit_rating || '—'}<small>{app.fit_rating ? '/ 100 suitability' : 'suitability'}</small></span></div>
    <div className="workflow-action-row detail-workflow-actions"><WorkflowButton action="interview_preparation" onClick={(action) => onLaunchWorkflow(action, { application: app })} disabled={!workflowsEnabled || !['applied', 'interview', 'offer'].includes(app.application_status.toLowerCase())}/><WorkflowButton action="record_outcome" onClick={(action) => onLaunchWorkflow(action, { application: app })} disabled={!workflowsEnabled}/></div>
    <div className="detail-facts"><div><span>Application date</span><strong>{formatDate(app.date)}</strong></div><div><span>Deadline</span><strong><DeadlineLabel value={app.deadline}/></strong></div><div><span>Sector</span><strong>{app.sector || 'Not recorded'}</strong></div><div><span>Channel</span><strong>{channelLabel(app.channel)}</strong></div><div><span>Role type</span><strong>{app.role_type || 'Not recorded'}</strong></div><div><span>Contact</span><strong>{app.contact_person || 'Not recorded'}</strong></div></div>
    {app.source && /^https?:\/\//i.test(app.source) && <a className="button secondary" href={app.source} target="_blank" rel="noreferrer">Open source posting <Icon name="external" size={15}/></a>}
    <DetailSection title="Associated vacancy">{vacancy ? <button className="associated-application" onClick={() => onSelectJob(vacancy)}><span>{vacancy.company} · {vacancy.title}<small>Vacancy ID: {vacancy.vacancy_id}</small></span><VacancyBadge value={vacancy.vacancy_status}/></button> : <p className={app.vacancy_match === 'ambiguous' ? 'warning-text' : 'muted'}>{app.vacancy_match === 'ambiguous' ? 'Several vacancies match this company and role. No vacancy was selected.' : 'No unique saved vacancy match was found.'}</p>}</DetailSection>
    {app.notes && <DetailSection title="Tracker notes"><pre className="plain-copy short-copy">{app.notes}</pre></DetailSection>}
    {app.outcome && <DetailSection title="Interview and outcome history"><div className="fact-line"><span>Archive status</span><strong>{app.outcome.status || 'Not recorded'}</strong></div>{app.outcome.date_resolved && <div className="fact-line"><span>Date resolved</span><strong>{formatDate(app.outcome.date_resolved)}</strong></div>}{app.outcome.interview_stages.length > 0 ? <ul className="stage-list">{app.outcome.interview_stages.map((stage) => <li key={stage}><Icon name="check" size={15}/>{stage}</li>)}</ul> : <p className="muted">No interview stages are checked in the outcome file.</p>}{app.outcome.notes && <pre className="plain-copy short-copy">{app.outcome.notes}</pre>}</DetailSection>}
    {app.documents.length > 0 && <DetailSection title="Available documents"><div className="document-list">{app.documents.map((doc) => <DocumentLink document={doc} onOpen={onOpenDocument} key={doc.id}/>)}</div></DetailSection>}
    {app.missing_documents.length > 0 && <DetailSection title="Unavailable tracker references"><div className="missing-list">{app.missing_documents.map((doc) => <div key={doc.label}><span>{doc.label}</span><code>{doc.reference}</code><strong>{doc.state === 'missing' ? 'File not found' : 'Unavailable'}</strong></div>)}</div></DetailSection>}
  </DetailModal>;
}

function ModeSelector({ status, onSwitchBegin, onSwitchFailed, onChanged }) {
  const [feedback, setFeedback] = useState('');
  const [busy, setBusy] = useState(false);
  const currentMode = status?.mode || 'demo';

  useEffect(() => { setFeedback(''); }, [status?.instance_id]);

  async function selectMode(event) {
    const target = event.target.value;
    if (target === currentMode) return;
    setFeedback('');
    if (!status?.mode_switch_enabled) {
      setFeedback('Use the managed local launcher to enable safe mode switching. No workspace path is accepted in the browser.');
      event.target.value = currentMode;
      return;
    }
    if (target === 'live' && !status.live_workspace_configured) {
      setFeedback('workspace-not-configured');
      event.target.value = currentMode;
      return;
    }
    setBusy(true);
    const oldInstance = status.instance_id;
    onSwitchBegin(target);
    try {
      const response = await fetch('/api/mode', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Mode-Token': status.mode_token || '',
          'X-Bridge-Instance': oldInstance || '',
        },
        body: JSON.stringify({ mode: target }),
      });
      const result = await response.json();
      if (!response.ok) {
        setFeedback(result.message || result.error || 'Mode change was refused.');
        event.target.value = currentMode;
        onSwitchFailed();
        return;
      }
      if (!result.restarting) {
        event.target.value = currentMode;
        onSwitchFailed();
        return;
      }
      setFeedback(`Switching to ${target === 'demo' ? 'Demo' : 'Live'}…`);
      for (let attempt = 0; attempt < 80; attempt += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, 250));
        try {
          const nextResponse = await fetch('/api/status', { headers: { Accept: 'application/json' } });
          if (!nextResponse.ok) continue;
          const nextStatus = await nextResponse.json();
          if (nextStatus.instance_id !== oldInstance) {
            onChanged();
            window.location.reload();
            return;
          }
        } catch { /* the bridge is between the old and new process */ }
      }
      setFeedback('The service is still restarting. Refresh the page to reconnect.');
    } catch (reason) {
      setFeedback(reason.message || 'Could not change workspace mode.');
      event.target.value = currentMode;
      onSwitchFailed();
    } finally {
      setBusy(false);
    }
  }

  return <div className="mode-control">
    <label className="mode-select-label"><span>Workspace</span><select aria-label="Workspace mode" value={currentMode} disabled={busy} onChange={selectMode}><option value="demo">Demo</option><option value="live">Live</option></select></label>
    <div className="mode-summary"><span className={`mode-pill mode-${currentMode}`}>{currentMode === 'demo' ? 'Demo' : 'Live'}</span><small>{workspaceDescription(status)}</small>{status?.mode === 'live' && status.workspace_environment === 'test' && <strong className="environment-label">Test workspace</strong>}</div>
    {feedback && <div className="mode-feedback" role="status">
      {feedback === 'workspace-not-configured' ? <>
        <strong>Demo mode uses fictional sample data.</strong>
        <span>To view your saved records, run this from the project root:</span>
        <code>python3 tools/start_local_frontend.py --mode live --workspace /path/to/private/ai-job-search</code>
        <small>Setup guide: tools/README_LOCAL_FRONTEND.md, “Live workspace”.</small>
      </> : feedback}
    </div>}
  </div>;
}

export default function App() {
  const [data, setData] = useState(null);
  const [bridgeStatus, setBridgeStatus] = useState(null);
  const [actionToken, setActionToken] = useState('');
  const [dataWriteToken, setDataWriteToken] = useState('');
  const [modeMismatch, setModeMismatch] = useState('');
  const [error, setError] = useState('');
  const [view, setView] = useState('dashboard');
  const [selectedJob, setSelectedJob] = useState(null);
  const [selectedApplication, setSelectedApplication] = useState(null);
  const [selectedDocument, setSelectedDocument] = useState(null);
  const [workflowAction, setWorkflowAction] = useState(null);
  const [activityOpen, setActivityOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [switchingTo, setSwitchingTo] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      setModeMismatch('');
      let loaded = false;
      for (let attempt = 0; attempt < 2 && !loaded; attempt += 1) {
        const statusResponse = await fetch('/api/status', { headers: { Accept: 'application/json' } });
        if (!statusResponse.ok) throw new Error(`Local bridge status returned ${statusResponse.status}`);
        const status = await statusResponse.json();
        setBridgeStatus(status); setActionToken(status.action_token || ''); setDataWriteToken(status.data_write_token || '');
        const response = await fetch('/api/data?refresh=1', {
          headers: { Accept: 'application/json', 'X-Bridge-Instance': status.instance_id || '' },
        });
        if (response.status === 409 && attempt === 0) continue;
        if (!response.ok) throw new Error(`Local bridge returned ${response.status}`);
        const value = await response.json();
        if (!snapshotMatchesStatus(status, value)) {
          if (attempt === 0) continue;
          setData(null);
          setModeMismatch('The backend mode or workspace changed while data was loading. Reload before using this view.');
          setError('');
          return;
        }
        setData(value);
        setError('');
        loaded = true;
      }
    } catch (reason) {
      setError(reason.message || 'Could not connect to the local data bridge.');
    } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, []);

  useEffect(() => {
    if (!bridgeStatus?.instance_id) return undefined;
    const knownInstance = bridgeStatus.instance_id;
    let checking = false;
    const timer = window.setInterval(async () => {
      if (checking || switchingTo) return;
      checking = true;
      try {
        const response = await fetch('/api/status', { headers: { Accept: 'application/json' }, cache: 'no-store' });
        if (!response.ok) return;
        const status = await response.json();
        if (status.instance_id !== knownInstance) {
          setData(null);
          setBridgeStatus(status);
          setActionToken(status.action_token || '');
          setDataWriteToken(status.data_write_token || '');
          setModeMismatch('The backend workspace changed in another tab. Reloading against the current authoritative mode.');
          window.location.reload();
        }
      } catch { /* the bridge may be restarting */ }
      finally { checking = false; }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [bridgeStatus?.instance_id, switchingTo]);

  const metrics = useMemo(() => data ? computeMetrics(data.applications, data.jobs) : null, [data]);
  const openApplication = (app) => { setSelectedJob(null); setSelectedApplication(app); setView('applications'); };
  const openJob = (job) => { setSelectedApplication(null); setSelectedJob(job); };
  const navigate = (nextView) => { setSelectedJob(null); setSelectedApplication(null); setView(nextView); };
  const workflowEnabled = bridgeStatus?.mode === 'live' && snapshotMatchesStatus(bridgeStatus, data)
    && bridgeStatus?.workflows_enabled === true && Boolean(actionToken);
  const canManageJobs = bridgeStatus?.mode === 'live' && snapshotMatchesStatus(bridgeStatus, data) && Boolean(dataWriteToken);
  const setVacancyDisposition = async (job, disposition) => {
    if (!canManageJobs || !job?.vacancy_key) throw new Error('Saved-vacancy updates are unavailable. Refresh the Live workspace and try again.');
    const response = await fetch(`/api/jobs/${encodeURIComponent(job.vacancy_key)}/disposition`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Data-Token': dataWriteToken, 'X-Bridge-Instance': bridgeStatus?.instance_id || '' },
      body: JSON.stringify({ disposition }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || `Could not update this saved vacancy (${response.status}).`);
    await load();
  };
  const launchWorkflow = (action, target = {}) => { setWorkflowAction({ action, target }); };
  const startWorkflow = async (action, inputs) => {
    if (!workflowEnabled) throw new Error(data?.mode === 'demo' ? 'Workflows cannot run in Demo Mode.' : 'The local Codex controller is not connected.');
    const response = await fetch('/api/workflows/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Action-Token': actionToken, 'X-Bridge-Instance': bridgeStatus?.instance_id || '', 'Idempotency-Key': crypto.randomUUID() },
      body: JSON.stringify({ action, inputs }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || `Workflow request failed (${response.status}).`);
    setWorkflowAction(null); setActivityOpen(true);
    return result.run;
  };

  if (switchingTo) return <div className="loading-screen workspace-switch-screen" role="status" aria-live="polite">
    <span className="brand-mark"><Icon name="spark" size={21}/></span>
    <strong>Switching to {switchingTo === 'demo' ? 'Demo' : 'Live'}</strong>
    <span>The current workspace is hidden while the local service restarts. Existing runs will not be resumed automatically.</span>
    <button className="button secondary" onClick={() => window.location.reload()}>Refresh connection</button>
  </div>;

  if (loading && !data) return <div className="loading-screen"><span className="brand-mark"><Icon name="spark" size={21}/></span><strong>Loading your workspace</strong><span>Connecting to the local workspace bridge…</span></div>;
  if ((error || modeMismatch) && !data) return <div className="loading-screen error-screen"><span className="brand-mark"><Icon name="spark" size={21}/></span><strong>{modeMismatch ? 'Workspace changed' : 'Local bridge unavailable'}</strong><span>{modeMismatch || error}</span><button className="button primary" onClick={load}>Try again</button><small>{bridgeStatus?.mode ? `Backend mode: ${bridgeStatus.mode} · ${bridgeStatus.workspace_label}` : 'Start the local bridge, then reload this page.'}</small></div>;
  const activeMode = bridgeStatus?.mode || data?.mode || 'demo';

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><span className="brand-mark"><Icon name="spark" size={19}/></span><span><strong>AI Job Search</strong><small>Personal workspace</small></span></div>
      <div className="nav-caption">WORKSPACE</div>
      <nav aria-label="Primary navigation">{NAV.map((item) => <button key={item.id} title={item.label} aria-label={item.label} className={`nav-item ${view === item.id ? 'active' : ''}`} onClick={() => navigate(item.id)}><Icon name={item.icon} size={18}/><span>{item.label}</span>{view === item.id && <span className="nav-active-mark"/>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="read-only-card"><span className="read-only-icon"><Icon name="check" size={15}/></span><div><strong>{workflowEnabled ? 'Approval-controlled' : activeMode === 'live' ? 'Local edits available' : 'Read-only mode'}</strong><small>{workflowEnabled ? 'No submission or employer contact' : activeMode === 'live' ? 'Vacancy triage only' : 'Source files stay untouched'}</small></div></div><div className="sidebar-footer">Local data · {bridgeStatus?.workspace_label || 'Workspace status unavailable'}</div></div>
    </aside>
    <main className="main-area">
      <header className="topbar"><div className="breadcrumb"><span>Workspace</span><span>/</span><strong>{NAV.find((item) => item.id === view)?.label}</strong></div><div className="topbar-right"><ModeSelector status={bridgeStatus} onSwitchBegin={setSwitchingTo} onSwitchFailed={() => setSwitchingTo('')} onChanged={() => setLoading(true)}/><span className="system-state"><i className={`live-dot ${workflowEnabled ? '' : 'offline-dot'}`}/>{workflowEnabled ? 'Codex controller ready' : activeMode === 'demo' ? 'Workflow execution disabled' : bridgeStatus?.live_setup_complete ? 'Codex execution disabled' : 'Setup required'}</span><button className="button secondary activity-button" onClick={() => setActivityOpen(true)}>Activity</button><button className="icon-button refresh-button" title="Refresh data" onClick={load}><span className={loading ? 'refreshing' : ''}>↻</span></button></div></header>
      <div className="page-content">
        {modeMismatch && <div className="notice warning-notice"><strong>Workspace changed.</strong><span>{modeMismatch}</span></div>}
        {bridgeStatus?.startup_warning && <div className="notice warning-notice"><strong>Workspace setup needs attention.</strong><span>{bridgeStatus.startup_warning}</span></div>}
        {activeMode === 'live' && !bridgeStatus?.live_setup_complete && <div className="notice warning-notice"><strong>Complete setup before using Live workflows.</strong><span>Run the existing AI Job Search setup workflow, then restart with a configured private workspace and --setup-complete. No Codex workflows are available until setup passes.</span></div>}
        {data.warnings.length > 0 && <div className="notice warning-notice"><strong>Some data could not be loaded.</strong><span>{data.warnings.join(' ')}</span></div>}
        {view === 'dashboard' && <Dashboard data={data} metrics={metrics} onNavigate={navigate} onSelectJob={openJob} onOpenDocument={setSelectedDocument} onLaunchWorkflow={launchWorkflow} workflowsEnabled={workflowEnabled}/>}
        {view === 'jobs' && <JobsView data={data} onSelectJob={openJob} onSelectApplication={openApplication} onSetDisposition={setVacancyDisposition} canManageJobs={canManageJobs}/>}
        {view === 'applications' && <ApplicationsView data={data} onOpenApplication={openApplication} onSelectJob={openJob} onOpenDocument={setSelectedDocument}/>}
        {view === 'documents' && <DocumentsView data={data} onOpenDocument={setSelectedDocument} onOpenApplication={openApplication}/>}
      </div>
    </main>
    {selectedJob && <JobDetails job={selectedJob} data={data} onClose={() => setSelectedJob(null)} onSelectApplication={openApplication} onOpenDocument={setSelectedDocument} onLaunchWorkflow={launchWorkflow} workflowsEnabled={workflowEnabled}/>}
    {selectedApplication && <ApplicationDetails app={selectedApplication} data={data} onClose={() => setSelectedApplication(null)} onSelectJob={openJob} onOpenDocument={setSelectedDocument} onLaunchWorkflow={launchWorkflow} workflowsEnabled={workflowEnabled}/>}
    <DocumentViewer document={selectedDocument} onClose={() => setSelectedDocument(null)} instanceId={bridgeStatus?.instance_id}/>
    <ActionLauncher action={workflowAction?.action} target={workflowAction?.target} data={data} mode={activeMode} enabled={workflowEnabled} onClose={() => setWorkflowAction(null)} onStart={startWorkflow}/>
    <ActivityPanel open={activityOpen} onClose={() => setActivityOpen(false)} mode={activeMode} enabled={workflowEnabled} token={actionToken} instanceId={bridgeStatus?.instance_id} data={data} onRefreshData={load} onOpenDocument={setSelectedDocument} onLaunchWorkflow={launchWorkflow}/>
  </div>;
}
