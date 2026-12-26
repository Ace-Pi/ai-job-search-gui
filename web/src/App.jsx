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

function BarChart({ items, color = '#126b64', ariaLabel, emptyLabel = 'No application data yet' }) {
  const rows = items.filter((item) => item.count > 0);
  if (!rows.length) return <div className="chart-empty">{emptyLabel}</div>;
  const max = Math.max(...rows.map((item) => item.count));
  return <div className="readable-bars" role="img" aria-label={ariaLabel}>{rows.map((item) => <div className="readable-bar" key={item.label}><span>{item.label}</span><div className="readable-track"><i style={{ width: `${item.count / max * 100}%`, background: color }}/></div><strong>{item.count}</strong></div>)}</div>;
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
  }, [document.id, instanceId]);

  if (loading) return <div className="source-loading">Loading local source…</div>;
  if (error) return <div className="source-loading source-error">{error}</div>;
  return <pre className="source-preview">{source}</pre>;
}

function DocumentViewer({ document, onClose, instanceId, inline = false, onExpand }) {
  if (!document) return null;
  const url = `/api/documents/${encodeURIComponent(document.id)}/content?instance=${encodeURIComponent(instanceId || '')}`;
  const content = <section className={`document-viewer ${inline ? 'inline-viewer' : ''}`} role={inline ? 'region' : 'dialog'} aria-modal={inline ? undefined : true} aria-label={document.title}>
    <header className="viewer-header"><div><div className="eyebrow">{document.extension.slice(1).toUpperCase()} preview</div><h2>{document.title}</h2><span>{document.path}</span></div>{inline ? <button className="button secondary" onClick={() => onExpand(document)}>Expand preview</button> : <button className="icon-button" type="button" onClick={onClose} aria-label="Close document"><Icon name="close"/></button>}</header>
    {document.extension === '.docx'
      ? <div className="viewer-empty"><p>This file type can’t be previewed in the browser.</p><a className="button secondary" href={url}>Download document</a></div>
      : document.extension === '.pdf'
        ? <iframe key={`${instanceId}:${document.id}`} title={document.title} src={url} className="document-frame"/>
        : <SourceDocumentPreview document={document} instanceId={instanceId}/>}
  </section>;
  return inline ? content : <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>{content}</div>;
}

function SearchField({ value, onChange, placeholder = 'Search company, role, location…' }) {
  return <label className="search-field"><Icon name="search" size={18}/><input aria-label={placeholder} value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder}/></label>;
}

function SelectFilter({ label, value, onChange, options }) {
  return <label className="filter-select"><span>{label}</span><select value={value} onChange={(event) => onChange(event.target.value)}>{options.map(([optionValue, optionLabel]) => <option key={optionValue} value={optionValue}>{optionLabel}</option>)}</select></label>;
}

