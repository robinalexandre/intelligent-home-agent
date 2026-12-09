import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import aboutOf130 from '../../test/responses/about-1.3.0.json';
import about from '../../test/responses/about.json';
import { dataStrings, frenchLeft, inEnglish } from '../../test/english';
import { clone, fixtures } from '../../test/fixtures';
import { mockFetch, renderApp, signIn, type FetchCall, type MockRoutes } from '../../test/renderApp';
import { aboutStore } from '../../shared/assistant';
import { devFixtures } from '../dev/testFixtures';
import { firstRunStore } from './entry';

const API = '/hub/v1';
const GITHUB = 'github-github.com';
const ADO = 'ado-dev.azure.com-acme';
const LEVEL_4 = { ...about, api_level: 4, version: '1.5.0' };
const [widgets, gadgets] = fixtures.devRepos.repos;
const githubAccount = fixtures.devAccounts.accounts[0]!;

const writes = (calls: FetchCall[]) => calls.filter((call) => call.method !== 'GET');
const toastText = () => document.querySelector('.toast-region')?.textContent ?? '';
const card = (id: string) => screen.getByTestId(`account-${id}`);

function serve(server: object = LEVEL_4) {
  aboutStore.set(server as typeof LEVEL_4);
  return server;
}

function open(path: string, routes: MockRoutes = {}, server: object = LEVEL_4) {
  signIn();
  serve(server);
  const calls = mockFetch({
    [`GET ${API}/overview`]: { body: fixtures.overview },
    [`GET ${API}/about`]: { body: server },
    [`GET ${API}/dev`]: { body: devFixtures.dev },
    [`GET ${API}/dev/accounts`]: { body: fixtures.devAccounts },
    [`GET ${API}/dev/repos`]: { body: fixtures.devRepos },
    [`GET ${API}/dev/accounts/${GITHUB}/repos`]: { body: fixtures.devProviderRepos },
    ...routes,
  });
  const user = userEvent.setup();
  return { ...renderApp(path), calls, user };
}

/** `PUT /dev/accounts/{github}` answers `after`, and the list reads it from then on, as the hub does. */
function accountChanges(after: typeof githubAccount): MockRoutes {
  let changed = false;
  return {
    [`PUT ${API}/dev/accounts/${GITHUB}`]: () => {
      changed = true;
      return { body: { account: after } };
    },
    [`GET ${API}/dev/accounts`]: () => ({
      body: changed
        ? { ...fixtures.devAccounts, accounts: fixtures.devAccounts.accounts.map((a) => (a.id === GITHUB ? after : a)) }
        : fixtures.devAccounts,
    }),
  };
}

beforeEach(() => {
  inEnglish();
  firstRunStore.set('done');
});

afterEach(() => {
  vi.unstubAllGlobals();
  firstRunStore.clear();
});

