/** The words of Réglages, in French, English, Spanish and Chinese (`shared/i18n.ts`). */

import { assistantName, thatAssistant } from '../../shared/assistant';
import { localized, pluralEn, pluralEs, pluralFr } from '../../shared/i18n';

const fr = {
  title: 'Réglages',
  thisDevice: 'Cet appareil',
  machine: (machine: string) => `Ordinateur : ${machine}`,
  noMachine: 'Ordinateur : aucun',
  version: (version: string) => `Version web ${version}`,
  signOut: 'Déconnecter',
  signingOut: 'Déconnexion…',
  signOutConfirm: 'Déconnecter ce navigateur ? Le serveur oublie cet appareil : il faudra un nouveau code pour l’appairer à nouveau.',
  signOutFooter: 'Efface la clé de ce navigateur et ce qu’il garde des données. Les autres appareils restent appairés.',
  rest: 'Les autres réglages arrivent bientôt.',
  language: 'Langue',
  languageHub: (name: string) => `Celle du hub (${name})`,
  languageBrowser: (name: string) => `Celle du navigateur (${name})`,
  languageFooter: 'Gardée sur cet appareil seulement.',

  assistant: {
    get title() {
      return assistantName();
    },
    back: 'Réglages',
    followUps: 'Relances',
    get followUpsFooter() {
      return `Les mails ${thatAssistant()} surveille après un brouillon : sans réponse au bout de quelques jours, une relance t’est proposée.`;
    },
    sentinel: 'Sentinelle',
    get sentinelFooter() {
      return `Ce ${thatAssistant()} surveille à la maison : un nouvel appareil sur le Wi-Fi, un mouvement pendant ton absence, les batteries.`;
    },
    approvals: 'Autorisations',
    get approvalsFooter() {
      return `Ce ${thatAssistant()} fait sans te demander, et ce qui est compté avant de te le proposer.`;
    },
    mailSend: 'Envoi des e-mails',
    get mailSendFooter() {
      return `Les boîtes depuis lesquelles ${assistantName()} peut envoyer un brouillon, après ton appui sur cet e-mail.`;
    },
    loading: 'Chargement…',
    actions: (name: string) => `Actions pour « ${name} »`,
    error: {
      closed: 'Cette relance est terminée : il n’y a plus rien à attendre.',
      tooMany: '50 autorisations au plus : retires-en une d’abord.',
      storage: 'Le hub n’a pas pu garder le changement. Réessaie.',
      invalid: 'Le hub a refusé cette valeur.',
    },
  },

  followUps: {
    off: 'Les relances ne sont pas en place sur le hub.',
    enabled: 'Relancer les mails sans réponse',
    defaultDays: 'Attente par défaut',
    days: (n: number) => `${n} ${pluralFr(n, 'jour', 'jours')}`,
    get footer() {
      return `${assistantName()} regarde tes mails envoyés de 8 h à 21 h, et te demande dans le chat s’il faut relancer quand personne n’a répondu.`;
    },
    get footerOff() {
      return `Coupé, ${assistantName()} ne lit aucune boîte et ne demande rien. Les relances sont gardées et reprennent quand tu rallumes.`;
    },
    empty: 'Aucune relance en cours.',
    open: 'En cours',
    closed: 'Terminées',
    closedFooter: 'Une relance terminée depuis plus de 60 jours est oubliée.',
    move: 'Changer le jour',
    moveDay: 'Me demander le',
    moveWait: 'Attendre (jours)',
    get moveFooter() {
      return `${assistantName()} te demande ce jour-là s’il faut relancer, si personne n’a répondu d’ici là.`;
    },
    get moveFooterUnsent() {
      return `Le mail n’est pas encore parti : ${assistantName()} attendra ces jours-là après son envoi.`;
    },
    save: 'Enregistrer',
    drop: 'Laisser tomber',
    dropTitle: (who: string) => `Laisser tomber la relance de « ${who} » ?`,
    get dropMessage() {
      return `${assistantName()} ne te demandera plus rien pour ce mail.`;
    },
    moved: 'Jour changé',
    dropped: 'Relance laissée tomber',
    status: {
      waiting_send: (days: number) => `Attend que le mail parte, puis ${days} ${pluralFr(days, 'jour', 'jours')} sans réponse`,
      waiting_reply: (day: string) => `Attend une réponse · ${assistantName()} te demande le ${day}`,
      get asked() {
        return `Sans réponse : ${assistantName()} t’a demandé s’il faut relancer`;
      },
      answered: 'Répondu',
      get drafted() {
        return `Relance écrite par ${assistantName()}`;
      },
      dropped: 'Laissée tomber',
      unknown: 'État inconnu',
    },
  },

  sentinel: {
    off: 'La sentinelle est coupée sur le hub, ou il n’a ni routeur, ni Netatmo, ni Nuki.',
    rules: 'Règles',
    ruleFailed: 'La dernière vérification a échoué.',
    checked: (ago: string) => `Vérifié ${ago}`,
    missing: {
      router: 'Indisponible : aucun routeur n’est configuré sur le hub. Allumée, la règle tourne dès qu’il l’est.',
      netatmo: 'Indisponible : les caméras Netatmo ne sont pas configurées sur le hub. Allumée, la règle tourne dès qu’elles le sont.',
      presence: 'Indisponible : il faut le contrôle de départ allumé, avec ton téléphone suivi sur le Wi-Fi. Seul lui voit quand tu rentres.',
      nuki_or_netatmo: 'Indisponible : ni serrure Nuki ni Netatmo configurée sur le hub.',
      unknown: 'Indisponible : il manque un appareil sur le hub.',
    },
    away: 'Tu es absent, d’après le contrôle de départ.',
    home: 'Tu es à la maison, d’après le contrôle de départ.',
    awayUnknown: 'Le contrôle de départ ne sait pas si tu es là.',
    alerts: 'Dernières alertes',
    alertsEmpty: 'Aucune alerte récente.',
    devices: 'Appareils sur le réseau',
    devicesEmpty: 'La box n’a encore montré aucun appareil.',
    devicesFooter: '« Je le connais » le range parmi les connus, « Inconnu » le garde à l’œil. Pour le bloquer, passe par l’administration de ta box.',
    status: { known: 'connu', new: 'nouveau', flagged: 'inconnu' },
    connection: { wifi: 'Wi-Fi', guest_wifi: 'Wi-Fi invités', ethernet: 'Ethernet' },
    seen: (ago: string) => `vu ${ago}`,
    markKnown: 'Je le connais',
    markFlagged: 'Inconnu',
    rename: 'Renommer',
    renameField: 'Ton nom pour cet appareil',
    renameMessage: (name: string) => `La box l’appelle « ${name} ». Laisse vide pour reprendre ce nom.`,
    forget: 'Oublier',
    forgetTitle: (name: string) => `Oublier « ${name} » ?`,
    get forgetMessage() {
      return `S’il revient sur le Wi-Fi, ${assistantName()} te le signale comme un nouvel appareil.`;
    },
    forgotten: 'Appareil oublié',
  },

  features: {
    title: 'Fonctionnalités',
    linkFooter: 'Ce que l’app montre, sur tous tes appareils : repas, sport, rappels…',
    footer:
      'Coupée, une fonctionnalité disparaît de l’app sur tous tes appareils. Ses données restent sur le hub et reviennent quand tu la rallumes.',
    off: 'Ce hub ne permet pas encore de choisir ses fonctionnalités.',
    intro: 'Tout ce que Lineup sait faire, rangé comme à l’installation, et où en est chaque chose.',
    state: { on: 'Activé', off: 'Désactivé', connect: 'À connecter', device: 'Sur chaque téléphone' },
    other: 'Autres',
    search: 'Chercher une fonctionnalité',
    clearSearch: 'Effacer la recherche',
    noMatch: (query: string) => `Aucune fonctionnalité ne correspond à « ${query} ».`,
    matches: (n: number) => `${n} ${pluralFr(n, 'résultat', 'résultats')}`,
    groupCount: (total: number, on: number) =>
      `${total} ${pluralFr(total, 'fonction', 'fonctions')}, ${on} ${pluralFr(on, 'activée', 'activées')}`,
    toConnect: (n: number) => `${n} ${pluralFr(n, 'chose', 'choses')} à connecter`,
    toConnectFooter: 'Configure-les ici, dans leur groupe ci-dessous, ou relance l’assistant de configuration sur le serveur.',
    guide: 'Guide',
    guideFor: (label: string) => `Guide : ${label}`,
    perDevice: 'Se règle dans l’app Lineup de chaque téléphone, dans Réglages › Notifications.',
    serverOnly: 'Se change dans les réglages du serveur.',
    serverFallback: 'Elle se met en place sur le serveur, avec l’assistant de configuration.',
    restartOn: 'Allumée : elle apparaîtra au prochain démarrage du serveur.',
    get restartAssistant() {
      return `Allumée ici ; ${assistantName()} s’en servira au prochain démarrage du serveur.`;
    },
    get restartOff() {
      return `Masquée ; ${assistantName()} s’en sert jusqu’au prochain démarrage du serveur.`;
    },
    turnedOn: (label: string) => `« ${label} » allumée`,
    turnedOff: (label: string) => `« ${label} » coupée`,
    notSetUp: 'Il faut d’abord la mettre en place sur le serveur.',
    whatsappScan:
      'Sur ton téléphone : WhatsApp › Appareils connectés › Connecter un appareil, puis scanne ce code.',
    whatsappQr: 'Code QR qui lie WhatsApp',
    whatsappStarting: 'WhatsApp démarre sur le serveur…',
    get whatsappLinked() {
      return `WhatsApp est lié : ${assistantName()} t’écrit dans « Message à vous-même ».`;
    },
    whatsappFailed: 'WhatsApp ne répond pas sur le serveur. Réessaie dans un instant.',
    browserOpen: 'Ouvrir le navigateur',
    browserFooter: 'Un lien valable dix minutes, pour ce navigateur seulement.',
    browserFailed: 'Le navigateur à distance ne répond pas encore. Réessaie dans un instant.',
    fill: {
      action: 'Remplir depuis mes mots de passe',
      title: 'Remplir depuis mes mots de passe',
      signingIn: (site: string) => `Tu te connectes à ${site}`,
      address: (origin: string) => `Page : ${origin}`,
      username: 'Identifiant',
      password: 'Mot de passe',
      footnote:
        'Ton navigateur propose les identifiants enregistrés pour l’adresse de Lineup ; une extension de gestionnaire de mots de passe (1Password, Bitwarden…) te laisse chercher ceux du site. Tapés une seule fois dans la page, jamais gardés.',
      send: 'Remplir',
      sending: 'Remplissage…',
      vault: (name: string) => `Remplir depuis ${name}`,
      filled: 'Rempli dans la page du navigateur.',
      empty: 'Saisis ou choisis un identifiant ou un mot de passe.',
      tapField: 'Aucun champ de connexion sur la page du navigateur à distance : ouvre d’abord la page de connexion du site.',
      chatFootnote: 'L’e-mail, puis le mot de passe sur l’écran suivant si le site le demande là, puis le formulaire est envoyé : tu restes dans la discussion.',
      chatDone: (site: string) => `C’est fait : ma connexion sur ${site} est remplie et envoyée.`,
      chatEmailOnly: (site: string) => `Seul mon e-mail est passé sur ${site} : l’écran du mot de passe n’est pas venu.`,
      originChanged: 'La page a changé de site depuis l’ouverture : rien n’a été tapé. Rouvre ce panneau.',
      inFrame: 'Ce champ est dans un cadre de la page : rien n’a été tapé.',
      insecure: 'Cette page n’est pas sécurisée (pas de https) : aucune connexion n’y est remplie.',
      untrusted: 'Remplir une connexion depuis ce navigateur demande sa clé d’accès, ou l’app Apple.',
      noLogin: 'Le coffre n’a aucun identifiant pour ce site.',
      severalLogins: 'Le coffre a plusieurs identifiants pour ce site : gardes-en un seul.',
      failed: 'Le remplissage n’a pas marché. Réessaie dans un instant.',
      checking: 'Je regarde si le site demande un code…',
      codeTitle: 'Saisir le code',
      codeLabel: 'Code',
      codeHelp: 'Le site demande un code (SMS, application ou e-mail). Tapé une seule fois dans la page, jamais gardé.',
      codeSend: 'Envoyer le code',
      codeStill: 'Le site demande encore un code : vérifie-le et réessaie.',
      codeMissing: 'Plus de champ de code sur la page : rien n’a été tapé.',
      chatWaitingCode: (site: string) => `Ma connexion sur ${site} est remplie, et le site attend un code.`,
    },
    configure: {
      action: 'Configurer',
      actionFor: (label: string) => `Configurer ${label}`,
      needs: 'Ce qu’il faut',
      save: 'Enregistrer',
      saving: 'Enregistrement…',
      saved: (label: string) => `« ${label} » enregistrée`,
      savedRestart: (label: string) => `« ${label} » enregistrée : elle s’applique au prochain démarrage du serveur.`,
      secretSet: '•••• enregistrée',
      replace: 'Remplacer',
      remove: 'Retirer',
      keep: 'Garder l’actuelle',
      removed: 'Sera retirée à l’enregistrement.',
      undo: 'Annuler',
      secretPlaceholder: 'Colle-la ici',
      fromServer: 'Réglée sur le serveur',
      optional: 'facultatif',
      required: 'Ce champ est nécessaire.',
      range: (min: number, max: number) => `Un nombre de ${min} à ${max}.`,
      number: 'Un nombre entier.',
      add: 'Ajouter',
      addItem: 'Ajouter un élément',
      removeItem: (label: string) => `Retirer ${label}`,
      empty: 'Aucun pour l’instant.',
      openAccounts: 'Ouvrir Comptes',
      signedIn: 'Une boîte mail en écriture est là.',
      test: 'Tester la connexion',
      testing: 'Test…',
      unsupported: 'Ce réglage se change sur le serveur.',
      failed: 'Le serveur n’a pas pu charger ces réglages.',
    },
    connectors: {
      signIn: 'Se connecter à un service',
      signInFooter: 'Pour un service qui se connecte dans le navigateur (Qonto) : le serveur garde la connexion, jamais l’app.',
      name: 'Nom court',
      label: 'Affiché comme',
      url: 'Adresse du serveur MCP',
      scope: 'Scopes',
      scopeHelp: 'Vide : ceux que le service demande.',
      clientId: 'Identifiant client',
      clientIdHelp: 'Seulement si le service t’en a donné un.',
      writes: 'Modifications',
      readOnly: 'Lecture seule',
      onMyYes: 'Sur mon accord',
      start: 'Ouvrir la page de connexion',
      starting: 'Ouverture…',
      openPage: 'Ouvrir la page de connexion',
      waiting: 'Termine la connexion dans l’onglet ouvert, puis reviens ici.',
      blocked: 'Le navigateur a bloqué le nouvel onglet : ouvre la page avec ce lien.',
      connectedAs: (account: string) => `Connecté en tant que ${account}`,
      connectedOn: (day: string) => `Connecté le ${day}`,
      connected: 'Connecté',
      justConnected: (name: string, account: string | null) =>
        account ? `${name} est connecté en tant que ${account}.` : `${name} est connecté.`,
      disconnect: 'Déconnecter',
      disconnectFor: (name: string) => `Déconnecter ${name}`,
      disconnectTitle: (name: string) => `Déconnecter ${name} ?`,
      disconnectMessage: 'Le serveur retire ce connecteur et révoque sa connexion là où le service le permet.',
      revoked: (name: string) => `${name} est déconnecté, et sa connexion révoquée.`,
      notRevoked: (name: string) => `${name} est déconnecté. Retire aussi l’accès sur la page du service.`,
    },
    callback: {
      title: 'Connexion à un service',
      working: 'Le serveur termine la connexion…',
      connected: (name: string, account: string | null) =>
        account ? `${name} est connecté en tant que ${account}.` : `${name} est connecté.`,
      restart: 'Il servira à l’assistant après le prochain démarrage du serveur.',
      declined: 'La connexion a été refusée sur la page du service.',
      missing: 'Cette page ne porte aucune réponse du service.',
      failed: 'Le serveur n’a pas pu terminer la connexion.',
      close: 'Tu peux fermer cet onglet.',
      back: 'Retour aux fonctionnalités',
    },
    trust: {
      action: 'Ordinateurs',
      actionFor: (label: string) => `Ordinateurs de ${label}`,
      title: 'Passations qui se lancent seules',
      intro: 'Seul chaque ordinateur peut l’autoriser, sur place. D’ici, tu peux seulement le demander : la demande apparaît sur cet ordinateur, avec la ligne à y lancer.',
      fingerprint: (signer: string, fingerprint: string) => `Clé du serveur (${signer}) : ${fingerprint}`,
      empty: 'Aucun ordinateur n’a encore publié sa clé.',
      status: {
        none: (computer: string) => `Pas autorisé sur ${computer}`,
        waiting: (computer: string) => `En attente d’autorisation sur ${computer}`,
        approved: (computer: string) => `Autorisé sur ${computer}`,
        refused: (computer: string) => `Refusé sur ${computer}`,
        withdrawn: (computer: string) => `Demande retirée pour ${computer}`,
        outdated: (computer: string) => `La clé du serveur a changé : redemande à ${computer}`,
      } as Record<string, (computer: string) => string>,
      unknown: (computer: string) => `État inconnu sur ${computer}`,
      ask: (computer: string) => `Demander à ${computer}`,
      asked: (computer: string) => `Demande envoyée à ${computer}.`,
      approveThere: (computer: string) =>
        `Autorise-la sur ${computer} : sa liste de passations montre cette demande à la prochaine session.`,
      openHandoff: (computer: string) => `Ouvre la passation sur ${computer}.`,
      approveOn: (computer: string) => `Pour autoriser, lance sur ${computer} :`,
      refuseOn: 'Pour refuser :',
      copy: 'Copier',
      copied: 'Copié.',
      copyFailed: 'Le presse-papiers n’est pas disponible.',
      withdraw: 'Retirer la demande',
      withdrawn: (computer: string) => `Demande à ${computer} retirée.`,
      noKey: 'Pas de clé publiée : lance handoff.sh key sur cet ordinateur.',
      failed: 'Le serveur n’a pas pu lire les ordinateurs.',
    },
    restart: {
      needed: 'Des changements attendent le redémarrage du serveur.',
      manual: 'Redémarre le serveur pour les appliquer.',
      action: 'Redémarrer',
      confirmTitle: 'Redémarrer le serveur ?',
      get confirmMessage() {
        return `${assistantName()} ne répond plus pendant une minute environ, puis reprend avec tes réglages.`;
      },
      started: 'Le serveur redémarre…',
      failed: 'Le serveur n’a pas pu redémarrer.',
    },
    serverAdd: {
      action: 'Ajouter au serveur',
      actionFor: (label: string) => `Ajouter au serveur : ${label}`,
      confirmTitle: 'Ajouter au serveur ?',
      confirm: 'Ajouter',
      progress: 'Sur le serveur',
      restarting: 'Le serveur redémarre…',
      done: (label: string) => `${label} : ajouté au serveur`,
      failed: 'Le serveur n’a pas pu l’ajouter.',
    },
  },

  confidential: {
    title: 'Travail confidentiel',
    footer:
      'Tout ce qui nomme l’un de ces sites, dépôts ou ordinateurs est classé Pro : il disparaît de l’espace Perso, des notifications sur ce téléphone et de ce que l’assistant te résume ailleurs.',
    hosts: {
      title: 'Sites',
      help: 'Le nom d’un site (par exemple intranet.exemple.fr) : ses sous-domaines comptent aussi.',
      placeholder: 'intranet.exemple.fr',
    },
    repos: {
      title: 'Dépôts',
      help: 'Un dépôt au format propriétaire/nom (par exemple acme/api).',
      placeholder: 'acme/api',
    },
    machines: {
      title: 'Ordinateurs',
      help: 'Le nom d’un ordinateur, tel que ce hub le voit (par exemple pc-travail).',
      placeholder: 'pc-travail',
    },
    empty: 'Aucun pour l’instant.',
    add: 'Ajouter',
    remove: (name: string) => `Retirer ${name}`,
    off: 'Ce hub ne permet pas encore de régler le travail confidentiel.',
    refused: 'Le hub a refusé ce nom : vérifie son format.',
  },

  mainChannels: {
    title: 'Discussion principale',
    get footer() {
      return `${assistantName()} t’écrit et te pose ses questions ici. La première réponse compte.`;
    },
    lastOne: 'Il en faut au moins une.',
    notConfigured: 'Pas configuré',
    off: 'Ce hub ne permet pas encore de choisir la discussion principale.',
    refused: 'Le hub a refusé ce choix : il faut au moins une discussion, parmi celles configurées.',
  },

  featureOff: {
    title: (label: string) => `« ${label} » est coupée sur ton hub`,
    titleUnknown: 'Cette fonctionnalité est coupée sur ton hub',
    switchable: 'Tu peux la rallumer : tout ce qu’elle gardait revient.',
    turnOn: 'Rallumer',
    turningOn: 'Allumage…',
    allFeatures: 'Voir les fonctionnalités',
  },

  updates: {
    title: 'Mises à jour',
    mode: 'Nouvelle version',
    modes: { ask: 'Demander à chaque fois', auto: 'Automatique', never: 'Jamais' } as Record<string, string>,
    get footer() {
      return `Une fois par jour, entre 9 h et 20 h, ${assistantName()} regarde si une nouvelle version est sortie. En automatique, il l’installe tout seul ; sinon il te la propose dans la discussion principale.`;
    },
    current: (version: string) => `Version du serveur : ${version}`,
    latest: (version: string) => `Nouvelle version : ${version}`,
    upToDate: 'Le serveur est à jour.',
    install: 'Installer',
    installing: 'Installation en cours…',
    installed: 'Installation demandée',
    byHand: 'Ce serveur se met à jour à la main.',
    status: {
      done: (version: string) => `Dernière mise à jour : ${version}, réussie.`,
      rolled_back: (version: string) => `La mise à jour vers la ${version} n’a pas marché : le serveur est revenu à la version d’avant.`,
      failed: (version: string) => `La mise à jour vers la ${version} n’a pas pu se faire. Rien n’a changé.`,
      broken: (version: string) => `La mise à jour vers la ${version} a échoué, et le retour en arrière aussi : le serveur a besoin d’un coup d’œil.`,
    } as Record<string, (version: string) => string>,
    off: 'Ce hub ne gère pas encore ses mises à jour.',
    refused: 'Cette version n’est plus celle à installer, ou une installation est déjà en cours.',
  },

  mailSend: {
    off: 'L’envoi d’e-mails n’est pas en place sur le hub.',
    get intro() {
      return `${assistantName()} n’envoie un e-mail qu’après ton appui sur Envoyer, sur cet e-mail précis. Chaque e-mail demande son propre appui ; rien ne part jamais tout seul.`;
    },
    mailboxes: 'Boîtes mail',
    noMailbox: 'Aucune boîte mail n’est configurée sur le hub.',
    limits: (perHour: number, undo: number) => `Au plus ${perHour} e-mails par heure · ${undo} s pour annuler après ton appui`,
    cannotSend: 'Cette boîte ne peut pas envoyer d’e-mails depuis le hub.',
    recent: 'Envois récents',
    recentEmpty: 'Aucun e-mail envoyé pour l’instant.',
    recentFooter: (days: number) => `Les envois des ${days} derniers jours.`,
    to: (who: string) => `À ${who}`,
    cc: (who: string) => `Cc ${who}`,
    attachments: (n: number) => `${n} ${pluralFr(n, 'pièce jointe', 'pièces jointes')}`,
    noSubject: '(sans objet)',
    status: { sent: 'Envoyé', failed: 'Échec', cancelled: 'Annulé', held: 'En attente d’envoi', unknown: 'État inconnu' },
    sentCopy: {
      saved: 'copie gardée dans Envoyés',
      by_provider: 'copie gardée par la messagerie',
      not_saved: 'aucune copie dans Envoyés',
    },
    draft: { in_trash: 'brouillon mis à la corbeille', kept: 'brouillon gardé' },
  },

  approvals: {
    off: 'Le hub ne garde pas d’autorisations.',
    enabled: 'Agir sans demander',
    threshold: 'Proposer après',
    thresholdValue: (n: number) => `${n} validations`,
    explainer:
      'Seulement des actions réversibles, dans tes propres comptes, et toujours sur la cible fixée par la règle : le même dossier, la même liste, le même fournisseur. Coupé, aucune ne s’applique, mais elles sont gardées.',
    grants: 'Actives',
    grantsEmpty: 'Aucune autorisation pour l’instant.',
    usesNone: 'Pas encore utilisée',
    uses: (n: number, last: string) => `Utilisée ${n} fois, la dernière ${last}`,
    revoke: 'Retirer',
    revokeTitle: 'Retirer cette autorisation ?',
    revokeMessage: (rule: string) => `« ${rule} » : ${assistantName()} te redemandera à chaque fois, et ne te proposera plus de le faire sans demander.`,
    revoked: 'Autorisation retirée',
    counting: 'En cours de décompte',
    count: (count: number, threshold: number) => `${count}/${threshold} validations`,
    asked: 'Question posée dans le chat',
    get countingFooter() {
      return `Au seuil, ${assistantName()} te demande dans le chat s’il peut le faire sans demander. Un refus remet le compte à zéro.`;
    },
    declined: 'Refusées',
    get declinedFooter() {
      return `Tu as dit non : ${assistantName()} ne repose plus la question. Tu peux quand même l’autoriser d’ici.`;
    },
    grant: 'Autoriser',
    grantTitle: 'Autoriser sans demander ?',
    grantMessage: (rule: string) => `${assistantName()} pourra ${rule} sans te demander, toujours sur cette même cible.`,
    granted: 'Autorisation donnée',
  },
};

