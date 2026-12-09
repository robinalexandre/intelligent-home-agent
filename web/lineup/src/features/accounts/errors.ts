/** A failed call of the Accounts screen in words (docs/hub-api.md §28's codes first). */

import { isHubError } from '../../api/errors';
import { commonCopy, errorMessage } from '../../shared/copy';
import { accountsCopy as copy } from './copy';

export function accountsErrorText(error: unknown, off: string = copy.off): string {
  if (!isHubError(error)) return commonCopy.error.unknown;
  switch (error.code) {
    case 'sign_in_failed':
      return copy.error.signInFailed;
    case 'exists':
      return copy.error.exists;
    case 'not_available':
      return copy.error.notAvailable;
    case 'reauthorize':
      return copy.error.reauthorize;
    case 'upstream':
      return copy.error.upstream;
    case 'invalid':
      return copy.error.invalid;
    case 'not_found':
    case 'disabled':
      return off;
    default:
      return errorMessage(error);
  }
}