function Dashboard({ data, metrics, onNavigate, onSelectJob, onLaunchWorkflow, workflowsEnabled }) {
  const recentJobs = data.jobs.filter((job) => job.vacancy_status.toLowerCase() !== 'rejected').sort((a, b) => String(b.posted_date || b.first_seen).localeCompare(String(a.posted_date || a.first_seen))).slice(0, 4);
  const deadlines = data.applications.filter((app) => ['upcoming', 'soon'].includes(deadlineCategory(app.deadline))).sort((a, b) => a.deadline.localeCompare(b.deadline)).slice(0, 4);
  const [showSectors, setShowSectors] = useState(false);
  const unranked = data.jobs.filter((job) => job.vacancy_status.toLowerCase() !== 'rejected' && job.rank_score == null && job.vacancy_status.toLowerCase() !== 'ranked').length;
  return <div className="view-stack">
    <div className="welcome-row"><div><h1>Your job search</h1><p>Your search at a glance, with the next useful steps in view.</p></div><div className="welcome-actions"><div className="updated-label"><span className="live-dot"/>Updated {formatDate(data.generated_at.slice(0, 10))}</div><div className="workflow-action-row"><WorkflowButton action="rank_jobs" onClick={onLaunchWorkflow} disabled={!workflowsEnabled}/><WorkflowButton action="find_jobs" className="find-jobs-button" onClick={onLaunchWorkflow} disabled={!workflowsEnabled}/></div></div></div>
    <div className="metric-grid">
      <MetricCard label="Saved jobs" value={metrics.jobsDiscovered} detail={`${metrics.vacanciesRanked} ranked`} icon="briefcase"/>
      <MetricCard label="Drafts" value={metrics.drafts} detail="Not submitted" icon="file"/>
      <MetricCard label="Active applications" value={metrics.statusBuckets.Active} detail="Awaiting an outcome" icon="arrow"/>
      <MetricCard label="Applications sent" value={metrics.applicationsSent} detail="Drafts excluded" icon="check"/>
      <MetricCard label="Interviews" value={metrics.funnel.interview} detail={metrics.interviewConversion === null ? 'None recorded' : `${metrics.interviewConversion}% of applications sent`} icon="calendar"/>
    </div>
    <div className="next-step"><div><strong>Pick up where you left off</strong><p>{unranked} saved {unranked === 1 ? 'vacancy has' : 'vacancies have'} no ranking. {metrics.drafts} application {metrics.drafts === 1 ? 'draft remains' : 'drafts remain'} unsubmitted.</p></div><button className="button secondary" onClick={() => onNavigate('jobs')}>Review jobs</button></div>
    <div className="dashboard-main-grid">
      <Panel title="Recent vacancies" action={<button className="text-button" onClick={() => onNavigate('jobs')}>See all jobs</button>}>
        {recentJobs.length ? <div className="compact-list">{recentJobs.map((job) => <button className="compact-row" key={job.vacancy_key || job.vacancy_id} onClick={() => onSelectJob(job)}><span className="company-mark">{job.company.slice(0, 1).toUpperCase()}</span><span className="compact-copy"><strong>{job.title}</strong><small>{job.company} · {job.location || 'Location not stated'}</small></span>{job.rank_score == null ? <span className="muted">Unranked</span> : <span className="dashboard-score">{job.rank_score}<small>/100</small></span>}<Icon name="arrow" size={16}/></button>)}</div> : <EmptyState title="No current vacancies" text="Saved jobs will appear here."/>}
      </Panel>
      <Panel title="Application progress" action={<button className="text-button" onClick={() => onNavigate('applications')}>Open tracker</button>}>
        <p className="progress-caption">{data.applications.length} records, including {metrics.drafts} unsubmitted drafts</p>
        <div className="progress-strip" role="img" aria-label={`Application status: ${STATUS_ORDER.map((name) => `${name} ${metrics.statusBuckets[name]}`).join(', ')}`}>{STATUS_ORDER.filter((name) => metrics.statusBuckets[name] > 0).map((name) => <span key={name} style={{ flex: metrics.statusBuckets[name], background: STATUS_COLORS[name] }}/>)}</div>
        <div className="progress-legend">{STATUS_ORDER.map((name) => <span key={name}><i style={{background: STATUS_COLORS[name]}}/><strong>{metrics.statusBuckets[name]}</strong> {name}</span>)}</div>
        <div className="dashboard-deadlines"><h3>Upcoming application deadlines</h3>{deadlines.length ? deadlines.map((app) => <div className="deadline-row" key={app.application_id}><div className="compact-copy"><strong>{app.company}</strong><small>{app.role}</small></div><DeadlineLabel value={app.deadline}/></div>) : <p className="muted">No upcoming application deadlines recorded.</p>}</div>
        {metrics.unknownStatuses.length > 0 && <div className="unknown-note">Unrecognised status: {metrics.unknownStatuses.map((item) => `${item.status} (${item.count})`).join(', ')}</div>}
      </Panel>
    </div>
    <div className="chart-grid">
      <Panel title="Applications by sector" action={metrics.sectors.length > 3 && <button className="text-button" aria-expanded={showSectors} onClick={() => setShowSectors(!showSectors)}>{showSectors ? 'Show top 3' : 'View full breakdown'}</button>}><BarChart items={showSectors ? metrics.sectors : metrics.sectors.slice(0, 3)} ariaLabel="Submitted applications by sector"/>{!showSectors && metrics.sectors.length > 3 && <p className="chart-note">Top 3 sectors shown. The full breakdown stays available.</p>}</Panel>
      <Panel title="Application channels"><BarChart items={metrics.channels.map((item) => ({ ...item, label: channelLabel(item.label) }))} ariaLabel="Submitted applications by channel"/></Panel>
    </div>
    <details className="panel dashboard-more"><summary>More application insights</summary><div className="chart-grid"><Panel title="Application funnel"><FunnelChart funnel={metrics.funnel}/></Panel><Panel title="Recorded outcomes"><div className="fact-line"><span>Rejection rate</span><strong>{metrics.rejectionRate === null ? '—' : `${metrics.rejectionRate}%`}</strong></div><p className="chart-note">Final outcomes only.</p><div className="year-strip"><span>Applications by year</span>{metrics.years.map((item) => <span className="year-chip" key={item.label}><strong>{item.label}</strong>{item.count}</span>)}</div></Panel></div></details>
  </div>;
}

