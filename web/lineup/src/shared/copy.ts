/**
 * Words used by more than one feature (the native app's `Common` table), one table per
 * language (`i18n.ts`); English keeps the typographic apostrophe and puts no space before
 * ? ! : ;. French typography:
 * a typographic apostrophe (’), a narrow no-break space ( ) before ? ! : ; and a
 * no-break space ( ) between a number and its unit. `copy.test.ts` checks every copy
 * module for it.
 */

import type { HubError } from '../api/errors';
import { localized, pluralEn, pluralEs, pluralFr } from './i18n';

const fr = {
  jumpToLatest: 'Aller au dernier message',
  appName: 'Lineup',
  cancel: 'Annuler',
  close: 'Fermer',
  retry: 'Réessayer',
  refresh: 'Actualiser',
  refreshed: 'Actualisé.',
  refreshedAdo: 'Actualisé. Azure DevOps se met à jour depuis l’ordinateur qui y a accès.',
  loading: 'Chargement',
  preparing: 'Préparation…',
  open: 'Ouvrir',
  soon: 'Bientôt.',
  nothingSelected: 'Rien de sélectionné.',
  seeAll: (n: number) => `Tout voir (${n})`,
  seeLess: 'Afficher moins',
  unread: 'non lu',
  unreadFeminine: 'non lue',

  scope: {
    label: 'Espace affiché',
    all: 'Tout',
    pro: 'Pro',
    perso: 'Perso',
    hiddenAttention: (n: number, name: string) =>
      `${name}, ${n} ${pluralFr(n,'élément à traiter', 'éléments à traiter')}`,
  },

  age: {
    now: 'à l’instant',
    minutes: (n: number) => `${n} min`,
    hours: (n: number) => `${n} h`,
    yesterday: 'hier',
    days: (n: number) => `${n} j`,
    agoMinutes: (n: number) => `il y a ${n} min`,
    agoHours: (n: number) => `il y a ${n} h`,
    agoDays: (n: number) => `il y a ${n} j`,
    durationHours: (n: number) => `${n} h`,
    durationDays: (n: number) => `${n} ${pluralFr(n,'jour', 'jours')}`,
  },

  day: {
    today: 'aujourd’hui',
    tomorrow: 'demain',
    yesterday: 'hier',
    todayTitle: 'Aujourd’hui',
    yesterdayTitle: 'Hier',
    on: (day: string) => `le ${day}`,
    lastNight: 'Cette nuit',
    nightBetween: (evening: string, morning: string) => `Nuit de ${evening} à ${morning}`,
    nightOf: (day: string) => `Nuit du ${day}`,
  },

  source: {
    github: 'GitHub',
    ado: 'Azure DevOps',
    gitlab: 'GitLab',
    notes: 'Rappels et handoffs',
    kb: 'Savoir',
    sessions: 'Sessions',
  },

  freshness: {
    chip: (source: string, age: string) => `${source} · ${age}`,
    chipBy: (source: string, computer: string, age: string) => `${source} · ${computer}, ${age}`,
    never: 'Jamais actualisé',
    lowPower: ' · actualisation ralentie (batterie)',
    errors: 'La veille des PR a rencontré une erreur',
    detail: (day: string, time: string, by: string) => `Actualisé le ${day} à ${time} par ${by}.`,
    detailNoMachine: (day: string, time: string) => `Actualisé le ${day} à ${time}.`,
    adoNote: 'Les PR Azure DevOps ne sont lues que par l’ordinateur qui y a accès. L’app montre le dernier état qu’il a envoyé.',
    bannerStale: (source: string, span: string) => `${source} n’a pas été actualisé depuis ${span}.`,
    bannerStaleNotes: (span: string) => `Rappels et handoffs n’ont pas été actualisés depuis ${span}.`,
    bannerAdo: (span: string) => `L’ordinateur qui lit Azure DevOps n’a pas synchronisé depuis ${span}. Ces PR ont pu changer.`,
    staleMany: (names: string) => `Données en retard : ${names}.`,
  },

  banner: {
    offline: (time: string) => `Hors ligne · données de ${time}`,
    offlineShort: 'Hors ligne.',
    unpaired: 'Cet appareil n’est plus appairé.',
    unpairedAction: 'Appairer à nouveau',
  },

  state: {
    offlineEmpty: 'Hors ligne, et rien en mémoire pour l’instant.',
    sendFailed: 'Échec de l’envoi',
    unavailableOffline: 'Indisponible hors ligne',
  },

  status: {
    attention: 'À traiter',
    waiting: 'En attente',
    running: 'En cours',
    ready: 'Prêt',
    quiet: 'Rien à faire',
    acknowledged: 'Acquitté',
    parked: 'De côté',
    asLastSeen: 'état vu pour la dernière fois',
  },

  space: {
    pro: 'Pro',
    perso: 'Perso',
  },

  error: {
    unauthorized: 'Cet appareil n’est plus appairé.',
    notFound: 'Introuvable : cet élément a peut-être été fermé sur un ordinateur.',
    runsByItself: 'Ce handoff s’exécute seul : il se change sur l’ordinateur.',
    hostUnreachable: 'Depuis Azure DevOps uniquement.',
    hostRefused: (detail: string) => `GitHub a refusé : ${detail}`,
    hostRefusedUnknown: 'GitHub a refusé cette action. Vois la PR sur GitHub.',
    disabled: 'Actions GitHub désactivées sur le serveur.',
    changedElsewhere: 'Modifié ailleurs entre-temps. Voici la dernière version.',
    tooLarge: 'Trop volumineux. Raccourcis le texte ou réduis la photo.',
    rateLimited: 'Trop de tentatives. Réessaie dans une minute.',
    nameTaken: 'Une note porte déjà ce nom. Change le titre et réessaie.',
    upstream: (time: string) => `GitHub ne répond pas. Tes données restent celles de ${time}.`,
    upstreamUnknown: 'GitHub ne répond pas.',
    server: (ago: string) => `Le serveur ne répond pas. Dernière synchro ${ago}.`,
    serverUnknown: 'Le serveur ne répond pas.',
    offline: 'Hors ligne.',
    unknown: 'Quelque chose n’a pas marché. Réessaie.',
  },
};

