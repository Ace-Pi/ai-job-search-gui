import React, { useEffect, useMemo, useState } from 'react';

export const ACTION_TITLES = {
  find_jobs: 'Find Jobs',
  rank_jobs: 'Rank Jobs',
  prepare_application: 'Prepare Application',
  interview_preparation: 'Interview Preparation',
  record_outcome: 'Record Outcome',
};

const WAITING = new Set(['awaiting_fit_approval', 'awaiting_posting_integrity_approval', 'awaiting_outcome_approval', 'awaiting_tool_approval', 'awaiting_user_input']);
const TERMINAL = new Set(['completed', 'failed', 'interrupted', 'cancelled', 'needs_attention']);
const OUTCOME_STATUSES = ['applied', 'interview', 'offer', 'hired', 'offer_declined', 'rejected', 'no_response', 'interview_only', 'withdrawn'];
const STAGES = [['', 'No stage update'], ['phone', 'Phone screen'], ['technical', 'Technical interview'], ['case', 'Case interview'], ['final', 'Final round'], ['offer', 'Offer received']];
const DRAFT_CHECK_LABELS = {
  independent_review_passed: 'Independent review',
  factual_grounding_passed: 'Factual grounding',
  cv_pdf_compiled: 'CV PDF compilation',
  cover_letter_pdf_compiled: 'Cover letter PDF compilation',
  cv_page_count_passed: 'CV page count',
  cover_letter_page_count_passed: 'Cover letter page count',
  cv_layout_passed: 'CV layout',
  cover_letter_layout_passed: 'Cover letter layout',
  cv_visual_inspection_passed: 'CV visual inspection',
  cover_letter_visual_inspection_passed: 'Cover letter visual inspection',
  cv_ats_parseability_passed: 'CV ATS parseability',
  cv_contact_data_passed: 'CV contact data',
  cv_reading_order_passed: 'CV reading order',
  cv_ascii_dates_passed: 'CV ASCII dates',
  keyword_coverage_checked: 'Keyword coverage',
  final_checklist_passed: 'Final checklist',
  workflow_budgets_respected: 'Workflow time budgets',
  retry_limits_respected: 'Retry limits',
};

function draftCheckLabel(name) {
  return DRAFT_CHECK_LABELS[name] || name.replaceAll('_', ' ');
}

function failedCheckLabel(name) {
  if (name === 'workflow_state_not_verified') return 'Workflow state was not verified';
  if (name === 'recording_started_before_verification') return 'Recording started before verification';
  if (name === 'external_action_reported') return 'An external action was reported';
  if (name === 'keyword_coverage_checked') return 'Keyword coverage was not checked';
  if (name === 'workflow_budgets_respected') return 'Workflow time budget was exceeded';
  if (name === 'retry_limits_respected') return 'A retry limit was exceeded';
  if (name.endsWith('_passed') || name.endsWith('_compiled')) return `${draftCheckLabel(name)} check failed`;
  return `${draftCheckLabel(name)} was not verified`;
}