function EmptyState({ title, text }) {
  return <div className="empty-state"><span className="empty-icon"><Icon name="folder" size={20}/></span><strong>{title}</strong><p>{text}</p></div>;
}

function JobsView({ data, selectedJob, onSelectJob, onSelectApplication, onSetDisposition, canManageJobs, onOpenDocument, onLaunchWorkflow, workflowsEnabled }) {
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState(() => selectedJob?.vacancy_status?.toLowerCase() === 'rejected' ? 'all' : 'current');
  const [portal, setPortal] = useState('all');
  const [fit, setFit] = useState('all');
  const [deadline, setDeadline] = useState('all');
  const [score, setScore] = useState('all');
  const [sortBy, setSortBy] = useState('posted_date');
  const [descending, setDescending] = useState(true);
  const [actionKey, setActionKey] = useState('');
  const [moreFilters, setMoreFilters] = useState(false);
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
  const current = filtered.find((job) => (job.vacancy_key || job.vacancy_id) === (selectedJob?.vacancy_key || selectedJob?.vacancy_id)) || filtered[0];
  return <div className="view-stack">
    <div className="welcome-row"><div><h1>Jobs</h1><p>{activeCount} current vacancies. Scan the essentials, open the detail.</p></div><div className="workflow-action-row"><WorkflowButton action="rank_jobs" onClick={onLaunchWorkflow} disabled={!workflowsEnabled}/><WorkflowButton action="find_jobs" className="find-jobs-button" onClick={onLaunchWorkflow} disabled={!workflowsEnabled}/></div></div>
    <div className="view-tabs" aria-label="Vacancy views">{[['current',`Current jobs · ${activeCount}`],['all',`All saved · ${data.jobs.length}`],['rejected',`Rejected · ${rejectedCount}`]].map(([value,label]) => <button key={value} aria-pressed={status === value} className={status === value ? 'active' : ''} onClick={() => setStatus(value)}>{label}</button>)}</div>
    <div className="focus-toolbar"><SearchField value={search} onChange={setSearch}/><SelectFilter label="Quick fit" value={fit} onChange={setFit} options={ [['all','All labels'],['high','High'],['medium','Medium'],['low','Low']] }/><button className="button secondary" aria-expanded={moreFilters} onClick={() => setMoreFilters(!moreFilters)}>More filters{[portal !== 'all',deadline !== 'all',score !== 'all',!['current','all','rejected'].includes(status)].filter(Boolean).length > 0 ? ' · active' : ''}</button></div>
    {moreFilters && <div className="advanced-filters"><SelectFilter label="Vacancy status" value={status} onChange={setStatus} options={ [['current','Current jobs'],['all','All saved jobs'], ...statuses.map((item) => [item,item.replaceAll('_',' ')])] }/><SelectFilter label="Portal" value={portal} onChange={setPortal} options={ [['all','All portals'], ...portals.map((item) => [item,item])] }/><SelectFilter label="Deadline" value={deadline} onChange={setDeadline} options={ [['all','Any deadline'],['has','Has deadline'],['soon','Due within 7 days'],['overdue','Overdue']] }/><SelectFilter label="Ranking score" value={score} onChange={setScore} options={ [['all','All jobs'],['scored','Score available'],['unscored','No score']] }/><SelectFilter label="Sort by" value={sortBy} onChange={setSortBy} options={ [['posted_date','Posted date'],['company','Company'],['rank_score','Rank score']] }/><button className="button secondary" onClick={() => setDescending(!descending)}>{descending ? 'Descending ↓' : 'Ascending ↑'}</button></div>}
    {actionError && <div className="notice warning-notice" role="alert">{actionError}</div>}
    {filtered.length ? <div className="focus-layout">
      <section className="focus-list panel"><div className="list-caption">{filtered.length} {filtered.length === 1 ? 'vacancy' : 'vacancies'} shown</div><div className="table-scroll"><table className="focus-table"><thead><tr><th aria-sort={sortBy === 'company' ? descending ? 'descending' : 'ascending' : 'none'}><button onClick={() => changeSort('company')}>Company / role</button></th><th>Quick fit</th><th aria-sort={sortBy === 'rank_score' ? descending ? 'descending' : 'ascending' : 'none'}><button onClick={() => changeSort('rank_score')}>Rank score{sortBy === 'rank_score' ? descending ? ' ↓' : ' ↑' : ''}</button></th></tr></thead><tbody>{filtered.map((job) => {
        const isSelected = job === current;
        return <tr key={job.vacancy_key || job.vacancy_id} className={isSelected ? 'selected-row' : ''}><td><button className="record-select" aria-pressed={isSelected} onClick={() => onSelectJob(job)}><span className="company-mark">{job.company.slice(0,1).toUpperCase()}</span><span className="record-copy"><strong>{job.company}</strong><span>{job.title}</span><small>{job.location || 'Location not stated'}</small></span></button></td><td><FitBadge value={job.quick_fit}/></td><td>{job.rank_score == null ? <span className="muted">Unranked</span> : <span className="score-value">{job.rank_score}<small>{job.rank_verdict}</small></span>}</td></tr>;
      })}</tbody></table></div></section>
      <div className="focus-detail"><JobDetails key={current.vacancy_key || current.vacancy_id} inline job={current} data={data} onSelectApplication={onSelectApplication} onOpenDocument={onOpenDocument} onLaunchWorkflow={onLaunchWorkflow} workflowsEnabled={workflowsEnabled}/><div className="disposition-row"><span>Manage saved vacancy</span><button className="button secondary" disabled={!canManageJobs || !current.vacancy_key || Boolean(actionKey)} onClick={(event) => changeDisposition(event, current)}>{actionKey ? 'Saving…' : current.vacancy_status.toLowerCase() === 'rejected' ? 'Restore to current jobs' : 'Reject vacancy'}</button></div></div>
    </div> : <EmptyState title="No matching jobs" text="Adjust your search or filters. Rejected jobs remain available under All saved."/>}
  </div>;
}

