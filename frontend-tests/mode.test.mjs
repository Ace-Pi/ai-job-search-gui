import test from 'node:test';
import assert from 'node:assert/strict';
import { liveModeReady, snapshotMatchesStatus, workspaceDescription } from '../web/src/mode.js';

const status = {
  mode: 'live',
  workspace_environment: 'test',
  workspace_key: 'fictional-test-workspace',
  instance_id: 'bridge-instance-1',
  configuration_matches_data: true,
  workflows_enabled: false,
  live_workspace_configured: true,
  live_setup_complete: true,
};

const snapshot = {
  mode: 'live',
  workspace_environment: 'test',
  workspace_key: 'fictional-test-workspace',
  bridge_instance_id: 'bridge-instance-1',
};

test('authoritative status must match the data snapshot mode, environment, root and bridge instance', () => {
  assert.equal(snapshotMatchesStatus(status, snapshot), true);
  assert.equal(snapshotMatchesStatus({ ...status, mode: 'demo' }, snapshot), false);
  assert.equal(snapshotMatchesStatus({ ...status, workspace_key: 'other' }, snapshot), false);
  assert.equal(snapshotMatchesStatus({ ...status, instance_id: 'old-instance' }, snapshot), false);
  assert.equal(snapshotMatchesStatus({ ...status, workspace_environment: 'private' }, snapshot), false);
  assert.equal(snapshotMatchesStatus({ ...status, configuration_matches_data: false }, snapshot), false);
});

test('mode labels explain execution boundaries and use the configured environment label', () => {
  assert.match(workspaceDescription({ mode: 'demo' }), /read-only.*no Codex execution/i);
  assert.match(workspaceDescription({ ...status, workflows_enabled: true }), /Codex execution available/i);
  assert.match(workspaceDescription({ ...status, workflows_enabled: false }), /Vacancy updates available.*Codex execution disabled/i);
  assert.match(workspaceDescription({ ...status, workspace_environment: 'private', workflows_enabled: true }), /Configured private workspace.*Codex execution available/i);
  assert.equal(liveModeReady(status), true);
  assert.equal(liveModeReady({ ...status, live_setup_complete: false }), false);
});