export function ActionLauncher({ action, data, target, mode, enabled, onClose, onStart }) {
  const [focus, setFocus] = useState('');
  const [location, setLocation] = useState('');
  const [limit, setLimit] = useState('10');
  const [stage, setStage] = useState('');
  const [outcome, setOutcome] = useState('interview');
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [notes, setNotes] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  if (!action) return null;
  const title = ACTION_TITLES[action];
  const application = target?.application;
  const job = target?.job;
  const disabled = mode !== 'live' || !enabled;
  const requiredDate = action === 'record_outcome' && application?.application_status?.toLowerCase() === 'drafted';

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      let inputs = {};
      if (action === 'find_jobs') inputs = { focus: focus.trim(), location: location.trim() };
      if (action === 'rank_jobs') inputs = { focus: focus.trim(), limit: Number(limit) };
      if (action === 'prepare_application') inputs = { vacancy_id: job?.vacancy_id };
      if (action === 'interview_preparation') inputs = { application_id: application?.application_id, stage };
      if (action === 'record_outcome') inputs = { application_id: application?.application_id, details: { status: outcome, date, stage, notes: notes.trim() } };
      await onStart(action, inputs);
    } catch (reason) {
      setError(reason.message || 'Could not start the workflow.');
    } finally {
      setBusy(false);
    }
  }

  return <div className="workflow-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
    <section className="workflow-dialog" role="dialog" aria-modal="true" aria-label={title}>
      <header className="workflow-dialog-header"><div><div className="eyebrow">Existing Codex workflow</div><h2>{title}</h2></div><button className="icon-button" type="button" aria-label="Close" onClick={onClose}>×</button></header>
      <form onSubmit={submit} className="workflow-form">
        {disabled && <div className="notice warning-notice"><strong>Workflow execution is unavailable.</strong><span>{mode === 'demo' ? 'Demo mode is strictly read-only.' : 'The local Codex controller is not connected.'}</span></div>}
        {action === 'find_jobs' && <>
          <p>Search through the saved portal skills and search strategy. Results will be deduplicated into the existing vacancy data.</p>
          <label>Focus area <input value={focus} maxLength={160} onChange={(event) => setFocus(event.target.value)} placeholder="Optional, e.g. data engineering"/></label>
          <label>Location <input value={location} maxLength={160} onChange={(event) => setLocation(event.target.value)} placeholder="Use saved preferences or specify a market"/></label>
        </>}
        {action === 'rank_jobs' && <>
          <p>Rank saved eligible vacancies using the existing ranking workflow and independent scorer requirement.</p>
          <label>Focus area <input value={focus} maxLength={160} onChange={(event) => setFocus(event.target.value)} placeholder="Optional"/></label>
          <label>Maximum jobs <select value={limit} onChange={(event) => setLimit(event.target.value)}>{[5, 10].map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
        </>}
        {action === 'prepare_application' && <>
          <p>This starts a read-only fit assessment for the selected vacancy. Drafting remains paused until you approve the assessment.</p>
          {job && <div className="workflow-target"><strong>{job.company} · {job.title}</strong><small>Vacancy ID: {job.vacancy_id}</small></div>}
        </>}
        {action === 'interview_preparation' && <>
          <p>Prepare from the selected application's existing archive and interview history.</p>
          {application && <div className="workflow-target"><strong>{application.company} · {application.role}</strong><small>Application ID: {application.application_id}</small></div>}
          <label>Upcoming stage <select value={stage} onChange={(event) => setStage(event.target.value)}>{STAGES.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
        </>}
        {action === 'record_outcome' && <>
          <p>Enter the outcome you reported. The workflow first shows the exact tracker and archive changes; it will wait for a separate approval before writing.</p>
          {application && <div className="workflow-target"><strong>{application.company} · {application.role}</strong><small>Current tracker status: {application.application_status} · {application.application_id}</small></div>}
          <label>Outcome / new status <select value={outcome} onChange={(event) => setOutcome(event.target.value)}>{OUTCOME_STATUSES.map((value) => <option value={value} key={value}>{value.replaceAll('_', ' ')}</option>)}</select></label>
          <label>{requiredDate ? 'Actual submission date (required)' : 'Outcome date'} <input type="date" required={requiredDate} value={date} onChange={(event) => setDate(event.target.value)}/></label>
          <label>Interview stage reached <select value={stage} onChange={(event) => setStage(event.target.value)}>{STAGES.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
          <label>Notes <textarea value={notes} maxLength={1500} onChange={(event) => setNotes(event.target.value)} placeholder="Only details you reported; optional" rows={4}/></label>
        </>}
        {error && <div className="workflow-error" role="alert">{error}</div>}
        <footer className="workflow-form-actions"><button type="button" className="button secondary" onClick={onClose}>Cancel</button><button className="button primary" disabled={disabled || busy || (action !== 'find_jobs' && action !== 'rank_jobs' && !(job || application))}>{busy ? 'Starting…' : action === 'prepare_application' ? 'Start read-only assessment' : `Start ${title}`}</button></footer>
      </form>
    </section>
  </div>;
}

function statusLabel(run) {
  if (run.status?.startsWith('awaiting_')) return 'Awaiting approval';
  return run.status?.replaceAll('_', ' ') || 'Unknown';
}

function jsonText(value) {
  return JSON.stringify(value ?? {}, null, 2);
}

function AssessmentCard({ run, assessment, action, token, instanceId, reload }) {
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [error, setError] = useState('');
  if (!assessment) return <p className="muted">Waiting for the workflow assessment…</p>;
  const isOutcome = run.action === 'record_outcome';
  const result = isOutcome ? assessment.assessment : assessment.assessment;
  async function decide(decision) {
    setBusy(true); setError('');
    try {
      const endpoint = isOutcome ? 'outcome-approval' : 'business-approval';
      const body = isOutcome
        ? { decision, application_id: run.application_id, proposal_version: assessment.proposal_version }
        : { decision, vacancy_id: assessment.vacancy_id, assessment_version: assessment.assessment_version };
      const response = await fetch(`/api/workflows/runs/${run.id}/${endpoint}`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Action-Token': token, 'X-Bridge-Instance': instanceId || '' }, body: JSON.stringify(body) });
      const value = await response.json();
      if (!response.ok) throw new Error(value.error || 'Approval was rejected. Refresh the activity panel and review the current request.');
      await reload(run.id);
    } catch (reason) { setError(reason.message || 'Approval failed.'); }
    finally { setBusy(false); }
  }
  if (run.status === 'awaiting_posting_integrity_approval') {
    return <section className="approval-card"><div className="eyebrow">Posting integrity gate</div><h3>Review before assessment</h3><p>{result?.verdict_line || 'The posting raised integrity findings.'}</p>{result?.counts && <pre>{jsonText(result.counts)}</pre>}<div className="approval-actions"><button className="button secondary" disabled={busy} onClick={() => decide('skip')}>Skip</button><button className="button primary" disabled={busy} onClick={() => decide('continue_with_posting')}>Continue with posting</button></div>{error && <p className="workflow-error">{error}</p>}</section>;
  }
  if (isOutcome) {
    return <section className="approval-card"><div className="eyebrow">Outcome approval · read-only proposal</div><h3>{result.company} · {result.role}</h3><div className="fact-line"><span>Current tracker status</span><strong>{result.current_status}</strong></div><div className="fact-line"><span>Proposed tracker status</span><strong>{result.proposed_status}</strong></div><div className="fact-line"><span>Date</span><strong>{result.date || 'Not recorded'}</strong></div><div className="fact-line"><span>Tracker note</span><strong>{result.tracker_note || 'None'}</strong></div><div className="fact-line"><span>Archive changes</span><strong>{result.archive_changes?.join('; ') || 'None'}</strong></div><p>{result.summary}</p><details><summary>Review full assessment</summary><pre>{jsonText(result)}</pre></details><div className="approval-actions"><button className="button secondary" disabled={busy} onClick={() => decide('skip')}>Skip application</button><button className="button primary" disabled={busy} onClick={() => decide('approve')}>Approve outcome update</button></div>{error && <p className="workflow-error">{error}</p>}</section>;
  }
  const eligible = run.fit_approval_eligible === true;
  return <section className="approval-card"><div className="eyebrow">Fit approval · read-only assessment</div><h3>{result.company} · {result.role_title}</h3><div className="fit-score-large">{result.overall_fit_score ?? '—'}<small>/ 100 suitability</small></div><p>{result.summary}</p><div className="fact-line"><span>Recommendation</span><strong>{result.recommendation || 'Not stated'}</strong></div><div className="fact-line"><span>Eligibility</span><strong>{result.eligibility?.verdict || 'Not recorded'}</strong></div><p>{result.eligibility?.summary}</p><div className="fact-line"><span>Language gate</span><strong>{result.language_gate?.verdict || 'Not recorded'}</strong></div><p>{result.language_gate?.summary}</p>{Array.isArray(result.strengths) && result.strengths.length > 0 && <><h4>Strengths</h4><ul>{result.strengths.map((item, index) => <li key={index}>{item}</li>)}</ul></>}{Array.isArray(result.gaps) && result.gaps.length > 0 && <><h4>Gaps</h4><ul>{result.gaps.map((item, index) => <li key={index}>{item}</li>)}</ul></>}{!eligible && <div className="notice warning-notice"><strong>Drafting is blocked.</strong><span>{(run.fit_approval_blocked_reasons || []).join(', ') || 'Eligibility or language criteria did not pass.'}</span></div>}<details><summary>Review full assessment</summary><pre>{jsonText(result)}</pre></details><div className="approval-actions"><button className="button secondary" disabled={busy} onClick={() => decide('skip')}>Skip application</button><button className="button primary" disabled={!eligible || busy} onClick={() => decide('approve_drafting')}>Approve Drafting</button></div>{error && <p className="workflow-error">{error}</p>}</section>;
}

function NativeApproval({ run, approval, token, instanceId, reload }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function decide(decision) {
    setBusy(true); setError('');
    try {
      const response = await fetch(`/api/workflows/runs/${run.id}/approvals/${approval.id}`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Action-Token': token, 'X-Bridge-Instance': instanceId || '' }, body: JSON.stringify({ decision }) });
      const value = await response.json();
      if (!response.ok) throw new Error(value.error || 'Codex tool approval is stale or out of scope.');
      await reload(run.id);
    } catch (reason) { setError(reason.message || 'Decision failed.'); }
    finally { setBusy(false); }
  }
  return <section className="approval-card native-approval"><div className="eyebrow">Native Codex tool approval</div><h3>{approval.method}</h3><p>Approve this exact one-time operation. This is separate from application fit approval.</p><pre>{jsonText(approval.params)}</pre><div className="approval-actions"><button className="button secondary" disabled={busy} onClick={() => decide('deny')}>Deny</button><button className="button primary" disabled={busy} onClick={() => decide('approve')}>Approve this operation</button></div>{error && <p className="workflow-error">{error}</p>}</section>;
}

function UserInputRequest({ run, request, token, instanceId, reload }) {
  const [answers, setAnswers] = useState({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const questions = request.params?.questions || [];
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const response = await fetch(`/api/workflows/runs/${run.id}/user-input/${request.id}`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Action-Token': token, 'X-Bridge-Instance': instanceId || '' }, body: JSON.stringify({ answers }) });
      const value = await response.json();
      if (!response.ok) throw new Error(value.error || 'The requested answers were rejected.');
      await reload(run.id);
    } catch (reason) { setError(reason.message || 'Could not send answers.'); }
    finally { setBusy(false); }
  }
  return <form className="approval-card user-input-card" onSubmit={submit}><div className="eyebrow">Codex needs information</div>{questions.map((question) => <div className="question-block" key={question.id}><strong>{question.question || question.header || 'Please choose an answer'}</strong>{question.options?.length ? <div className="question-options">{question.options.map((option) => <label key={option.label || option.value}><input type={question.isMultiSelect ? 'checkbox' : 'radio'} name={question.id} value={option.value || option.label} checked={(answers[question.id] || []).includes(option.value || option.label)} onChange={(event) => setAnswers((current) => {
    const selected = current[question.id] || [];
    const next = question.isMultiSelect
      ? event.target.checked ? [...selected, event.target.value] : selected.filter((item) => item !== event.target.value)
      : [event.target.value];
    return { ...current, [question.id]: next };
  })}/>{option.label || option.value}</label>)}</div> : null}{question.allowFreeResponse !== false && <textarea aria-label={`${question.header || question.id} response`} rows={2} value={(answers[question.id] || []).filter((item) => !question.options?.some((option) => item === (option.value || option.label))).join('\n')} onChange={(event) => setAnswers((current) => ({ ...current, [question.id]: [...(current[question.id] || []).filter((item) => !question.options?.some((option) => item === (option.value || option.label))), ...(event.target.value ? [event.target.value] : [])] }))} placeholder="Your answer"/>}</div>)}{error && <p className="workflow-error">{error}</p>}<button className="button primary" disabled={busy}>Send answers</button></form>;
}

export function ActivityPanel({ open, onClose, mode, enabled, token, instanceId, data, onRefreshData, onOpenDocument }) {
  const [runs, setRuns] = useState([]);
  const [selectedId, setSelectedId] = useState('');
  const [selectedRun, setSelectedRun] = useState(null);
  const [assessment, setAssessment] = useState(null);
  const [verification, setVerification] = useState(null);
  const [events, setEvents] = useState([]);
  const [error, setError] = useState('');
  const [notificationPermission, setNotificationPermission] = useState(typeof Notification === 'undefined' ? 'unsupported' : Notification.permission);
  const [busy, setBusy] = useState(false);
  const [runsLoaded, setRunsLoaded] = useState(false);
  const liveEnabled = mode === 'live' && enabled;

  async function fetchJson(url, options = {}) {
    const response = await fetch(url, { ...options, headers: { ...(options.headers || {}), 'X-Bridge-Instance': instanceId || '', ...(options.method === 'POST' ? { 'Content-Type': 'application/json', 'X-Action-Token': token } : {}) } });
    const value = await response.json();
    if (!response.ok) throw new Error(value.error || `Local workflow service returned ${response.status}`);
    return value;
  }
  async function fetchRuns() {
    if (!liveEnabled) return;
    try {
      const value = await fetchJson('/api/workflows/runs');
      setRuns(value.runs || []);
      setRunsLoaded(true);
      if (!selectedId && value.runs?.length) setSelectedId(value.runs[0].id);
    } catch (reason) { setRunsLoaded(true); setError(reason.message || 'Could not load workflow history.'); }
  }
  async function reloadRun(runId) {
    await fetchRuns();
    if (!runId) return;
    try {
      const value = await fetchJson(`/api/workflows/runs/${runId}`);
      setSelectedRun(value.run);
      setEvents(value.run.events || []);
      if (TERMINAL.has(value.run.status)) onRefreshData();
    } catch (reason) { setError(reason.message || 'Could not refresh workflow.'); }
  }

  useEffect(() => { if (open) { setError(''); setRunsLoaded(false); fetchRuns(); } }, [open, liveEnabled]);
  useEffect(() => {
    const run = runs.find((item) => item.id === selectedId);
    if (!run) { setSelectedRun(null); return; }
    setSelectedRun(run); setEvents(run.events || []);
    if (run.status?.startsWith('awaiting_')) {
      fetchJson(`/api/workflows/runs/${run.id}/assessment`).then(setAssessment).catch(() => setAssessment(null));
    } else setAssessment(null);
    if (TERMINAL.has(run.status)) fetchJson(`/api/workflows/runs/${run.id}/verification`).then((value) => setVerification(value.verification)).catch(() => setVerification(null));
    else setVerification(null);
  }, [selectedId, runs]);
  useEffect(() => {
    if (!open || !liveEnabled || !runsLoaded || !selectedId) return undefined;
    const selected = runs.find((item) => item.id === selectedId);
    const after = (selected?.events || []).reduce((sequence, item) => Math.max(sequence, Number(item.seq) || 0), 0);
    const eventSource = new EventSource(`/api/workflows/runs/${selectedId}/events?after=${after}&instance=${encodeURIComponent(instanceId || '')}`);
    eventSource.addEventListener('workflow', (event) => {
      let item;
      try { item = JSON.parse(event.data); } catch { return; }
      setEvents((current) => current.some((entry) => entry.seq === item.seq) ? current : [...current, item].slice(-200));
      fetchRuns();
      fetchJson(`/api/workflows/runs/${selectedId}`).then((value) => {
        setSelectedRun(value.run);
        if (TERMINAL.has(value.run.status)) onRefreshData();
      }).catch(() => {});
      if (['completed', 'failed', 'needs_attention', 'tool_approval_requested', 'fit_assessment_ready', 'outcome_proposal_ready'].includes(item.type) && notificationPermission === 'granted') {
        const title = item.type === 'tool_approval_requested' || item.type === 'fit_assessment_ready' || item.type === 'outcome_proposal_ready' ? 'AI Job Search needs your approval' : `Workflow ${item.type.replaceAll('_', ' ')}`;
        new Notification(title, { body: item.message || 'Open the activity panel for details.' });
      }
    });
    eventSource.onerror = () => {};
    return () => eventSource.close();
  }, [open, liveEnabled, runsLoaded, selectedId, notificationPermission]);

  async function cancelRun(run) {
    setBusy(true); setError('');
    try { await fetchJson(`/api/workflows/runs/${run.id}/cancel`, { method: 'POST', body: '{}' }); await reloadRun(run.id); }
    catch (reason) { setError(reason.message || 'Cancellation failed.'); }
    finally { setBusy(false); }
  }
  async function enableNotifications() {
    if (typeof Notification === 'undefined') return;
    setNotificationPermission(await Notification.requestPermission());
  }

  const pendingCount = runs.reduce((count, run) => count + (WAITING.has(run.status) ? 1 : 0), 0);
  const current = selectedRun || runs.find((run) => run.id === selectedId);
  const validationSummary = current?.result_summary || [...events].reverse().find((item) => ['failed', 'needs_attention'].includes(item.type) && typeof item.data?.summary === 'string')?.data.summary;
  const runArtifactPaths = current?.result_artifacts || verification?.draft?.artifacts || [];
  const runArtifacts = useMemo(() => runArtifactPaths.map((path) => data?.documents?.find((document) => document.path === path)).filter(Boolean), [runArtifactPaths, data]);
  if (!open) return null;
  return <div className="workflow-backdrop activity-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
    <section className="activity-panel" role="dialog" aria-modal="true" aria-label="Workflow activity">
      <header className="workflow-dialog-header"><div><div className="eyebrow">Local Codex app-server</div><h2>Workflow activity</h2></div><button className="icon-button" type="button" aria-label="Close activity" onClick={onClose}>×</button></header>
      <div className="activity-toolbar"><span className={`system-state ${liveEnabled ? '' : 'system-disabled'}`}><i className="live-dot"/>{liveEnabled ? 'Controller connected' : mode === 'demo' ? 'Execution disabled in demo mode' : 'Controller unavailable'}</span>{typeof Notification !== 'undefined' && <button className="text-button small" onClick={enableNotifications} disabled={notificationPermission === 'granted'}>{notificationPermission === 'granted' ? 'Browser notifications on' : 'Enable notifications'}</button>}</div>
      {error && <div className="workflow-error" role="alert">{error}</div>}
      {!liveEnabled ? <div className="empty-state"><strong>Activity is unavailable</strong><p>Workflow history and every action are disabled in Demo Mode.</p></div> : <div className="activity-layout">
        <aside className="workflow-run-list"><div className="eyebrow">Recent execution history · {runs.length}</div>{runs.length ? runs.map((run) => <button key={run.id} className={`workflow-run-row ${selectedId === run.id ? 'selected' : ''}`} onClick={() => setSelectedId(run.id)}><span className={`workflow-state-dot state-${run.status?.replaceAll('_', '-')}`}/><span className="workflow-run-copy"><strong>{ACTION_TITLES[run.action] || run.action?.replaceAll('_', ' ')}</strong><small>{run.application_company ? `${run.application_company} · ${run.application_role}` : run.assessment_company ? `${run.assessment_company} · ${run.assessment_role}` : run.vacancy_id ? `Vacancy ${run.vacancy_id}` : run.phase || 'Workflow'} · {new Date(run.created_at).toLocaleString()}</small><em>{statusLabel(run)}</em></span></button>) : <p className="muted">No workflows started yet.</p>}</aside>
        <div className="workflow-run-detail">{current ? <>
          <div className="run-detail-heading"><div><div className="eyebrow">{ACTION_TITLES[current.action] || current.action?.replaceAll('_', ' ')}</div><h3>{current.application_company ? `${current.application_company} · ${current.application_role}` : current.assessment_company ? `${current.assessment_company} · ${current.assessment_role}` : current.vacancy_id ? `Vacancy ${current.vacancy_id}` : current.id}</h3></div><div className={`run-status state-${current.status?.replaceAll('_', '-')}`}>{statusLabel(current)}</div></div>
          <div className="run-stage-line"><span>Current stage</span><strong>{current.phase?.replaceAll('_', ' ') || (TERMINAL.has(current.status) ? 'Finished' : 'Queued')}</strong>{current.turn_id && <small>Turn {current.turn_id}</small>}</div>
          {current.status === 'awaiting_fit_approval' && <AssessmentCard run={current} assessment={assessment} action={fetchJson} token={token} instanceId={instanceId} reload={reloadRun}/>}
          {current.status === 'awaiting_posting_integrity_approval' && <AssessmentCard run={current} assessment={assessment} action={fetchJson} token={token} instanceId={instanceId} reload={reloadRun}/>}
          {current.status === 'awaiting_outcome_approval' && <AssessmentCard run={current} assessment={assessment} action={fetchJson} token={token} instanceId={instanceId} reload={reloadRun}/>}
          {TERMINAL.has(current.status) && ((current.pending_native_approvals || []).length > 0 || (current.pending_user_inputs || []).length > 0) && <div className="notice warning-notice"><strong>This workflow ended before the request was handled.</strong><span>Nothing was approved. Start a new workflow if you want to retry.</span></div>}
          {!TERMINAL.has(current.status) && (current.pending_native_approvals || []).map((approval) => <NativeApproval key={approval.id} run={current} approval={approval} token={token} instanceId={instanceId} reload={reloadRun}/>)}
          {!TERMINAL.has(current.status) && (current.pending_user_inputs || []).map((request) => <UserInputRequest key={request.id} run={current} request={request} token={token} instanceId={instanceId} reload={reloadRun}/>)}
          {!TERMINAL.has(current.status) && <button className="button secondary cancel-run-button" disabled={busy} onClick={() => cancelRun(current)}>Cancel this workflow</button>}
          {validationSummary && <section className="run-summary"><div className="eyebrow">Why it stopped</div><p>{validationSummary}</p></section>}
          {current.failed_checks?.length > 0 && <section className="run-summary"><h4>Validation blocked completion</h4><ul>{current.failed_checks.map((check) => <li key={check}>{failedCheckLabel(check)}</li>)}</ul></section>}
          {current.diagnostics?.length > 0 && <section className="run-summary"><h4>Diagnostics</h4><ul>{current.diagnostics.map((item, index) => <li key={index}>{item}</li>)}</ul></section>}
          {runArtifacts.length > 0 && <section className="run-summary"><h4>Available artifacts</h4><div className="document-list">{runArtifacts.map((document) => <button key={document.id} className="document-link" onClick={() => onOpenDocument(document)}>{document.title} · {document.path}</button>)}</div></section>}
          {verification?.draft?.checks && <section className="run-summary"><h4>Draft validation checks</h4><div className="check-grid">{Object.entries(verification.draft.checks).map(([key, passed]) => <span className={passed ? 'check-pass' : 'check-fail'} key={key}>{passed ? '✓' : '×'} {draftCheckLabel(key)}</span>)}</div></section>}
          {verification?.action && <section className="run-summary"><h4>Workflow validation</h4><pre>{jsonText(verification.action)}</pre></section>}
          <section className="run-summary"><h4>Recent activity</h4>{events.length ? <ol className="event-list">{[...events].reverse().slice(0, 30).map((item) => <li key={item.seq}><time>{new Date(item.at).toLocaleTimeString()}</time><span><strong>{item.type.replaceAll('_', ' ')}</strong><small>{item.message}</small>{item.data?.operation && <details><summary>Requested operation</summary><pre>{jsonText(item.data.operation)}</pre></details>}</span></li>)}</ol> : <p className="muted">Waiting for workflow events…</p>}</section>
        </> : <div className="empty-state"><strong>Select a workflow</strong><p>Progress, approvals, diagnostics, and recent activity will appear here.</p></div>}</div>
      </div>}
    </section>
  </div>;
}

export function WorkflowButton({ action, onClick, disabled = false, className = '' }) {
  return <button type="button" className={`button secondary workflow-action-button ${className}`} onClick={() => onClick(action)} disabled={disabled}>{ACTION_TITLES[action]}</button>;
}
