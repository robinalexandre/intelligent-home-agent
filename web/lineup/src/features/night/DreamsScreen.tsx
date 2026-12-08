/**
 * Rêves (docs/hub-api.md §22): what the assistant thought about at night, dated. Last night
 * first, then the nights before, each named in words and holding only what it left: the dream
 * (its proposal apart), what it learned about the user and the idea of the morning after, each
 * with what the user can do with it. The actions are the hub's (keep, drop, remember a fact)
 * and the app's own reminder form, prefilled, which the user saves. Nothing here runs a
 * proposal.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { answerDream, answerFact, answerIdea, dreamsQuery, type Answer, type Dreams, type Night, type NightFact } from '../../api/dreams';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { Icon } from '../../design/Icon';
import { offers } from '../../shared/assistant';
import { clock, localDay, nightTitle, onDay, parseInstant } from '../../shared/format';
import { useToast } from '../../shared/toast';
import { ReminderFormDialog } from '../reminders/ReminderFormDialog';
import { AssistantProblem, FormSection } from '../settings/AssistantParts';
import { nightCopy } from './copy';
import { NightPage, nightErrorText } from './parts';

const copy = nightCopy.dreams;
/** A reminder's title holds at most 200 characters (§6.1). */
const REMINDER_TITLE_MAX = 200;

function replaced(dreams: Dreams, night: Night): Dreams {
  return {
    ...dreams,
    last_night: dreams.last_night?.night === night.night ? night : dreams.last_night,
    nights: dreams.nights.map((entry) => (entry.night === night.night ? night : entry)),
  };
}

