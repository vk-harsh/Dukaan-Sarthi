/**
 * Semantic ID Registry for Tier-1 In-App Native Control.
 * Every interactive element in Dukaan Sarthi has a data-agent-id for Asistent to target directly.
 */

export type AgentId =
  // Navigation
  | 'nav-dashboard'
  | 'nav-billing'
  | 'nav-maal'
  | 'nav-shop'
  | 'nav-data'
  | 'nav-insights'
  | 'nav-settings'
  | 'nav-help'

  // Data Ingestion
  | 'drop-zone'
  | 'file-input'
  | 'ingest-table-select'
  | 'ingest-sheet-select'
  | 'ingest-btn'
  | 'table-list'
  | 'table-row'
  | 'table-preview'

  // Query & Insights
  | 'nl-query-input'
  | 'nl-query-btn'
  | 'nl-query-examples'
  | 'query-history'
  | 'chart-type-select'
  | 'export-pdf'
  | 'export-excel'
  | 'export-csv'
  | 'refresh-data'
  | 'new-chart'

  // Asistent Panel
  | 'asistent-toggle'
  | 'asistent-chat-input'
  | 'asistent-send-btn'
  | 'asistent-voice-btn'
  | 'asistent-mode-guide'
  | 'asistent-mode-approve'
  | 'asistent-mode-handsfree'
  | 'asistent-clear-chat'
  | 'asistent-settings'

  // Filters & Controls
  | 'filter-date-range'
  | 'filter-category'
  | 'filter-store'
  | 'filter-apply'
  | 'filter-clear'
  | 'kpi-card'
  | 'insight-item'

  // Overlay & Safety
  | 'approval-approve'
  | 'approval-cancel'
  | 'approval-guide'
  | 'takeover-indicator'
  | 'voice-orb'

  // Settings
  | 'settings-local-mode'
  | 'settings-api-key'
  | 'settings-theme'
  | 'settings-language'
  | 'settings-save';

export const AGENT_ID_GROUPS = {
  navigation: [
    'nav-dashboard',
    'nav-billing',
    'nav-maal',
    'nav-shop',
    'nav-data',
    'nav-insights',
    'nav-settings',
    'nav-help',
  ] as AgentId[],

  dataIngestion: [
    'drop-zone',
    'file-input',
    'ingest-table-select',
    'ingest-sheet-select',
    'ingest-btn',
    'table-list',
    'table-row',
    'table-preview',
  ] as AgentId[],

  queryInsights: [
    'nl-query-input',
    'nl-query-btn',
    'nl-query-examples',
    'query-history',
    'chart-type-select',
    'export-pdf',
    'export-excel',
    'export-csv',
    'refresh-data',
    'new-chart',
  ] as AgentId[],

  asistent: [
    'asistent-toggle',
    'asistent-chat-input',
    'asistent-send-btn',
    'asistent-voice-btn',
    'asistent-mode-guide',
    'asistent-mode-approve',
    'asistent-mode-handsfree',
    'asistent-clear-chat',
    'asistent-settings',
  ] as AgentId[],

  filters: [
    'filter-date-range',
    'filter-category',
    'filter-store',
    'filter-apply',
    'filter-clear',
    'kpi-card',
    'insight-item',
  ] as AgentId[],

  safety: [
    'approval-approve',
    'approval-cancel',
    'approval-guide',
    'takeover-indicator',
    'voice-orb',
  ] as AgentId[],

  settings: [
    'settings-local-mode',
    'settings-api-key',
    'settings-theme',
    'settings-language',
    'settings-save',
  ] as AgentId[],
} as const;

export const ALL_AGENT_IDS = [
  ...AGENT_ID_GROUPS.navigation,
  ...AGENT_ID_GROUPS.dataIngestion,
  ...AGENT_ID_GROUPS.queryInsights,
  ...AGENT_ID_GROUPS.asistent,
  ...AGENT_ID_GROUPS.filters,
  ...AGENT_ID_GROUPS.safety,
  ...AGENT_ID_GROUPS.settings,
] as const;