describe('Followed repositories', () => {
  it('shows the accounts, the followed repositories and the account’s others to tick', async () => {
    const { calls } = open('/settings/repos');
    expect(await screen.findByRole('heading', { level: 1, name: 'Followed repositories' })).toBeInTheDocument();
    await screen.findByTestId(`account-${GITHUB}`);

    expect(card(GITHUB)).toHaveTextContent('GitHub · github.com');
    expect(card(GITHUB)).toHaveTextContent('Signed in as sam · 2 repositories followed');
    expect(within(card(GITHUB)).getByRole('switch', { name: 'Allow actions' })).not.toBeChecked();
    const gitlab = card('gitlab-git.example.com');
    expect(gitlab).toHaveTextContent('GitLab · git.example.com');
    expect(within(gitlab).getByText('Paused')).toBeInTheDocument();
    expect(within(gitlab).getByRole('button', { name: /Resume/ })).toBeInTheDocument();
    expect(within(gitlab).getByRole('switch', { name: 'Follow every repository' })).toBeChecked();
    expect(card(ADO)).toHaveTextContent('Azure DevOps · acme');
    expect(card(ADO)).toHaveTextContent('Read through your computers');
    // Read through the computers, the server cannot act there: no write switch.
    expect(within(card(ADO)).queryByRole('switch', { name: 'Allow actions' })).toBeNull();

    // The first account's repositories: what each follows, only the kinds GitHub offers.
    const followed = await screen.findByTestId(`repo-${widgets!.path}`);
    const kinds = within(followed).getByRole('group', { name: 'What to follow in acme/widgets' });
    expect(within(kinds).getAllByRole('checkbox').map((box) => box.parentElement?.textContent)).toEqual([
      'Pull requests',
      'CI runs',
      'Issues',
      'Security watch',
      'Coding jobs',
    ]);
    expect(within(kinds).getByRole('checkbox', { name: 'Issues' })).toBeChecked();
    expect(within(kinds).getByRole('checkbox', { name: 'Security watch' })).not.toBeChecked();
    expect(within(screen.getByTestId(`repo-${gadgets!.path}`)).getByText('Paused')).toBeInTheDocument();

    expect(await screen.findByRole('checkbox', { name: 'Follow acme/docs-site' })).not.toBeChecked();
    expect(screen.getByRole('checkbox', { name: 'Follow acme/widgets' })).toBeChecked();
    expect(within(screen.getByTestId('pick-sam/dotfiles')).getByText('Archived')).toBeInTheDocument();
    expect(calls.some((call) => call.path.startsWith(`${API}/dev/accounts/${GITHUB}/repos`))).toBe(true);
    expect(screen.getByRole('link', { name: 'Open Features' })).toHaveAttribute('href', '/lineup/settings/features');
    expect(frenchLeft(document.querySelector('main')!, dataStrings(fixtures.devAccounts, fixtures.devRepos, fixtures.devProviderRepos))).toEqual([]);
  });

  it('follows a ticked repository with the right PUT', async () => {
    const followedNow = { repo: { ...clone(widgets!), id: 'r_aa11bb22cc', path: 'acme/docs-site', name: 'docs-site' } };
    const { calls, user } = open('/settings/repos', { [`PUT ${API}/dev/repos`]: { status: 201, body: followedNow } });

    await user.click(await screen.findByRole('checkbox', { name: 'Follow acme/docs-site' }));

    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]).toMatchObject({
      method: 'PUT',
      path: `${API}/dev/repos`,
      body: { account: GITHUB, path: 'acme/docs-site', url: 'https://github.com/acme/docs-site' },
    });
    await waitFor(() => expect(toastText()).toContain('Following acme/docs-site'));
  });

  it('changes what a repository is followed for, sending every kind', async () => {
    const changed = { repo: { ...clone(widgets!), follow: { ...widgets!.follow, issues: false } } };
    const { calls, user } = open('/settings/repos', { [`PUT ${API}/dev/repos/${widgets!.id}`]: { body: changed } });
    const row = await screen.findByTestId(`repo-${widgets!.path}`);

    await user.click(within(row).getByRole('checkbox', { name: 'Issues' }));

    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]).toMatchObject({
      method: 'PUT',
      path: `${API}/dev/repos/${widgets!.id}`,
      body: { follow: { prs: true, ci: true, issues: false, security: false, jobs: false } },
    });
  });

  it('pauses an account', async () => {
    const paused = { account: { ...clone(githubAccount), paused: true } };
    const { calls, user } = open('/settings/repos', accountChanges(paused.account));
    await screen.findByTestId(`account-${GITHUB}`);

    await user.click(within(card(GITHUB)).getByRole('button', { name: /Pause/ }));

    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]).toMatchObject({ method: 'PUT', path: `${API}/dev/accounts/${GITHUB}`, body: { paused: true } });
    await waitFor(() => expect(toastText()).toContain('Account paused'));
    await waitFor(() => expect(within(card(GITHUB)).getByText('Paused')).toBeInTheDocument());
  });

  it('allows actions only when asked, and says when the sign-in must be done again', async () => {
    const after = { account: { ...clone(githubAccount), write: true, write_needs_sign_in: true } };
    const { calls, user } = open('/settings/repos', accountChanges(after.account));
    await screen.findByTestId(`account-${GITHUB}`);

    await user.click(within(card(GITHUB)).getByRole('switch', { name: 'Allow actions' }));

    await waitFor(() => expect(writes(calls)[0]).toMatchObject({ body: { write: true } }));
    expect(await within(card(GITHUB)).findByText('Sign in again to allow actions.')).toBeInTheDocument();
  });

  it('searches the account’s repositories once the typing settles', async () => {
    const { calls, user } = open('/settings/repos');
    const search = await screen.findByRole('searchbox', { name: 'Search repositories' });

    await user.type(search, 'docs');

    await waitFor(() => expect(calls.some((call) => call.path.endsWith('/repos?q=docs'))).toBe(true));
    const asked = calls.filter((call) => call.path.startsWith(`${API}/dev/accounts/${GITHUB}/repos`)).map((call) => call.path);
    expect(asked.filter((path) => /q=(d|do|doc)$/.test(path))).toEqual([]);
  });

  it('types a repository of an account read through the computers', async () => {
    const added = { repo: { ...clone(fixtures.devRepos.repos[2]!), id: 'r_99', path: 'acme/shop/web' } };
    const { calls, user } = open('/settings/repos', { [`PUT ${API}/dev/repos`]: { status: 201, body: added } });
    await screen.findByTestId(`account-${ADO}`);

    await user.click(within(card(ADO)).getByRole('button', { name: /Choose repositories/ }));
    const panel = await screen.findByTestId('repos-panel');
    expect(panel).toHaveTextContent('Repositories · Azure DevOps · acme');
    expect(within(panel).getByTestId('repo-acme/shop/shop-api')).toBeInTheDocument();
    await user.type(within(panel).getByRole('textbox', { name: 'Repository path' }), 'acme/shop/web');
    await user.click(within(panel).getByRole('button', { name: 'Add' }));

    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]).toMatchObject({ method: 'PUT', body: { account: ADO, path: 'acme/shop/web' } });
    expect(calls.some((call) => call.path.startsWith(`${API}/dev/accounts/${ADO}/repos`))).toBe(false);
  });

  it('asks before removing an account', async () => {
    const { calls, user } = open('/settings/repos', { [`DELETE ${API}/dev/accounts/${GITHUB}`]: { status: 204 } });
    await screen.findByTestId(`account-${GITHUB}`);

    await user.click(within(card(GITHUB)).getByRole('button', { name: 'Remove' }));
    const dialog = await screen.findByRole('alertdialog');
    expect(dialog).toHaveTextContent('Remove this account?');
    expect(dialog).toHaveTextContent('its 2 followed repositories go with it');
    expect(writes(calls)).toEqual([]);
    await user.click(within(dialog).getByRole('button', { name: 'Remove' }));

    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]).toMatchObject({ method: 'DELETE', path: `${API}/dev/accounts/${GITHUB}` });
  });

  it('signs in with the device flow: the code, then a look every interval until it is done', async () => {
    const signingIn = { ...clone(githubAccount), id: 'gitlab-gitlab.com', provider: 'gitlab', host: 'gitlab.com', label: 'GitLab', login: null, has_token: false, signing_in: true };
    const device = {
      user_code: 'WDJB-MJHT',
      verification_uri: 'https://gitlab.com/oauth/device',
      verification_uri_complete: null,
      interval: 1,
      expires_in: 900,
    };
    let polls = 0;
    const { calls, user } = open('/settings/repos', {
      [`POST ${API}/dev/accounts`]: { status: 201, body: { account: signingIn, device } },
      [`POST ${API}/dev/accounts/gitlab-gitlab.com/device/poll`]: () => {
        polls += 1;
        return polls < 2
          ? { body: { state: 'pending', account: signingIn } }
          : { body: { state: 'done', account: { ...signingIn, login: 'sam', has_token: true, signing_in: false } } };
      },
    });
    await screen.findByTestId(`account-${GITHUB}`);

    await user.click(screen.getByRole('button', { name: /Add an account/ }));
    const sheet = await screen.findByRole('dialog', { name: 'Add an account' });
    // A provider this app does not know is not offered.
    expect(within(sheet).getAllByRole('radio').map((r) => r.textContent)).not.toContain('Forge');
    await user.click(within(sheet).getByRole('radio', { name: 'GitLab' }));
    expect(within(sheet).getByRole('radio', { name: /^Sign in with GitLab/ })).toBeChecked();
    await user.click(within(sheet).getByRole('button', { name: 'Add' }));

    await waitFor(() => expect(writes(calls)[0]).toMatchObject({ method: 'POST', body: { provider: 'gitlab', auth: 'device', everything: false } }));
    expect(writes(calls)[0]!.headers.get('Idempotency-Key')).toBeTruthy();
    const signIn = await screen.findByRole('dialog', { name: 'Sign in to GitLab' });
    expect(within(signIn).getByTestId('device-code')).toHaveTextContent('WDJB-MJHT');
    expect(within(signIn).getByRole('button', { name: 'Copy' })).toBeInTheDocument();
    expect(within(signIn).getByRole('link', { name: 'Open gitlab.com' })).toHaveAttribute('href', 'https://gitlab.com/oauth/device');
    expect(within(signIn).getByRole('status')).toHaveTextContent('Waiting for you to confirm');

    await waitFor(() => expect(toastText()).toContain('Signed in as sam'), { timeout: 6000 });
    expect(polls).toBe(2);
    expect(screen.queryByRole('dialog', { name: 'Sign in to GitLab' })).toBeNull();
  });

  it('sends a token once and never keeps it on screen', async () => {
    const TOKEN = 'glpat-FAKE-0000-example';
    let answer = 0;
    const { calls, user } = open('/settings/repos', {
      [`POST ${API}/dev/accounts`]: () => {
        answer += 1;
        return answer === 1
          ? { status: 422, body: { detail: 'GitLab did not accept this token.', code: 'invalid', field: 'token' } }
          : { status: 201, body: { account: { ...clone(githubAccount), id: 'gitlab-git.example.org', provider: 'gitlab', host: 'git.example.org', label: 'GitLab', auth: 'token' } } };
      },
    });
    await screen.findByTestId(`account-${GITHUB}`);
    await user.click(screen.getByRole('button', { name: /Add an account/ }));
    const sheet = await screen.findByRole('dialog', { name: 'Add an account' });
    await user.click(within(sheet).getByRole('radio', { name: 'GitLab' }));
    await user.type(within(sheet).getByRole('textbox', { name: 'Server' }), 'git.example.org');
    // No OAuth application for that host: the token is the way in.
    expect(within(sheet).queryByRole('radio', { name: /^Sign in with GitLab/ })).toBeNull();
    const field = within(sheet).getByLabelText('Token');
    expect(field).toHaveAttribute('type', 'password');

    await user.type(field, TOKEN);
    await user.click(within(sheet).getByRole('button', { name: 'Add' }));

    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]).toMatchObject({ body: { provider: 'gitlab', host: 'git.example.org', auth: 'token', token: TOKEN } });
    expect(await within(sheet).findByText('The host did not accept this token.')).toBeInTheDocument();
    expect(within(sheet).getByLabelText('Token')).toHaveValue('');
    expect(document.body.innerHTML).not.toContain(TOKEN);

    await user.type(within(sheet).getByLabelText('Token'), `${TOKEN}-2`);
    await user.click(within(sheet).getByRole('button', { name: 'Add' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Add an account' })).toBeNull());

    expect(document.body.innerHTML).not.toContain(TOKEN);
    expect(calls.every((call) => !call.path.includes(TOKEN) && !call.headers.get('Idempotency-Key')?.includes(TOKEN))).toBe(true);
    expect(JSON.stringify({ ...window.localStorage })).not.toContain(TOKEN);
  });

  it('sends the port and the local network only for a custom host, and only when asked', async () => {
    const added = { ...clone(githubAccount), id: 'gitlab-git.home.example', provider: 'gitlab', host: 'git.home.example', label: 'GitLab', auth: 'token', port: 8443, local_network: true };
    const { calls, user } = open('/settings/repos', { [`POST ${API}/dev/accounts`]: { status: 201, body: { account: added } } });
    await screen.findByTestId(`account-${GITHUB}`);
    await user.click(screen.getByRole('button', { name: /Add an account/ }));
    const sheet = await screen.findByRole('dialog', { name: 'Add an account' });
    await user.click(within(sheet).getByRole('radio', { name: 'GitLab' }));
    expect(within(sheet).queryByLabelText('Port')).toBeNull();
    expect(within(sheet).queryByRole('checkbox', { name: /On my local network/ })).toBeNull();

    await user.type(within(sheet).getByRole('textbox', { name: 'Server' }), 'git.home.example');
    const localNetwork = within(sheet).getByRole('checkbox', { name: /On my local network/ });
    expect(localNetwork).not.toBeChecked();
    expect(sheet).toHaveTextContent('Only for a server on your home or office network that the server’s owner allowed (DEV_LOCAL_HOSTS).');
    await user.type(within(sheet).getByLabelText('Port'), '8443');
    await user.click(localNetwork);
    await user.type(within(sheet).getByLabelText('Token'), 'glpat-FAKE-0000-example');
    await user.click(within(sheet).getByRole('button', { name: 'Add' }));

    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]).toMatchObject({
      method: 'POST',
      body: { provider: 'gitlab', host: 'git.home.example', port: 8443, local_network: true, auth: 'token' },
    });
  });

  it('shows why the server refuses a host under the host field', async () => {
    const DETAIL = 'git.home.example resolves to a private address: turn on "On my local network" if it is yours.';
    const { calls, user } = open('/settings/repos', {
      [`POST ${API}/dev/accounts`]: { status: 422, body: { detail: DETAIL, code: 'host_not_allowed', field: 'host' } },
    });
    await screen.findByTestId(`account-${GITHUB}`);
    await user.click(screen.getByRole('button', { name: /Add an account/ }));
    const sheet = await screen.findByRole('dialog', { name: 'Add an account' });
    await user.click(within(sheet).getByRole('radio', { name: 'GitLab' }));
    const host = within(sheet).getByRole('textbox', { name: 'Server' });
    await user.type(host, 'git.home.example');
    await user.type(within(sheet).getByLabelText('Token'), 'glpat-FAKE-0000-example');
    await user.click(within(sheet).getByRole('button', { name: 'Add' }));

    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]!.body).not.toHaveProperty('local_network');
    expect(writes(calls)[0]!.body).not.toHaveProperty('port');
    expect(await within(sheet).findByText(DETAIL)).toBeInTheDocument();
    expect(host).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByRole('dialog', { name: 'Add an account' })).toBeInTheDocument();
  });

  it('shows the server’s words under the port, then next to the local-network box', async () => {
    const PORT_DETAIL = 'Port 3000 is not allowed: use 443 or 8443, or list git.home.example:3000 in DEV_LOCAL_HOSTS.';
    const LOCAL_DETAIL = 'git.home.example is not in DEV_LOCAL_HOSTS: add it on the server to reach it on the local network.';
    let answer = 0;
    const { calls, user } = open('/settings/repos', {
      [`POST ${API}/dev/accounts`]: () => {
        answer += 1;
        return answer === 1
          ? { status: 422, body: { detail: PORT_DETAIL, code: 'invalid', field: 'port' } }
          : { status: 422, body: { detail: LOCAL_DETAIL, code: 'host_not_allowed', field: 'local_network' } };
      },
    });
    await screen.findByTestId(`account-${GITHUB}`);
    await user.click(screen.getByRole('button', { name: /Add an account/ }));
    const sheet = await screen.findByRole('dialog', { name: 'Add an account' });
    await user.click(within(sheet).getByRole('radio', { name: 'GitLab' }));
    await user.type(within(sheet).getByRole('textbox', { name: 'Server' }), 'git.home.example');
    const port = within(sheet).getByLabelText('Port');
    await user.type(port, '3000');
    const box = within(sheet).getByRole('checkbox', { name: /On my local network/ });
    await user.click(box);
    await user.type(within(sheet).getByLabelText('Token'), 'glpat-FAKE-0000-example');
    await user.click(within(sheet).getByRole('button', { name: 'Add' }));

    expect(await within(sheet).findByText(PORT_DETAIL)).toBeInTheDocument();
    expect(port).toHaveAttribute('aria-invalid', 'true');

    await user.clear(port);
    await user.type(within(sheet).getByLabelText('Token'), 'glpat-FAKE-0000-example');
    await user.click(within(sheet).getByRole('button', { name: 'Add' }));

    expect(await within(sheet).findByText(LOCAL_DETAIL)).toBeInTheDocument();
    expect(within(sheet).queryByText(PORT_DETAIL)).toBeNull();
    expect(box).toHaveAttribute('aria-invalid', 'true');
    expect(writes(calls)).toHaveLength(2);
    expect(writes(calls)[1]!.body).toMatchObject({ host: 'git.home.example', local_network: true });
    expect(writes(calls)[1]!.body).not.toHaveProperty('port');
  });

  it('shows the server’s refusal under an account’s local-network switch', async () => {
    const GITLAB = 'gitlab-git.example.com';
    const DETAIL = 'git.example.com is not in DEV_LOCAL_HOSTS: add it on the server to reach it on the local network.';
    const { calls, user } = open('/settings/repos', {
      [`PUT ${API}/dev/accounts/${GITLAB}`]: { status: 422, body: { detail: DETAIL, code: 'host_not_allowed', field: 'local_network' } },
    });
    await screen.findByTestId(`account-${GITLAB}`);

    await user.click(within(card(GITLAB)).getByRole('switch', { name: /On my local network/ }));

    expect(await within(card(GITLAB)).findByText(DETAIL)).toBeInTheDocument();
    expect(writes(calls)).toHaveLength(1);
    expect(within(card(GITLAB)).getByRole('switch', { name: /On my local network/ })).not.toBeChecked();
  });

  it('turns the local network on for an account on a custom host', async () => {
    const GITLAB = 'gitlab-git.example.com';
    const gitlab = fixtures.devAccounts.accounts.find((account) => account.id === GITLAB)!;
    const { calls, user } = open('/settings/repos', {
      [`PUT ${API}/dev/accounts/${GITLAB}`]: { body: { account: { ...clone(gitlab), local_network: true } } },
    });
    await screen.findByTestId(`account-${GITLAB}`);
    expect(within(card(GITHUB)).queryByRole('switch', { name: /On my local network/ })).toBeNull();

    await user.click(within(card(GITLAB)).getByRole('switch', { name: /On my local network/ }));

    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]).toMatchObject({ method: 'PUT', path: `${API}/dev/accounts/${GITLAB}`, body: { local_network: true } });
  });
});