const en: typeof fr = {
  title: 'Settings',
  thisDevice: 'This device',
  machine: (machine: string) => `Computer: ${machine}`,
  noMachine: 'Computer: none',
  version: (version: string) => `Web version ${version}`,
  signOut: 'Sign out',
  signingOut: 'Signing out…',
  signOutConfirm: 'Sign out this browser? The server forgets this device: you’ll need a new code to pair it again.',
  signOutFooter: 'Erases this browser’s key and the data it keeps. Your other devices stay paired.',
  rest: 'More settings are coming soon.',
  language: 'Language',
  languageHub: (name: string) => `Same as the hub (${name})`,
  languageBrowser: (name: string) => `Same as the browser (${name})`,
  languageFooter: 'Kept on this device only.',

  assistant: {
    get title() {
      return assistantName();
    },
    back: 'Settings',
    followUps: 'Follow-ups',
    get followUpsFooter() {
      return `The emails ${assistantName()} watches after a draft: with no reply after a few days, you’re offered a follow-up.`;
    },
    sentinel: 'Sentinel',
    get sentinelFooter() {
      return `What ${assistantName()} watches at home: a new device on the Wi-Fi, movement while you’re away, the batteries.`;
    },
    approvals: 'Approvals',
    get approvalsFooter() {
      return `What ${assistantName()} does without asking you, and what is counted before it’s offered to you.`;
    },
    mailSend: 'Sending emails',
    get mailSendFooter() {
      return `The mailboxes ${assistantName()} may send a draft from, after you tap Send on that email.`;
    },
    loading: 'Loading…',
    actions: (name: string) => `Actions for “${name}”`,
    error: {
      closed: 'This follow-up is over: there’s nothing left to wait for.',
      tooMany: '50 approvals at most: remove one first.',
      storage: 'The hub couldn’t keep the change. Try again.',
      invalid: 'The hub refused this value.',
    },
  },

  followUps: {
    off: 'Follow-ups aren’t set up on the hub.',
    enabled: 'Follow up unanswered emails',
    defaultDays: 'Default wait',
    days: (n: number) => `${n} ${pluralEn(n, 'day', 'days')}`,
    get footer() {
      return `${assistantName()} checks your sent emails from 8 am to 9 pm, and asks you in the chat whether to follow up when nobody has replied.`;
    },
    get footerOff() {
      return `Off, ${assistantName()} reads no mailbox and asks nothing. Follow-ups are kept and resume when you turn them back on.`;
    },
    empty: 'No follow-ups running.',
    open: 'Running',
    closed: 'Finished',
    closedFooter: 'A follow-up finished more than 60 days ago is forgotten.',
    move: 'Change the day',
    moveDay: 'Ask me on',
    moveWait: 'Wait (days)',
    get moveFooter() {
      return `${assistantName()} asks you that day whether to follow up, if nobody has replied by then.`;
    },
    get moveFooterUnsent() {
      return `The email hasn’t gone yet: ${assistantName()} will wait that many days after it’s sent.`;
    },
    save: 'Save',
    drop: 'Drop',
    dropTitle: (who: string) => `Drop the follow-up to “${who}”?`,
    get dropMessage() {
      return `${assistantName()} won’t ask you anything more about this email.`;
    },
    moved: 'Day changed',
    dropped: 'Follow-up dropped',
    status: {
      waiting_send: (days: number) => `Waiting for the email to go, then ${days} ${pluralEn(days, 'day', 'days')} without a reply`,
      waiting_reply: (day: string) => `Waiting for a reply · ${assistantName()} asks you on ${day}`,
      get asked() {
        return `No reply: ${assistantName()} asked you whether to follow up`;
      },
      answered: 'Replied',
      get drafted() {
        return `Follow-up written by ${assistantName()}`;
      },
      dropped: 'Dropped',
      unknown: 'Unknown state',
    },
  },

  sentinel: {
    off: 'The sentinel is off on the hub, or it has no router, Netatmo or Nuki.',
    rules: 'Rules',
    ruleFailed: 'The last check failed.',
    checked: (ago: string) => `Checked ${ago}`,
    missing: {
      router: 'Unavailable: no router is set up on the hub. Turned on, the rule runs as soon as one is.',
      netatmo: 'Unavailable: the Netatmo cameras aren’t set up on the hub. Turned on, the rule runs as soon as they are.',
      presence: 'Unavailable: it needs the departure check on, with your phone tracked on the Wi-Fi. Only that check sees when you come home.',
      nuki_or_netatmo: 'Unavailable: no Nuki lock or Netatmo set up on the hub.',
      unknown: 'Unavailable: a device is missing on the hub.',
    },
    away: 'You’re away, according to the departure check.',
    home: 'You’re at home, according to the departure check.',
    awayUnknown: 'The departure check doesn’t know whether you’re here.',
    alerts: 'Latest alerts',
    alertsEmpty: 'No recent alerts.',
    devices: 'Devices on the network',
    devicesEmpty: 'The router hasn’t shown any devices yet.',
    devicesFooter: '“I know it” files it with the known ones, “Unknown” keeps an eye on it. To block it, use your router’s admin page.',
    status: { known: 'known', new: 'new', flagged: 'unknown' },
    connection: { wifi: 'Wi-Fi', guest_wifi: 'Guest Wi-Fi', ethernet: 'Ethernet' },
    seen: (ago: string) => `seen ${ago}`,
    markKnown: 'I know it',
    markFlagged: 'Unknown',
    rename: 'Rename',
    renameField: 'Your name for this device',
    renameMessage: (name: string) => `The router calls it “${name}”. Leave empty to go back to that name.`,
    forget: 'Forget',
    forgetTitle: (name: string) => `Forget “${name}”?`,
    get forgetMessage() {
      return `If it comes back on the Wi-Fi, ${assistantName()} reports it as a new device.`;
    },
    forgotten: 'Device forgotten',
  },

  features: {
    title: 'Features',
    linkFooter: 'What the app shows, on all your devices: meals, sport, reminders…',
    footer:
      'Turned off, a feature disappears from the app on all your devices. Its data stays on the hub and comes back when you turn it on again.',
    off: 'This hub doesn’t let you choose its features yet.',
    intro: 'Everything Lineup can do, grouped as in the setup, and where each one stands.',
    state: { on: 'On', off: 'Off', connect: 'To connect', device: 'On each phone' },
    other: 'Other',
    search: 'Search features',
    clearSearch: 'Clear the search',
    noMatch: (query: string) => `No feature matches “${query}”.`,
    matches: (n: number) => `${n} ${pluralEn(n, 'result', 'results')}`,
    groupCount: (total: number, on: number) => `${total} ${pluralEn(total, 'feature', 'features')}, ${on} on`,
    toConnect: (n: number) => `${n} ${pluralEn(n, 'thing', 'things')} to connect`,
    toConnectFooter: 'Set them up here, in their group below, or run the setup assistant on the server again.',
    guide: 'Guide',
    guideFor: (label: string) => `Guide: ${label}`,
    perDevice: 'Set in the Lineup app on each phone, in Settings › Notifications.',
    serverOnly: 'Changed in the server’s settings.',
    serverFallback: 'It’s set up on the server, with the setup assistant.',
    restartOn: 'On: it will appear when the server next starts.',
    get restartAssistant() {
      return `On here; ${assistantName()} will use it when the server next starts.`;
    },
    get restartOff() {
      return `Hidden; ${assistantName()} uses it until the server next starts.`;
    },
    turnedOn: (label: string) => `“${label}” turned on`,
    turnedOff: (label: string) => `“${label}” turned off`,
    notSetUp: 'It needs setting up on the server first.',
    whatsappScan: 'On your phone: WhatsApp › Linked devices › Link a device, then scan this code.',
    whatsappQr: 'QR code that links WhatsApp',
    whatsappStarting: 'WhatsApp is starting on the server…',
    get whatsappLinked() {
      return `WhatsApp is linked: ${assistantName()} writes to you in “Message yourself”.`;
    },
    whatsappFailed: 'WhatsApp doesn’t answer on the server. Try again in a moment.',
    browserOpen: 'Open the browser',
    browserFooter: 'A link valid ten minutes, for this browser only.',
    browserFailed: 'The remote browser doesn’t answer yet. Try again in a moment.',
    fill: {
      action: 'Fill from my passwords',
      title: 'Fill from my passwords',
      signingIn: (site: string) => `You’re signing in to ${site}`,
      address: (origin: string) => `Page: ${origin}`,
      username: 'Username',
      password: 'Password',
      footnote:
        'Your browser offers the logins saved for Lineup’s address; a password manager extension (1Password, Bitwarden…) lets you search the site’s. Typed once into the page, never kept.',
      send: 'Fill',
      sending: 'Filling…',
      vault: (name: string) => `Fill from ${name}`,
      filled: 'Filled in the browser’s page.',
      empty: 'Type or pick a username or a password.',
      tapField: 'No login field on the page in the remote browser: open the site’s login page first.',
      chatFootnote: 'The email, then the password on the next screen if the site asks for it there, then the form is sent: you stay in the chat.',
      chatDone: (site: string) => `Done: my login on ${site} is filled and sent.`,
      chatEmailOnly: (site: string) => `Only my email went in on ${site}: the password screen didn’t show.`,
      originChanged: 'The page moved to another site since this opened: nothing was typed. Open it again.',
      inFrame: 'That field sits in a frame of the page: nothing was typed.',
      insecure: 'This page isn’t secure (no https): logins are never filled there.',
      untrusted: 'Filling a login from this browser needs its passkey, or the Apple app.',
      noLogin: 'The vault has no login for this site.',
      severalLogins: 'The vault has several logins for this site: keep only one.',
      checking: 'Checking whether the site asks for a code…',
      codeTitle: 'Enter the code',
      codeLabel: 'Code',
      codeHelp: 'The site asks for a code (text message, app or email). Typed once into the page, never kept.',
      codeSend: 'Send the code',
      codeStill: 'The site still asks for a code: check it and try again.',
      codeMissing: 'No code field on the page any more: nothing was typed.',
      chatWaitingCode: (site: string) => `My login on ${site} is filled, and the site is waiting for a code.`,
      failed: 'Filling didn’t work. Try again in a moment.',
    },
    configure: {
      action: 'Configure',
      actionFor: (label: string) => `Configure ${label}`,
      needs: 'What it needs',
      save: 'Save',
      saving: 'Saving…',
      saved: (label: string) => `“${label}” saved`,
      savedRestart: (label: string) => `“${label}” saved: it applies at the server’s next start.`,
      secretSet: '•••• set',
      replace: 'Replace',
      remove: 'Remove',
      keep: 'Keep the current one',
      removed: 'Removed when you save.',
      undo: 'Undo',
      secretPlaceholder: 'Paste it here',
      fromServer: 'Set on the server',
      optional: 'optional',
      required: 'This is needed.',
      range: (min: number, max: number) => `A number from ${min} to ${max}.`,
      number: 'A whole number.',
      add: 'Add',
      addItem: 'Add one',
      removeItem: (label: string) => `Remove ${label}`,
      empty: 'None yet.',
      openAccounts: 'Open Accounts',
      signedIn: 'A mailbox with write access is there.',
      test: 'Test the connection',
      testing: 'Testing…',
      unsupported: 'This setting is changed on the server.',
      failed: 'The server could not load these settings.',
    },
    connectors: {
      signIn: 'Sign in to a service',
      signInFooter: 'For a service that signs in in the browser (Qonto): the server keeps the sign-in, never the app.',
      name: 'Short name',
      label: 'Shown as',
      url: 'MCP server address',
      scope: 'Scopes',
      scopeHelp: 'Empty: those the service asks for.',
      clientId: 'Client ID',
      clientIdHelp: 'Only if the service gave you one.',
      writes: 'Changes',
      readOnly: 'Read only',
      onMyYes: 'On my yes',
      start: 'Open the sign-in page',
      starting: 'Opening…',
      openPage: 'Open the sign-in page',
      waiting: 'Finish signing in in the tab that opened, then come back here.',
      blocked: 'The browser blocked the new tab: open the page with this link.',
      connectedAs: (account: string) => `Connected as ${account}`,
      connectedOn: (day: string) => `Connected on ${day}`,
      connected: 'Connected',
      justConnected: (name: string, account: string | null) => (account ? `${name} is connected as ${account}.` : `${name} is connected.`),
      disconnect: 'Disconnect',
      disconnectFor: (name: string) => `Disconnect ${name}`,
      disconnectTitle: (name: string) => `Disconnect ${name}?`,
      disconnectMessage: 'The server removes this connector and revokes its sign-in where the service allows it.',
      revoked: (name: string) => `${name} is disconnected, and its sign-in revoked.`,
      notRevoked: (name: string) => `${name} is disconnected. Also remove the access on the service’s own page.`,
    },
    callback: {
      title: 'Signing in to a service',
      working: 'The server is finishing the sign-in…',
      connected: (name: string, account: string | null) => (account ? `${name} is connected as ${account}.` : `${name} is connected.`),
      restart: 'The assistant uses it after the server’s next start.',
      declined: 'The sign-in was declined on the service’s page.',
      missing: 'This page carries no answer from the service.',
      failed: 'The server could not finish the sign-in.',
      close: 'You can close this tab.',
      back: 'Back to Features',
    },
    trust: {
      action: 'Computers',
      actionFor: (label: string) => `Computers for ${label}`,
      title: 'Handoffs that run by themselves',
      intro: 'Only each computer can allow it, there. From here you can only ask: the request shows up on that computer, with the line to run there.',
      fingerprint: (signer: string, fingerprint: string) => `Server key (${signer}): ${fingerprint}`,
      empty: 'No computer has published its key yet.',
      status: {
        none: (computer: string) => `Not allowed on ${computer}`,
        waiting: (computer: string) => `Waiting for approval on ${computer}`,
        approved: (computer: string) => `Approved on ${computer}`,
        refused: (computer: string) => `Refused on ${computer}`,
        withdrawn: (computer: string) => `Request withdrawn for ${computer}`,
        outdated: (computer: string) => `The server’s key changed: ask ${computer} again`,
      } as Record<string, (computer: string) => string>,
      unknown: (computer: string) => `Unknown state on ${computer}`,
      ask: (computer: string) => `Ask ${computer}`,
      asked: (computer: string) => `Request sent to ${computer}.`,
      approveThere: (computer: string) => `Approve it on ${computer}: its handoff list shows this request at the next session.`,
      openHandoff: (computer: string) => `Open the handoff on ${computer}.`,
      approveOn: (computer: string) => `To allow it, run on ${computer}:`,
      refuseOn: 'To refuse:',
      copy: 'Copy',
      copied: 'Copied.',
      copyFailed: 'The clipboard isn’t available.',
      withdraw: 'Withdraw the request',
      withdrawn: (computer: string) => `Request to ${computer} withdrawn.`,
      noKey: 'No key published: run handoff.sh key on that computer.',
      failed: 'The server could not read the computers.',
    },
    restart: {
      needed: 'Some changes wait for the server to restart.',
      manual: 'Restart the server to apply them.',
      action: 'Restart',
      confirmTitle: 'Restart the server?',
      get confirmMessage() {
        return `${assistantName()} stops answering for about a minute, then comes back with your settings.`;
      },
      started: 'The server is restarting…',
      failed: 'The server could not restart.',
    },
    serverAdd: {
      action: 'Add to the server',
      actionFor: (label: string) => `Add to the server: ${label}`,
      confirmTitle: 'Add to the server?',
      confirm: 'Add',
      progress: 'On the server',
      restarting: 'The server is restarting…',
      done: (label: string) => `${label}: added to the server`,
      failed: 'The server could not add it.',
    },
  },

  mainChannels: {
    title: 'Main chat',
    get footer() {
      return `${assistantName()} writes to you and asks its questions here. The first answer counts.`;
    },
    lastOne: 'At least one is needed.',
    notConfigured: 'Not set up',
    off: 'This hub doesn’t let you choose the main chat yet.',
    refused: 'The hub refused this choice: at least one chat is needed, among those set up.',
  },

  confidential: {
    title: 'Confidential work',
    footer:
      'Anything that names one of these sites, repositories or computers is filed as Pro: it stays out of the Personal space, out of notifications on this phone and out of what the assistant sums up elsewhere.',
    hosts: {
      title: 'Sites',
      help: 'A site’s name (for example intranet.example.com): its subdomains count too.',
      placeholder: 'intranet.example.com',
    },
    repos: {
      title: 'Repositories',
      help: 'A repository as owner/name (for example acme/api).',
      placeholder: 'acme/api',
    },
    machines: {
      title: 'Computers',
      help: 'A computer’s name, as this hub sees it (for example work-pc).',
      placeholder: 'work-pc',
    },
    empty: 'None yet.',
    add: 'Add',
    remove: (name: string) => `Remove ${name}`,
    off: 'This hub doesn’t let you set confidential work yet.',
    refused: 'The hub refused this name: check its format.',
  },

  updates: {
    title: 'Updates',
    mode: 'New version',
    modes: { ask: 'Ask each time', auto: 'Automatic', never: 'Never' },
    get footer() {
      return `Once a day, between 9 am and 8 pm, ${assistantName()} checks whether a new version is out. On automatic, it installs it by itself; otherwise it offers it to you in the main chat.`;
    },
    current: (version: string) => `Server version: ${version}`,
    latest: (version: string) => `New version: ${version}`,
    upToDate: 'The server is up to date.',
    install: 'Install',
    installing: 'Installing…',
    installed: 'Install requested',
    byHand: 'This server is updated by hand.',
    status: {
      done: (version: string) => `Last update: ${version}, done.`,
      rolled_back: (version: string) => `The update to ${version} didn’t work: the server went back to the version before.`,
      failed: (version: string) => `The update to ${version} couldn’t be done. Nothing changed.`,
      broken: (version: string) => `The update to ${version} failed, and going back did too: the server needs a look.`,
    },
    off: 'This hub doesn’t manage its updates yet.',
    refused: 'This version is no longer the one to install, or an install is already under way.',
  },

  featureOff: {
    title: (label: string) => `“${label}” is off on your hub`,
    titleUnknown: 'This feature is off on your hub',
    switchable: 'You can turn it back on: everything it kept comes back.',
    turnOn: 'Turn back on',
    turningOn: 'Turning on…',
    allFeatures: 'See the features',
  },

  mailSend: {
    off: 'Sending emails isn’t set up on the hub.',
    get intro() {
      return `${assistantName()} sends an email only after you tap Send on that exact email. Each email needs its own tap; nothing is ever sent by itself.`;
    },
    mailboxes: 'Mailboxes',
    noMailbox: 'No mailbox is set up on the hub.',
    limits: (perHour: number, undo: number) => `At most ${perHour} emails an hour · ${undo} s to cancel after your tap`,
    cannotSend: 'This mailbox can’t send emails from the hub.',
    recent: 'Recent sends',
    recentEmpty: 'No email sent yet.',
    recentFooter: (days: number) => `Sends from the last ${days} days.`,
    to: (who: string) => `To ${who}`,
    cc: (who: string) => `Cc ${who}`,
    attachments: (n: number) => `${n} ${pluralEn(n, 'attachment', 'attachments')}`,
    noSubject: '(no subject)',
    status: { sent: 'Sent', failed: 'Failed', cancelled: 'Cancelled', held: 'Waiting to send', unknown: 'Unknown state' },
    sentCopy: {
      saved: 'copy kept in Sent',
      by_provider: 'copy kept by the mail provider',
      not_saved: 'no copy in Sent',
    },
    draft: { in_trash: 'draft moved to the trash', kept: 'draft kept' },
  },

  approvals: {
    off: 'The hub keeps no approvals.',
    enabled: 'Act without asking',
    threshold: 'Offer after',
    thresholdValue: (n: number) => `${n} ${pluralEn(n, 'approval', 'approvals')}`,
    explainer:
      'Only reversible actions, in your own accounts, and always on the target the rule sets: the same folder, the same list, the same supplier. Turned off, none applies, but they are kept.',
    grants: 'Active',
    grantsEmpty: 'No approvals yet.',
    usesNone: 'Not used yet',
    uses: (n: number, last: string) => `Used ${n} ${pluralEn(n, 'time', 'times')}, last ${last}`,
    revoke: 'Remove',
    revokeTitle: 'Remove this approval?',
    revokeMessage: (rule: string) => `“${rule}”: ${assistantName()} will ask you every time, and won’t offer to do it without asking any more.`,
    revoked: 'Approval removed',
    counting: 'Being counted',
    count: (count: number, threshold: number) => `${count}/${threshold} approvals`,
    asked: 'Question asked in the chat',
    get countingFooter() {
      return `At the threshold, ${assistantName()} asks you in the chat whether it may do it without asking. A no resets the count.`;
    },
    declined: 'Declined',
    get declinedFooter() {
      return `You said no: ${assistantName()} won’t ask again. You can still allow it from here.`;
    },
    grant: 'Allow',
    grantTitle: 'Allow without asking?',
    grantMessage: (rule: string) => `${assistantName()} will be able to ${rule} without asking you, always on this same target.`,
    granted: 'Approval given',
  },
};