const en: typeof fr = {
  jumpToLatest: 'Jump to latest message',
  appName: 'Lineup',
  cancel: 'Cancel',
  close: 'Close',
  retry: 'Try again',
  refresh: 'Refresh',
  refreshed: 'Refreshed.',
  refreshedAdo: 'Refreshed. Azure DevOps updates from the computer that can reach it.',
  loading: 'Loading',
  preparing: 'Preparing…',
  open: 'Open',
  soon: 'Coming soon.',
  nothingSelected: 'Nothing selected.',
  seeAll: (n: number) => `See all (${n})`,
  seeLess: 'Show less',
  unread: 'unread',
  unreadFeminine: 'unread',

  scope: {
    label: 'Space shown',
    all: 'All',
    pro: 'Pro',
    perso: 'Perso',
    hiddenAttention: (n: number, name: string) =>
      `${name}, ${n} ${pluralEn(n, 'item to handle', 'items to handle')}`,
  },

  age: {
    now: 'just now',
    minutes: (n: number) => `${n} min`,
    hours: (n: number) => `${n} h`,
    yesterday: 'yesterday',
    days: (n: number) => `${n} d`,
    agoMinutes: (n: number) => `${n} min ago`,
    agoHours: (n: number) => `${n} h ago`,
    agoDays: (n: number) => `${n} d ago`,
    durationHours: (n: number) => `${n} h`,
    durationDays: (n: number) => `${n} ${pluralEn(n, 'day', 'days')}`,
  },

  day: {
    today: 'today',
    tomorrow: 'tomorrow',
    yesterday: 'yesterday',
    todayTitle: 'Today',
    yesterdayTitle: 'Yesterday',
    on: (day: string) => `on ${day}`,
    lastNight: 'Last night',
    nightBetween: (evening: string, _morning: string) => `${evening} night`,
    nightOf: (day: string) => `Night of ${day}`,
  },

  source: {
    github: 'GitHub',
    ado: 'Azure DevOps',
    gitlab: 'GitLab',
    notes: 'Reminders and handoffs',
    kb: 'Knowledge',
    sessions: 'Sessions',
  },

  freshness: {
    chip: (source: string, age: string) => `${source} · ${age}`,
    chipBy: (source: string, computer: string, age: string) => `${source} · ${computer}, ${age}`,
    never: 'Never refreshed',
    lowPower: ' · refreshing less often (battery)',
    errors: 'The PR watch ran into an error',
    detail: (day: string, time: string, by: string) => `Refreshed on ${day} at ${time} by ${by}.`,
    detailNoMachine: (day: string, time: string) => `Refreshed on ${day} at ${time}.`,
    adoNote: 'Azure DevOps pull requests are read only by the computer that can reach it. The app shows the last state it sent.',
    bannerStale: (source: string, span: string) => `${source} hasn’t been refreshed for ${span}.`,
    bannerStaleNotes: (span: string) => `Reminders and handoffs haven’t been refreshed for ${span}.`,
    bannerAdo: (span: string) => `The computer that reads Azure DevOps hasn’t synced for ${span}. These PRs may have changed.`,
    staleMany: (names: string) => `Data behind: ${names}.`,
  },

  banner: {
    offline: (time: string) => `Offline · data from ${time}`,
    offlineShort: 'Offline.',
    unpaired: 'This device is no longer paired.',
    unpairedAction: 'Pair again',
  },

  state: {
    offlineEmpty: 'Offline, and nothing saved yet.',
    sendFailed: 'Couldn’t send',
    unavailableOffline: 'Unavailable offline',
  },

  status: {
    attention: 'To handle',
    waiting: 'Waiting',
    running: 'Running',
    ready: 'Ready',
    quiet: 'Nothing to do',
    acknowledged: 'Acknowledged',
    parked: 'Set aside',
    asLastSeen: 'state last seen',
  },

  space: {
    pro: 'Pro',
    perso: 'Perso',
  },

  error: {
    unauthorized: 'This device is no longer paired.',
    notFound: 'Not found: it may have been closed on a computer.',
    runsByItself: 'This handoff runs by itself: change it on the computer.',
    hostUnreachable: 'From Azure DevOps only.',
    hostRefused: (detail: string) => `GitHub refused: ${detail}`,
    hostRefusedUnknown: 'GitHub refused this action. See the PR on GitHub.',
    disabled: 'GitHub actions are turned off on the server.',
    changedElsewhere: 'Changed elsewhere in the meantime. Here is the latest version.',
    tooLarge: 'Too large. Shorten the text or shrink the photo.',
    rateLimited: 'Too many tries. Try again in a minute.',
    nameTaken: 'A note already has this name. Change the title and try again.',
    upstream: (time: string) => `GitHub isn’t answering. Your data stays as of ${time}.`,
    upstreamUnknown: 'GitHub isn’t answering.',
    server: (ago: string) => `The server isn’t answering. Last sync ${ago}.`,
    serverUnknown: 'The server isn’t answering.',
    offline: 'Offline.',
    unknown: 'Something went wrong. Try again.',
  },
};

