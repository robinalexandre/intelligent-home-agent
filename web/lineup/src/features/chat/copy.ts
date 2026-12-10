/** The words of the chat (docs/hub-api.md §20). */

import { assistantName, assistantPossessive, before } from '../../shared/assistant';
import { localized, pluralEn, pluralEs, pluralFr } from '../../shared/i18n';

const counted = (count: number, one: string, many: string) => `${count} ${pluralFr(count, one, many)}`;
const countedEn = (count: number, one: string, many: string) => `${count} ${pluralEn(count, one, many)}`;
const countedEs = (count: number, one: string, many: string) => `${count} ${pluralEs(count, one, many)}`;

const fr = {
  get title() {
    return `Discussion avec ${assistantName()}`;
  },
  place: 'Discussion',
  empty: {
    get title() {
      return `Écris à ${assistantName()}`;
    },
    body: 'Une question, une photo, un message vocal. Ce qui doit agir t’est d’abord proposé ici, et ne part qu’avec ton accord.',
  },
  older: 'Messages précédents',
  loadingOlder: 'Chargement…',
  newMessages: 'Nouveaux messages',
  you: 'Toi',
  get assistant() {
    return assistantName();
  },
  /** The assistant's card, opened from the chat's title, as a contact's in a messaging app. */
  profile: {
    /** « Fiche de Sam », « Fiche d’Alma »: the card's title and the label of the chat's title. */
    get title() {
      return `Fiche ${before('de', assistantName())}`;
    },
    waits: 'quelque chose t’attend',
    back: 'Discussion',
    rows: {
      portrait: 'Ce qu’il sait de toi',
      dreams: 'Ses nuits',
      followUps: 'Relances',
      sentinel: 'Ce qu’il surveille',
      approvals: 'Ce qu’il fait seul',
    },
    portraitWaiting: (n: number) => counted(n, 'ligne à valider', 'lignes à valider'),
    portraitFacts: (n: number) => counted(n, 'fait retenu', 'faits retenus'),
    portraitNone: 'Rien de retenu pour l’instant',
    dreamsDream: 'Un rêve cette nuit',
    dreamsIdea: 'Une idée ce matin',
    dreamsFacts: (n: number) => counted(n, 'chose apprise cette nuit', 'choses apprises cette nuit'),
    dreamsNone: 'Rien de neuf',
    followUpsAsked: (n: number) => counted(n, 'relance à décider', 'relances à décider'),
    followUpsOpen: (n: number) => counted(n, 'mail suivi', 'mails suivis'),
    followUpsNone: 'Aucun mail suivi',
    sentinelNew: (n: number) => counted(n, 'nouvel appareil', 'nouveaux appareils'),
    sentinelRules: (n: number) => counted(n, 'règle active', 'règles actives'),
    sentinelNone: 'Aucune règle active',
    approvalsGrants: (n: number) => counted(n, 'autorisation', 'autorisations'),
    approvalsNone: 'Aucune autorisation pour l’instant',
    approvalsOff: 'Coupé',
  },
  working: {
    get label() {
      return `${assistantName()} travaille`;
    },
    stop: 'Arrêter',
    stopHint: 'Échap',
    queued: 'En attente',
  },
  steps: (count: number) => `${count} ${pluralFr(count,'étape', 'étapes')}`,
  composer: {
    get placeholder() {
      return `Message à ${assistantName()}`;
    },
    label: 'Message',
    send: 'Envoyer',
    attach: 'Joindre un fichier',
    photo: 'Prendre une photo',
    remove: (name: string) => `Retirer ${name}`,
    hint: 'Entrée pour envoyer, Maj + Entrée pour aller à la ligne',
    tooMany: 'Quatre fichiers au plus par message.',
    tooBig: (name: string) => `${name} dépasse 10 Mo.`,
    tooMuch: 'Les fichiers dépassent 15 Mo ensemble.',
    dropHere: 'Dépose les fichiers pour les joindre',
    failed: 'Le message n’est pas parti. Réessaie.',
    reply: 'Répondre',
    replyingTo: (who: string) => `Réponse à ${who}`,
    cancelReply: 'Annuler la réponse',
    quotedOther: 'Fichier ou carte',
  },
  voice: {
    record: 'Message vocal',
    recordHint: 'Touche pour enregistrer, ou maintiens et relâche pour envoyer',
    recording: 'Enregistrement',
    send: 'Envoyer le message vocal',
    cancel: 'Annuler l’enregistrement',
    unavailable: 'Les messages vocaux demandent la transcription sur le hub (WHISPER_MODEL).',
    unsupported: 'Ce navigateur ne sait pas enregistrer le micro.',
    denied: 'Le micro est refusé : autorise-le dans les réglages du site, puis réessaie.',
    noDevice: 'Aucun micro trouvé.',
    failed: 'L’enregistrement a échoué.',
    transcribing: 'Transcription…',
    transcript: 'Transcription',
    play: 'Écouter',
    pause: 'Pause',
    tooShort: 'Trop court : maintiens un peu plus longtemps.',
  },
  card: {
    title: (count: number) =>
      count === 0
        ? 'Actions proposées'
        : `${count} ${pluralFr(count,'action attend', 'actions attendent')} ton accord`,
    others:
      'Ces actions viennent d’une demande qui a lu un contenu écrit par d’autres (un e-mail, une page, un fichier). Vérifie chaque ligne avant d’accepter.',
    hostile:
      'Le contenu lu contenait des instructions adressées à un assistant. Ces actions peuvent venir de son auteur, pas de toi : vérifie chaque ligne, rien n’est coché d’office.',
    plan: 'Plan en plusieurs étapes',
    approveSelected: (count: number) => (count > 0 ? `Accepter la sélection (${count})` : 'Accepter la sélection'),
    approveAll: 'Tout accepter',
    confirmAll: 'Confirmer : tout accepter',
    decline: 'Refuser la sélection',
    shortcut: 'Ctrl Entrée accepte la sélection',
    status: {
      pending: 'En attente',
      running: 'En cours',
      done: 'Fait',
      failed: 'Échec',
      declined: 'Refusée',
      expired: 'Expirée',
    },
    changed: 'Ces actions ont changé depuis : voici la liste à jour, choisis à nouveau.',
    busy: (name: string) => `${name} travaille encore dans cette discussion : réessaie dans un instant.`,
    done: (count: number) => `${count} ${pluralFr(count,'action faite', 'actions faites')}`,
    declined: (count: number) => `${count} ${pluralFr(count,'action refusée', 'actions refusées')}`,
    expires: (when: string) => `Expire ${when}`,
  },
  /** An email the assistant would send: approved on its own, never with the others. */
  email: {
    label: (subject: string) => `E-mail à envoyer : ${subject}`,
    title: 'E-mail à envoyer',
    account: (name: string) => `Boîte ${name}`,
    from: 'De',
    to: 'À',
    cc: 'Cc',
    bcc: 'Cci',
    recipients: (n: number) => `${n} ${pluralFr(n, 'destinataire', 'destinataires')}`,
    subject: 'Objet',
    noSubject: '(sans objet)',
    noText: '(sans texte)',
    attachments: 'Pièces jointes',
    more: 'Afficher plus',
    less: 'Afficher moins',
    send: 'Envoyer',
    dontSend: 'Ne pas envoyer',
    oneTap: 'Cet e-mail ne part qu’avec son propre bouton Envoyer, jamais avec les autres actions.',
    unshown: 'Cet e-mail ne peut pas être affiché en entier ici, donc il ne peut pas être envoyé d’ici. Envoie-le depuis ton app de mail, ou refuse-le.',
    unfoldFirst: 'Affiche tout l’e-mail avant de l’envoyer : il vient d’un contenu écrit par d’autres.',
    sending: 'Envoi demandé…',
    countdown: (seconds: number) => `Envoi dans ${seconds} s`,
    cancel: 'Annuler l’envoi',
    cancelling: 'Annulation…',
    leaving: 'Envoi en cours…',
    cancelled: 'Annulé : rien n’est parti.',
    tooLate: 'Déjà envoyé',
    gone: 'Cet envoi n’attend plus.',
  },
  other: {
    title: 'Ailleurs',
    waiting: (count: number, label: string) =>
      `${count} ${pluralFr(count,'action attend', 'actions attendent')} dans ${label}`,
    note: (label: string) => `Le résultat est envoyé dans ${label}, comme si tu avais coché son sondage.`,
  },
  choice: {
    send: 'Répondre',
    elsewhere: (channel: string) => `Demandé aussi dans ${channel} : la réponse arrive là-bas.`,
    answered: (answers: string) => `Ta réponse : ${answers}`,
  },
  result: 'Résultat',
  link: {
    leads: 'Ce lien mène à',
    elsewhere: 'Ce lien mène ailleurs',
    check: 'Vérifie avant de l’ouvrir.',
    open: 'Ouvrir quand même',
    cancel: 'Annuler',
    reasons: {
      scheme: 'Ce n’est pas un lien web ordinaire.',
      userinfo: 'L’adresse cache un autre nom avant « @ ».',
      ip: 'Il mène à une adresse en chiffres, pas à un nom de site.',
      homograph: 'Le nom du site contient des caractères qui imitent d’autres lettres.',
      shortener: 'C’est un lien raccourci : sa vraie destination n’apparaît qu’à l’ouverture.',
      mismatch: 'Son texte affiche un autre site que celui où il mène.',
      unfamiliar: 'L’assistant l’a écrit après avoir lu des contenus d’autres personnes, et tu n’as jamais ouvert ce site ici.',
      deeplink: 'Il déclenche une action dans Lineup, et l’assistant l’a écrit après avoir lu des contenus d’autres personnes.',
    },
  },
  file: (name: string, size: string) => `${name}, ${size}`,
  sizes: { kb: 'Ko', mb: 'Mo' },
  offline: 'Hors ligne : la discussion reprend dès le retour du réseau.',
  polling: 'Connexion en direct indisponible : actualisation toutes les quelques secondes.',
  loadFailed: 'La discussion n’a pas pu être chargée.',
  retry: 'Réessayer',
};

