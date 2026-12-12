/**
 * The hub's own response fixtures, shared with the native app's tests
 * (`apple/Packages/HubKit/Tests/Fixtures/responses/`): the API's real shapes.
 */

import type { PairResponse } from '../api/devices';
import type { Handoff, HandoffsResponse, SentToAssistant } from '../api/handoffs';
import type { Overview } from '../api/overview';
import type { Reminder, RemindersResponse } from '../api/reminders';
import errorChangedElsewhere from './responses/error-changed-elsewhere.json';
import errorRunsByItself from './responses/error-runs-by-itself.json';
import handoffCreated from './responses/handoff-created.json';
import handoffDone from './responses/handoff-done.json';
import handoffReplied from './responses/handoff-replied.json';
import handoffSentToAssistant from './responses/handoff-sent-to-assistant.json';
import handoffsEmpty from './responses/handoffs-empty.json';
import handoffs from './responses/handoffs.json';
import reminderCreated from './responses/reminder-created.json';
import remindersEmpty from './responses/reminders-empty.json';
import reminders from './responses/reminders.json';
import devicePair from './responses/device-pair.json';
import errorUnauthorized from './responses/error-unauthorized.json';
import overviewDevDown from './responses/overview-dev-down.json';
import overviewEmpty from './responses/overview-empty.json';
import overviewStale from './responses/overview-stale.json';
import overview from './responses/overview.json';
import overviewPerso from './responses/overview-perso.json';
import guides from './responses/guides.json';
import guidesEmpty from './responses/guides-empty.json';
import guideWorkout from './responses/guide-workout.json';
import guideRecipe from './responses/guide-recipe.json';
import guideSteps from './responses/guide-steps.json';
import guideUpdated from './responses/guide-updated.json';
import guideRestored from './responses/guide-restored.json';
import errorGuideChanged from './responses/error-guide-changed.json';
import errorDisabled from './responses/error-disabled.json';
import errorInvalid from './responses/error-invalid.json';
import errorRateLimited from './responses/error-rate-limited.json';
import logs from './responses/logs.json';
import logsEmpty from './responses/logs-empty.json';
import log from './responses/log.json';
import logCreated from './responses/log-created.json';
import logUpdated from './responses/log-updated.json';
import exerciseHistory from './responses/exercise-history.json';
import activity from './responses/activity.json';
import projects from './responses/projects.json';
import meals from './responses/meals.json';
import mealsEmpty from './responses/meals-empty.json';
import mealsEstimating from './responses/meals-estimating.json';
import mealsEstimateFailed from './responses/meals-estimate-failed.json';
import mealCreated from './responses/meal-created.json';
import mealUpdated from './responses/meal-updated.json';
import mealEstimating from './responses/meal-estimating.json';
import mealEstimateCorrected from './responses/meal-estimate-corrected.json';
import mealFromRecipe from './responses/meal-from-recipe.json';
import assistantRequest from './responses/assistant-request.json';
import assistantRequestDone from './responses/assistant-request-done.json';
import tasks from './responses/tasks.json';
import tasksEmpty from './responses/tasks-empty.json';
import taskSkipped from './responses/task-skipped.json';
import taskCanceled from './responses/task-canceled.json';
import taskMoved from './responses/task-moved.json';
import type { Guide, GuideSummary, Log, LogsResponse, ExerciseHistory, StepsGuide, WorkoutGuide } from '../api/guides';
import type { AssistantRequest } from '../api/assistant';
import type { ActivityResponse } from '../api/goals';
import type { ProjectsResponse } from '../api/projects';
import type { Meal, MealsResponse } from '../api/meals';
import type { AssistantTask, TasksResponse } from '../api/tasks';
import followUps from './responses/followups.json';
import followUpsSettings from './responses/followups-settings.json';
import followUpUpdated from './responses/followup-updated.json';
import sentinel from './responses/sentinel.json';
import sentinelDevices from './responses/sentinel-devices.json';
import sentinelDevice from './responses/sentinel-device.json';
import autonomy from './responses/autonomy.json';
import autonomyGrant from './responses/autonomy-grant.json';
import type { Autonomy, StandingGrant } from '../api/autonomy';
import mailRules from './responses/mail-rules.json';
import mailRulesEn from './responses/mail-rules-en.json';
import accounts from './responses/accounts.json';
import accountsAdded from './responses/accounts-added.json';
import accountsFlowDone from './responses/accounts-flow-done.json';
import accountsFlowGoogle from './responses/accounts-flow-google.json';
import accountsFlowMicrosoft from './responses/accounts-flow-microsoft.json';
import mailActivity from './responses/mail-activity.json';
import mailActivityEn from './responses/mail-activity-en.json';
import type { MailActivity, MailRules } from '../api/mailAutomations';
import watches from './responses/watches.json';
import watchesEmpty from './responses/watches-empty.json';
import watchBike from './responses/watch.json';
import watchFlights from './responses/watch-flights.json';
import watchFlat from './responses/watch-flat.json';
import watchCoffee from './responses/watch-coffee.json';
import watchHotel from './responses/watch-hotel.json';
import watchCar from './responses/watch-car.json';
import type { WatchDetail, WatchList } from '../api/watches';
import mailSendAccounts from './responses/mail-send-accounts.json';
import mailSendActivity from './responses/mail-send-activity.json';
import chatEmailCard from './responses/chat-email-card.json';
import type { SendAccounts, SendActivityList } from '../api/mailSend';
import type { ChatMessage } from '../api/chat';
import portrait from './responses/portrait.json';
import dreams from './responses/dreams.json';
import type { Dreams } from '../api/dreams';
import type { Portrait } from '../api/portrait';
import locationZones from './responses/location-zones.json';
import locationTasks from './responses/location-tasks.json';
import locationSettings from './responses/location-history-settings.json';
import locationSettingsLostPhone from './responses/location-settings-lost-phone.json';
import locationNow from './responses/location-now.json';
import type { LocationNow, LocationSettings, LocationZone, ZoneTask } from '../api/location';
import type { FollowUp, FollowUpSettings } from '../api/followups';
import features from './responses/features.json';
import toConnect from './responses/to-connect.json';
import type { FeatureState, ToConnect } from '../api/features';
import type { NetworkDevice, SentinelOverview } from '../api/sentinel';
import devAccounts from './responses/dev-accounts.json';
import devRepos from './responses/dev-repos.json';
import devProviderRepos from './responses/dev-provider-repos.json';
import type { Account, AccountsAnswer, ProviderRepo, Repo } from '../api/repos';