const es: typeof fr = {
  jumpToLatest: 'Ir al último mensaje',
  appName: 'Lineup',
  cancel: 'Cancelar',
  close: 'Cerrar',
  retry: 'Reintentar',
  refresh: 'Actualizar',
  refreshed: 'Actualizado.',
  refreshedAdo: 'Actualizado. Azure DevOps se actualiza desde el ordenador que tiene acceso.',
  loading: 'Cargando',
  preparing: 'Preparando…',
  open: 'Abrir',
  soon: 'Próximamente.',
  nothingSelected: 'No hay nada seleccionado.',
  seeAll: (n: number) => `Ver todo (${n})`,
  seeLess: 'Mostrar menos',
  unread: 'no leído',
  unreadFeminine: 'no leída',

  scope: {
    label: 'Espacio mostrado',
    all: 'Todo',
    pro: 'Pro',
    perso: 'Perso',
    hiddenAttention: (n: number, name: string) =>
      `${name}, ${n} ${pluralEs(n, 'elemento por atender', 'elementos por atender')}`,
  },

  age: {
    now: 'ahora mismo',
    minutes: (n: number) => `${n} min`,
    hours: (n: number) => `${n} h`,
    yesterday: 'ayer',
    days: (n: number) => `${n} d`,
    agoMinutes: (n: number) => `hace ${n} min`,
    agoHours: (n: number) => `hace ${n} h`,
    agoDays: (n: number) => `hace ${n} d`,
    durationHours: (n: number) => `${n} h`,
    durationDays: (n: number) => `${n} ${pluralEs(n, 'día', 'días')}`,
  },

  day: {
    today: 'hoy',
    tomorrow: 'mañana',
    yesterday: 'ayer',
    todayTitle: 'Hoy',
    yesterdayTitle: 'Ayer',
    on: (day: string) => `el ${day}`,
    lastNight: 'Anoche',
    nightBetween: (evening: string, morning: string) => `Noche del ${evening} al ${morning}`,
    nightOf: (day: string) => `Noche del ${day}`,
  },

  source: {
    github: 'GitHub',
    ado: 'Azure DevOps',
    gitlab: 'GitLab',
    notes: 'Recordatorios y handoffs',
    kb: 'Conocimiento',
    sessions: 'Sesiones',
  },

  freshness: {
    chip: (source: string, age: string) => `${source} · ${age}`,
    chipBy: (source: string, computer: string, age: string) => `${source} · ${computer}, ${age}`,
    never: 'Nunca actualizado',
    lowPower: ' · actualización más lenta (batería)',
    errors: 'El seguimiento de PR ha encontrado un error',
    detail: (day: string, time: string, by: string) => `Actualizado el ${day} a las ${time} por ${by}.`,
    detailNoMachine: (day: string, time: string) => `Actualizado el ${day} a las ${time}.`,
    adoNote: 'Las PR de Azure DevOps solo las lee el ordenador que tiene acceso. La app muestra el último estado que envió.',
    bannerStale: (source: string, span: string) => `${source} no se actualiza desde hace ${span}.`,
    bannerStaleNotes: (span: string) => `Los recordatorios y handoffs no se actualizan desde hace ${span}.`,
    bannerAdo: (span: string) =>
      `El ordenador que lee Azure DevOps no se sincroniza desde hace ${span}. Puede que estas PR hayan cambiado.`,
    staleMany: (names: string) => `Datos con retraso: ${names}.`,
  },

  banner: {
    offline: (time: string) => `Sin conexión · datos de ${time}`,
    offlineShort: 'Sin conexión.',
    unpaired: 'Este dispositivo ya no está vinculado.',
    unpairedAction: 'Volver a vincular',
  },

  state: {
    offlineEmpty: 'Sin conexión, y aún no hay nada guardado.',
    sendFailed: 'No se pudo enviar',
    unavailableOffline: 'No disponible sin conexión',
  },

  status: {
    attention: 'Por atender',
    waiting: 'En espera',
    running: 'En curso',
    ready: 'Listo',
    quiet: 'Nada que hacer',
    acknowledged: 'Confirmado',
    parked: 'Aparcado',
    asLastSeen: 'estado visto por última vez',
  },

  space: {
    pro: 'Pro',
    perso: 'Perso',
  },

  error: {
    unauthorized: 'Este dispositivo ya no está vinculado.',
    notFound: 'No encontrado: puede que se haya cerrado en un ordenador.',
    runsByItself: 'Este handoff se ejecuta solo: se cambia en el ordenador.',
    hostUnreachable: 'Solo desde Azure DevOps.',
    hostRefused: (detail: string) => `GitHub lo rechazó: ${detail}`,
    hostRefusedUnknown: 'GitHub rechazó esta acción. Mira la PR en GitHub.',
    disabled: 'Las acciones de GitHub están desactivadas en el servidor.',
    changedElsewhere: 'Se cambió en otro sitio mientras tanto. Esta es la última versión.',
    tooLarge: 'Demasiado grande. Acorta el texto o reduce la foto.',
    rateLimited: 'Demasiados intentos. Vuelve a intentarlo en un minuto.',
    nameTaken: 'Ya hay una nota con este nombre. Cambia el título y vuelve a intentarlo.',
    upstream: (time: string) => `GitHub no responde. Tus datos siguen siendo los de ${time}.`,
    upstreamUnknown: 'GitHub no responde.',
    server: (ago: string) => `El servidor no responde. Última sincronización: ${ago}.`,
    serverUnknown: 'El servidor no responde.',
    offline: 'Sin conexión.',
    unknown: 'Algo ha fallado. Vuelve a intentarlo.',
  },
};