const es: typeof fr = {
  title: 'Ajustes',
  thisDevice: 'Este dispositivo',
  machine: (machine: string) => `Ordenador: ${machine}`,
  noMachine: 'Ordenador: ninguno',
  version: (version: string) => `Versión web ${version}`,
  signOut: 'Cerrar sesión',
  signingOut: 'Cerrando sesión…',
  signOutConfirm: '¿Cerrar sesión en este navegador? El servidor olvida este dispositivo: necesitarás un código nuevo para volver a vincularlo.',
  signOutFooter: 'Borra la clave de este navegador y los datos que guarda. Tus otros dispositivos siguen vinculados.',
  rest: 'Pronto llegarán más ajustes.',
  language: 'Idioma',
  languageHub: (name: string) => `El del hub (${name})`,
  languageBrowser: (name: string) => `El del navegador (${name})`,
  languageFooter: 'Se guarda solo en este dispositivo.',

  assistant: {
    get title() {
      return assistantName();
    },
    back: 'Ajustes',
    followUps: 'Seguimientos',
    get followUpsFooter() {
      return `Los correos que ${assistantName()} vigila tras un borrador: si no hay respuesta en unos días, te propone hacer un seguimiento.`;
    },
    sentinel: 'Centinela',
    get sentinelFooter() {
      return `Lo que ${assistantName()} vigila en casa: un dispositivo nuevo en el Wi-Fi, movimiento mientras no estás, las baterías.`;
    },
    approvals: 'Autorizaciones',
    get approvalsFooter() {
      return `Lo que ${assistantName()} hace sin preguntarte y lo que cuenta antes de proponértelo.`;
    },
    mailSend: 'Envío de correos',
    get mailSendFooter() {
      return `Los buzones desde los que ${assistantName()} puede enviar un borrador, después de que pulses Enviar en ese correo.`;
    },
    loading: 'Cargando…',
    actions: (name: string) => `Acciones para «${name}»`,
    error: {
      closed: 'Este seguimiento ha terminado: ya no hay nada que esperar.',
      tooMany: '50 autorizaciones como máximo: retira una primero.',
      storage: 'El hub no pudo guardar el cambio. Vuelve a intentarlo.',
      invalid: 'El hub rechazó este valor.',
    },
  },

  followUps: {
    off: 'Los seguimientos no están configurados en el hub.',
    enabled: 'Hacer seguimiento de los correos sin respuesta',
    defaultDays: 'Espera predeterminada',
    days: (n: number) => `${n} ${pluralEs(n, 'día', 'días')}`,
    get footer() {
      return `${assistantName()} revisa tus correos enviados de 8:00 a 21:00 y te pregunta en el chat si hay que hacer seguimiento cuando nadie ha respondido.`;
    },
    get footerOff() {
      return `Desactivado, ${assistantName()} no lee ningún buzón ni pregunta nada. Los seguimientos se guardan y se reanudan cuando lo reactivas.`;
    },
    empty: 'No hay seguimientos en curso.',
    open: 'En curso',
    closed: 'Terminados',
    closedFooter: 'Un seguimiento terminado hace más de 60 días se olvida.',
    move: 'Cambiar el día',
    moveDay: 'Preguntarme el',
    moveWait: 'Esperar (días)',
    get moveFooter() {
      return `${assistantName()} te pregunta ese día si hay que hacer seguimiento, si nadie ha respondido para entonces.`;
    },
    get moveFooterUnsent() {
      return `El correo aún no ha salido: ${assistantName()} esperará esos días después de enviarlo.`;
    },
    save: 'Guardar',
    drop: 'Descartar',
    dropTitle: (who: string) => `¿Descartar el seguimiento de «${who}»?`,
    get dropMessage() {
      return `${assistantName()} ya no te preguntará nada sobre este correo.`;
    },
    moved: 'Día cambiado',
    dropped: 'Seguimiento descartado',
    status: {
      waiting_send: (days: number) => `Esperando a que salga el correo y luego ${days} ${pluralEs(days, 'día', 'días')} sin respuesta`,
      waiting_reply: (day: string) => `Esperando respuesta · ${assistantName()} te pregunta el ${day}`,
      get asked() {
        return `Sin respuesta: ${assistantName()} te preguntó si hay que hacer seguimiento`;
      },
      answered: 'Respondido',
      get drafted() {
        return `Seguimiento escrito por ${assistantName()}`;
      },
      dropped: 'Descartado',
      unknown: 'Estado desconocido',
    },
  },

  sentinel: {
    off: 'El centinela está desactivado en el hub, o no tiene router, Netatmo ni Nuki.',
    rules: 'Reglas',
    ruleFailed: 'La última comprobación falló.',
    checked: (ago: string) => `Comprobado ${ago}`,
    missing: {
      router: 'No disponible: no hay ningún router configurado en el hub. Activada, la regla se ejecuta en cuanto lo esté.',
      netatmo: 'No disponible: las cámaras Netatmo no están configuradas en el hub. Activada, la regla se ejecuta en cuanto lo estén.',
      presence: 'No disponible: hace falta el control de salida activado, con tu teléfono seguido en el Wi-Fi. Solo él ve cuándo vuelves a casa.',
      nuki_or_netatmo: 'No disponible: ni cerradura Nuki ni Netatmo configurados en el hub.',
      unknown: 'No disponible: falta un dispositivo en el hub.',
    },
    away: 'No estás en casa, según el control de salida.',
    home: 'Estás en casa, según el control de salida.',
    awayUnknown: 'El control de salida no sabe si estás en casa.',
    alerts: 'Últimas alertas',
    alertsEmpty: 'No hay alertas recientes.',
    devices: 'Dispositivos en la red',
    devicesEmpty: 'El router aún no ha mostrado ningún dispositivo.',
    devicesFooter: '«Lo conozco» lo pasa a los conocidos, «Desconocido» lo mantiene vigilado. Para bloquearlo, usa la página de administración de tu router.',
    status: { known: 'conocido', new: 'nuevo', flagged: 'desconocido' },
    connection: { wifi: 'Wi-Fi', guest_wifi: 'Wi-Fi de invitados', ethernet: 'Ethernet' },
    seen: (ago: string) => `visto ${ago}`,
    markKnown: 'Lo conozco',
    markFlagged: 'Desconocido',
    rename: 'Renombrar',
    renameField: 'Tu nombre para este dispositivo',
    renameMessage: (name: string) => `El router lo llama «${name}». Déjalo vacío para recuperar ese nombre.`,
    forget: 'Olvidar',
    forgetTitle: (name: string) => `¿Olvidar «${name}»?`,
    get forgetMessage() {
      return `Si vuelve al Wi-Fi, ${assistantName()} te lo avisará como un dispositivo nuevo.`;
    },
    forgotten: 'Dispositivo olvidado',
  },

  features: {
    title: 'Funciones',
    linkFooter: 'Lo que muestra la app, en todos tus dispositivos: comidas, deporte, recordatorios…',
    footer:
      'Desactivada, una función desaparece de la app en todos tus dispositivos. Sus datos se quedan en el hub y vuelven cuando la reactivas.',
    off: 'Este hub aún no permite elegir sus funciones.',
    intro: 'Todo lo que Lineup sabe hacer, agrupado como en la instalación, y en qué punto está cada cosa.',
    state: { on: 'Activado', off: 'Desactivado', connect: 'Por conectar', device: 'En cada teléfono' },
    other: 'Otras',
    search: 'Buscar una función',
    clearSearch: 'Borrar la búsqueda',
    noMatch: (query: string) => `Ninguna función coincide con «${query}».`,
    matches: (n: number) => `${n} ${pluralEs(n, 'resultado', 'resultados')}`,
    groupCount: (total: number, on: number) =>
      `${total} ${pluralEs(total, 'función', 'funciones')}, ${on} ${pluralEs(on, 'activada', 'activadas')}`,
    toConnect: (n: number) => `${n} ${pluralEs(n, 'cosa', 'cosas')} por conectar`,
    toConnectFooter: 'Configúralos aquí, en su grupo más abajo, o vuelve a abrir el asistente de configuración en el servidor.',
    guide: 'Guía',
    guideFor: (label: string) => `Guía: ${label}`,
    perDevice: 'Se ajusta en la app Lineup de cada teléfono, en Ajustes › Notificaciones.',
    serverOnly: 'Se cambia en los ajustes del servidor.',
    serverFallback: 'Se configura en el servidor, con el asistente de configuración.',
    restartOn: 'Activada: aparecerá en el próximo arranque del servidor.',
    get restartAssistant() {
      return `Activada aquí; ${assistantName()} la usará en el próximo arranque del servidor.`;
    },
    get restartOff() {
      return `Oculta; ${assistantName()} la usa hasta el próximo arranque del servidor.`;
    },
    turnedOn: (label: string) => `«${label}» activada`,
    turnedOff: (label: string) => `«${label}» desactivada`,
    notSetUp: 'Primero hay que configurarla en el servidor.',
    whatsappScan: 'En tu teléfono: WhatsApp › Dispositivos vinculados › Vincular un dispositivo y luego escanea este código.',
    whatsappQr: 'Código QR que vincula WhatsApp',
    whatsappStarting: 'WhatsApp se está iniciando en el servidor…',
    get whatsappLinked() {
      return `WhatsApp está vinculado: ${assistantName()} te escribe en «Envíate un mensaje».`;
    },
    whatsappFailed: 'WhatsApp no responde en el servidor. Vuelve a intentarlo en un momento.',
    browserOpen: 'Abrir el navegador',
    browserFooter: 'Un enlace válido diez minutos, solo para este navegador.',
    browserFailed: 'El navegador remoto aún no responde. Vuelve a intentarlo en un momento.',
    fill: {
      action: 'Rellenar con mis contraseñas',
      title: 'Rellenar con mis contraseñas',
      signingIn: (site: string) => `Estás iniciando sesión en ${site}`,
      address: (origin: string) => `Página: ${origin}`,
      username: 'Usuario',
      password: 'Contraseña',
      footnote:
        'Tu navegador ofrece los accesos guardados para la dirección de Lineup; una extensión de gestor de contraseñas (1Password, Bitwarden…) te deja buscar los del sitio. Se escriben una sola vez en la página y nunca se guardan.',
      send: 'Rellenar',
      sending: 'Rellenando…',
      vault: (name: string) => `Rellenar con ${name}`,
      filled: 'Rellenado en la página del navegador.',
      empty: 'Escribe o elige un usuario o una contraseña.',
      tapField: 'No hay campo de inicio de sesión en la página del navegador remoto: abre primero la página de acceso del sitio.',
      chatFootnote: 'El correo, luego la contraseña en la pantalla siguiente si el sitio la pide ahí, y se envía el formulario: sigues en el chat.',
      chatDone: (site: string) => `Listo: mi acceso a ${site} está rellenado y enviado.`,
      chatEmailOnly: (site: string) => `Solo entró mi correo en ${site}: la pantalla de la contraseña no apareció.`,
      originChanged: 'La página cambió de sitio desde que se abrió esto: no se escribió nada. Vuelve a abrirlo.',
      inFrame: 'Ese campo está en un marco de la página: no se escribió nada.',
      insecure: 'Esta página no es segura (sin https): nunca se rellenan accesos en ella.',
      untrusted: 'Rellenar un acceso desde este navegador requiere su llave de acceso, o la app de Apple.',
      noLogin: 'La bóveda no tiene ningún acceso para este sitio.',
      severalLogins: 'La bóveda tiene varios accesos para este sitio: deja solo uno.',
      checking: 'Comprobando si el sitio pide un código…',
      codeTitle: 'Introduce el código',
      codeLabel: 'Código',
      codeHelp: 'El sitio pide un código (SMS, aplicación o correo). Se escribe una sola vez en la página, nunca se guarda.',
      codeSend: 'Enviar el código',
      codeStill: 'El sitio sigue pidiendo un código: compruébalo e inténtalo de nuevo.',
      codeMissing: 'Ya no hay campo de código en la página: no se escribió nada.',
      chatWaitingCode: (site: string) => `Mi acceso a ${site} está rellenado y el sitio espera un código.`,
      failed: 'No se pudo rellenar. Vuelve a intentarlo en un momento.',
    },
    configure: {
      action: 'Configurar',
      actionFor: (label: string) => `Configurar ${label}`,
      needs: 'Lo que necesita',
      save: 'Guardar',
      saving: 'Guardando…',
      saved: (label: string) => `«${label}» guardada`,
      savedRestart: (label: string) => `«${label}» guardada: se aplica en el próximo arranque del servidor.`,
      secretSet: '•••• guardada',
      replace: 'Sustituir',
      remove: 'Quitar',
      keep: 'Mantener la actual',
      removed: 'Se quitará al guardar.',
      undo: 'Deshacer',
      secretPlaceholder: 'Pégala aquí',
      fromServer: 'Ajustada en el servidor',
      optional: 'opcional',
      required: 'Este campo es necesario.',
      range: (min: number, max: number) => `Un número de ${min} a ${max}.`,
      number: 'Un número entero.',
      add: 'Añadir',
      addItem: 'Añadir uno',
      removeItem: (label: string) => `Quitar ${label}`,
      empty: 'Ninguno por ahora.',
      openAccounts: 'Abrir Cuentas',
      signedIn: 'Hay un buzón con permiso de escritura.',
      test: 'Probar la conexión',
      testing: 'Probando…',
      unsupported: 'Este ajuste se cambia en el servidor.',
      failed: 'El servidor no pudo cargar estos ajustes.',
    },
    connectors: {
      signIn: 'Iniciar sesión en un servicio',
      signInFooter: 'Para un servicio que inicia sesión en el navegador (Qonto): el servidor guarda la sesión, nunca la app.',
      name: 'Nombre corto',
      label: 'Se muestra como',
      url: 'Dirección del servidor MCP',
      scope: 'Scopes',
      scopeHelp: 'Vacío: los que pide el servicio.',
      clientId: 'ID de cliente',
      clientIdHelp: 'Solo si el servicio te dio uno.',
      writes: 'Cambios',
      readOnly: 'Solo lectura',
      onMyYes: 'Con mi visto bueno',
      start: 'Abrir la página de inicio de sesión',
      starting: 'Abriendo…',
      openPage: 'Abrir la página de inicio de sesión',
      waiting: 'Termina el inicio de sesión en la pestaña que se abrió y vuelve aquí.',
      blocked: 'El navegador bloqueó la nueva pestaña: abre la página con este enlace.',
      connectedAs: (account: string) => `Conectado como ${account}`,
      connectedOn: (day: string) => `Conectado el ${day}`,
      connected: 'Conectado',
      justConnected: (name: string, account: string | null) => (account ? `${name} está conectado como ${account}.` : `${name} está conectado.`),
      disconnect: 'Desconectar',
      disconnectFor: (name: string) => `Desconectar ${name}`,
      disconnectTitle: (name: string) => `¿Desconectar ${name}?`,
      disconnectMessage: 'El servidor quita este conector y revoca su sesión donde el servicio lo permite.',
      revoked: (name: string) => `${name} está desconectado y su sesión revocada.`,
      notRevoked: (name: string) => `${name} está desconectado. Quita también el acceso en la página del servicio.`,
    },
    callback: {
      title: 'Inicio de sesión en un servicio',
      working: 'El servidor está terminando el inicio de sesión…',
      connected: (name: string, account: string | null) => (account ? `${name} está conectado como ${account}.` : `${name} está conectado.`),
      restart: 'El asistente lo usará tras el próximo arranque del servidor.',
      declined: 'El inicio de sesión se rechazó en la página del servicio.',
      missing: 'Esta página no trae ninguna respuesta del servicio.',
      failed: 'El servidor no pudo terminar el inicio de sesión.',
      close: 'Puedes cerrar esta pestaña.',
      back: 'Volver a las funciones',
    },
    trust: {
      action: 'Ordenadores',
      actionFor: (label: string) => `Ordenadores de ${label}`,
      title: 'Handoffs que se ejecutan solos',
      intro: 'Solo cada ordenador puede autorizarlo, allí mismo. Desde aquí solo puedes pedirlo: la solicitud aparece en ese ordenador, con la línea que hay que ejecutar allí.',
      fingerprint: (signer: string, fingerprint: string) => `Clave del servidor (${signer}): ${fingerprint}`,
      empty: 'Ningún ordenador ha publicado aún su clave.',
      status: {
        none: (computer: string) => `No autorizado en ${computer}`,
        waiting: (computer: string) => `Esperando autorización en ${computer}`,
        approved: (computer: string) => `Autorizado en ${computer}`,
        refused: (computer: string) => `Rechazado en ${computer}`,
        withdrawn: (computer: string) => `Solicitud retirada para ${computer}`,
        outdated: (computer: string) => `La clave del servidor cambió: vuelve a pedírselo a ${computer}`,
      } as Record<string, (computer: string) => string>,
      unknown: (computer: string) => `Estado desconocido en ${computer}`,
      ask: (computer: string) => `Pedírselo a ${computer}`,
      asked: (computer: string) => `Solicitud enviada a ${computer}.`,
      approveThere: (computer: string) =>
        `Autorízalo en ${computer}: su lista de handoffs muestra esta solicitud en la próxima sesión.`,
      openHandoff: (computer: string) => `Abre el handoff en ${computer}.`,
      approveOn: (computer: string) => `Para autorizarlo, ejecuta en ${computer}:`,
      refuseOn: 'Para rechazarlo:',
      copy: 'Copiar',
      copied: 'Copiado.',
      copyFailed: 'El portapapeles no está disponible.',
      withdraw: 'Retirar la solicitud',
      withdrawn: (computer: string) => `Solicitud a ${computer} retirada.`,
      noKey: 'Ninguna clave publicada: ejecuta handoff.sh key en ese ordenador.',
      failed: 'El servidor no pudo leer los ordenadores.',
    },
    restart: {
      needed: 'Algunos cambios esperan a que el servidor se reinicie.',
      manual: 'Reinicia el servidor para aplicarlos.',
      action: 'Reiniciar',
      confirmTitle: '¿Reiniciar el servidor?',
      get confirmMessage() {
        return `${assistantName()} deja de responder un minuto aproximadamente y vuelve con tus ajustes.`;
      },
      started: 'El servidor se está reiniciando…',
      failed: 'El servidor no pudo reiniciarse.',
    },
    serverAdd: {
      action: 'Añadir al servidor',
      actionFor: (label: string) => `Añadir al servidor: ${label}`,
      confirmTitle: '¿Añadir al servidor?',
      confirm: 'Añadir',
      progress: 'En el servidor',
      restarting: 'El servidor se está reiniciando…',
      done: (label: string) => `${label}: añadido al servidor`,
      failed: 'El servidor no pudo añadirlo.',
    },
  },

  mainChannels: {
    title: 'Chat principal',
    get footer() {
      return `${assistantName()} te escribe y te hace sus preguntas aquí. Cuenta la primera respuesta.`;
    },
    lastOne: 'Se necesita al menos uno.',
    notConfigured: 'No configurado',
    off: 'Este hub aún no permite elegir el chat principal.',
    refused: 'El hub rechazó esta elección: se necesita al menos un chat, entre los configurados.',
  },

  confidential: {
    title: 'Trabajo confidencial',
    footer:
      'Todo lo que nombre uno de estos sitios, repositorios u ordenadores se clasifica como Pro: queda fuera del espacio Personal, de las notificaciones de este teléfono y de lo que el asistente resume en otros sitios.',
    hosts: {
      title: 'Sitios',
      help: 'El nombre de un sitio (por ejemplo intranet.ejemplo.es): sus subdominios también cuentan.',
      placeholder: 'intranet.ejemplo.es',
    },
    repos: {
      title: 'Repositorios',
      help: 'Un repositorio con el formato propietario/nombre (por ejemplo acme/api).',
      placeholder: 'acme/api',
    },
    machines: {
      title: 'Ordenadores',
      help: 'El nombre de un ordenador, tal como lo ve este hub (por ejemplo pc-trabajo).',
      placeholder: 'pc-trabajo',
    },
    empty: 'Ninguno por ahora.',
    add: 'Añadir',
    remove: (name: string) => `Quitar ${name}`,
    off: 'Este hub aún no permite ajustar el trabajo confidencial.',
    refused: 'El hub rechazó este nombre: revisa su formato.',
  },

  updates: {
    title: 'Actualizaciones',
    mode: 'Nueva versión',
    modes: { ask: 'Preguntar cada vez', auto: 'Automático', never: 'Nunca' },
    get footer() {
      return `Una vez al día, entre las 9:00 y las 20:00, ${assistantName()} mira si ha salido una nueva versión. En automático, la instala solo; si no, te la propone en el chat principal.`;
    },
    current: (version: string) => `Versión del servidor: ${version}`,
    latest: (version: string) => `Nueva versión: ${version}`,
    upToDate: 'El servidor está al día.',
    install: 'Instalar',
    installing: 'Instalando…',
    installed: 'Instalación solicitada',
    byHand: 'Este servidor se actualiza a mano.',
    status: {
      done: (version: string) => `Última actualización: ${version}, completada.`,
      rolled_back: (version: string) => `La actualización a ${version} no funcionó: el servidor volvió a la versión anterior.`,
      failed: (version: string) => `La actualización a ${version} no se pudo hacer. No ha cambiado nada.`,
      broken: (version: string) => `La actualización a ${version} falló, y la vuelta atrás también: hay que revisar el servidor.`,
    },
    off: 'Este hub aún no gestiona sus actualizaciones.',
    refused: 'Esta versión ya no es la que hay que instalar, o ya hay una instalación en curso.',
  },

  featureOff: {
    title: (label: string) => `«${label}» está desactivada en tu hub`,
    titleUnknown: 'Esta función está desactivada en tu hub',
    switchable: 'Puedes volver a activarla: todo lo que guardaba vuelve.',
    turnOn: 'Volver a activar',
    turningOn: 'Activando…',
    allFeatures: 'Ver las funciones',
  },

  mailSend: {
    off: 'El envío de correos no está configurado en el hub.',
    get intro() {
      return `${assistantName()} solo envía un correo después de que pulses Enviar en ese correo concreto. Cada correo necesita su propia pulsación; nunca se envía nada por sí solo.`;
    },
    mailboxes: 'Buzones',
    noMailbox: 'No hay ningún buzón configurado en el hub.',
    limits: (perHour: number, undo: number) => `Como máximo ${perHour} correos por hora · ${undo} s para cancelar después de pulsar`,
    cannotSend: 'Este buzón no puede enviar correos desde el hub.',
    recent: 'Envíos recientes',
    recentEmpty: 'Aún no se ha enviado ningún correo.',
    recentFooter: (days: number) => `Los envíos de los últimos ${days} días.`,
    to: (who: string) => `Para ${who}`,
    cc: (who: string) => `Cc ${who}`,
    attachments: (n: number) => `${n} ${pluralEs(n, 'adjunto', 'adjuntos')}`,
    noSubject: '(sin asunto)',
    status: { sent: 'Enviado', failed: 'Fallido', cancelled: 'Cancelado', held: 'Esperando el envío', unknown: 'Estado desconocido' },
    sentCopy: {
      saved: 'copia guardada en Enviados',
      by_provider: 'copia guardada por el proveedor de correo',
      not_saved: 'sin copia en Enviados',
    },
    draft: { in_trash: 'borrador movido a la papelera', kept: 'borrador conservado' },
  },

  approvals: {
    off: 'El hub no guarda autorizaciones.',
    enabled: 'Actuar sin preguntar',
    threshold: 'Proponer después de',
    thresholdValue: (n: number) => `${n} ${pluralEs(n, 'aprobación', 'aprobaciones')}`,
    explainer:
      'Solo acciones reversibles, en tus propias cuentas, y siempre sobre el objetivo que fija la regla: la misma carpeta, la misma lista, el mismo proveedor. Desactivado, no se aplica ninguna, pero se conservan.',
    grants: 'Activas',
    grantsEmpty: 'Aún no hay autorizaciones.',
    usesNone: 'Aún no usada',
    uses: (n: number, last: string) => `Usada ${n} ${pluralEs(n, 'vez', 'veces')}, la última ${last}`,
    revoke: 'Retirar',
    revokeTitle: '¿Retirar esta autorización?',
    revokeMessage: (rule: string) => `«${rule}»: ${assistantName()} te preguntará cada vez y ya no te propondrá hacerlo sin preguntar.`,
    revoked: 'Autorización retirada',
    counting: 'En recuento',
    count: (count: number, threshold: number) => `${count}/${threshold} aprobaciones`,
    asked: 'Pregunta hecha en el chat',
    get countingFooter() {
      return `Al llegar al umbral, ${assistantName()} te pregunta en el chat si puede hacerlo sin preguntar. Un no pone el recuento a cero.`;
    },
    declined: 'Rechazadas',
    get declinedFooter() {
      return `Dijiste que no: ${assistantName()} no volverá a preguntar. Aun así, puedes autorizarlo desde aquí.`;
    },
    grant: 'Autorizar',
    grantTitle: '¿Autorizar sin preguntar?',
    grantMessage: (rule: string) => `${assistantName()} podrá ${rule} sin preguntarte, siempre sobre este mismo objetivo.`,
    granted: 'Autorización dada',
  },
};

