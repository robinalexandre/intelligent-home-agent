/** What the hub answers on the routes of docs/hub-api.md §8.4, fictional. Tests only. */

import { SESSION_ID } from '../testFixtures';

export const NEW_SESSION_ID = '9b1d2c3e-4f5a-4b6c-8d7e-0f1a2b3c4d5e';

export const remoteStatus = {
  machines: [
    {
      machine: 'mac',
      enabled: true,
      computer: 'on',
      runner: true,
      online: true,
      last_poll_at: '2026-11-26T14:34:00Z',
      repos: [
        { id: 'widgets', default: true },
        { id: 'gadgets', default: false },
      ],
      coder: false,
      runner_version: '1.0',
      ready: true,
      // A newer hub's field: skipped.
      later_field: { x: 1 },
    },
    {
      machine: 'windows',
      enabled: false,
      computer: null,
      runner: false,
      online: false,
      last_poll_at: null,
      repos: [],
      coder: false,
      runner_version: null,
      ready: false,
    },
  ],
  queue_hours: { default: 48, max: 168 },
  prompt_minutes: 30,
  permission_modes: ['default', 'acceptEdits', 'plan'],
};

const base = {
  machine: 'mac',
  session_id: SESSION_ID,
  repo: 'widgets',
  branch: null,
  permission_mode: 'default',
  held: null,
  stop_requested: false,
  created_at: '2026-11-26T14:30:00Z',
  expires_at: '2026-11-28T14:30:00Z',
  started_at: null,
  finished_at: null,
  detail: null,
  prompt: null,
};

export const commands = [
  { ...base, id: 'rc_0000000000000001', kind: 'send', text: 'Run the tests again', state: 'queued', held: 'open_in_terminal' },
  { ...base, id: 'rc_0000000000000002', kind: 'send', text: 'Fix the lint', state: 'running', started_at: '2026-11-26T14:31:00Z' },
  { ...base, id: 'rc_0000000000000003', kind: 'send', text: null, state: 'done', finished_at: '2026-11-26T14:20:00Z' },
  { ...base, id: 'rc_0000000000000004', kind: 'send', text: null, state: 'expired', finished_at: '2026-11-25T14:20:00Z' },
];

export const permissionPrompt = {
  id: 'rp_0000000000000001',
  command_id: 'rc_0000000000000002',
  session_id: SESSION_ID,
  machine: 'mac',
  kind: 'permission',
  tool: 'Bash',
  summary: 'Run the test suite',
  detail: 'npm test',
  questions: null,
  state: 'pending',
  decision: null,
  message: null,
  answers: null,
  created_at: '2026-11-26T14:32:00Z',
  expires_at: '2026-11-26T15:02:00Z',
  answered_at: null,
  // What a later hub adds (#406): read past, never needed.
  risk: 'low',
};

export const questionPrompt = {
  ...permissionPrompt,
  id: 'rp_0000000000000002',
  kind: 'question',
  tool: 'AskUserQuestion',
  summary: null,
  detail: null,
  questions: [
    {
      question: 'Which format?',
      header: 'Format',
      multi_select: false,
      options: [
        { label: 'CSV', description: 'Plain text' },
        { label: 'JSON', description: null },
      ],
    },
    {
      question: 'Which columns?',
      header: null,
      multi_select: true,
      options: [
        { label: 'Date', description: null },
        { label: 'Amount', description: null },
        { label: 'Payee', description: null },
      ],
    },
  ],
};

export const rights = {
  session_id: SESSION_ID,
  machine: 'mac',
  command_id: 'rc_0000000000000002',
  reported_at: '2026-11-26T14:31:00Z',
  rights: {
    permission_mode: 'default',
    default_mode: { value: 'acceptEdits', source: 'project' },
    permissions: [
      { kind: 'allow', rule: 'Bash(npm test:*)', source: 'project' },
      { kind: 'ask', rule: 'Bash(git push:*)', source: 'local' },
      { kind: 'deny', rule: 'Read(./.env)', source: 'project' },
    ],
    hooks: [
      { event: 'PostToolUse', matcher: 'Edit', type: 'command', command: 'npx prettier --write', source: 'project' },
      { event: 'PermissionRequest', matcher: null, type: 'command', command: 'python3 -I session_remote.py hook', source: 'runner' },
    ],
    files: [
      { source: 'project', path: '.claude/settings.json', found: true },
      { source: 'local', path: '.claude/settings.local.json', found: false },
      { source: 'runner', path: 'this run’s settings', found: true },
    ],
    truncated: true,
  },
};