const zh: typeof fr = {
  jumpToLatest: '跳到最新消息',
  appName: 'Lineup',
  cancel: '取消',
  close: '关闭',
  retry: '重试',
  refresh: '刷新',
  refreshed: '已刷新。',
  refreshedAdo: '已刷新。Azure DevOps 由能访问它的电脑更新。',
  loading: '正在加载',
  preparing: '正在准备…',
  open: '打开',
  soon: '即将推出。',
  nothingSelected: '未选择任何内容。',
  seeAll: (n: number) => `查看全部（${n}）`,
  seeLess: '收起',
  unread: '未读',
  unreadFeminine: '未读',

  scope: {
    label: '显示的空间',
    all: '全部',
    pro: 'Pro',
    perso: 'Perso',
    hiddenAttention: (n: number, name: string) => `${name}，${n} 项待处理`,
  },

  age: {
    now: '刚刚',
    minutes: (n: number) => `${n} 分钟`,
    hours: (n: number) => `${n} 小时`,
    yesterday: '昨天',
    days: (n: number) => `${n} 天`,
    agoMinutes: (n: number) => `${n} 分钟前`,
    agoHours: (n: number) => `${n} 小时前`,
    agoDays: (n: number) => `${n} 天前`,
    durationHours: (n: number) => `${n} 小时`,
    durationDays: (n: number) => `${n} 天`,
  },

  day: {
    today: '今天',
    tomorrow: '明天',
    yesterday: '昨天',
    todayTitle: '今天',
    yesterdayTitle: '昨天',
    on: (day: string) => day,
    lastNight: '昨晚',
    nightBetween: (evening: string, _morning: string) => `${evening}夜里`,
    nightOf: (day: string) => `${day}夜里`,
  },

  source: {
    github: 'GitHub',
    ado: 'Azure DevOps',
    gitlab: 'GitLab',
    notes: '提醒和交接',
    kb: '知识库',
    sessions: '会话',
  },

  freshness: {
    chip: (source: string, age: string) => `${source} · ${age}`,
    chipBy: (source: string, computer: string, age: string) => `${source} · ${computer}，${age}`,
    never: '从未刷新',
    lowPower: ' · 刷新放缓（省电）',
    errors: 'PR 监控遇到了错误',
    detail: (day: string, time: string, by: string) => `由 ${by} 于 ${day} ${time} 刷新。`,
    detailNoMachine: (day: string, time: string) => `于 ${day} ${time} 刷新。`,
    adoNote: 'Azure DevOps 的 PR 只由能访问它的电脑读取。App 显示的是它最后发送的状态。',
    bannerStale: (source: string, span: string) => `${source} 已有 ${span} 未刷新。`,
    bannerStaleNotes: (span: string) => `提醒和交接已有 ${span} 未刷新。`,
    bannerAdo: (span: string) => `读取 Azure DevOps 的电脑已有 ${span} 未同步。这些 PR 可能已有变化。`,
    staleMany: (names: string) => `数据滞后：${names}。`,
  },

  banner: {
    offline: (time: string) => `离线 · ${time} 的数据`,
    offlineShort: '离线。',
    unpaired: '这台设备已不再配对。',
    unpairedAction: '重新配对',
  },

  state: {
    offlineEmpty: '离线，暂时没有缓存内容。',
    sendFailed: '发送失败',
    unavailableOffline: '离线时不可用',
  },

  status: {
    attention: '待处理',
    waiting: '等待中',
    running: '进行中',
    ready: '就绪',
    quiet: '无事可做',
    acknowledged: '已确认',
    parked: '已搁置',
    asLastSeen: '最后看到的状态',
  },

  space: {
    pro: 'Pro',
    perso: 'Perso',
  },

  error: {
    unauthorized: '这台设备已不再配对。',
    notFound: '找不到：它可能已在某台电脑上关闭。',
    runsByItself: '这个交接会自动运行：请在电脑上修改。',
    hostUnreachable: '只能通过 Azure DevOps 操作。',
    hostRefused: (detail: string) => `GitHub 拒绝了：${detail}`,
    hostRefusedUnknown: 'GitHub 拒绝了这个操作。在 GitHub 上查看这个 PR。',
    disabled: '服务器上已停用 GitHub 操作。',
    changedElsewhere: '这期间已在别处修改。这是最新版本。',
    tooLarge: '内容太大。请缩短文字或缩小照片。',
    rateLimited: '尝试次数太多。一分钟后再试。',
    nameTaken: '已有笔记使用这个名称。改一下标题再试。',
    upstream: (time: string) => `GitHub 没有响应。你的数据仍停留在 ${time}。`,
    upstreamUnknown: 'GitHub 没有响应。',
    server: (ago: string) => `服务器没有响应。上次同步：${ago}。`,
    serverUnknown: '服务器没有响应。',
    offline: '离线。',
    unknown: '出了点问题。请重试。',
  },
};