function ApplicationsView({ data, selectedApplication, onOpenApplication, onSelectJob, onOpenDocument, onLaunchWorkflow, workflowsEnabled }) {
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [sector, setSector] = useState('all');
  const [moreFilters, setMoreFilters] = useState(false);
  const sectors = [...new Set(data.applications.map((app) => app.sector).filter(Boolean))].sort();
  const statuses = [...new Set(data.applications.map((app) => app.application_status).filter(Boolean))].sort();
  const counts = computeMetrics(data.applications).statusBuckets;
  const filtered = data.applications.filter((app) => {
    const query = search.trim().toLowerCase();
    const normalized = normalizeStatus(app.application_status);
    return (!query || [app.company, app.role, app.sector, app.channel].join(' ').toLowerCase().includes(query))
      && (status === 'all' || status === 'active' && ['Active','Interview','Offer'].includes(normalized.bucket) || status === 'closed' && normalized.bucket === 'Rejected/Closed' || normalized.canonical === status)
      && (sector === 'all' || app.sector === sector);
  });
  const current = filtered.find((app) => app.application_id === selectedApplication?.application_id) || filtered[0];
  return <div className="view-stack">
    <div className="welcome-row"><div><h1>Applications</h1><p>A clear record of what is drafted, sent and resolved.</p></div><span className="read-only-note">{data.applications.length} tracker records</span></div>
    <div className="view-tabs" aria-label="Application views">{[['all',`All records · ${data.applications.length}`],['active',`Active · ${counts.Active + counts.Interview + counts.Offer}`],['drafted',`Drafts · ${counts.Drafted}`],['closed',`Closed / rejected · ${counts['Rejected/Closed']}`]].map(([value,label]) => <button key={value} className={status === value ? 'active' : ''} aria-pressed={status === value} onClick={() => setStatus(value)}>{label}</button>)}</div>
    <div className="focus-toolbar"><SearchField value={search} onChange={setSearch} placeholder="Search company, role or sector…"/><SelectFilter label="Status" value={status} onChange={setStatus} options={ [['all','All statuses'],['active','All active stages'],['closed','Closed / rejected'],...statuses.map((item) => [normalizeStatus(item).canonical,item])] }/><button className="button secondary" aria-expanded={moreFilters} onClick={() => setMoreFilters(!moreFilters)}>More filters{sector !== 'all' ? ' · active' : ''}</button></div>
    {moreFilters && <div className="advanced-filters"><SelectFilter label="Sector" value={sector} onChange={setSector} options={ [['all','All sectors'], ...sectors.map((item) => [item,item])] }/></div>}
    {current ? <div className="focus-layout"><section className="panel focus-list"><div className="list-caption">{filtered.length} records shown</div><div className="table-scroll"><table className="focus-table application-focus-table"><thead><tr><th>Application</th><th>Status</th><th>Applied</th></tr></thead><tbody>{filtered.map((app) => <tr key={app.application_id} className={app === current ? 'selected-row' : ''}><td><button className="record-select" aria-pressed={app === current} onClick={() => onOpenApplication(app)}><span className="company-mark">{app.company.slice(0,1).toUpperCase()}</span><span className="record-copy"><strong>{app.company}</strong><span>{app.role}</span><small>{app.sector}</small></span></button></td><td><StatusBadge value={app.application_status}/></td><td>{normalizeStatus(app.application_status).canonical === 'drafted' ? <span className="muted">Not submitted</span> : formatDate(app.date)}</td></tr>)}</tbody></table></div></section><div className="focus-detail"><ApplicationDetails key={current.application_id} inline app={current} data={data} onSelectJob={onSelectJob} onOpenDocument={onOpenDocument} onLaunchWorkflow={onLaunchWorkflow} workflowsEnabled={workflowsEnabled}/></div></div> : <EmptyState title="No matching applications" text="Adjust your search or filters to see more records."/>}
  </div>;
}

