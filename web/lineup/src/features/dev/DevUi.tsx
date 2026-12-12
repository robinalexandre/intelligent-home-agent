/**
 * The sheets and dialogs a Dev screen opens (Acquitter, Mettre de côté, Confier à Claude, the
 * host actions' confirmations), from its buttons, menus or keys, one at a time.
 */

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';
import type { DraftKind, DraftMode } from '../../api/delegate';
import type { CommentBody, Deployment } from '../../api/dev';
import type { HunkRef, SessionDraftRequest } from '../../api/sessionFeedback';
import type { Space } from '../../api/types';
import { ConfirmDialog } from './components';
import { DelegateSheet } from './DelegateSheet';
import { SessionSheet } from './SessionSheet';
import { AckSheet, AskHunkSheet, CommentSheet, DeploymentReviewSheet, ParkSheet } from './sheets';
import { useDevActions } from './useDev';

export type DevSheet =
  | { kind: 'ack'; prId: string; ref: string; repo: string; asksDate?: boolean }
  | { kind: 'ackRun'; runId: string; title: string }
  | { kind: 'park'; prId: string; ref: string }
  | { kind: 'delegate'; about: { kind: DraftKind; id: string }; mode: DraftMode; space?: Space | undefined }
  | { kind: 'toSession'; request: SessionDraftRequest }
  | { kind: 'askHunk'; prId: string; hunk: HunkRef }
  | { kind: 'comment'; prId: string; subject: string; body: Omit<CommentBody, 'text'> }
  | { kind: 'deployReview'; deployment: Deployment; state: 'approved' | 'rejected' }
  | { kind: 'confirm'; title: string; button: string; destructive?: boolean; onConfirm: () => void };

interface DevUiValue {
  open: (sheet: DevSheet) => void;
  isOpen: boolean;
}

const DevUiContext = createContext<DevUiValue | null>(null);

export function DevUiProvider({ children }: { children: ReactNode }) {
  const [sheet, setSheet] = useState<DevSheet | null>(null);
  const actions = useDevActions();
  const close = useCallback(() => setSheet(null), []);
  const value = useMemo(() => ({ open: setSheet, isOpen: sheet !== null }), [sheet]);

  let shown: ReactNode = null;
  if (sheet) {
    switch (sheet.kind) {
      case 'ack':
        shown = (
          <AckSheet
            subject={{ kind: 'pr', id: sheet.prId, ref: sheet.ref, repo: sheet.repo }}
            asksDate={sheet.asksDate ?? false}
            actions={actions}
            onClose={close}
          />
        );
        break;
      case 'ackRun':
        shown = <AckSheet subject={{ kind: 'run', id: sheet.runId, title: sheet.title }} actions={actions} onClose={close} />;
        break;
      case 'park':
        shown = <ParkSheet id={sheet.prId} refText={sheet.ref} actions={actions} onClose={close} />;
        break;
      case 'delegate':
        shown = <DelegateSheet about={sheet.about} initialMode={sheet.mode} space={sheet.space} onClose={close} />;
        break;
      case 'toSession':
        shown = <SessionSheet request={sheet.request} onClose={close} />;
        break;
      case 'comment':
        shown = <CommentSheet prId={sheet.prId} subject={sheet.subject} body={sheet.body} onClose={close} />;
        break;
      case 'deployReview':
        shown = <DeploymentReviewSheet deployment={sheet.deployment} state={sheet.state} onClose={close} />;
        break;
      case 'askHunk': {
        const { prId, hunk } = sheet;
        shown = (
          <AskHunkSheet
            path={hunk.path}
            onCancel={close}
            onNext={(question) =>
              setSheet({ kind: 'toSession', request: { about: { kind: 'pr', id: prId }, topic: 'hunk', hunk, question } })
            }
          />
        );
        break;
      }
      case 'confirm':
        shown = (
          <ConfirmDialog
            title={sheet.title}
            button={sheet.button}
            destructive={sheet.destructive ?? false}
            onCancel={close}
            onConfirm={() => {
              close();
              sheet.onConfirm();
            }}
          />
        );
        break;
    }
  }

  return (
    <DevUiContext.Provider value={value}>
      {children}
      {shown}
    </DevUiContext.Provider>
  );
}

export function useDevUi(): DevUiValue {
  const value = useContext(DevUiContext);
  if (!value) throw new Error('useDevUi needs a DevUiProvider.');
  return value;
}
