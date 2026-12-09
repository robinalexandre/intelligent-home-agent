/** Shapes shared by several Hub API resources (docs/hub-api.md §1, §3, §4). */

/** An instant, ISO 8601 UTC with a `Z`. */
export type Instant = string;
/** A local day, `YYYY-MM-DD`. */
export type LocalDay = string;
/** A local moment, `YYYY-MM-DD` or `YYYY-MM-DD HH:MM`. */
export type LocalMoment = string;

/** §3: every item belongs to one space. */
export type Space = 'pro' | 'perso';
/** The scope picker's value; `all` is "Tout". */
export type Scope = Space | 'all';

/** `gitlab` from API level 4 (docs/hub-api.md §7, §29). */
export type Host = 'github' | 'ado' | 'gitlab';

/** §4: one source's freshness. */
export interface SourceFreshness {
  refreshed_at: Instant | null;
  refreshed_by: string | null;
  stale: boolean;
  low_power?: boolean;
  commit?: string | null;
  errors: string[];
}

export interface SessionsFreshness {
  machines: { machine: string; last_upload_at: Instant | null }[];
}

export interface Sources {
  github?: SourceFreshness;
  ado?: SourceFreshness;
  gitlab?: SourceFreshness;
  notes?: SourceFreshness;
  kb?: SourceFreshness & { notes?: number };
  sessions?: SessionsFreshness;
}

export type SourceName = 'github' | 'ado' | 'gitlab' | 'notes' | 'kb';
