/** The words of the window around the screens (the native app's `Shell` table). */

import { assistantName, assistantPossessive, ofAssistant } from '../shared/assistant';
import { localized } from '../shared/i18n';

/** The narrow no-break space before a French colon. */
const NNBSP = ' ';

const fr = {
  appName: 'Lineup',
  groups: {
    pro: 'Pro',
    perso: 'Perso',
  },
  place: {
    today: 'Aujourd’hui',
    chat: 'Discussion',
    knowledge: 'Savoir',
    portrait: 'Portrait',
    dreams: 'Rêves',
    places: 'Lieux',
    pullRequests: 'Pull requests',
    reviews: 'Revues demandées',
    pipelines: 'Pipelines',
    issues: 'Issues',
    proReminders: 'Rappels',
    handoffs: 'Handoffs',
    sessions: 'Sessions',
    sport: 'Sport et activité',
    meals: 'Journal alimentaire',
    persoProjects: 'Projets',
    proProjects: 'Projets',
    recipes: 'Recettes',
    guides: 'Guides',
    persoReminders: 'Rappels',
    get tasks() {
      return `Tâches ${ofAssistant()}`;
    },
    mails: 'Mails',
    watches: 'Veilles',
    timers: 'Minuteurs',
    search: 'Recherche',
    settings: 'Réglages',
  },
  sidebar: 'Barre latérale',
  showSidebar: 'Afficher la barre latérale',
  hideSidebar: 'Masquer la barre latérale',
  refresh: 'Actualiser',
  search: 'Rechercher dans Lineup',
  settings: 'Réglages',
  sync: {
    fresh: (time: string) => `À jour · ${time}`,
    offline: (time: string) => `Hors ligne · données de ${time}`,
    failed: (time: string) => `Synchro en échec · ${time}`,
    unpaired: 'Non appairé',
    loading: 'Préparation…',
  },
  plainHttp: {
    badge: 'Non chiffré',
    detail: `Connexion sans HTTPS sur le réseau local${NNBSP}: quelqu’un sur le même Wi-Fi pourrait voir tes échanges. À éviter sur un Wi-Fi partagé.`,
  },
  palette: {
    title: 'Palette de commandes',
    placeholder: 'Chercher une PR, un rappel, une action…',
    soon: 'Bientôt : la recherche et les actions arrivent ici.',
    goTo: (place: string) => `Aller à ${place}`,
  },
  shortcuts: {
    hint: 'Raccourcis : Ctrl K palette, Ctrl 1 2 3 espace, Ctrl R actualiser, J K se déplacer.',
  },
  placeholder: {
    soon: 'Bientôt.',
    item: (id: string) => `Élément : ${id}`,
  },
  notFound: 'Cette page n’existe pas.',
  backToToday: 'Revenir à Aujourd’hui',
};

const en: typeof fr = {
  appName: 'Lineup',
  groups: {
    pro: 'Pro',
    perso: 'Perso',
  },
  place: {
    today: 'Today',
    chat: 'Chat',
    knowledge: 'Knowledge',
    portrait: 'Portrait',
    dreams: 'Dreams',
    places: 'Places',
    pullRequests: 'Pull requests',
    reviews: 'Review requests',
    pipelines: 'Pipelines',
    issues: 'Issues',
    proReminders: 'Reminders',
    handoffs: 'Handoffs',
    sessions: 'Sessions',
    sport: 'Sport and activity',
    meals: 'Food journal',
    persoProjects: 'Projects',
    proProjects: 'Projects',
    recipes: 'Recipes',
    guides: 'Guides',
    persoReminders: 'Reminders',
    get tasks() {
      return `${assistantPossessive()} tasks`;
    },
    mails: 'Mail',
    watches: 'Watches',
    timers: 'Timers',
    search: 'Search',
    settings: 'Settings',
  },
  sidebar: 'Sidebar',
  showSidebar: 'Show the sidebar',
  hideSidebar: 'Hide the sidebar',
  refresh: 'Refresh',
  search: 'Search Lineup',
  settings: 'Settings',
  sync: {
    fresh: (time: string) => `Up to date · ${time}`,
    offline: (time: string) => `Offline · data from ${time}`,
    failed: (time: string) => `Sync failed · ${time}`,
    unpaired: 'Not paired',
    loading: 'Preparing…',
  },
  plainHttp: {
    badge: 'Not encrypted',
    detail:
      'Connected without HTTPS on the home network: someone on the same Wi-Fi could see what you exchange. Avoid a shared Wi-Fi.',
  },
  palette: {
    title: 'Command palette',
    placeholder: 'Find a PR, a reminder, an action…',
    soon: 'Coming soon: search and actions will show here.',
    goTo: (place: string) => `Go to ${place}`,
  },
  shortcuts: {
    hint: 'Shortcuts: Ctrl K palette, Ctrl 1 2 3 space, Ctrl R refresh, J K move.',
  },
  placeholder: {
    soon: 'Coming soon.',
    item: (id: string) => `Item: ${id}`,
  },
  notFound: 'This page doesn’t exist.',
  backToToday: 'Back to Today',
};