function DocumentsView({ data, onOpenDocument, onOpenApplication, instanceId }) {
  const [search, setSearch] = useState('');
  const [type, setType] = useState('all');
  const [selectedGroup, setSelectedGroup] = useState('');
  const [selectedFile, setSelectedFile] = useState('');
  const docs = data.documents.filter((doc) => {
    const linkedApps = data.applications.filter((app) => doc.application_ids.includes(app.application_id));
    const text = [doc.title,doc.path,doc.kind,...linkedApps.flatMap((app) => [app.company,app.role])].join(' ').toLowerCase();
    return text.includes(search.trim().toLowerCase()) && (type === 'all' || type === 'pdf' && doc.extension === '.pdf' || type === 'text' && ['.txt','.md'].includes(doc.extension) || type === 'source' && !['.pdf','.txt','.md','.docx'].includes(doc.extension) || type === 'word' && doc.extension === '.docx');
  });
  const groups = data.applications.map((app) => ({ id: app.application_id, app, docs: docs.filter((doc) => doc.application_ids.includes(app.application_id)) })).filter((group) => group.docs.length);
  const assigned = new Set(groups.flatMap((group) => group.docs.map((doc) => doc.id)));
  const unassigned = docs.filter((doc) => !assigned.has(doc.id));
  if (unassigned.length) groups.push({ id: 'unassigned', app: null, docs: unassigned });
  const current = groups.find((group) => group.id === selectedGroup) || groups[0];
  const document = current?.docs.find((doc) => doc.id === selectedFile) || current?.docs.find((doc) => doc.extension === '.pdf' && doc.kind.startsWith('cv_')) || current?.docs.find((doc) => doc.extension === '.pdf') || current?.docs[0];
  return <div className="view-stack">
    <div className="welcome-row"><div><h1>Documents</h1><p>Find the right file, grouped with its application.</p></div><span className="read-only-note"><Icon name="check" size={16}/>Read-only file library · {data.documents.length} files</span></div>
    <div className="focus-toolbar"><SearchField value={search} onChange={setSearch} placeholder="Search documents or applications…"/><SelectFilter label="File type" value={type} onChange={setType} options={ [['all','All document types'],['pdf','PDF'],['text','Text / Markdown'],['source','Source files'],['word','Word']] }/></div>
    {current ? <div className="focus-layout documents-focus"><section className="document-browser"><div className="browser-heading"><h2>Grouped by application</h2><span>{docs.length} files shown</span></div><div className="folder-list">{groups.map((group) => <button key={group.id} className={`application-folder ${group === current ? 'selected' : ''}`} aria-pressed={group === current} onClick={() => { setSelectedGroup(group.id); setSelectedFile(''); }}><span className="folder-mark"><Icon name="folder" size={22}/></span><span className="folder-copy"><strong>{group.app?.company || 'Unassigned / legacy files'}</strong><span>{group.app?.role || 'Files without a unique application match'}</span><small>{group.docs.length} {group.docs.length === 1 ? 'file' : 'files'}</small></span>{group.app && <StatusBadge value={group.app.application_status}/>}</button>)}</div><div className="panel selected-group-files"><div className="panel-heading"><h2>{current.app ? 'Application files' : 'Unassigned files'}</h2>{current.app && <button className="text-button" onClick={() => onOpenApplication(current.app)}>Application details</button>}</div>{!current.app && <p className="group-explanation">These files have no unique tracker or application-folder match.</p>}<div className="document-list">{current.docs.map((doc) => <div className={document?.id === doc.id ? 'selected-file' : ''} key={doc.id}><DocumentLink document={doc} onOpen={(file) => setSelectedFile(file.id)}/></div>)}</div></div><p className="group-explanation">Files are linked using existing tracker references or exact archive folders. File availability does not confirm submission.</p></section><DocumentViewer key={`${instanceId}:${document.id}`} inline document={document} instanceId={instanceId} onExpand={onOpenDocument}/></div> : <EmptyState title="No documents found" text="Try another search or document type. Missing tracker references stay marked in the application record."/>}
  </div>;
}