/** The day before `today` as `YYYY-MM-DD`. */
function eve(today: Date): string {
  const day = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`;
}

export function DreamsScreen() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const query = useQuery(dreamsQuery(hub));
  const [reminding, setReminding] = useState<string | null>(null);
  const data = query.data;
  const canRemind = offers('reminders');
  const today = data ? localDay(data.today) : new Date();

  const write = async (call: () => Promise<{ night: Night }>, done: string) => {
    try {
      const { night } = await call();
      queryClient.setQueryData(dreamsQuery(hub).queryKey, (old) => (old ? replaced(old, night) : old));
      toast.show({ text: done });
    } catch (error) {
      toast.show({ text: nightErrorText(error, copy.off) });
      if (isHubError(error) && error.code !== 'offline') void query.refetch();
    }
    void queryClient.invalidateQueries({ queryKey: ['portrait'] });
  };

  const handlers: NightHandlers = {
    onDream: (night, answer) => void write(() => answerDream(hub, night.night, answer), answer === 'kept' ? copy.dreamKept : copy.dreamDropped),
    onFact: (night, fact, answer) =>
      void write(() => answerFact(hub, night.night, fact.id, answer), answer === 'kept' ? copy.factKept : copy.factDropped),
    onIdea: (night, answer) => void write(() => answerIdea(hub, night.night, answer), answer === 'kept' ? copy.ideaKept : copy.ideaDropped),
    onReminder: canRemind ? (text) => setReminding(text.slice(0, REMINDER_TITLE_MAX)) : null,
  };

  return (
    <NightPage title={copy.title} intro={copy.intro}>
      {query.error ? <AssistantProblem text={nightErrorText(query.error, copy.off)} onRetry={() => void query.refetch()} /> : null}
      {!query.error && query.isPending ? <p className="t-secondary">{nightCopy.loading}</p> : null}
      {data ? (
        data.nights.length === 0 ? (
          <div className="night__empty">
            <Icon name="moon" size={22} />
            <p className="t-secondary">{copy.empty}</p>
          </div>
        ) : (
          <>
            {data.last_night ? null : (
              <FormSection title={nightTitle(eve(today), today)}>
                <p className="assistant-row t-secondary">{copy.lastNightEmpty}</p>
              </FormSection>
            )}
            {data.nights.map((night, index) => (
              <FormSection key={night.night} title={nightTitle(night.night, today)} footer={index === data.nights.length - 1 ? copy.footer : undefined}>
                <NightCard night={night} today={today} handlers={handlers} />
              </FormSection>
            ))}
          </>
        )
      ) : null}
      {reminding !== null ? (
        <ReminderFormDialog
          title={reminding}
          space="perso"
          groups={[]}
          now={new Date()}
          onClose={() => setReminding(null)}
          onSaved={() => setReminding(null)}
        />
      ) : null}
    </NightPage>
  );
}

interface NightHandlers {
  onDream: (night: Night, answer: Answer) => void;
  onFact: (night: Night, fact: NightFact, answer: Answer) => void;
  onIdea: (night: Night, answer: Answer) => void;
  /** Null while the hub serves no reminders. */
  onReminder: ((text: string) => void) | null;
}

function AnswerButtons({ answer, label, onAnswer }: { answer: Answer | null; label: string; onAnswer: (answer: Answer) => void }) {
  return (
    <div className="night-card__actions" role="group" aria-label={label}>
      <button type="button" className="button button--plain" aria-pressed={answer === 'dropped'} onClick={() => onAnswer('dropped')}>
        {answer === 'dropped' ? nightCopy.dropped : nightCopy.drop}
      </button>
      <button type="button" className="button button--plain" aria-pressed={answer === 'kept'} onClick={() => onAnswer('kept')}>
        {answer === 'kept' ? nightCopy.kept : nightCopy.keep}
      </button>
    </div>
  );
}

/** « Raconté aujourd’hui à 08:02 » */
function told(at: string | null, today: Date): string {
  const date = parseInstant(at);
  if (!date) return copy.notTold;
  const day = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
  return copy.told(onDay(day, today), clock(date));
}

export function NightCard({ night, today, handlers }: { night: Night; today: Date; handlers: NightHandlers }) {
  const title = nightTitle(night.night, today);
  const dreamt = night.text !== null || night.proposal !== null;
  return (
    <article className="night-card" aria-label={title} data-testid={`night-${night.night}`}>
      {dreamt ? (
        <div className="night-card__dreamt">
          <div className="night-card__top">
            <p className="night-card__label">{copy.dream}</p>
            <span className="t-footnote t-secondary">{told(night.told_at, today)}</span>
          </div>
          {night.text ? <p className="night-card__dream">{night.text}</p> : null}
          <AnswerButtons answer={night.answer} label={copy.dream} onAnswer={(answer) => handlers.onDream(night, answer)} />
        </div>
      ) : null}
      {night.proposal ? (
        <div className="night-card__block">
          <p className="night-card__label">{copy.proposal}</p>
          <div className="night-card__row">
            <p className="t-body">{night.proposal}</p>
            {handlers.onReminder ? (
              <button type="button" className="button button--plain" onClick={() => handlers.onReminder?.(night.proposal ?? '')}>
                {copy.toReminder}
              </button>
            ) : null}
          </div>
        </div>
      ) : null}
      {night.facts.length > 0 ? (
        <div className="night-card__block">
          <p className="night-card__label">{copy.facts}</p>
          {night.facts.map((fact) => (
            <div key={fact.id} className="night-card__row" data-testid={`fact-${fact.id}`}>
              <p className="t-body">{fact.text}</p>
              {fact.answer ? (
                <span className={`night__state${fact.answer === 'kept' ? ' night__state--kept' : ''}`}>
                  {fact.answer === 'kept' ? copy.factKept : copy.factDropped}
                </span>
              ) : (
                <div className="night-card__actions" role="group" aria-label={fact.text}>
                  <button type="button" className="button button--plain" onClick={() => handlers.onFact(night, fact, 'dropped')}>
                    {nightCopy.drop}
                  </button>
                  <button type="button" className="button button--primary" onClick={() => handlers.onFact(night, fact, 'kept')}>
                    {copy.retain}
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      ) : null}
      {night.idea ? (
        <div className="night-card__block night-card__block--idea">
          <p className="night-card__label">
            <Icon name="sparkles" size={13} />
            {copy.idea}
          </p>
          <p className="t-body">{night.idea.text}</p>
          {night.idea.taken !== null ? (
            <p className="t-footnote t-secondary">{night.idea.taken ? copy.ideaTaken : copy.ideaNotTaken}</p>
          ) : null}
          <div className="night-card__row">
            <AnswerButtons answer={night.idea.answer} label={copy.idea} onAnswer={(answer) => handlers.onIdea(night, answer)} />
            {handlers.onReminder ? (
              <button type="button" className="button button--plain" onClick={() => handlers.onReminder?.(night.idea?.text ?? '')}>
                {copy.toReminder}
              </button>
            ) : null}
          </div>
        </div>
      ) : null}
    </article>
  );
}