const en: typeof fr = {
  get title() {
    return `Chat with ${assistantName()}`;
  },
  place: 'Chat',
  empty: {
    get title() {
      return `Write to ${assistantName()}`;
    },
    body: 'A question, a photo, a voice message. Anything that would act is offered to you here first, and only goes ahead once you agree.',
  },
  older: 'Earlier messages',
  loadingOlder: 'Loading…',
  newMessages: 'New messages',
  you: 'You',
  get assistant() {
    return assistantName();
  },
  profile: {
    get title() {
      return `${assistantPossessive()} profile`;
    },
    waits: 'something is waiting for you',
    back: 'Chat',
    rows: {
      get portrait() {
        return `What ${assistantName()} knows about you`;
      },
      get dreams() {
        return `${assistantPossessive()} nights`;
      },
      followUps: 'Follow-ups',
      get sentinel() {
        return `What ${assistantName()} watches`;
      },
      get approvals() {
        return `What ${assistantName()} does on its own`;
      },
    },
    portraitWaiting: (n: number) => countedEn(n, 'line to confirm', 'lines to confirm'),
    portraitFacts: (n: number) => countedEn(n, 'fact remembered', 'facts remembered'),
    portraitNone: 'Nothing remembered yet',
    dreamsDream: 'A dream last night',
    dreamsIdea: 'An idea this morning',
    dreamsFacts: (n: number) => countedEn(n, 'thing learned last night', 'things learned last night'),
    dreamsNone: 'Nothing new',
    followUpsAsked: (n: number) => countedEn(n, 'follow-up to decide', 'follow-ups to decide'),
    followUpsOpen: (n: number) => countedEn(n, 'email tracked', 'emails tracked'),
    followUpsNone: 'No email tracked',
    sentinelNew: (n: number) => countedEn(n, 'new device', 'new devices'),
    sentinelRules: (n: number) => countedEn(n, 'active rule', 'active rules'),
    sentinelNone: 'No active rule',
    approvalsGrants: (n: number) => countedEn(n, 'approval', 'approvals'),
    approvalsNone: 'No approvals yet',
    approvalsOff: 'Off',
  },
  working: {
    get label() {
      return `${assistantName()} is working`;
    },
    stop: 'Stop',
    stopHint: 'Esc',
    queued: 'Waiting',
  },
  steps: (count: number) => `${count} ${pluralEn(count, 'step', 'steps')}`,
  composer: {
    get placeholder() {
      return `Message ${assistantName()}`;
    },
    label: 'Message',
    send: 'Send',
    attach: 'Attach a file',
    photo: 'Take a photo',
    remove: (name: string) => `Remove ${name}`,
    hint: 'Enter to send, Shift + Enter for a new line',
    tooMany: 'Four files at most per message.',
    tooBig: (name: string) => `${name} is over 10 MB.`,
    tooMuch: 'The files are over 15 MB together.',
    dropHere: 'Drop the files to attach them',
    failed: 'The message didn’t go out. Try again.',
    reply: 'Reply',
    replyingTo: (who: string) => `Replying to ${who}`,
    cancelReply: 'Cancel the reply',
    quotedOther: 'File or card',
  },
  voice: {
    record: 'Voice message',
    recordHint: 'Tap to record, or hold and release to send',
    recording: 'Recording',
    send: 'Send the voice message',
    cancel: 'Cancel the recording',
    unavailable: 'Voice messages need transcription on the hub (WHISPER_MODEL).',
    unsupported: 'This browser can’t record from the microphone.',
    denied: 'The microphone is blocked: allow it in the site settings, then try again.',
    noDevice: 'No microphone found.',
    failed: 'The recording failed.',
    transcribing: 'Transcribing…',
    transcript: 'Transcript',
    play: 'Play',
    pause: 'Pause',
    tooShort: 'Too short: hold a little longer.',
  },
  card: {
    title: (count: number) =>
      count === 0
        ? 'Proposed actions'
        : `${count} ${pluralEn(count, 'action waits', 'actions wait')} for your approval`,
    others:
      'These actions come from a request that read content written by others (an email, a page, a file). Check each line before you accept.',
    hostile:
      'The content read held instructions meant for an assistant. These actions may come from its author, not from you: check each line, nothing is ticked for you.',
    plan: 'Multi-step plan',
    approveSelected: (count: number) => (count > 0 ? `Accept selected (${count})` : 'Accept selected'),
    approveAll: 'Accept all',
    confirmAll: 'Confirm: accept all',
    decline: 'Decline selected',
    shortcut: 'Ctrl Enter accepts the selection',
    status: {
      pending: 'Waiting',
      running: 'Running',
      done: 'Done',
      failed: 'Failed',
      declined: 'Declined',
      expired: 'Expired',
    },
    changed: 'These actions have changed since: here is the updated list, choose again.',
    busy: (name: string) => `${name} is still working in this chat: try again in a moment.`,
    done: (count: number) => `${count} ${pluralEn(count, 'action done', 'actions done')}`,
    declined: (count: number) => `${count} ${pluralEn(count, 'action declined', 'actions declined')}`,
    expires: (when: string) => `Expires ${when}`,
  },
  email: {
    label: (subject: string) => `Email to send: ${subject}`,
    title: 'Email to send',
    account: (name: string) => `${name} mailbox`,
    from: 'From',
    to: 'To',
    cc: 'Cc',
    bcc: 'Bcc',
    recipients: (n: number) => countedEn(n, 'recipient', 'recipients'),
    subject: 'Subject',
    noSubject: '(no subject)',
    noText: '(no text)',
    attachments: 'Attachments',
    more: 'Show more',
    less: 'Show less',
    send: 'Send',
    dontSend: 'Don’t send',
    oneTap: 'This email only goes with its own Send button, never with the other actions.',
    unshown: 'This email can’t be shown whole here, so it can’t be sent from here. Send it from your mail app, or decline it.',
    unfoldFirst: 'Show the whole email before sending it: it comes from content written by others.',
    sending: 'Send requested…',
    countdown: (seconds: number) => `Sending in ${seconds} s`,
    cancel: 'Cancel sending',
    cancelling: 'Cancelling…',
    leaving: 'Sending…',
    cancelled: 'Cancelled: nothing was sent.',
    tooLate: 'Already sent',
    gone: 'This send is no longer waiting.',
  },
  other: {
    title: 'Elsewhere',
    waiting: (count: number, label: string) =>
      `${count} ${pluralEn(count, 'action waits', 'actions wait')} in ${label}`,
    note: (label: string) => `The result is sent to ${label}, as if you had ticked its poll.`,
  },
  choice: {
    send: 'Reply',
    answered: (answers: string) => `Your answer: ${answers}`,
    elsewhere: (channel: string) => `Also asked in ${channel}: the reply comes there.`,
  },
  result: 'Result',
  link: {
    leads: 'This link leads to',
    elsewhere: 'This link leads elsewhere',
    check: 'Check before you open it.',
    open: 'Open anyway',
    cancel: 'Cancel',
    reasons: {
      scheme: 'It isn’t an ordinary web link.',
      userinfo: 'The address hides another name before “@”.',
      ip: 'It leads to an address in digits, not to a site name.',
      homograph: 'The site name has characters that imitate other letters.',
      shortener: 'It’s a shortened link: its real destination only shows once opened.',
      mismatch: 'Its text shows a different site from the one it leads to.',
      unfamiliar: 'The assistant wrote it after reading other people’s content, and you have never opened this site here.',
      deeplink: 'It triggers an action in Lineup, and the assistant wrote it after reading other people’s content.',
    },
  },
  file: (name: string, size: string) => `${name}, ${size}`,
  sizes: { kb: 'KB', mb: 'MB' },
  offline: 'Offline: the chat resumes as soon as the network is back.',
  polling: 'Live connection unavailable: refreshing every few seconds.',
  loadFailed: 'The chat couldn’t be loaded.',
  retry: 'Try again',
};

