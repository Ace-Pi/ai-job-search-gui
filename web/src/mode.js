export function snapshotMatchesStatus(status, data) {
  return Boolean(status && data
    && status.configuration_matches_data !== false
    && status.mode === data.mode
    && status.workspace_environment === data.workspace_environment
    && status.workspace_key === data.workspace_key
    && status.instance_id === data.bridge_instance_id);
}

export function liveModeReady(status) {
  return Boolean(status?.live_workspace_configured && status?.live_setup_complete);
}

export function workspaceDescription(status) {
  if (!status) return "Local workspace status unavailable";
  if (status.mode === "demo") return "Fictional sample data · read-only · no Codex execution";
  if (status.workspace_environment === "test") {
    return status.workflows_enabled ? "Vacancy updates and Codex execution available" : "Vacancy updates available · Codex execution disabled";
  }
  return status.workflows_enabled
    ? "Configured private workspace · vacancy updates and Codex execution available"
    : "Configured private workspace · vacancy updates available · Codex execution disabled";
}