export const fixtures = {
  overview: overview as unknown as Overview,
  overviewEmpty: overviewEmpty as unknown as Overview,
  overviewDevDown: overviewDevDown as unknown as Overview,
  overviewStale: overviewStale as unknown as Overview,
  devicePair: devicePair as unknown as PairResponse,
  errorUnauthorized: errorUnauthorized as { detail: string; code: string },
  // Rappels and Handoffs
  reminders: reminders as unknown as RemindersResponse,
  remindersEmpty: remindersEmpty as unknown as RemindersResponse,
  reminderCreated: reminderCreated as unknown as { reminder: Reminder },
  handoffs: handoffs as unknown as HandoffsResponse,
  handoffsEmpty: handoffsEmpty as unknown as HandoffsResponse,
  handoffCreated: handoffCreated as unknown as { handoff: Handoff },
  handoffDone: handoffDone as unknown as { handoff: Handoff },
  handoffReplied: handoffReplied as unknown as { handoff: Handoff },
  handoffSentToAssistant: handoffSentToAssistant as unknown as SentToAssistant,
  errorChangedElsewhere: errorChangedElsewhere as unknown as Record<string, unknown>,
  errorRunsByItself: errorRunsByItself as { detail: string; code: string },
  // Perso: Sport, Recettes, Journal alimentaire, the assistant's tasks
  overviewPerso: overviewPerso as unknown as Overview,
  guides: guides as unknown as { guides: GuideSummary[] },
  guidesEmpty: guidesEmpty as unknown as { guides: GuideSummary[] },
  guideWorkout: guideWorkout as unknown as { guide: WorkoutGuide; logs: Log[] },
  guideRecipe: guideRecipe as unknown as { guide: StepsGuide; logs: Log[] },
  guideSteps: guideSteps as unknown as { guide: StepsGuide; logs: Log[] },
  guideUpdated: guideUpdated as unknown as { guide: StepsGuide },
  guideRestored: guideRestored as unknown as { guide: Guide },
  errorGuideChanged: errorGuideChanged as unknown as Record<string, unknown>,
  errorDisabled: errorDisabled as { detail: string; code: string },
  errorInvalid: errorInvalid as unknown as Record<string, unknown>,
  errorRateLimited: errorRateLimited as unknown as Record<string, unknown>,
  logs: logs as unknown as LogsResponse,
  logsEmpty: logsEmpty as unknown as LogsResponse,
  log: log as unknown as { log: Log; guide: Guide | null },
  logCreated: logCreated as unknown as { log: Log },
  logUpdated: logUpdated as unknown as { log: Log },
  exerciseHistory: exerciseHistory as unknown as ExerciseHistory,
  activity: activity as unknown as ActivityResponse,
  projects: projects as unknown as ProjectsResponse,
  meals: meals as unknown as MealsResponse,
  mealsEmpty: mealsEmpty as unknown as MealsResponse,
  mealsEstimating: mealsEstimating as unknown as MealsResponse,
  mealsEstimateFailed: mealsEstimateFailed as unknown as MealsResponse,
  mealCreated: mealCreated as unknown as { meal: Meal },
  mealUpdated: mealUpdated as unknown as { meal: Meal },
  mealEstimating: mealEstimating as unknown as { meal: Meal; estimating: boolean },
  mealEstimateCorrected: mealEstimateCorrected as unknown as { meal: Meal },
  mealFromRecipe: mealFromRecipe as unknown as { meal: Meal },
  assistantRequest: assistantRequest as unknown as { request: AssistantRequest },
  assistantRequestDone: assistantRequestDone as unknown as { request: AssistantRequest },
  tasks: tasks as unknown as TasksResponse,
  tasksEmpty: tasksEmpty as unknown as TasksResponse,
  taskSkipped: taskSkipped as unknown as { task: AssistantTask },
  taskCanceled: taskCanceled as unknown as { task: AssistantTask },
  taskMoved: taskMoved as unknown as { task: AssistantTask },
  // Réglages › <assistant>
  followUps: followUps as unknown as { followups: FollowUp[] },
  followUpsSettings: followUpsSettings as FollowUpSettings,
  followUpUpdated: followUpUpdated as unknown as { followup: FollowUp },
  sentinel: sentinel as unknown as SentinelOverview,
  sentinelDevices: sentinelDevices as unknown as { devices: NetworkDevice[] },
  sentinelDevice: sentinelDevice as unknown as { device: NetworkDevice },
  autonomy: autonomy as unknown as Autonomy,
  autonomyGrant: autonomyGrant as unknown as { grant: StandingGrant },
  // Mails (Perso): written by the hub's own code (mail_automations.py), in French and English
  mailRules: mailRules as unknown as MailRules,
  mailRulesEn: mailRulesEn as unknown as MailRules,
  // Raw answers: the screen reads them through api/accounts.ts's lenient readers.
  accounts,
  accountsAdded,
  accountsFlowDone,
  accountsFlowGoogle,
  accountsFlowMicrosoft,
  mailActivity: mailActivity as unknown as MailActivity,
  mailActivityEn: mailActivityEn as unknown as MailActivity,
  // Veilles (Perso): written by the hub's own code (watches.py); the hub sends no words
  watches: watches as unknown as WatchList,
  watchesEmpty: watchesEmpty as unknown as WatchList,
  watchBike: watchBike as unknown as { watch: WatchDetail },
  watchFlights: watchFlights as unknown as { watch: WatchDetail },
  watchFlat: watchFlat as unknown as { watch: WatchDetail },
  watchCoffee: watchCoffee as unknown as { watch: WatchDetail },
  watchHotel: watchHotel as unknown as { watch: WatchDetail },
  watchCar: watchCar as unknown as { watch: WatchDetail },
  // Sending emails: the mailboxes that may send, the sends, and a card with an email to send
  mailSendAccounts: mailSendAccounts as unknown as SendAccounts,
  mailSendActivity: mailSendActivity as unknown as SendActivityList,
  chatEmailCard: chatEmailCard as unknown as ChatMessage,
  // Portrait and Rêves
  portrait: portrait as unknown as Portrait,
  dreams: dreams as unknown as Dreams,
  // Lieux
  locationZones: locationZones as unknown as { zones: LocationZone[] },
  locationTasks: locationTasks as unknown as { tasks: ZoneTask[] },
  locationSettings: locationSettings as LocationSettings,
  locationSettingsLostPhone: locationSettingsLostPhone as LocationSettings,
  locationNow: locationNow as unknown as { location: LocationNow },
  // Réglages › Fonctionnalités: a hub with notes, push and a few features off
  features: features as unknown as { features: FeatureState[] },
  toConnect: toConnect as unknown as { count: number; items: ToConnect[] },
  // Followed repositories (API level 4): fictional accounts on GitHub, a GitLab server and Azure DevOps
  devAccounts: devAccounts as unknown as AccountsAnswer,
  devRepos: devRepos as unknown as { repos: Repo[]; accounts: Account[] },
  devProviderRepos: devProviderRepos as unknown as { repos: ProviderRepo[]; account: Account },
};

/** A copy, so a test can change it freely. */
export function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}
