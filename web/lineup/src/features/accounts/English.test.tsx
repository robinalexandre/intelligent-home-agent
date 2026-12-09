import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { dataStrings, frenchLeft, inEnglish } from '../../test/english';
import { fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn } from '../../test/renderApp';

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date('2026-11-26T14:35:00Z'));
  inEnglish();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const main = () => document.querySelector('main')!;

describe('Accounts in English', () => {
  it('lists the accounts and walks the add sheet with no French left', async () => {
    signIn();
    mockFetch({
      'GET /hub/v1/overview': { body: fixtures.overview },
      'GET /hub/v1/accounts': { body: fixtures.accounts },
      'POST /hub/v1/accounts/oauth/microsoft': { status: 201, body: fixtures.accountsFlowMicrosoft },
    });
    renderApp('/settings/accounts');
    expect(await screen.findByRole('heading', { level: 1, name: 'Accounts' })).toBeInTheDocument();
    await screen.findByTestId(`account-${fixtures.accounts.accounts[0]!.id}`);
    expect(screen.getAllByRole('checkbox', { name: 'Show' }).length).toBeGreaterThan(0);
    const data = dataStrings(fixtures.accounts, fixtures.overview, fixtures.accountsFlowMicrosoft);
    expect(frenchLeft(main(), data)).toEqual([]);

    await userEvent.click(screen.getByRole('button', { name: 'Add an account' }));
    expect(screen.getByRole('dialog', { name: 'Add an account' })).toBeInTheDocument();
    expect(frenchLeft(document.body, data)).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: /^Fastmail/ }));
    expect(screen.getByRole('checkbox', { name: 'Contacts and birthdays' })).toBeChecked();
    expect(frenchLeft(document.body, data)).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }));
    expect(screen.getByLabelText('App password')).toHaveAttribute('type', 'password');
    expect(frenchLeft(document.body, data)).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    await userEvent.click(screen.getByRole('button', { name: /^Outlook/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Sign in with Microsoft' }));
    expect((await screen.findByTestId('user-code')).textContent).toBe('ABCD-EFGH');
    expect(frenchLeft(document.body, data)).toEqual([]);
  });
});
