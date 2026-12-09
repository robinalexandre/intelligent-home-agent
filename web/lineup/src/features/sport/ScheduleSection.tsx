/**
 * Sport's planned sessions (docs/hub-api.md §9.1): the days and times the user plans a
 * session ("every Tuesday at 14:00"). Aujourd'hui offers the next session only around one;
 * with none, the session is started from Sport. Hidden on a server older than the planned
 * sessions (`404 not_found`).
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { putWorkoutSchedule, workoutScheduleQuery, type WorkoutSlot } from '../../api/guides';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { useSession } from '../../auth/session';
import { Icon } from '../../design/Icon';
import { commonCopy, errorMessage } from '../../shared/copy';
import { useToast } from '../../shared/toast';
import { sportCopy as copy } from './copy';
import { sortedSlots, timeZone, weekdayName } from './model';

const WEEKDAYS = [1, 2, 3, 4, 5, 6, 7];
const MAX_SLOTS = 14;

export function ScheduleSection() {
  const { session } = useSession();
  const queryClient = useQueryClient();
  const toast = useToast();
  const query = useQuery({ ...workoutScheduleQuery(hub), enabled: session !== null });
  const [weekday, setWeekday] = useState(() => ((new Date().getDay() + 6) % 7) + 1);
  const [time, setTime] = useState('18:00');
  const [sending, setSending] = useState(false);

  if (!query.data) return null;
  const slots = sortedSlots(query.data.slots);

  const save = async (next: WorkoutSlot[]) => {
    setSending(true);
    try {
      const saved = await putWorkoutSchedule(hub, sortedSlots(next), timeZone());
      queryClient.setQueryData(workoutScheduleQuery(hub).queryKey, saved);
      void queryClient.invalidateQueries({ queryKey: ['overview'] });
    } catch (error) {
      toast.show({
        text: `${commonCopy.state.sendFailed} · ${isHubError(error) ? errorMessage(error) : commonCopy.error.unknown}`,
      });
    } finally {
      setSending(false);
    }
  };

  const label = (slot: WorkoutSlot) => copy.schedule.slot(weekdayName(slot.weekday), slot.time);
  const known = slots.some((slot) => slot.weekday === weekday && slot.time === time);

  return (
    <section className="sport-section sport-schedule" aria-labelledby="sport-schedule-title" id="sport-schedule">
      <h2 className="t-section-header" id="sport-schedule-title">
        {copy.schedule.title}
      </h2>
      <ul className="form-card">
        {slots.length === 0 ? (
          <li className="form-row t-secondary" data-testid="schedule-empty">
            {copy.schedule.empty}
          </li>
        ) : (
          slots.map((slot) => (
            <li className="form-row" key={`${slot.weekday}-${slot.time}`} data-testid="schedule-slot">
              <span>{label(slot)}</span>
              <button
                type="button"
                className="button button--plain form-row__end"
                aria-label={copy.schedule.removeNamed(label(slot))}
                disabled={sending}
                onClick={() => void save(slots.filter((other) => other !== slot))}
              >
                {copy.schedule.remove}
              </button>
            </li>
          ))
        )}
        <li className="form-row sport-schedule__add">
          <select
            className="form-input"
            aria-label={copy.schedule.day}
            value={weekday}
            onChange={(event) => setWeekday(Number(event.target.value))}
          >
            {WEEKDAYS.map((day) => (
              <option key={day} value={day}>
                {weekdayName(day)}
              </option>
            ))}
          </select>
          <input
            type="time"
            className="form-input"
            aria-label={copy.schedule.time}
            required
            value={time}
            onChange={(event) => event.target.value && setTime(event.target.value)}
          />
          <button
            type="button"
            className="button form-row__end"
            disabled={sending || known || slots.length >= MAX_SLOTS}
            onClick={() => void save([...slots, { weekday, time }])}
          >
            <Icon name="plus" size={14} />
            {copy.schedule.add}
          </button>
        </li>
      </ul>
      <p className="t-footnote t-secondary sport-schedule__help">{copy.schedule.help}</p>
    </section>
  );
}