export function isValidAgentId(id: string): id is AgentId {
  return ALL_AGENT_IDS.includes(id as AgentId);
}

export function getAgentIdGroup(id: AgentId): keyof typeof AGENT_ID_GROUPS | 'unknown' {
  for (const [group, ids] of Object.entries(AGENT_ID_GROUPS)) {
    if (ids.includes(id)) {
      return group as keyof typeof AGENT_ID_GROUPS;
    }
  }
  return 'unknown';
}

// Tooltip text for each agent ID (used by in_app_guide)
export const AGENT_ID_TOOLTIPS: Record<AgentId, string> = {
  // Navigation
  'nav-dashboard': 'Go to Dashboard overview',
  'nav-billing': 'Make a bill',
  'nav-maal': 'Products, stock and purchases',
  'nav-shop': 'Khata, customers and daybook',
  'nav-data': 'Manage data sources and tables',
  'nav-insights': 'View charts and insights',
  'nav-settings': 'Open Settings',
  'nav-help': 'Open Help & Documentation',

  // Data Ingestion
  'drop-zone': 'Drag and drop CSV/Excel files here to load data',
  'file-input': 'Click to browse and select a data file',
  'ingest-table-select': 'Choose a name for the new table',
  'ingest-sheet-select': 'Select which sheet to import (Excel only)',
  'ingest-btn': 'Load the selected file into DuckDB',
  'table-list': 'View all loaded tables',
  'table-row': 'Click to preview table data',
  'table-preview': 'Preview first 100 rows of the table',

  // Query & Insights
  'nl-query-input': 'Type your business question in plain English or Hinglish',
  'nl-query-btn': 'Generate SQL and run query',
  'nl-query-examples': 'See example questions you can ask',
  'query-history': 'View and rerun previous queries',
  'chart-type-select': 'Choose visualization type',
  'export-pdf': 'Export current view as PDF report',
  'export-excel': 'Export data and charts to Excel',
  'export-csv': 'Export raw data as CSV',
  'refresh-data': 'Reload data from source',
  'new-chart': 'Create a new chart from query results',

  // Asistent
  'asistent-toggle': 'Open or close Asistent copilot panel',
  'asistent-chat-input': 'Type a command or question for Asistent',
  'asistent-send-btn': 'Send message to Asistent',
  'asistent-voice-btn': 'Start/stop voice input',
  'asistent-mode-guide': 'Switch to Guide Mode - Asistent shows you what to do',
  'asistent-mode-approve': 'Switch to Approve Mode - Asistent asks before acting',
  'asistent-mode-handsfree': 'Switch to Hands-Free Mode - Asistent acts automatically',
  'asistent-clear-chat': 'Clear conversation history',
  'asistent-settings': 'Configure Asistent behavior',

  // Filters
  'filter-date-range': 'Filter data by date range',
  'filter-category': 'Filter by product category',
  'filter-store': 'Filter by store location',
  'filter-apply': 'Apply selected filters',
  'filter-clear': 'Clear all filters',
  'kpi-card': 'Key metric card - click for details',
  'insight-item': 'Business insight - click to explore',

  // Safety
  'approval-approve': 'Approve the pending action',
  'approval-cancel': 'Cancel the pending action',
  'approval-guide': 'Switch to Guide Mode for this action',
  'takeover-indicator': 'Human takeover active - automation paused',
  'voice-orb': 'Click to start voice command',

  // Settings
  'settings-local-mode': 'Enable Local Mode - statistical BI and local voice run offline',
  'settings-api-key': 'Configure cloud API keys (disabled in Local Mode)',
  'settings-theme': 'Choose light or dark theme',
  'settings-language': 'Set interface language',
  'settings-save': 'Save settings changes',
};

export function getTooltip(id: AgentId): string {
  return AGENT_ID_TOOLTIPS[id] || 'No description available';
}