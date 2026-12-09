/** The names of the dev hosts a row comes from (docs/hub-api.md §7): GitHub, GitLab, Azure DevOps. */

import { commonCopy } from './copy';

/** "GitHub", "GitLab", "Azure DevOps"; a host a newer server adds is shown as it is named. */
export function hostLabel(host: string): string {
  const names: Record<string, string> = {
    github: commonCopy.source.github,
    gitlab: commonCopy.source.gitlab,
    ado: commonCopy.source.ado,
  };
  return names[host] ?? host;
}

/** The capsule a row of another host than GitHub carries. */
export function hostCapsules(host: string | null | undefined): string[] {
  return host && host !== 'github' ? [hostLabel(host)] : [];
}
