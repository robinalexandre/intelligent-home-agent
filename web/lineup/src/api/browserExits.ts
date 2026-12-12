/**
 * How the remote browser's sites leave the server (`GET`/`PUT /browser/exits`, docs/hub-api.md
 * §31). A server without the remote browser, and an older one, answers `404`: the app shows
 * nothing.
 */

import { queryOptions } from '@tanstack/react-query';
import type { HubClient } from './client';

export type ExitKind = 'direct' | 'vpn' | 'home';

export interface BrowserExit {
  id: string;
  kind: ExitKind;
  /** The VPN's country. */
  country?: string;
  /** The home connection's Tailscale exit node. */
  node?: string;
  unavailable?: boolean;
}

export interface SiteRule {
  domain: string;
  exit: string;
  unavailable?: boolean;
}

export interface ExitNode {
  id: string;
  name: string;
  dns?: string;
  os?: string;
  online?: boolean;
  selected?: boolean;
  /** `kernel`, `userspace`, or one a later hub adds. */
  type?: string;
}

export interface BrowserExits {
  exits: BrowserExit[];
  rules: SiteRule[];
  available: string[];
  /** Null: the home connection's control does not answer. */
  nodes: ExitNode[] | null;
}

export function browserExitsQuery(client: HubClient) {
  return queryOptions({
    queryKey: ['browser-exits'] as const,
    queryFn: () => client.request<BrowserExits>('/browser/exits'),
  });
}

/** What the hub takes: no `unavailable` marks, which it works out itself. */
export function saveBrowserExits(client: HubClient, exits: BrowserExit[], rules: SiteRule[]): Promise<BrowserExits> {
  return client.request<BrowserExits>('/browser/exits', {
    method: 'PUT',
    body: {
      exits: exits.map(({ unavailable: _u, ...exit }) => exit),
      rules: rules.map(({ domain, exit }) => ({ domain, exit })),
    },
  });
}

export function isUserspace(node: ExitNode): boolean {
  return node.type === 'userspace';
}
