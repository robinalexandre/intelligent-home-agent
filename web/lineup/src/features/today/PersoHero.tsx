/**
 * The Perso hero card of Aujourd'hui (DESIGN §7.1): one card at a time, the first match of
 * `chooseHero`. It reads what this device keeps (the saved run, the timers, the cooking
 * step) and what the hub knows (today's meals, the programmes); it takes no room while
 * nothing applies or the data is not there yet.
 */

import { useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { Link } from 'react-router';
import { guideQuery, guidesQuery, isWorkout, type WorkoutSchedule } from '../../api/guides';
import { hub } from '../../api/hub';
import { mealsQuery } from '../../api/meals';
import type { LastWorkout } from '../../api/overview';
import { paths } from '../../app/links';
import { Icon, type IconName } from '../../design/Icon';
import { offers } from '../../shared/assistant';
import { useNow } from '../../shared/hooks';
import { cookingStore, latestCookingStep, savedRunStore } from '../../shared/persoState';
import { remainingMs, timers as timerActions, useTimers } from '../../shared/timers';
import { dayKey } from '../reminders/remindersModel';
import { TimerRing } from '../timers/TimerRing';
import { clockText, elapsedFraction } from '../timers/timersModel';
import { todayCopy } from './copy';
import { chooseHero, nextSessionOf, recentProgramme, type HeroChoice, type HeroMoment } from './heroModel';

const MOMENT_ICON: Record<HeroMoment, IconName> = { breakfast: 'cup', lunch: 'meals', dinner: 'moon' };

export function PersoHero({
  lastWorkout,
  schedule,
}: {
  lastWorkout: LastWorkout | null;
  /** Undefined from a server older than the planned sessions. */
  schedule?: WorkoutSchedule | null;
}) {
  const timers = useTimers();
  const now = useNow(timers.length > 0 ? 1000 : 30_000);
  const savedRun = savedRunStore.use();
  const cookingSteps = cookingStore.use();
  const today = dayKey(now);

  // A feature turned off on the hub is neither asked for nor offered here.
  const hasGuides = offers('guides');
  const hasMeals = offers('meals');
  const guides = useQuery({ ...guidesQuery(hub), enabled: hasGuides });
  const meals = useQuery({ ...mealsQuery(hub, today), enabled: hasMeals });
  const summaries = hasGuides ? (guides.data?.data.guides ?? null) : null;
  const programme = summaries ? recentProgramme(summaries, lastWorkout) : null;
  const plan = useQuery({ ...guideQuery(hub, programme?.id ?? ''), enabled: Boolean(programme) });

  const choice = useMemo(() => {
    const latest = hasGuides ? latestCookingStep(cookingSteps) : null;
    // A recipe deleted since its step was kept no longer offers to resume.
    const cooking =
      latest && (!summaries || summaries.some((guide) => guide.id === latest.guideId))
        ? { guideId: latest.guideId, title: latest.title, step: latest.index + 1, steps: latest.total }
        : null;
    const mealsLogged =
      hasMeals && meals.data ? new Set(meals.data.data.meals.map((meal) => meal.moment as string)) : null;
    const guide = plan.data?.guide;
    const sessions = guide && guide.id === programme?.id && isWorkout(guide) ? guide.sessions : null;
    return chooseHero({
      savedRun: hasGuides ? savedRun : null,
      timers,
      cooking,
      mealsLogged,
      nextSession: nextSessionOf(programme, lastWorkout, sessions),
      schedule,
      now,
    });
  }, [hasGuides, hasMeals, cookingSteps, summaries, meals.data, plan.data, programme, lastWorkout, schedule, savedRun, timers, now]);

  if (!choice) return null;
  return <PersoHeroCard choice={choice} now={Date.now()} />;
}

interface Content {
  icon: IconName;
  tone: 'sport' | 'recipes' | 'meals' | 'alarm';
  kicker: string;
  title: string;
  subtitle: string | null;
  to: string;
}

function content(choice: HeroChoice, now: number): Content {
  const copy = todayCopy.hero;
  switch (choice.kind) {
    case 'run':
      return {
        icon: 'sport',
        tone: 'sport',
        kicker: copy.run.kicker,
        title: copy.run.title(choice.run.sessionName || choice.run.guideTitle),
        subtitle: choice.run.total > 0 ? copy.step(choice.run.index + 1, choice.run.total) : null,
        to: paths.workout(choice.run.guideId, choice.run.session),
      };
    case 'timer': {
      const { timer, others } = choice;
      const countdown = clockText(remainingMs(timer, now));
      return {
        icon: timer.done ? 'bell' : 'timer',
        tone: timer.done ? 'alarm' : 'recipes',
        kicker: timer.done ? copy.timer.ringing : copy.timer.kicker,
        title: timer.label,
        subtitle: timer.done ? copy.timer.done : others > 0 ? `${countdown} ${copy.timer.others(others)}` : countdown,
        to: paths.timers(),
      };
    }
    case 'cooking':
      return {
        icon: 'recipes',
        tone: 'recipes',
        kicker: copy.cooking.kicker,
        title: choice.title,
        subtitle: choice.steps > 0 ? copy.step(choice.step, choice.steps) : null,
        to: paths.guide(choice.guideId, true),
      };
    case 'meal':
      return {
        icon: MOMENT_ICON[choice.moment],
        tone: 'meals',
        kicker: copy.meal.kicker,
        title: copy.meal.title(copy.moment[choice.moment]),
        subtitle: copy.meal.subtitle,
        to: paths.meals(),
      };
    case 'next':
      return {
        icon: 'dumbbell',
        tone: 'sport',
        kicker: copy.next.kicker,
        title: choice.next.estimate ? copy.next.title(choice.next.sessionName, choice.next.estimate) : choice.next.sessionName,
        subtitle: choice.next.guideTitle,
        to: paths.guide(choice.next.guideId),
      };
  }
}

export function PersoHeroCard({ choice, now }: { choice: HeroChoice; now: number }) {
  const card = content(choice, now);
  const copy = todayCopy.hero;
  return (
    <section className={`perso-hero perso-hero--${card.tone}`} aria-label={copy.label} data-hero={choice.kind}>
      <Link to={card.to} className="perso-hero__head">
        <span className="perso-hero__badge" aria-hidden="true">
          {choice.kind === 'timer' ? (
            <TimerRing left={1 - elapsedFraction(choice.timer, now)} ringing={choice.timer.done} size={44} stroke={4} />
          ) : null}
          <Icon name={card.icon} size={20} />
        </span>
        <span className="perso-hero__text">
          <span className="t-kicker perso-hero__kicker">{card.kicker}</span>
          <span className="perso-hero__title">{card.title}</span>
          {card.subtitle ? <span className="perso-hero__subtitle t-subheadline">{card.subtitle}</span> : null}
        </span>
      </Link>
      <div className="perso-hero__buttons">
        <HeroButtons choice={choice} />
      </div>
    </section>
  );
}

function HeroButtons({ choice }: { choice: HeroChoice }) {
  const copy = todayCopy.hero;
  switch (choice.kind) {
    case 'run':
      return (
        <Link className="button button--primary perso-hero__button" to={paths.workout(choice.run.guideId, choice.run.session)}>
          <Icon name="play" size={14} />
          {copy.resume}
        </Link>
      );
    case 'timer':
      return (
        <>
          {choice.timer.done ? (
            <button type="button" className="button button--primary perso-hero__button" onClick={() => timerActions.dismiss(choice.timer.key)}>
              <Icon name="stop" size={14} />
              {copy.timer.stop}
            </button>
          ) : null}
          <Link
            className={`button perso-hero__button${choice.timer.done ? '' : ' button--primary'}`}
            to={paths.timers()}
          >
            <Icon name="timer" size={14} />
            {copy.timer.all}
          </Link>
        </>
      );
    case 'cooking':
      return (
        <Link className="button button--primary perso-hero__button" to={paths.guide(choice.guideId, true)}>
          <Icon name="play" size={14} />
          {copy.resume}
        </Link>
      );
    case 'meal':
      return (
        <>
          <Link className="button button--primary perso-hero__button" to={paths.meals(null, 'photo')}>
            <Icon name="camera" size={14} />
            {todayCopy.meals.photo}
          </Link>
          <Link
            className="button button--icon perso-hero__icon-button"
            to={paths.meals(null, 'text')}
            aria-label={copy.meal.text}
            title={copy.meal.text}
          >
            <Icon name="pencil" size={15} />
          </Link>
        </>
      );
    case 'next':
      return (
        <Link className="button button--primary perso-hero__button" to={paths.workout(choice.next.guideId, choice.next.session)}>
          <Icon name="play" size={14} />
          {copy.start}
        </Link>
      );
  }
}