const es: typeof fr = {
  get title() {
    return `Chat con ${assistantName()}`;
  },
  place: 'Chat',
  empty: {
    get title() {
      return `Escribe a ${assistantName()}`;
    },
    body: 'Una pregunta, una foto, un mensaje de voz. Lo que vaya a actuar se te propone aquí primero, y solo sigue adelante con tu aprobación.',
  },
  older: 'Mensajes anteriores',
  loadingOlder: 'Cargando…',
  newMessages: 'Mensajes nuevos',
  you: 'Tú',
  get assistant() {
    return assistantName();
  },
  profile: {
    get title() {
      return `Ficha de ${assistantName()}`;
    },
    waits: 'algo te está esperando',
    back: 'Chat',
    rows: {
      get portrait() {
        return `Lo que ${assistantName()} sabe de ti`;
      },
      get dreams() {
        return `Las noches de ${assistantName()}`;
      },
      followUps: 'Seguimientos',
      get sentinel() {
        return `Lo que ${assistantName()} vigila`;
      },
      get approvals() {
        return `Lo que ${assistantName()} hace por su cuenta`;
      },
    },
    portraitWaiting: (n: number) => countedEs(n, 'línea por validar', 'líneas por validar'),
    portraitFacts: (n: number) => countedEs(n, 'dato recordado', 'datos recordados'),
    portraitNone: 'Aún no ha recordado nada',
    dreamsDream: 'Un sueño anoche',
    dreamsIdea: 'Una idea esta mañana',
    dreamsFacts: (n: number) => countedEs(n, 'cosa aprendida anoche', 'cosas aprendidas anoche'),
    dreamsNone: 'Nada nuevo',
    followUpsAsked: (n: number) => countedEs(n, 'seguimiento por decidir', 'seguimientos por decidir'),
    followUpsOpen: (n: number) => countedEs(n, 'correo en seguimiento', 'correos en seguimiento'),
    followUpsNone: 'Ningún correo en seguimiento',
    sentinelNew: (n: number) => countedEs(n, 'dispositivo nuevo', 'dispositivos nuevos'),
    sentinelRules: (n: number) => countedEs(n, 'regla activa', 'reglas activas'),
    sentinelNone: 'Ninguna regla activa',
    approvalsGrants: (n: number) => countedEs(n, 'autorización', 'autorizaciones'),
    approvalsNone: 'Aún no hay autorizaciones',
    approvalsOff: 'Desactivado',
  },
  working: {
    get label() {
      return `${assistantName()} está trabajando`;
    },
    stop: 'Detener',
    stopHint: 'Esc',
    queued: 'En espera',
  },
  steps: (count: number) => `${count} ${pluralEs(count, 'paso', 'pasos')}`,
  composer: {
    get placeholder() {
      return `Escribe a ${assistantName()}`;
    },
    label: 'Mensaje',
    send: 'Enviar',
    attach: 'Adjuntar un archivo',
    photo: 'Hacer una foto',
    remove: (name: string) => `Quitar ${name}`,
    hint: 'Intro para enviar, Mayús + Intro para una nueva línea',
    tooMany: 'Cuatro archivos como máximo por mensaje.',
    tooBig: (name: string) => `${name} supera los 10 MB.`,
    tooMuch: 'Los archivos superan los 15 MB en total.',
    dropHere: 'Suelta los archivos para adjuntarlos',
    failed: 'El mensaje no se ha enviado. Vuelve a intentarlo.',
    reply: 'Responder',
    replyingTo: (who: string) => `Respondiendo a ${who}`,
    cancelReply: 'Cancelar la respuesta',
    quotedOther: 'Archivo o tarjeta',
  },
  voice: {
    record: 'Mensaje de voz',
    recordHint: 'Toca para grabar, o mantén pulsado y suelta para enviar',
    recording: 'Grabando',
    send: 'Enviar el mensaje de voz',
    cancel: 'Cancelar la grabación',
    unavailable: 'Los mensajes de voz necesitan la transcripción en el hub (WHISPER_MODEL).',
    unsupported: 'Este navegador no puede grabar desde el micrófono.',
    denied: 'El micrófono está bloqueado: permítelo en los ajustes del sitio y vuelve a intentarlo.',
    noDevice: 'No se ha encontrado ningún micrófono.',
    failed: 'La grabación ha fallado.',
    transcribing: 'Transcribiendo…',
    transcript: 'Transcripción',
    play: 'Reproducir',
    pause: 'Pausa',
    tooShort: 'Demasiado corto: mantén pulsado un poco más.',
  },
  card: {
    title: (count: number) =>
      count === 0
        ? 'Acciones propuestas'
        : `${count} ${pluralEs(count, 'acción espera', 'acciones esperan')} tu aprobación`,
    others:
      'Estas acciones vienen de una petición que leyó contenido escrito por otros (un correo, una página, un archivo). Revisa cada línea antes de aceptar.',
    hostile:
      'El contenido leído contenía instrucciones dirigidas a un asistente. Estas acciones pueden venir de su autor, no de ti: revisa cada línea, nada viene marcado por defecto.',
    plan: 'Plan de varios pasos',
    approveSelected: (count: number) => (count > 0 ? `Aceptar selección (${count})` : 'Aceptar selección'),
    approveAll: 'Aceptar todo',
    confirmAll: 'Confirmar: aceptar todo',
    decline: 'Rechazar selección',
    shortcut: 'Ctrl Intro acepta la selección',
    status: {
      pending: 'En espera',
      running: 'En curso',
      done: 'Hecha',
      failed: 'Fallida',
      declined: 'Rechazada',
      expired: 'Caducada',
    },
    changed: 'Estas acciones han cambiado: aquí tienes la lista actualizada, vuelve a elegir.',
    busy: (name: string) => `${name} sigue trabajando en este chat: vuelve a intentarlo en un momento.`,
    done: (count: number) => `${count} ${pluralEs(count, 'acción hecha', 'acciones hechas')}`,
    declined: (count: number) => `${count} ${pluralEs(count, 'acción rechazada', 'acciones rechazadas')}`,
    expires: (when: string) => `Caduca ${when}`,
  },
  email: {
    label: (subject: string) => `Correo por enviar: ${subject}`,
    title: 'Correo por enviar',
    account: (name: string) => `Buzón ${name}`,
    from: 'De',
    to: 'Para',
    cc: 'Cc',
    bcc: 'Cco',
    recipients: (n: number) => countedEs(n, 'destinatario', 'destinatarios'),
    subject: 'Asunto',
    noSubject: '(sin asunto)',
    noText: '(sin texto)',
    attachments: 'Adjuntos',
    more: 'Mostrar más',
    less: 'Mostrar menos',
    send: 'Enviar',
    dontSend: 'No enviar',
    oneTap: 'Este correo solo sale con su propio botón Enviar, nunca con las demás acciones.',
    unshown: 'Este correo no se puede mostrar entero aquí, así que no se puede enviar desde aquí. Envíalo desde tu app de correo o recházalo.',
    unfoldFirst: 'Muestra todo el correo antes de enviarlo: viene de un contenido escrito por otros.',
    sending: 'Envío solicitado…',
    countdown: (seconds: number) => `Se envía en ${seconds} s`,
    cancel: 'Cancelar el envío',
    cancelling: 'Cancelando…',
    leaving: 'Enviando…',
    cancelled: 'Cancelado: no se ha enviado nada.',
    tooLate: 'Ya enviado',
    gone: 'Este envío ya no está en espera.',
  },
  other: {
    title: 'En otro sitio',
    waiting: (count: number, label: string) =>
      `${count} ${pluralEs(count, 'acción espera', 'acciones esperan')} en ${label}`,
    note: (label: string) => `El resultado se envía a ${label}, como si hubieras marcado su encuesta.`,
  },
  choice: {
    send: 'Responder',
    answered: (answers: string) => `Tu respuesta: ${answers}`,
    elsewhere: (channel: string) => `También preguntado en ${channel}: la respuesta llega allí.`,
  },
  result: 'Resultado',
  link: {
    leads: 'Este enlace lleva a',
    elsewhere: 'Este enlace lleva a otro sitio',
    check: 'Compruébalo antes de abrirlo.',
    open: 'Abrir de todos modos',
    cancel: 'Cancelar',
    reasons: {
      scheme: 'No es un enlace web normal.',
      userinfo: 'La dirección esconde otro nombre antes de «@».',
      ip: 'Lleva a una dirección en cifras, no a un nombre de sitio.',
      homograph: 'El nombre del sitio contiene caracteres que imitan otras letras.',
      shortener: 'Es un enlace acortado: su destino real solo aparece al abrirlo.',
      mismatch: 'Su texto muestra un sitio distinto de aquel al que lleva.',
      unfamiliar: 'El asistente lo escribió después de leer contenidos de otras personas, y nunca has abierto este sitio aquí.',
      deeplink: 'Activa una acción en Lineup, y el asistente lo escribió después de leer contenidos de otras personas.',
    },
  },
  file: (name: string, size: string) => `${name}, ${size}`,
  sizes: { kb: 'KB', mb: 'MB' },
  offline: 'Sin conexión: el chat se reanuda en cuanto vuelva la red.',
  polling: 'Conexión en directo no disponible: se actualiza cada pocos segundos.',
  loadFailed: 'No se ha podido cargar el chat.',
  retry: 'Reintentar',
};

