/**
 * Réglages (DESIGN §9.3): this device, its language and "Déconnecter", the passkeys, the
 * features, the main chats, then the assistant's screens.
 */

import { useId, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { paths } from '../../app/links';
import { useSession } from '../../auth/session';
import { Icon } from '../../design/Icon';
import { offers } from '../../shared/assistant';
import { LANGUAGES, LANGUAGE_NAMES, browserLanguage, hubLanguage, languageChoice, supported, useLanguage } from '../../shared/i18n';
import { accountsCopy } from '../accounts/copy';
import { PasskeysSection } from '../passkeys/PasskeysSection';
import { FollowedReposSettingsLink } from '../repos/entry';
import { remoteCopy } from '../sessions/remote/copy';
import { remoteOffered } from '../sessions/remote/queries';
import { settingsCopy as copy } from './copy';
import { ConfidentialSection } from './ConfidentialSection';
import { MainChannelsSection } from './MainChannelsSection';
import { UpdatesSection } from './UpdatesSection';
import './settings.css';

export function SettingsScreen() {
  const { device, signOut } = useSession();
  const navigate = useNavigate();
  const [working, setWorking] = useState(false);

  const links = [
    { feature: 'followups' as const, to: paths.followUps(), title: copy.assistant.followUps, footer: copy.assistant.followUpsFooter },
    { feature: 'sentinel' as const, to: paths.sentinel(), title: copy.assistant.sentinel, footer: copy.assistant.sentinelFooter },
    { feature: 'autonomy' as const, to: paths.approvals(), title: copy.assistant.approvals, footer: copy.assistant.approvalsFooter },
    { feature: 'mail_send' as const, to: paths.mailSend(), title: copy.assistant.mailSend, footer: copy.assistant.mailSendFooter },
  ].filter((link) => offers(link.feature));

  const onSignOut = async () => {
    if (!window.confirm(copy.signOutConfirm)) return;
    setWorking(true);
    await signOut();
    navigate(paths.pair(), { replace: true });
  };

  return (
    <section className="settings" aria-labelledby="settings-title">
      <h1 className="t-large-title" id="settings-title">
        {copy.title}
      </h1>
      <div className="settings__group">
        <h2 className="t-section-header">{copy.thisDevice}</h2>
        <div className="settings__card">
          <p className="t-headline">{device?.name}</p>
          <p className="t-subheadline">{device?.machine ? copy.machine(device.machine) : copy.noMachine}</p>
          <p className="t-subheadline">{copy.version(__APP_VERSION__)}</p>
        </div>
        <LanguagePicker />
        <button type="button" className="button settings__sign-out" onClick={onSignOut} disabled={working}>
          <Icon name="signOut" size={15} />
          {working ? copy.signingOut : copy.signOut}
        </button>
        <p className="t-subheadline">{copy.signOutFooter}</p>
      </div>
      <PasskeysSection />
      {offers('accounts') ? (
        <div className="settings__group">
          <h2 className="t-section-header">{accountsCopy.title}</h2>
          <nav className="settings__links" aria-label={accountsCopy.title}>
            <Link to={paths.accounts()} className="settings__link">
              <span className="t-headline">{accountsCopy.title}</span>
              <span className="t-subheadline t-secondary">{accountsCopy.linkFooter}</span>
              <Icon name="chevronRight" size={14} />
            </Link>
          </nav>
        </div>
      ) : null}
      <div className="settings__group">
        <h2 className="t-section-header">{copy.features.title}</h2>
        <nav className="settings__links" aria-label={copy.features.title}>
          <Link to={paths.features()} className="settings__link">
            <span className="t-headline">{copy.features.title}</span>
            <span className="t-subheadline t-secondary">{copy.features.linkFooter}</span>
            <Icon name="chevronRight" size={14} />
          </Link>
          <FollowedReposSettingsLink />
          {remoteOffered() ? (
            <Link to={paths.sessionsSettings()} className="settings__link">
              <span className="t-headline">{remoteCopy.settings.title}</span>
              <span className="t-subheadline t-secondary">{remoteCopy.settings.linkFooter}</span>
              <Icon name="chevronRight" size={14} />
            </Link>
          ) : null}
        </nav>
      </div>
      <MainChannelsSection />
      <ConfidentialSection />
      <UpdatesSection />
      {links.length > 0 ? (
        <div className="settings__group">
          <h2 className="t-section-header">{copy.assistant.title}</h2>
          <nav className="settings__links" aria-label={copy.assistant.title}>
            {links.map((link) => (
              <Link key={link.to} to={link.to} className="settings__link">
                <span className="t-headline">{link.title}</span>
                <span className="t-subheadline t-secondary">{link.footer}</span>
                <Icon name="chevronRight" size={14} />
              </Link>
            ))}
          </nav>
        </div>
      ) : null}
      <p className="t-secondary">{copy.rest}</p>
    </section>
  );
}

/** The app's language on this device; none chosen follows the hub's, else the browser's. */
function LanguagePicker() {
  const id = useId();
  const footerId = useId();
  useLanguage();
  const choice = languageChoice.use();
  const hub = hubLanguage();
  const follow = hub ? copy.languageHub(LANGUAGE_NAMES[hub]) : copy.languageBrowser(LANGUAGE_NAMES[browserLanguage()]);
  return (
    <>
      <div className="settings__card settings__language">
        <label className="t-headline" htmlFor={id}>
          {copy.language}
        </label>
        <select
          id={id}
          className="assistant__select"
          value={choice ?? ''}
          aria-describedby={footerId}
          onChange={(event) => languageChoice.set(supported(event.target.value))}
        >
          <option value="">{follow}</option>
          {LANGUAGES.map((language) => (
            <option key={language} value={language} lang={language}>
              {LANGUAGE_NAMES[language]}
            </option>
          ))}
        </select>
      </div>
      <p className="t-subheadline" id={footerId}>
        {copy.languageFooter}
      </p>
    </>
  );
}