const es: typeof fr = {
  appName: 'Lineup',
  groups: {
    pro: 'Pro',
    perso: 'Perso',
  },
  place: {
    today: 'Hoy',
    chat: 'Chat',
    knowledge: 'Conocimiento',
    portrait: 'Retrato',
    dreams: 'Sueños',
    places: 'Lugares',
    mails: 'Correo',
    watches: 'Seguimientos',
    pullRequests: 'Pull requests',
    reviews: 'Revisiones solicitadas',
    pipelines: 'Pipelines',
    issues: 'Issues',
    proReminders: 'Recordatorios',
    handoffs: 'Handoffs',
    sessions: 'Sesiones',
    sport: 'Deporte y actividad',
    meals: 'Diario de comidas',
    persoProjects: 'Proyectos',
    proProjects: 'Proyectos',
    recipes: 'Recetas',
    guides: 'Guías',
    persoReminders: 'Recordatorios',
    get tasks() {
      return `Tareas de ${assistantName()}`;
    },
    timers: 'Temporizadores',
    search: 'Buscar',
    settings: 'Ajustes',
  },
  sidebar: 'Barra lateral',
  showSidebar: 'Mostrar la barra lateral',
  hideSidebar: 'Ocultar la barra lateral',
  refresh: 'Actualizar',
  search: 'Buscar en Lineup',
  settings: 'Ajustes',
  sync: {
    fresh: (time: string) => `Al día · ${time}`,
    offline: (time: string) => `Sin conexión · datos de ${time}`,
    failed: (time: string) => `Sincronización fallida · ${time}`,
    unpaired: 'Sin vincular',
    loading: 'Preparando…',
  },
  plainHttp: {
    badge: 'Sin cifrar',
    detail:
      'Conectado sin HTTPS en la red local: alguien en la misma Wi-Fi podría ver lo que intercambias. Evítalo en una Wi-Fi compartida.',
  },
  palette: {
    title: 'Paleta de comandos',
    placeholder: 'Busca una PR, un recordatorio, una acción…',
    soon: 'Próximamente: la búsqueda y las acciones aparecerán aquí.',
    goTo: (place: string) => `Ir a ${place}`,
  },
  shortcuts: {
    hint: 'Atajos: Ctrl K paleta, Ctrl 1 2 3 espacio, Ctrl R actualizar, J K moverse.',
  },
  placeholder: {
    soon: 'Próximamente.',
    item: (id: string) => `Elemento: ${id}`,
  },
  notFound: 'Esta página no existe.',
  backToToday: 'Volver a Hoy',
};

const zh: typeof fr = {
  appName: 'Lineup',
  groups: {
    pro: 'Pro',
    perso: 'Perso',
  },
  place: {
    today: '今天',
    chat: '聊天',
    knowledge: '知识库',
    portrait: '画像',
    dreams: '梦境',
    places: '地点',
    mails: '邮件',
    watches: '关注',
    pullRequests: '拉取请求',
    reviews: '审查请求',
    pipelines: '流水线',
    issues: '议题',
    proReminders: '提醒',
    handoffs: '交接',
    sessions: '会话',
    sport: '运动与活动',
    meals: '饮食日志',
    persoProjects: '项目',
    proProjects: '项目',
    recipes: '食谱',
    guides: '指南',
    persoReminders: '提醒',
    get tasks() {
      return `${assistantName()}的任务`;
    },
    timers: '计时器',
    search: '搜索',
    settings: '设置',
  },
  sidebar: '侧边栏',
  showSidebar: '显示侧边栏',
  hideSidebar: '隐藏侧边栏',
  refresh: '刷新',
  search: '在 Lineup 中搜索',
  settings: '设置',
  sync: {
    fresh: (time: string) => `已是最新 · ${time}`,
    offline: (time: string) => `离线 · ${time} 的数据`,
    failed: (time: string) => `同步失败 · ${time}`,
    unpaired: '未配对',
    loading: '正在准备…',
  },
  plainHttp: {
    badge: '未加密',
    detail: '在本地网络上未使用 HTTPS 连接：同一 Wi-Fi 下的人可能看到你的通信内容。不要在共享 Wi-Fi 上这样使用。',
  },
  palette: {
    title: '命令面板',
    placeholder: '查找 PR、提醒、操作…',
    soon: '即将推出：搜索和操作将显示在这里。',
    goTo: (place: string) => `前往${place}`,
  },
  shortcuts: {
    hint: '快捷键：Ctrl K 命令面板，Ctrl 1 2 3 切换空间，Ctrl R 刷新，J K 移动。',
  },
  placeholder: {
    soon: '即将推出。',
    item: (id: string) => `项目：${id}`,
  },
  notFound: '这个页面不存在。',
  backToToday: '返回今天',
};

export const shellCopy = localized({ fr, en, es, zh });