const zh: typeof fr = {
  title: '设置',
  thisDevice: '此设备',
  machine: (machine: string) => `电脑：${machine}`,
  noMachine: '电脑：无',
  version: (version: string) => `网页版 ${version}`,
  signOut: '退出登录',
  signingOut: '正在退出…',
  signOutConfirm: '要在此浏览器上退出登录吗？服务器会忘记此设备：重新配对需要新的配对码。',
  signOutFooter: '删除此浏览器的密钥及其保存的数据。你的其他设备仍保持配对。',
  rest: '更多设置即将推出。',
  language: '语言',
  languageHub: (name: string) => `跟随 hub（${name}）`,
  languageBrowser: (name: string) => `跟随浏览器（${name}）`,
  languageFooter: '仅保存在此设备上。',

  assistant: {
    get title() {
      return assistantName();
    },
    back: '设置',
    followUps: '跟进',
    get followUpsFooter() {
      return `${assistantName()} 在起草后会关注的邮件：几天后仍无回复，它会提议你跟进。`;
    },
    sentinel: '哨兵',
    get sentinelFooter() {
      return `${assistantName()} 在家中关注的事：Wi-Fi 上的新设备、你不在时的动静、电池电量。`;
    },
    approvals: '授权',
    get approvalsFooter() {
      return `${assistantName()} 不问你就会做的事，以及它在向你提议前所计数的事。`;
    },
    mailSend: '发送邮件',
    get mailSendFooter() {
      return `${assistantName()} 可以从哪些邮箱发送草稿：必须在你点了那封邮件的“发送”之后。`;
    },
    loading: '加载中…',
    actions: (name: string) => `“${name}”的操作`,
    error: {
      closed: '此跟进已结束：没有什么可等的了。',
      tooMany: '最多 50 项授权：先移除一项。',
      storage: 'hub 未能保存此更改。再试一次。',
      invalid: 'hub 拒绝了这个值。',
    },
  },

  followUps: {
    off: 'hub 上尚未设置跟进。',
    enabled: '跟进未回复的邮件',
    defaultDays: '默认等待',
    days: (n: number) => `${n} 天`,
    get footer() {
      return `${assistantName()} 会在 8:00 到 21:00 查看你发出的邮件，无人回复时会在聊天中问你是否要跟进。`;
    },
    get footerOff() {
      return `关闭后，${assistantName()} 不会读取任何邮箱，也不会问你任何事。跟进会被保留，重新开启后继续。`;
    },
    empty: '暂无进行中的跟进。',
    open: '进行中',
    closed: '已结束',
    closedFooter: '结束超过 60 天的跟进会被遗忘。',
    move: '更改日期',
    moveDay: '哪天问我',
    moveWait: '等待（天）',
    get moveFooter() {
      return `如果届时仍无人回复，${assistantName()} 会在那天问你是否要跟进。`;
    },
    get moveFooterUnsent() {
      return `邮件尚未发出：${assistantName()} 会在发出后等待这么多天。`;
    },
    save: '保存',
    drop: '放弃',
    dropTitle: (who: string) => `放弃对“${who}”的跟进？`,
    get dropMessage() {
      return `${assistantName()} 不会再就这封邮件问你任何事。`;
    },
    moved: '日期已更改',
    dropped: '已放弃跟进',
    status: {
      waiting_send: (days: number) => `等待邮件发出，之后 ${days} 天无回复`,
      waiting_reply: (day: string) => `等待回复 · ${assistantName()} 会在 ${day} 问你`,
      get asked() {
        return `无回复：${assistantName()} 已问你是否要跟进`;
      },
      answered: '已回复',
      get drafted() {
        return `${assistantName()} 已写好跟进邮件`;
      },
      dropped: '已放弃',
      unknown: '状态未知',
    },
  },

  sentinel: {
    off: 'hub 上的哨兵已关闭，或者它没有路由器、Netatmo 和 Nuki。',
    rules: '规则',
    ruleFailed: '上次检查失败。',
    checked: (ago: string) => `检查于 ${ago}`,
    missing: {
      router: '不可用：hub 上未配置路由器。开启后，一旦配置完成，规则就会运行。',
      netatmo: '不可用：hub 上未配置 Netatmo 摄像头。开启后，一旦配置完成，规则就会运行。',
      presence: '不可用：需要开启离家检测，并通过 Wi-Fi 追踪你的手机。只有它能看到你何时回家。',
      nuki_or_netatmo: '不可用：hub 上既未配置 Nuki 门锁，也未配置 Netatmo。',
      unknown: '不可用：hub 上缺少某个设备。',
    },
    away: '根据离家检测，你不在家。',
    home: '根据离家检测，你在家。',
    awayUnknown: '离家检测无法确定你是否在家。',
    alerts: '最新警报',
    alertsEmpty: '暂无最近的警报。',
    devices: '网络上的设备',
    devicesEmpty: '路由器尚未显示任何设备。',
    devicesFooter: '“我认识”会把它归入已知设备，“未知”则会继续留意它。如需屏蔽，请在路由器的管理页面中操作。',
    status: { known: '已知', new: '新', flagged: '未知' },
    connection: { wifi: 'Wi-Fi', guest_wifi: '访客 Wi-Fi', ethernet: '以太网' },
    seen: (ago: string) => `上次出现：${ago}`,
    markKnown: '我认识',
    markFlagged: '未知',
    rename: '重命名',
    renameField: '你给此设备起的名称',
    renameMessage: (name: string) => `路由器称它为“${name}”。留空即可恢复此名称。`,
    forget: '忘记',
    forgetTitle: (name: string) => `忘记“${name}”？`,
    get forgetMessage() {
      return `如果它再次连上 Wi-Fi，${assistantName()} 会把它当作新设备通知你。`;
    },
    forgotten: '设备已忘记',
  },

  features: {
    title: '功能',
    linkFooter: '应用在你所有设备上显示的内容：餐食、运动、提醒…',
    footer: '关闭后，功能会从你所有设备上的应用中消失。它的数据仍保留在 hub 上，重新开启后就会回来。',
    off: '此 hub 尚不支持选择功能。',
    intro: 'Lineup 能做的一切，按安装时的分组排列，并显示每一项的状态。',
    state: { on: '已开启', off: '已关闭', connect: '待连接', device: '在每部手机上' },
    other: '其他',
    search: '搜索功能',
    clearSearch: '清除搜索',
    noMatch: (query: string) => `没有与“${query}”匹配的功能。`,
    matches: (n: number) => `${n} 个结果`,
    groupCount: (total: number, on: number) => `${total} 项功能，${on} 项已开启`,
    toConnect: (n: number) => `${n} 项待连接`,
    toConnectFooter: '可以在下方对应分组中直接配置，也可以在服务器上重新运行设置助手。',
    guide: '指南',
    guideFor: (label: string) => `指南：${label}`,
    perDevice: '在每部手机的 Lineup App 中设置：设置 › 通知。',
    serverOnly: '在服务器设置中更改。',
    serverFallback: '需在服务器上通过设置助手进行设置。',
    restartOn: '已开启：服务器下次启动时会出现。',
    get restartAssistant() {
      return `已在此开启；${assistantName()} 会在服务器下次启动时使用它。`;
    },
    get restartOff() {
      return `已隐藏；在服务器下次启动前，${assistantName()} 仍会使用它。`;
    },
    turnedOn: (label: string) => `已开启“${label}”`,
    turnedOff: (label: string) => `已关闭“${label}”`,
    notSetUp: '需要先在服务器上设置。',
    whatsappScan: '在你的手机上：WhatsApp › 已关联的设备 › 关联新设备，然后扫描此二维码。',
    whatsappQr: '关联 WhatsApp 的二维码',
    whatsappStarting: 'WhatsApp 正在服务器上启动…',
    get whatsappLinked() {
      return `WhatsApp 已关联：${assistantName()} 会在“给自己发消息”里给你发消息。`;
    },
    whatsappFailed: 'WhatsApp 在服务器上没有响应。稍后再试。',
    browserOpen: '打开浏览器',
    browserFooter: '链接十分钟内有效，仅限此浏览器。',
    browserFailed: '远程浏览器暂未响应。稍后再试。',
    fill: {
      action: '用我的密码填写',
      title: '用我的密码填写',
      signingIn: (site: string) => `你正在登录 ${site}`,
      address: (origin: string) => `页面：${origin}`,
      username: '用户名',
      password: '密码',
      footnote:
        '你的浏览器会提供为 Lineup 地址保存的登录信息；密码管理器扩展（1Password、Bitwarden 等）可让你搜索该网站的登录信息。只在页面中输入一次，绝不保存。',
      send: '填写',
      sending: '正在填写…',
      vault: (name: string) => `用 ${name} 填写`,
      filled: '已填入浏览器页面。',
      empty: '请输入或选择用户名或密码。',
      tapField: '远程浏览器的页面上没有登录框：请先打开网站的登录页面。',
      chatFootnote: '先填邮箱，如果网站在下一页要密码就再填密码，然后提交表单：你一直留在聊天里。',
      chatDone: (site: string) => `好了：${site} 的登录信息已填写并提交。`,
      chatEmailOnly: (site: string) => `${site} 只填了邮箱：密码页面没有出现。`,
      originChanged: '打开此面板后页面已换到另一个网站：没有输入任何内容。请重新打开。',
      inFrame: '该输入框位于页面的框架中：没有输入任何内容。',
      insecure: '此页面不安全（没有 https）：从不在这里填写登录信息。',
      untrusted: '要在此浏览器中填写登录信息，需要先用它的通行密钥验证，或使用 Apple 应用。',
      noLogin: '保险库中没有此网站的登录信息。',
      severalLogins: '保险库中有此网站的多个登录信息：只保留一个。',
      checking: '正在查看网站是否需要验证码…',
      codeTitle: '输入验证码',
      codeLabel: '验证码',
      codeHelp: '网站需要验证码（短信、应用或邮件）。只在页面中输入一次，绝不保存。',
      codeSend: '发送验证码',
      codeStill: '网站仍在要求验证码：请检查后重试。',
      codeMissing: '页面上已没有验证码输入框：未输入任何内容。',
      chatWaitingCode: (site: string) => `我在 ${site} 的登录已填写，网站正在等待验证码。`,
      failed: '填写失败，请稍后再试。',
    },
    configure: {
      action: '配置',
      actionFor: (label: string) => `配置${label}`,
      needs: '所需条件',
      save: '保存',
      saving: '正在保存…',
      saved: (label: string) => `已保存“${label}”`,
      savedRestart: (label: string) => `已保存“${label}”：将在服务器下次启动时生效。`,
      secretSet: '•••• 已设置',
      replace: '替换',
      remove: '移除',
      keep: '保留当前值',
      removed: '保存时移除。',
      undo: '撤销',
      secretPlaceholder: '粘贴到这里',
      fromServer: '在服务器上设置',
      optional: '可选',
      required: '此项必填。',
      range: (min: number, max: number) => `请输入 ${min} 到 ${max} 之间的数字。`,
      number: '请输入整数。',
      add: '添加',
      addItem: '添加一项',
      removeItem: (label: string) => `移除${label}`,
      empty: '暂无。',
      openAccounts: '打开“账户”',
      signedIn: '已有一个可写入的邮箱。',
      test: '测试连接',
      testing: '正在测试…',
      unsupported: '此设置需在服务器上更改。',
      failed: '服务器无法加载这些设置。',
    },
    connectors: {
      signIn: '登录服务',
      signInFooter: '适用于在浏览器中登录的服务（如 Qonto）：登录由服务器保存，应用从不保存。',
      name: '简称',
      label: '显示名称',
      url: 'MCP 服务器地址',
      scope: 'Scope',
      scopeHelp: '留空：使用服务要求的 scope。',
      clientId: '客户端 ID',
      clientIdHelp: '仅当服务给了你一个时填写。',
      writes: '修改',
      readOnly: '只读',
      onMyYes: '经我同意',
      start: '打开登录页面',
      starting: '正在打开…',
      openPage: '打开登录页面',
      waiting: '请在新打开的标签页中完成登录，然后回到这里。',
      blocked: '浏览器阻止了新标签页：请用此链接打开页面。',
      connectedAs: (account: string) => `已以 ${account} 身份连接`,
      connectedOn: (day: string) => `连接于 ${day}`,
      connected: '已连接',
      justConnected: (name: string, account: string | null) => (account ? `${name} 已以 ${account} 身份连接。` : `${name} 已连接。`),
      disconnect: '断开连接',
      disconnectFor: (name: string) => `断开 ${name}`,
      disconnectTitle: (name: string) => `断开 ${name}？`,
      disconnectMessage: '服务器将移除此连接器，并在服务允许时撤销其登录。',
      revoked: (name: string) => `${name} 已断开，其登录已撤销。`,
      notRevoked: (name: string) => `${name} 已断开。请同时在该服务的页面上移除访问权限。`,
    },
    callback: {
      title: '登录服务',
      working: '服务器正在完成登录…',
      connected: (name: string, account: string | null) => (account ? `${name} 已以 ${account} 身份连接。` : `${name} 已连接。`),
      restart: '服务器下次启动后，助手即可使用。',
      declined: '登录在服务的页面上被拒绝。',
      missing: '此页面没有带回服务的任何响应。',
      failed: '服务器无法完成登录。',
      close: '你可以关闭此标签页。',
      back: '返回功能',
    },
    trust: {
      action: '电脑',
      actionFor: (label: string) => `${label} 的电脑`,
      title: '自动运行的交接',
      intro: '只有每台电脑本身能够允许。在这里你只能发出请求：请求会出现在那台电脑上，并附上要在那里运行的命令。',
      fingerprint: (signer: string, fingerprint: string) => `服务器密钥（${signer}）：${fingerprint}`,
      empty: '还没有电脑发布其密钥。',
      status: {
        none: (computer: string) => `未在 ${computer} 上允许`,
        waiting: (computer: string) => `等待 ${computer} 批准`,
        approved: (computer: string) => `已在 ${computer} 上批准`,
        refused: (computer: string) => `已在 ${computer} 上拒绝`,
        withdrawn: (computer: string) => `已撤回对 ${computer} 的请求`,
        outdated: (computer: string) => `服务器密钥已更改：请再次请求 ${computer}`,
      } as Record<string, (computer: string) => string>,
      unknown: (computer: string) => `${computer} 状态未知`,
      ask: (computer: string) => `请求 ${computer}`,
      asked: (computer: string) => `请求已发送到 ${computer}。`,
      approveThere: (computer: string) => `请在 ${computer} 上批准：下次会话时，它的交接列表会显示此请求。`,
      openHandoff: (computer: string) => `请在 ${computer} 上打开该交接。`,
      approveOn: (computer: string) => `如要允许，请在 ${computer} 上运行：`,
      refuseOn: '如要拒绝：',
      copy: '复制',
      copied: '已复制。',
      copyFailed: '剪贴板不可用。',
      withdraw: '撤回请求',
      withdrawn: (computer: string) => `已撤回对 ${computer} 的请求。`,
      noKey: '尚未发布密钥：请在那台电脑上运行 handoff.sh key。',
      failed: '服务器无法读取电脑列表。',
    },
    restart: {
      needed: '有些更改需等待服务器重启后生效。',
      manual: '请重启服务器以应用更改。',
      action: '重启',
      confirmTitle: '要重启服务器吗？',
      get confirmMessage() {
        return `${assistantName()} 将在约一分钟内无法响应，之后会带着你的设置回来。`;
      },
      started: '服务器正在重启…',
      failed: '服务器无法重启。',
    },
    serverAdd: {
      action: '添加到服务器',
      actionFor: (label: string) => `添加到服务器：${label}`,
      confirmTitle: '要添加到服务器吗？',
      confirm: '添加',
      progress: '服务器上',
      restarting: '服务器正在重启…',
      done: (label: string) => `${label}：已添加到服务器`,
      failed: '服务器无法添加。',
    },
  },

  mainChannels: {
    title: '主聊天',
    get footer() {
      return `${assistantName()} 会在这里给你发消息、向你提问。以第一个回答为准。`;
    },
    lastOne: '至少需要一个。',
    notConfigured: '未设置',
    off: '此 hub 尚不支持选择主聊天。',
    refused: 'hub 拒绝了此选择：至少需要一个已设置的聊天。',
  },

  confidential: {
    title: '机密工作',
    footer: '凡是提到这些网站、仓库或电脑的内容都会归为工作（Pro）：不会出现在个人空间、这部手机的通知中，也不会出现在助手别处的摘要里。',
    hosts: {
      title: '网站',
      help: '网站名称（例如 intranet.example.com）：其子域名同样适用。',
      placeholder: 'intranet.example.com',
    },
    repos: {
      title: '仓库',
      help: '格式为 所有者/名称 的仓库（例如 acme/api）。',
      placeholder: 'acme/api',
    },
    machines: {
      title: '电脑',
      help: '此 hub 看到的电脑名称（例如 work-pc）。',
      placeholder: 'work-pc',
    },
    empty: '暂无。',
    add: '添加',
    remove: (name: string) => `移除 ${name}`,
    off: '此 hub 尚不支持设置机密工作。',
    refused: 'hub 拒绝了此名称：请检查其格式。',
  },

  updates: {
    title: '更新',
    mode: '新版本',
    modes: { ask: '每次都询问', auto: '自动', never: '从不' },
    get footer() {
      return `每天一次，在 9:00 到 20:00 之间，${assistantName()} 会查看是否有新版本。设为自动时，它会自行安装；否则会在主聊天中向你提议。`;
    },
    current: (version: string) => `服务器版本：${version}`,
    latest: (version: string) => `新版本：${version}`,
    upToDate: '服务器已是最新。',
    install: '安装',
    installing: '正在安装…',
    installed: '已请求安装',
    byHand: '此服务器需要手动更新。',
    status: {
      done: (version: string) => `上次更新：${version}，已完成。`,
      rolled_back: (version: string) => `更新到 ${version} 未成功：服务器已回到之前的版本。`,
      failed: (version: string) => `无法更新到 ${version}。没有任何改动。`,
      broken: (version: string) => `更新到 ${version} 失败，回退也失败了：服务器需要检查一下。`,
    },
    off: '此 hub 尚不能管理自己的更新。',
    refused: '这个版本已不是要安装的版本，或已有安装正在进行。',
  },

  featureOff: {
    title: (label: string) => `“${label}”已在你的 hub 上关闭`,
    titleUnknown: '此功能已在你的 hub 上关闭',
    switchable: '你可以重新开启：它保存的一切都会回来。',
    turnOn: '重新开启',
    turningOn: '正在开启…',
    allFeatures: '查看功能',
  },

  mailSend: {
    off: 'hub 上尚未设置邮件发送。',
    get intro() {
      return `只有当你在那封邮件上点了“发送”，${assistantName()} 才会发送它。每封邮件都需要你单独点一次；不会有任何邮件自行发出。`;
    },
    mailboxes: '邮箱',
    noMailbox: 'hub 上没有配置邮箱。',
    limits: (perHour: number, undo: number) => `每小时最多 ${perHour} 封邮件 · 点按后有 ${undo} 秒可以取消`,
    cannotSend: '此邮箱无法从 hub 发送邮件。',
    recent: '最近发送',
    recentEmpty: '还没有发送过邮件。',
    recentFooter: (days: number) => `最近 ${days} 天的发送记录。`,
    to: (who: string) => `收件人：${who}`,
    cc: (who: string) => `抄送：${who}`,
    attachments: (n: number) => `${n} 个附件`,
    noSubject: '（无主题）',
    status: { sent: '已发送', failed: '失败', cancelled: '已取消', held: '等待发送', unknown: '未知状态' },
    sentCopy: {
      saved: '已在“已发送”中保留副本',
      by_provider: '邮件服务商保留了副本',
      not_saved: '“已发送”中没有副本',
    },
    draft: { in_trash: '草稿已移到废纸篓', kept: '草稿已保留' },
  },

  approvals: {
    off: 'hub 不保存授权。',
    enabled: '不经询问直接执行',
    threshold: '提议前所需次数',
    thresholdValue: (n: number) => `${n} 次批准`,
    explainer:
      '仅限可撤销的操作，仅在你自己的账户中，且始终针对规则设定的目标：同一个文件夹、同一个列表、同一个供应商。关闭后，所有授权都不生效，但会保留。',
    grants: '生效中',
    grantsEmpty: '暂无授权。',
    usesNone: '尚未使用',
    uses: (n: number, last: string) => `已使用 ${n} 次，最近一次：${last}`,
    revoke: '移除',
    revokeTitle: '移除此授权？',
    revokeMessage: (rule: string) => `“${rule}”：${assistantName()} 每次都会问你，也不会再提议不经询问直接去做。`,
    revoked: '授权已移除',
    counting: '计数中',
    count: (count: number, threshold: number) => `${count}/${threshold} 次批准`,
    asked: '已在聊天中询问',
    get countingFooter() {
      return `达到阈值时，${assistantName()} 会在聊天中问你能否不经询问直接去做。拒绝一次，计数就会归零。`;
    },
    declined: '已拒绝',
    get declinedFooter() {
      return `你已拒绝：${assistantName()} 不会再问。你仍可以在这里允许。`;
    },
    grant: '允许',
    grantTitle: '允许不经询问直接执行？',
    grantMessage: (rule: string) => `${assistantName()} 将可以不问你就${rule}，始终针对同一个目标。`,
    granted: '已授权',
  },
};