export const commonCopy = localized({ fr, en, es, zh });

/**
 * The sentence for a failed call (DESIGN §10). `dataFrom` is the time of what stays shown
 * ("14:32"), `lastSync` how long ago the last good answer came ("il y a 12 min").
 */
export function errorMessage(error: HubError, context: { dataFrom?: string; lastSync?: string } = {}): string {
  const copy = commonCopy.error;
  switch (error.code) {
    case 'unauthorized':
      return copy.unauthorized;
    case 'not_found':
      return copy.notFound;
    case 'runs_by_itself':
      return copy.runsByItself;
    case 'host_unreachable':
      return copy.hostUnreachable;
    case 'host_refused':
      return error.detail ? copy.hostRefused(error.detail) : copy.hostRefusedUnknown;
    case 'disabled':
      return copy.disabled;
    case 'changed_elsewhere':
      return copy.changedElsewhere;
    case 'too_large':
      return copy.tooLarge;
    case 'rate_limited':
      return copy.rateLimited;
    case 'name_taken':
      return copy.nameTaken;
    case 'invalid':
      return error.detail;
    case 'upstream':
      return context.dataFrom ? copy.upstream(context.dataFrom) : copy.upstreamUnknown;
    case 'internal':
    case 'timeout':
      return context.lastSync ? copy.server(context.lastSync) : copy.serverUnknown;
    case 'offline':
      return copy.offline;
    default:
      return copy.unknown;
  }
}