function DetailModal({ title, eyebrow, onClose, children, inline = false }) {
  if (inline) return <section className="inline-detail panel" aria-label={title}><header className="detail-header"><div><div className="eyebrow">{eyebrow}</div><h2>{title}</h2></div></header><div className="detail-content">{children}</div></section>;
  return <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
    <section className="detail-modal" role="dialog" aria-modal="true" aria-label={title}>
      <header className="detail-header"><div><div className="eyebrow">{eyebrow}</div><h2>{title}</h2></div><button className="icon-button" type="button" onClick={onClose} aria-label="Close details"><Icon name="close"/></button></header>
      <div className="detail-content">{children}</div>
    </section>
  </div>;
}

function JobDetails({ job, data, onClose, onSelectApplication, onOpenDocument, onLaunchWorkflow, workflowsEnabled, inline = false }) {
  const applications = job.application_ids.map((id) => data.applications.find((app) => app.application_id === id)).filter(Boolean);
  const savedDescriptions = data.documents.filter((doc) => job.description_document_ids.includes(doc.id));
  const researchSources = Object.entries(job.research?.sources ?? {});
  const rejected = job.vacancy_status.toLowerCase() === 'rejected';
  return <DetailModal inline={inline} title={job.title} eyebrow={job.company} onClose={onClose}>
    <div className="detail-topline"><VacancyBadge value={job.vacancy_status}/><span className="labelled-fit">Quick fit <FitBadge value={job.quick_fit}/></span><span className="score-pill">Rank score: {job.rank_score === null ? 'Not ranked' : `${job.rank_score} · ${job.rank_verdict || 'Rank score'}`}</span></div>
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

function ApplicationDetails({ app, data, onClose, onSelectJob, onOpenDocument, onLaunchWorkflow, workflowsEnabled, inline = false }) {
  const vacancy = data.jobs.find((job) => job.vacancy_id === app.vacancy_id);
  return <DetailModal inline={inline} title={app.role} eyebrow={app.company} onClose={onClose}>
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
  const [density, setDensity] = useState(() => { try { return localStorage.getItem('job-search-density') === 'compact' ? 'compact' : 'comfortable'; } catch { return 'comfortable'; } });
  const [contentWidth, setContentWidth] = useState(() => { try { return localStorage.getItem('job-search-width') === 'wide' ? 'wide' : 'balanced'; } catch { return 'balanced'; } });
  useEffect(() => { try { localStorage.setItem('job-search-density', density); localStorage.setItem('job-search-width', contentWidth); } catch { /* Preferences remain available for this session. */ } }, [density, contentWidth]);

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
  const openJob = (job) => { setSelectedApplication(null); setSelectedJob(job); setView('jobs'); };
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

  return <div className={`app-shell density-${density} width-${contentWidth}`}>
    <aside className="sidebar">
      <div className="brand"><span className="brand-mark"><Icon name="spark" size={19}/></span><span><strong>AI Job Search</strong><small>Personal workspace</small></span></div>

      <nav aria-label="Primary navigation">{NAV.map((item) => <button key={item.id} title={item.label} aria-label={item.label} aria-current={view === item.id ? 'page' : undefined} className={`nav-item ${view === item.id ? 'active' : ''}`} onClick={() => navigate(item.id)}><Icon name={item.icon} size={18}/><span>{item.label}</span>{view === item.id && <span className="nav-active-mark"/>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="read-only-card"><span className="read-only-icon"><Icon name="check" size={15}/></span><div><strong>{workflowEnabled ? 'Approval-controlled' : activeMode === 'live' ? 'Local edits available' : 'Read-only mode'}</strong><small>{workflowEnabled ? 'No submission or employer contact' : activeMode === 'live' ? 'Vacancy triage only' : 'Source files stay untouched'}</small></div></div><div className="sidebar-footer">Local data · {bridgeStatus?.workspace_label || 'Workspace status unavailable'}</div></div>
    </aside>
    <main className="main-area">
      <header className="topbar"><div className="breadcrumb"><span>Workspace</span><span>/</span><strong>{NAV.find((item) => item.id === view)?.label}</strong></div><div className="topbar-right"><ModeSelector status={bridgeStatus} onSwitchBegin={setSwitchingTo} onSwitchFailed={() => setSwitchingTo('')} onChanged={() => setLoading(true)}/><span className="system-state"><i className={`live-dot ${workflowEnabled ? '' : 'offline-dot'}`}/>{workflowEnabled ? 'Codex controller ready' : activeMode === 'demo' ? 'Workflow execution disabled' : bridgeStatus?.live_setup_complete ? 'Codex execution disabled' : 'Setup required'}</span><button className="button secondary activity-button" onClick={() => setActivityOpen(true)}>Activity</button><button className="icon-button refresh-button" title="Refresh data" onClick={load}><span className={loading ? 'refreshing' : ''}>↻</span></button></div></header>
      <div className="page-content"><div className="view-preferences"><label>Spacing <select aria-label="View spacing" value={density} onChange={(event) => setDensity(event.target.value)}><option value="comfortable">Comfortable</option><option value="compact">Compact</option></select></label><label>Width <select aria-label="Content width" value={contentWidth} onChange={(event) => setContentWidth(event.target.value)}><option value="balanced">Balanced</option><option value="wide">Full width</option></select></label></div>
        {modeMismatch && <div className="notice warning-notice"><strong>Workspace changed.</strong><span>{modeMismatch}</span></div>}
        {bridgeStatus?.startup_warning && <div className="notice warning-notice"><strong>Workspace setup needs attention.</strong><span>{bridgeStatus.startup_warning}</span></div>}
        {activeMode === 'live' && !bridgeStatus?.live_setup_complete && <div className="notice warning-notice"><strong>Complete setup before using Live workflows.</strong><span>Run the existing AI Job Search setup workflow, then restart with a configured private workspace and --setup-complete. No Codex workflows are available until setup passes.</span></div>}
        {data.warnings.length > 0 && <div className="notice warning-notice"><strong>Some data could not be loaded.</strong><span>{data.warnings.join(' ')}</span></div>}
        {view === 'dashboard' && <Dashboard data={data} metrics={metrics} onNavigate={navigate} onSelectJob={openJob} onOpenDocument={setSelectedDocument} onLaunchWorkflow={launchWorkflow} workflowsEnabled={workflowEnabled}/>}
        {view === 'jobs' && <JobsView selectedJob={selectedJob} onOpenDocument={setSelectedDocument} onLaunchWorkflow={launchWorkflow} workflowsEnabled={workflowEnabled} data={data} onSelectJob={openJob} onSelectApplication={openApplication} onSetDisposition={setVacancyDisposition} canManageJobs={canManageJobs}/>}
        {view === 'applications' && <ApplicationsView selectedApplication={selectedApplication} onLaunchWorkflow={launchWorkflow} workflowsEnabled={workflowEnabled} data={data} onOpenApplication={openApplication} onSelectJob={openJob} onOpenDocument={setSelectedDocument}/>}
        {view === 'documents' && <DocumentsView instanceId={bridgeStatus?.instance_id} data={data} onOpenDocument={setSelectedDocument} onOpenApplication={openApplication}/>}
      </div>
    </main>
    <DocumentViewer document={selectedDocument} onClose={() => setSelectedDocument(null)} instanceId={bridgeStatus?.instance_id}/>
    <ActionLauncher action={workflowAction?.action} target={workflowAction?.target} data={data} mode={activeMode} enabled={workflowEnabled} onClose={() => setWorkflowAction(null)} onStart={startWorkflow}/>
    <ActivityPanel open={activityOpen} onClose={() => setActivityOpen(false)} mode={activeMode} enabled={workflowEnabled} token={actionToken} instanceId={bridgeStatus?.instance_id} data={data} onRefreshData={load} onOpenDocument={setSelectedDocument} onLaunchWorkflow={launchWorkflow}/>
  </div>;
}