export const settingsCopy = localized({ fr, en, es, zh });

// One part each, for the screens that only read it: a module-level `settingsCopy.x` would keep
// the language of the first read.
export const assistantCopy = localized({ fr: fr.assistant, en: en.assistant, es: es.assistant, zh: zh.assistant });
export const followUpsCopy = localized({ fr: fr.followUps, en: en.followUps, es: es.followUps, zh: zh.followUps });
export const sentinelCopy = localized({ fr: fr.sentinel, en: en.sentinel, es: es.sentinel, zh: zh.sentinel });
export const featuresCopy = localized({ fr: fr.features, en: en.features, es: es.features, zh: zh.features });
export const featureOffCopy = localized({ fr: fr.featureOff, en: en.featureOff, es: es.featureOff, zh: zh.featureOff });
export const approvalsCopy = localized({ fr: fr.approvals, en: en.approvals, es: es.approvals, zh: zh.approvals });
export const mailSendCopy = localized({ fr: fr.mailSend, en: en.mailSend, es: es.mailSend, zh: zh.mailSend });
export const mainChannelsCopy = localized({
  fr: fr.mainChannels,
  en: en.mainChannels,
  es: es.mainChannels,
  zh: zh.mainChannels,
});
export const confidentialCopy = localized({
  fr: fr.confidential,
  en: en.confidential,
  es: es.confidential,
  zh: zh.confidential,
});
export const updatesCopy =localized({ fr: fr.updates, en: en.updates, es: es.updates, zh: zh.updates });