describe('Followed repositories on an older server', () => {
  it('shows no entry and asks nothing on a server below level 4', async () => {
    const level3 = { ...about, api_level: 3 };
    const { calls } = open('/settings', {}, level3);
    expect(await screen.findByRole('heading', { level: 1, name: 'Settings' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Followed repositories/ })).toBeNull();
    expect(calls.some((call) => call.path.startsWith(`${API}/dev/accounts`))).toBe(false);
  });

  it('says so quietly when a link opens it on a 1.3.0 server', async () => {
    const { calls } = open('/settings/repos', {}, { ...aboutOf130, features: [...aboutOf130.features, 'dev'] });
    expect(await screen.findByText(/does not offer followed repositories yet/)).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(calls.some((call) => call.path.startsWith(`${API}/dev/accounts`) || call.path.startsWith(`${API}/dev/repos`))).toBe(false);
  });

  it('keeps the Dev lists’ link to level 4', async () => {
    open('/pr', {}, { ...about, api_level: 3 });
    await screen.findByRole('heading', { level: 1, name: 'Pull requests' });
    expect(screen.queryByRole('link', { name: 'Followed repositories' })).toBeNull();
  });
});

describe('Ways in', () => {
  it('links the Dev lists and Settings to it', async () => {
    open('/pr');
    await screen.findByRole('heading', { level: 1, name: 'Pull requests' });
    expect(await screen.findByRole('link', { name: 'Followed repositories' })).toHaveAttribute('href', '/lineup/settings/repos');
  });

  it('opens from hub://repos links on what they ask', async () => {
    const { router } = open('/repos/add?provider=gitlab&sign_in=1');
    const sheet = await screen.findByRole('dialog', { name: 'Add an account' });
    expect(within(sheet).getByRole('radio', { name: 'GitLab' })).toHaveAttribute('aria-checked', 'true');
    expect(router.state.location.pathname).toBe('/lineup/settings/repos');
  });

  it('opens an account’s repositories searched from hub://repos/<account>?q=', async () => {
    const { calls } = open('/repos/github-github.com?q=docs');
    expect(await screen.findByRole('searchbox', { name: 'Search repositories' })).toHaveValue('docs');
    await waitFor(() => expect(calls.some((call) => call.path.endsWith(`/dev/accounts/${GITHUB}/repos?q=docs`))).toBe(true));
  });

  it('has a row in Settings', async () => {
    open('/settings');
    expect(await screen.findByRole('link', { name: /Followed repositories/ })).toHaveAttribute('href', '/lineup/settings/repos');
  });
});

