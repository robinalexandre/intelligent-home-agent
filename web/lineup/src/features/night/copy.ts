/** The words of Portrait and Rêves (docs/hub-api.md §21, §22), as the native app says them. */

import { assistantName, thatAssistant } from '../../shared/assistant';

/** The narrow no-break space French puts before ? ! : ; */
const NB = ' ';

const plural = (n: number, one: string, other: string) => (Math.abs(n) < 2 ? one : other);

export const nightCopy = {
  loading: 'Chargement…',
  cancel: 'Annuler',
  save: 'Enregistrer',
  keep: 'Garder',
  drop: 'Écarter',
  kept: 'Gardé',
  dropped: 'Écarté',
  reword: 'Reformuler',
  forget: 'Oublier',
  undo: 'Annuler',
  changedElsewhere: `Ça a changé entre-temps${NB}: voici la version à jour.`,
  refused: `Ce texte n’a pas été accepté${NB}: une seule ligne, sans lien, adresse, mot de passe ni clé.`,
  answered: 'Tu as déjà répondu, peut-être depuis un autre appareil.',
  memoryOff: `La mémoire est coupée sur ton hub${NB}: rien ne peut être retenu.`,

  portrait: {
    title: 'Portrait',
    get intro() {
      return `Ce ${thatAssistant()} sait de toi aujourd’hui. Corrige ou fais oublier ce qui ne te ressemble pas.`;
    },
    off: 'Le portrait est coupé sur ton hub.',

    waiting: 'Nouveau portrait à relire',
    written: (when: string) => `Écrit ${when}, d’après tes derniers échanges.`,
    lastNight: 'cette nuit',
    waitingFooter: `Décoche ce qui ne te ressemble pas, reformule une ligne si besoin, puis adopte-le. Tant que tu ne l’as pas adopté, il ne sert à rien.`,
    whatMoved: 'Ce qui change',
    adopt: 'Adopter',
    adoptCount: (kept: number, total: number) => `Adopter ${kept} ${plural(kept, 'ligne', 'lignes')} sur ${total}`,
    refuse: 'Refuser',
    refuseTitle: `Refuser ce portrait${NB}?`,
    refuseMessage: 'Il ne servira pas. Un autre sera proposé la semaine prochaine.',
    adopted: 'Portrait adopté',
    refused: 'Portrait refusé',
    allDropped: `Toutes les lignes sont écartées${NB}: refuse le portrait plutôt.`,

    mine: 'Ton portrait',
    since: (when: string) => `Adopté ${when}`,
    get mineFooter() {
      return `${assistantName()} le relit avant chaque réponse pour mieux te comprendre. Ce que tu dis sur le moment passe toujours avant.`;
    },
    get noPortrait() {
      return `Pas encore de portrait. Une fois par semaine, ${assistantName()} en écrit un d’après vos échanges, et tu le relis avant qu’il serve.`;
    },
    forgetLineTitle: `Oublier cette ligne${NB}?`,
    forgetLineMessage: (text: string) => `« ${text} » sortira de ton portrait.`,
    lineForgotten: 'Ligne oubliée',
    lineReworded: 'Ligne reformulée',
    forgetAll: 'Oublier tout le portrait',
    forgetAllTitle: `Oublier ton portrait${NB}?`,
    forgetAllMessage: 'Il ne servira plus à aucune réponse. Un nouveau portrait à relire, s’il y en a un, reste là.',
    forgotten: 'Portrait oublié',

    memory: 'Retenu sur toi',
    memoryFooter: `Ce que tu as demandé de retenir, ou accepté de garder. Relu avant chaque réponse${NB}; une phrase reformulée compte d’aujourd’hui.`,
    memoryEmpty: 'Rien de retenu pour l’instant. Dis « retiens que… » dans la discussion.',
    memoryUnavailable: 'Ce qui est retenu n’a pas pu être lu pour l’instant. Réessaie dans un moment.',
    factSince: (when: string) => `Retenu ${when}`,
    factUntil: (day: string) => `jusqu’au ${day}`,
    forgetFactTitle: `Oublier cette phrase${NB}?`,
    forgetFactMessage: `Elle ne sera plus retenue${NB}: aucune réponse ne s’en servira.`,
    factForgotten: 'Phrase oubliée',
    factReworded: 'Phrase reformulée',
    toKeepLink: (count: number) =>
      count < 2 ? `${count} chose apprise la nuit attend ta réponse` : `${count} choses apprises la nuit attendent ta réponse`,

    habits: 'Tes habitudes',
    record: (hits: number, checked: number, days: number) => `Vu juste ${hits} fois sur ${checked} ces ${days} derniers jours`,
    noRecord: `Rien de vérifié pour l’instant${NB}: il faut quelques jours d’échanges.`,
    sure: (hits: number, checked: number) => `Les plus probables${NB}: ${hits} fois sur ${checked}`,
    told: `Ça tombe juste assez souvent${NB}: le briefing du matin s’en sert pour te préparer une réponse.`,
    notTold: 'Le briefing du matin n’en parle pas tant que ça ne tombe pas juste assez souvent.',
    habitsFooter: `Chaque nuit, ce que tu vas sans doute demander le lendemain est noté, puis vérifié la nuit d’après. Ça ne déclenche jamais rien${NB}: ça sert seulement à mieux te répondre.`,
    today: 'Attendu aujourd’hui',
    todayEmpty: 'Rien d’attendu pour aujourd’hui.',
    recent: 'Vérifié les jours d’avant',
    likelihood: (confidence: number) => (confidence >= 0.7 ? 'Très probable' : confidence >= 0.4 ? 'Probable' : 'Possible'),
    cameTrue: 'C’est arrivé',
    missed: 'Pas arrivé',
    unchecked: 'Pas encore vérifié',
  },

  dreams: {
    title: 'Rêves',
    get intro() {
      return `Ce à quoi ${assistantName()} a repensé pendant la nuit, à partir de ta journée, et ce que tu peux en faire.`;
    },
    off: 'Les rêves sont coupés sur ton hub.',
    lastNightEmpty: 'Rien cette nuit qui valait d’être raconté.',
    get empty() {
      return `Pas encore de rêve. Chaque nuit, ${assistantName()} repense à ta journée${NB}; quand il en ressort quelque chose d’utile, ça arrive ici et dans le briefing du matin.`;
    },
    get footer() {
      return `Rien ne se fait tout seul. Garder ou écarter dit à ${assistantName()} si la piste t’intéresse, et les nuits suivantes en tiennent compte. « Retenir » ajoute la phrase à ton portrait.`;
    },
    dream: 'Le rêve',
    told: (when: string, time: string) => `Raconté ${when} à ${time}`,
    notTold: 'Pas encore raconté',
    proposal: 'Une proposition',
    toReminder: 'En faire un rappel',
    facts: 'Appris sur toi',
    retain: 'Retenir',
    idea: 'Une idée pour toi',
    ideaTaken: 'Tu l’as reprise dans la journée.',
    ideaNotTaken: 'Tu ne l’as pas reprise dans la journée.',
    dreamKept: 'Rêve gardé',
    dreamDropped: 'Rêve écarté',
    ideaKept: 'Idée gardée',
    ideaDropped: 'Idée écartée',
    factKept: 'Retenu dans ton portrait',
    factDropped: 'Écarté',
  },
};