const zh: typeof fr = {
  get title() {
    return `与${assistantName()}聊天`;
  },
  place: '聊天',
  empty: {
    get title() {
      return `给${assistantName()}写点什么`;
    },
    body: '一个问题、一张照片、一条语音消息。凡是会执行的操作，都会先在这里交给你，等你同意后才会进行。',
  },
  older: '更早的消息',
  loadingOlder: '加载中…',
  newMessages: '新消息',
  you: '你',
  get assistant() {
    return assistantName();
  },
  profile: {
    get title() {
      return `${assistantName()}的资料卡`;
    },
    waits: '有事在等你',
    back: '聊天',
    rows: {
      get portrait() {
        return `${assistantName()}对你的了解`;
      },
      get dreams() {
        return `${assistantName()}的夜晚`;
      },
      followUps: '跟进',
      get sentinel() {
        return `${assistantName()}在留意的事`;
      },
      get approvals() {
        return `${assistantName()}自己会做的事`;
      },
    },
    portraitWaiting: (n: number) => `${n} 行待确认`,
    portraitFacts: (n: number) => `记住了 ${n} 条信息`,
    portraitNone: '暂未记住任何内容',
    dreamsDream: '昨晚做了一个梦',
    dreamsIdea: '今早有一个想法',
    dreamsFacts: (n: number) => `昨晚学到 ${n} 件事`,
    dreamsNone: '没有新内容',
    followUpsAsked: (n: number) => `${n} 个跟进待决定`,
    followUpsOpen: (n: number) => `${n} 封邮件跟进中`,
    followUpsNone: '没有跟进中的邮件',
    sentinelNew: (n: number) => `${n} 台新设备`,
    sentinelRules: (n: number) => `${n} 条规则生效中`,
    sentinelNone: '没有生效的规则',
    approvalsGrants: (n: number) => `${n} 项授权`,
    approvalsNone: '暂无授权',
    approvalsOff: '已关闭',
  },
  working: {
    get label() {
      return `${assistantName()}正在工作`;
    },
    stop: '停止',
    stopHint: 'Esc',
    queued: '等待中',
  },
  steps: (count: number) => `${count} 个步骤`,
  composer: {
    get placeholder() {
      return `给${assistantName()}发消息`;
    },
    label: '消息',
    send: '发送',
    attach: '添加文件',
    photo: '拍照',
    remove: (name: string) => `移除 ${name}`,
    hint: '按 Enter 发送，Shift + Enter 换行',
    tooMany: '每条消息最多 4 个文件。',
    tooBig: (name: string) => `${name} 超过 10 MB。`,
    tooMuch: '文件总大小超过 15 MB。',
    dropHere: '松开即可添加文件',
    failed: '消息没有发出去，再试一次。',
    reply: '回复',
    replyingTo: (who: string) => `回复 ${who}`,
    cancelReply: '取消回复',
    quotedOther: '文件或卡片',
  },
  voice: {
    record: '语音消息',
    recordHint: '点按开始录音，或按住后松开发送',
    recording: '录音中',
    send: '发送语音消息',
    cancel: '取消录音',
    unavailable: '语音消息需要 hub 支持转写（WHISPER_MODEL）。',
    unsupported: '此浏览器无法用麦克风录音。',
    denied: '麦克风被阻止：在网站设置中允许后再试一次。',
    noDevice: '没有找到麦克风。',
    failed: '录音失败。',
    transcribing: '正在转写…',
    transcript: '转写',
    play: '播放',
    pause: '暂停',
    tooShort: '太短了：多按住一会儿。',
  },
  card: {
    title: (count: number) => (count === 0 ? '建议的操作' : `${count} 个操作等你同意`),
    others: '这些操作来自一个读过他人所写内容（邮件、网页、文件）的请求。接受前逐行检查。',
    hostile: '读到的内容里有写给助手的指令。这些操作可能来自内容的作者，而不是你：逐行检查，默认不会勾选任何一项。',
    plan: '多步骤计划',
    approveSelected: (count: number) => (count > 0 ? `接受所选（${count}）` : '接受所选'),
    approveAll: '全部接受',
    confirmAll: '确认：全部接受',
    decline: '拒绝所选',
    shortcut: 'Ctrl Enter 接受所选',
    status: {
      pending: '等待中',
      running: '进行中',
      done: '已完成',
      failed: '失败',
      declined: '已拒绝',
      expired: '已过期',
    },
    changed: '这些操作已有变化：这是最新列表，请重新选择。',
    busy: (name: string) => `${name}还在这个聊天里工作：稍后再试。`,
    done: (count: number) => `已完成 ${count} 个操作`,
    declined: (count: number) => `已拒绝 ${count} 个操作`,
    expires: (when: string) => `${when}过期`,
  },
  email: {
    label: (subject: string) => `待发送的邮件：${subject}`,
    title: '待发送的邮件',
    account: (name: string) => `${name} 邮箱`,
    from: '发件人',
    to: '收件人',
    cc: '抄送',
    bcc: '密送',
    recipients: (n: number) => `${n} 位收件人`,
    subject: '主题',
    noSubject: '（无主题）',
    noText: '（无正文）',
    attachments: '附件',
    more: '显示更多',
    less: '收起',
    send: '发送',
    dontSend: '不发送',
    oneTap: '这封邮件只能用它自己的“发送”按钮发出，绝不会和其他操作一起发送。',
    unshown: '这封邮件无法在这里完整显示，所以不能从这里发送。请从你的邮件应用发送，或拒绝它。',
    unfoldFirst: '发送前请先显示整封邮件：它来自别人写的内容。',
    sending: '已请求发送…',
    countdown: (seconds: number) => `${seconds} 秒后发送`,
    cancel: '取消发送',
    cancelling: '正在取消…',
    leaving: '正在发送…',
    cancelled: '已取消：没有发出任何内容。',
    tooLate: '已经发出',
    gone: '这次发送已不在等待中。',
  },
  other: {
    title: '其他地方',
    waiting: (count: number, label: string) => `${label} 中有 ${count} 个操作在等待`,
    note: (label: string) => `结果会发送到 ${label}，就像你勾选了它的投票一样。`,
  },
  choice: {
    send: '回复',
    answered: (answers: string) => `你的回答：${answers}`,
    elsewhere: (channel: string) => `也在 ${channel} 中提问：回复会在那里。`,
  },
  result: '结果',
  link: {
    leads: '此链接指向',
    elsewhere: '此链接指向别处',
    check: '打开前先确认一下。',
    open: '仍然打开',
    cancel: '取消',
    reasons: {
      scheme: '这不是普通的网页链接。',
      userinfo: '地址在“@”前藏了另一个名称。',
      ip: '它指向一串数字地址，而不是网站名称。',
      homograph: '网站名称里有模仿其他字母的字符。',
      shortener: '这是短链接：只有打开后才能看到真正的目的地。',
      mismatch: '它显示的网站与实际指向的网站不同。',
      unfamiliar: '助手是在读了他人的内容之后写下它的，而你从未在这里打开过这个网站。',
      deeplink: '它会在 Lineup 中触发操作，而且是助手读了他人的内容之后写的。',
    },
  },
  file: (name: string, size: string) => `${name}，${size}`,
  sizes: { kb: 'KB', mb: 'MB' },
  offline: '离线：网络恢复后聊天会继续。',
  polling: '实时连接不可用：每隔几秒刷新一次。',
  loadFailed: '无法加载聊天。',
  retry: '重试',
};

export const chatCopy = localized({ fr, en, es, zh });