describe('First run', () => {
  it('asks once after pairing, and Skip never asks again on this device', async () => {
    firstRunStore.set('pending');
    const { user, unmount } = open('/today');
    const step = await screen.findByRole('dialog', { name: 'Do you code?' });
    expect(step).toHaveTextContent('Sam can follow your repositories on GitHub, GitLab or Azure DevOps');

    await user.click(within(step).getByRole('button', { name: 'Skip' }));

    expect(screen.queryByRole('dialog', { name: 'Do you code?' })).toBeNull();
    expect(firstRunStore.get()).toBe('done');
    unmount();
    open('/today');
    await screen.findByRole('complementary', { name: 'Sidebar' });
    expect(screen.queryByRole('dialog', { name: 'Do you code?' })).toBeNull();
  });

  it('turns the dev activity on when it is off, then opens the screen', async () => {
    firstRunStore.set('pending');
    const off = { ...about, api_level: 4, features: about.features.filter((name) => name !== 'dev') };
    const dev = fixtures.features.features.find((feature) => feature.name === 'dev')!;
    const { calls, user, router } = open(
      '/today',
      {
        [`GET ${API}/features`]: { body: fixtures.features },
        [`PUT ${API}/features/dev`]: { body: { feature: { ...dev, on: true, served: true } } },
      },
      off,
    );
    const step = await screen.findByRole('dialog', { name: 'Do you code?' });

    await user.click(within(step).getByRole('button', { name: 'Follow my repositories' }));

    await waitFor(() => expect(writes(calls)[0]).toMatchObject({ method: 'PUT', body: { on: true } }));
    expect(writes(calls)[0]!.path).toContain(`${API}/features/dev`);
    await waitFor(() => expect(router.state.location.pathname).toBe('/lineup/settings/repos'));
    expect(firstRunStore.get()).toBe('done');
  });

  it('is not shown, and not kept for later, on an older server', async () => {
    firstRunStore.set('pending');
    open('/today', {}, { ...about, api_level: 3 });
    await waitFor(() => expect(firstRunStore.get()).toBe('done'));
    expect(screen.queryByRole('dialog', { name: 'Do you code?' })).toBeNull();
  });
});

describe('A GitLab row in the Dev lists', () => {
  it('names its host instead of passing it for GitHub', async () => {
    const dev = clone(devFixtures.dev);
    const pr = dev.prs.find((item) => item.host === 'github')!;
    pr.host = 'gitlab';
    dev.sources = { ...dev.sources, gitlab: { refreshed_at: '2026-11-26T14:30:00Z', refreshed_by: null, stale: false, errors: [] } };
    open('/pr', { [`GET ${API}/dev`]: { body: dev } });
    const row = await screen.findByRole('link', { name: new RegExp(pr.title.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')) });
    expect(row).toHaveTextContent('GitLab');
  });
});
