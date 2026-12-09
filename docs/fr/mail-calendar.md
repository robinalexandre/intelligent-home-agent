---
source: docs/mail-calendar.md
source-sha256: 894a4bf5ee13fcceb5d89dac9555b152348c7dfc206608f48d5f16d60d8e4e2b
---

# Mails, agenda et contacts

| | |
|---|---|
| **Ce que ça fait** | Lit vos boîtes mail (IMAP), vos agendas (CalDAV) et les anniversaires de vos contacts (CardDAV), et vous signale un mail important dès qu'il arrive. Si vous l'autorisez : brouillons, drapeaux, classement des mails, nouveaux événements dans l'agenda, et un brouillon envoyé sur votre geste (SMTP). Il ne supprime jamais un mail, et n'en envoie jamais un de lui-même. |
| **Ce qu'il vous faut** | Un fournisseur qui propose ces standards avec un mot de passe d'application : iCloud, Gmail (mail), Fastmail, Nextcloud, la plupart des hébergeurs. Outlook.com, Microsoft 365 et Google Agenda se connectent par OAuth depuis l'écran Comptes de l'app Lineup ([accounts.md](accounts.md)). |
| **Réglages** | L'écran Comptes de l'app Lineup, ou `MAIL_ACCOUNTS`, `MAIL_REALTIME`, `MAIL_SEND`, `CALDAV_URL` / `CALDAV_USERNAME` / `CALDAV_PASSWORD`, `CALDAV_WRITE`, `CARDDAV_URL` ; les rubriques `mail` et `calendar` de l'assistant d'installation. Tous les réglages : [settings.md](../settings.md#mail-and-calendar). |
| **Vérifier que ça marche** | `get_recent_emails` et `get_calendar_events` figurent parmi les outils du journal de démarrage ; demandez « qu'est-ce que j'ai aujourd'hui ? », « un mail de ma banque cette semaine ? ». Avec `MAIL_REALTIME`, le journal affiche `Mail watch: <account> is now idle` pour chaque boîte surveillée. Avec un compte qui peut envoyer, `send_email_draft` figure parmi les outils ; allumez l'envoi pour lui dans l'app Lineup, puis demandez « envoie ce brouillon à Sam ». |
| **Vérifié** | Essayé sur le vrai service : iCloud (mail, agenda, contacts) et Gmail (mail). Pas essayé : Fastmail, Nextcloud et les autres serveurs ([plus bas](#ce-qui-a-été-essayé)). La surveillance des mails (IDLE) n'a tourné que contre un faux serveur IMAP, dans les tests. L'envoi (SMTP) n'a tourné que contre des serveurs SMTP et IMAP simulés, dans les tests : jamais encore chez un vrai fournisseur. |

L'assistant lit vos boîtes mail par IMAP, vos agendas par CalDAV et les anniversaires de
vos contacts par CardDAV. Ce sont des standards ouverts : tout fournisseur qui les
propose avec un mot de passe convient. Par défaut, il ne fait que lire. L'écriture
(brouillons, drapeaux, classement, nouveaux événements) se choisit compte mail par compte
mail, et à part pour l'agenda ; envoyer un brouillon est un autre choix, compte par compte,
en plus de l'écriture.

`python3 scripts/setup.py` vous demande tout cela (les rubriques `mail` et `calendar` de
son menu) ; les réglages sont décrits plus bas pour
le faire à la main. Avec l'app Lineup, son écran Comptes les ajoute, les met en pause et
les retire aussi, et connecte les comptes Google et Microsoft par OAuth ([accounts.md](accounts.md)).

## Ce que fait l'assistant

| | En lecture seule (par défaut) | Avec l'écriture allumée |
|---|---|---|
| Mail | Liste les mails récents de tous les dossiers (boîte de réception, vos dossiers, la corbeille), cherche par expéditeur, destinataire, objet ou texte, mails envoyés compris, et lit un mail en entier. Ses pièces jointes sont gardées pour la conversation. | Enregistre un brouillon dans votre dossier Brouillons, avec des fichiers joints ; modifie ou supprime un brouillon ; met un drapeau sur un mail ; range un mail dans un de vos propres dossiers, du même compte ou d'un autre ; crée un dossier. |
| Agenda | Les événements d'un jour ou d'une période, de tous les agendas ou de ceux que vous nommez. | Ajoute un événement dans un agenda. |
| Contacts | Les anniversaires, affichés comme des événements sur la journée entière dans l'agenda. | Rien : les contacts ne sont jamais modifiés. |

Ce qu'il ne fait jamais, quels que soient les réglages :

- **Il n'envoie jamais un mail de lui-même.** Un brouillon attend dans votre app de mail ;
  vous le relisez et vous appuyez sur Envoyer. Là où vous avez allumé
  [l'envoi](#envoyer-un-mail), il peut aussi envoyer un brouillon, mais seulement une fois
  que vous avez touché Envoyer pour ce mail précis, affiché en entier.
- **Il ne supprime jamais un mail** et n'en met jamais un dans la corbeille, les
  indésirables, les envoyés ou les brouillons. Il ne range que dans vos propres dossiers.
- Un brouillon qu'il remplace ou supprime part dans la corbeille du compte, où vous pouvez
  le récupérer. Quand le serveur ne sait pas y déplacer un seul message, le brouillon
  reste où il est.
- Lire ne marque jamais un mail comme lu (les dossiers sont ouverts en lecture seule, le
  contenu est récupéré avec `BODY.PEEK`).
- Il ne modifie ni ne supprime jamais un événement de l'agenda, et n'invite jamais
  personne.

### Quand il demande d'abord

Les mails, les brouillons et les événements sont écrits par d'autres : une demande qui a lu
un contenu extérieur (un mail, une page web…) devient *non sûre*. Les écritures ci-dessous attendent alors votre accord : elles
sont listées sous la réponse avec leur contenu exact, et ne se font que si votre message
suivant les approuve ([Modèle de sécurité](README.md#le-modèle-de-sécurité)).

| Action | Se fait tout de suite | Attend votre accord |
|---|---|---|
| Enregistrer un nouveau brouillon | toujours (rien ne part : c'est un brouillon) | |
| Mettre un drapeau sur un mail | dans une demande qui n'a rien lu | après toute lecture |
| Ajouter un événement à l'agenda | dans une demande qui n'a rien lu | après toute lecture (une invitation, un mail) |
| Ranger un mail dans un dossier | dans une demande qui n'a rien lu, quand vous l'avez demandé | après toute lecture ; jamais de lui-même dans une tâche programmée |
| Créer un dossier de mail | | toujours |
| Modifier ou supprimer un brouillon | | toujours |
| Envoyer un brouillon | jamais | toujours, et seulement sur votre geste sur la carte ou l'option de ce mail |

Chaque brouillon enregistré est signalé sous la réponse par le code, avec ses
destinataires et ses fichiers. Quand un brouillon contient des fichiers et que la demande
a lu du contenu écrit par d'autres, cette note vous demande aussi de vérifier les
destinataires avant l'envoi.

### Ce que vous avez déjà fait

Avant qu'une écriture se fasse ou attende votre accord, l'assistant regarde ce que vous
avez déjà fait, et ne fait rien si c'est déjà là :

- un brouillon pour la même personne avec le même objet (sans ses marques Re:/Fwd:), ou le
  même mail envoyé dans les 14 derniers jours : le brouillon n'est pas enregistré ;
- un événement ce jour-là dans n'importe lequel de vos agendas (pas seulement ceux qu'il
  lit) qui commence à moins de 30 minutes d'écart, ou dont le titre nomme la même chose ou
  le même lieu : l'événement n'est pas ajouté.

`check_email_answered` lui dit si vous avez déjà répondu à quelqu'un (ce que vous lui avez
envoyé depuis l'arrivée de son mail, et vos brouillons pour lui), avant de vous dire de
répondre. Si vous voulez quand même un second brouillon, dites-le : l'assistant passe
alors `even_if_done`.

## Mail

```bash
MAIL_ACCOUNTS=[{"name":"Personal","host":"imap.example.com","username":"me@example.com","password":"app-password","write":true}]
```

Une liste JSON sur une seule ligne, un objet par compte :

| Champ | Par défaut | Signification |
|---|---|---|
| `name` | obligatoire | Nom court que l'assistant donne au compte (« Perso », « Travail »). |
| `host`, `port` | obligatoire, `993` | Le serveur IMAP, en TLS. |
| `username`, `password` | obligatoire | L'identifiant. Utilisez un mot de passe fait pour une seule app, voir plus bas. |
| `write` | `false` | `true` permet à l'assistant d'enregistrer des brouillons, de mettre des drapeaux et de ranger dans ce compte. |
| `address` | l'identifiant | L'adresse d'expéditeur des brouillons, quand vous vous connectez avec un identifiant qui n'est pas votre adresse. |
| `mailbox` | `INBOX` | La boîte de réception. |
| `drafts`, `sent`, `trash` | trouvés tout seuls | Les noms exacts des dossiers, seulement quand l'assistant se trompe (voir « Dossiers spéciaux »). |
| `realtime` | `true` | `false` exclut ce compte des [nouveaux mails dès leur arrivée](#les-nouveaux-mails-dès-leur-arrivée) : ses mails ne sont alors lus que par vos tâches et quand vous le demandez. |
| `send` | `false` | `true` permet à l'assistant d'[envoyer un brouillon](#envoyer-un-mail) de ce compte sur votre geste ; il faut `write`. L'interrupteur du compte dans l'app Lineup l'emporte dès que vous vous en êtes servi. |
| `smtp_host`, `smtp_port` | le serveur IMAP avec `imap.` changé en `smtp.`, `587` | Le serveur d'envoi SMTP : `587` avec STARTTLS, ou `465` en TLS dès le départ. |
| `smtp_username`, `smtp_password` | l'identifiant IMAP | Seulement quand le fournisseur veut un autre identifiant pour l'envoi. |
| `sent_copy` | oui, sauf sur Gmail | Si l'assistant garde ce qu'il a envoyé dans le dossier Envoyés ; `false` pour un fournisseur qui l'y range lui-même. |
### Fournisseurs

Utilisez un *mot de passe d'application* : un mot de passe à part pour un seul programme,
que vous pouvez révoquer sans changer le vôtre. La plupart des fournisseurs l'exigent dès
que la validation en deux étapes est activée, et refusent votre mot de passe habituel en
IMAP.

| Fournisseur | Serveur | Comment obtenir le mot de passe | Remarques |
|---|---|---|---|
| iCloud Mail | `imap.mail.me.com` | [account.apple.com](https://account.apple.com) > Connexion et sécurité > Mots de passe pour app. L'identification à deux facteurs doit être activée. | L'identifiant est votre adresse iCloud Mail, ou seulement la partie avant le `@` quand l'adresse complète est refusée ; dans ce cas, renseignez `address` pour que les brouillons portent le bon expéditeur. Le même mot de passe sert pour l'agenda et les contacts. |
| Gmail | `imap.gmail.com` | [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords). La validation en deux étapes doit être activée. | Indisponible pour les comptes inscrits au Programme Protection Avancée, et un administrateur Google Workspace peut désactiver les mots de passe d'application. |
| Fastmail | `imap.fastmail.com` | Settings > Privacy & Security > App passwords > New app password, avec l'accès au mail (et aux agendas et contacts pour s'en servir aussi). | |
| Un autre fournisseur ou votre propre serveur | son serveur IMAP | Un mot de passe d'application si le fournisseur en propose, sinon le mot de passe du compte. | Port 993 en TLS uniquement : STARTTLS sur le port 143 n'est pas pris en charge. Le certificat du serveur et son nom sont toujours vérifiés (un certificat auto-signé est refusé). |
| Outlook.com, Microsoft 365 | `outlook.office365.com` | Aucun : ils n'acceptent que OAuth. Ajoutez le compte dans l'écran Comptes de Lineup, qui se connecte chez Microsoft ([accounts.md](accounts.md#microsoft)). | Connexion par XOAUTH2. |

### Ce qui change d'un fournisseur à l'autre, et comment c'est géré

L'assistant regarde ce que dit le serveur plutôt que le nom du fournisseur : un serveur
absent de la liste suit donc les mêmes règles.

- **Dossiers spéciaux** (brouillons, envoyés, corbeille, indésirables). Trouvés grâce aux
  marques que le serveur leur met (SPECIAL-USE, RFC 6154 : Gmail, Fastmail, iCloud et la
  plupart des serveurs actuels), puis par leurs noms habituels en anglais, français,
  allemand, espagnol, italien et néerlandais (« Sent Messages » et « Deleted Messages »
  sur iCloud, « Brouillons », « Papierkorb »…). Si les vôtres s'appellent autrement,
  nommez-les dans le compte : `"drafts":"To finish"`, `"sent":"Outgoing"`,
  `"trash":"Bin"`. Un dossier nommé là n'est jamais un endroit où ranger des mails. Si
  aucun dossier de brouillons n'est trouvé ni nommé, les brouillons vont dans `Drafts`.
- **Séparateur de dossiers.** Les sous-dossiers s'écrivent `Parent/Child` sur certains
  serveurs et `Parent.Child` sur d'autres ; l'assistant lit le séparateur sur le serveur.
  Sur les serveurs qui rangent tous les dossiers sous la boîte de réception
  (`INBOX.Invoices`), les nouveaux dossiers y vont aussi.
- **Libellés Gmail.** Dans Gmail, un dossier est un libellé et « Tous les messages »
  contient tous les mails. L'assistant reconnaît Gmail à une capacité que le serveur
  annonce (`X-GM-EXT-1`), pas à son nom d'hôte. Il lit alors la boîte de réception, « Tous
  les messages » (sauf ce qui est dans la boîte de réception, les envoyés, les brouillons,
  les chats, la corbeille et le spam) et la corbeille, pour qu'un mail n'apparaisse qu'une
  fois. Ranger un mail archivé lui ajoute le libellé et le laisse dans « Tous les
  messages ». Les dossiers propres à Gmail (`[Gmail]/...`) peuvent porter des noms dans
  votre langue ; ils sont trouvés par leurs marques.
- **Ranger d'un compte à l'autre.** Le mail est copié dans le dossier de l'autre compte
  avec sa date et son état lu ou non lu, la copie est vérifiée, et seulement ensuite
  l'original est archivé, quand son serveur a une archive qui garde tout (« Tous les
  messages » de Gmail). Sur les autres serveurs, l'original reste où il était : rien
  n'est supprimé pour terminer un déplacement.
- **Déplacer.** Avec la commande `MOVE` du serveur quand elle existe ; sinon copie, puis
  suppression de ce seul mail (`UID EXPUNGE`) ; sur un serveur qui n'a ni l'un ni
  l'autre, le mail est copié et l'original reste.
- **Chercher.** Un seul terme de recherche avec des accents à la fois (une limite de la
  commande de recherche d'IMAP), et le destinataire doit être écrit sans accents. Une
  recherche parcourt tous les dossiers et peut prendre une minute sur une grosse boîte.
- **Limites de connexions.** Les fournisseurs limitent le nombre de connexions simultanées
  par compte (15 sur Gmail, celle de votre téléphone comprise). L'assistant en ouvre au
  plus quatre par compte et patiente un peu quand le serveur dit qu'il est plein.

### Relances

Avec un compte en `"write":true` et une discussion (WhatsApp ou Telegram), l'assistant
peut relancer un mail qui attend une réponse (un devis, un propriétaire, une
administration). Après avoir enregistré un tel brouillon, il propose `follow_up_email`,
qui attend votre accord comme toute écriture ; vous pouvez aussi en demander une pour un
mail déjà envoyé.

À partir de là, le code surveille, toutes les demi-heures entre 8 h et 21 h :

- tant que vous ne l'avez pas envoyé : le dossier Envoyés de chaque compte, à la recherche
  d'un mail à cette adresse avec le même objet (sans ses `Re:` et `Fwd:`). S'il n'est pas
  envoyé sous 14 jours, la relance est abandonnée sans rien dire ;
- une fois envoyé et `FOLLOW_UP_DAYS` (5) jours passés : les boîtes de réception, à la
  recherche de tout mail de cette adresse depuis. S'il y en a un, la relance se clôt sans
  rien dire. S'il n'y en a pas : un choix dans la discussion, « Prépare une relance »,
  « Attends 3 jours », « Laisse tomber ».

« Prépare une relance » lance une demande que le code écrit d'après ce qu'il a gardé
(jamais d'après un mail) : l'assistant lit votre mail et enregistre une courte relance
pour cette seule adresse, dans le même fil ; un brouillon pour quelqu'un d'autre attend
votre accord. Rien n'est envoyé : la relance attend dans vos brouillons. « Laisse tomber
la relance pour Sam » ou « qu'est-ce que tu relances ? » marchent à tout moment. Les
relances sont gardées dans `DATA_DIR/followups.json` ; `FOLLOW_UPS=false` les éteint.

Sans discussion, pas de relances : la question demande une réponse à toucher.

### Les nouveaux mails dès leur arrivée

**En clair.** Votre serveur de mail prévient l'assistant dès qu'un mail arrive dans votre
boîte de réception : un mail qui compte (quelqu'un qui attend une réponse, de l'argent,
une échéance, un rendez-vous, un colis) vous parvient en moins d'une minute au lieu
d'attendre le prochain point. Les lettres d'information et les notifications ne vous sont
jamais signalées, et quand rien ne compte, vous n'entendez rien. Ce que le mail invite à
faire (un brouillon, le ranger, un événement) est seulement proposé : cela attend votre
accord, comme après n'importe quel mail. Vos propres tâches (le point du matin, une tâche
qui range les factures) continuent comme avant, et ne vous reparlent jamais d'un mail
dont vous avez déjà entendu parler.

C'est allumé par défaut dès qu'il y a une boîte mail et un moyen de vous joindre (une
discussion ou ntfy), entre 7 h et 22 h (`MAIL_REALTIME_FROM_HOUR`,
`MAIL_REALTIME_TO_HOUR`) ; ce qui arrive la nuit est laissé à vos tâches, à commencer par
le point du matin. `MAIL_REALTIME=false` l'éteint, `"realtime":false` dans un compte
exclut celui-là. Avec le hub, l'app Lineup l'affiche parmi les fonctionnalités
(`mail_realtime`) et peut l'éteindre pour le prochain démarrage.

**Comment ça marche.** Pour chaque compte, l'assistant garde une connexion IMAP ouverte
sur la boîte de réception, en lecture seule (`EXAMINE`), en `IDLE` (RFC 2177) : le serveur
envoie `EXISTS` quand un message arrive. L'assistant demande alors seulement les nouveaux
UID et leur `Message-ID`, attend 20 secondes pour qu'une rafale arrive d'un coup, et
transmet le compte et l'identifiant de chacun (jamais leur texte) au même type
d'exécution qu'une tâche récurrente : elle démarre *non sûre*, les lit avec
`read_email`, et répond `NOTHING_NEW` quand aucun ne compte, ce qui n'envoie rien.

- **Une connexion par compte**, en plus des quatre que l'assistant peut ouvrir pour lire
  (Gmail en autorise 15). Elle dort dans la connexion réseau : aucune interrogation
  régulière. `IDLE` est renouvelé toutes les 24 minutes, sous les 29 minutes après
  lesquelles la RFC permet à un serveur de couper un client inactif.
- **Coupures et redémarrages.** Une connexion perdue est rouverte après 5 secondes, puis
  avec une attente deux fois plus longue à chaque fois, jusqu'à 30 minutes ; une
  connexion refusée est retentée une heure plus tard. Le dernier message vu est gardé dans
  `DATA_DIR/mail-watch.json` : après un redémarrage, ce qui est arrivé entre-temps est
  signalé si l'assistant a été absent moins de 12 heures (les mails plus anciens sont
  laissés à vos tâches). Au plus 20 mails par exécution.
- **Solution de repli.** Un serveur sans `IDLE`, ou qui le refuse, est laissé à vos tâches
  seules (le journal le signale) et réessayé un jour plus tard. Rien ne change pour les
  tâches.
- **Jamais deux fois.** `DATA_DIR/mail-told.json` garde, pendant deux semaines, chaque
  mail par son `Message-ID` (son identifiant dans la boîte quand il n'en a pas) : ceux
  que la surveillance a traités, et ceux que le `get_recent_emails` d'une tâche a listés
  en premier. Dans l'exécution d'une tâche, un mail déjà traité par la surveillance
  arrive marqué `told_in_real_time` : la tâche ne le signale pas à nouveau, mais le range
  quand même si c'est son travail ; un mail qu'une tâche a vu en premier n'est pas
  signalé à nouveau par la surveillance.
- **Les identifiants** ne partent vers le serveur que dans la commande `LOGIN` ; aucune
  ligne du journal ne contient l'identifiant, le mot de passe ou la réponse du serveur à
  une connexion refusée.

| Fournisseur | Envoi immédiat par IMAP (`IDLE`) | Remarques |
|---|---|---|
| iCloud Mail | oui | Mot de passe pour app, comme pour la lecture. |
| Gmail | oui | Mot de passe d'application ; IMAP doit être activé dans les paramètres de Gmail. L'envoi immédiat propre à Gmail (Pub/Sub) demande un projet Google Cloud et OAuth : pas utilisé, IDLE donne la même minute. |
| Fastmail, Yahoo, la plupart des hébergeurs (Dovecot, Cyrus) | oui | Mot de passe d'application. |
| Outlook.com, Hotmail, Microsoft 365 | oui | Connecté depuis l'écran Comptes de Lineup (XOAUTH2). Les notifications de changement de Microsoft Graph ne sont pas utilisées : elles demanderaient un webhook HTTPS public. |
| Un serveur sans `IDLE` | non | Laissé à vos tâches, comme avant. |

### Suggestions de dossier

**En clair.** Quand vous lisez un mail de votre boîte de réception, l'assistant vous
propose l'un de vos dossiers pour lui : « Ranger dans « Sam Lee » ? », ou « Créer
« Locataires/Jo Park » et y ranger ? » quand il revient clairement à une nouvelle personne
à côté des dossiers que vous tenez déjà pour d'autres comme elle. Un geste le range (en
créant d'abord le dossier), un geste l'écarte ; rien ne bouge sans votre geste, et un
expéditeur écarté n'a plus de suggestion pendant 30 jours. Les newsletters, les
notifications et les adresses « no-reply » n'en ont jamais.

**Où vous la voyez.** Dans la discussion, quand l'assistant vous montre un mail (il l'a lu
avec `read_email` à votre demande), la suggestion attend sous sa réponse comme toute action
après un mail : la carte de l'app (Tout accepter le range, le dossier créé d'abord), un
choix dans WhatsApp ou Telegram, ou « oui » dans un nouveau message. Refusée là, son
expéditeur est écarté. L'app Lineup peut aussi demander la suggestion d'un mail et
l'afficher sous l'en-tête du mail avec Accepter et une croix
([API du hub §23](../hub-api.md#23-mail-folder-suggestions)). Aucune des apps n'a encore
d'écran qui affiche un mail : la route est là pour lui.

**Comment le dossier est choisi**, le moins coûteux d'abord, et rien quand aucune étape
n'est sûre :

1. **Le fil** : un mail précédent de la même conversation est dans un dossier.
2. **L'expéditeur** : la plupart (60 %) des mails de cette adresse que vous avez rangés
   sont dans un même dossier.
3. **Le domaine**, sauf celui d'un fournisseur public (Gmail, iCloud, Outlook…) : au
   moins deux de ses mails, dont 70 % dans un même dossier.
4. **Un nom** : un seul dossier porte le nom de l'expéditeur (« Sam Lee » pour Sam Lee) ou
   de son domaine (« Acme » pour acme.example).
5. **Le modèle, une fois**, pour le reste : avec la liste de vos dossiers et l'expéditeur,
   l'objet et les 300 premiers caractères du mail, il répond l'un des dossiers, un nouveau
   sous-dossier d'un dossier qui en contient déjà, ou rien (la plupart des mails).
   `MAIL_FOLDER_MODEL` choisit le modèle, `LLM_MODEL` sinon ; avec un abonnement Claude,
   l'appel passe par l'abonnement.

Ce qui a été rangé où est lu dans vos dossiers eux-mêmes, une fois par jour : les en-têtes
`From` et `Message-ID` des 200 mails les plus récents de chaque dossier de chaque compte
en `"write":true`, gardés dans `DATA_DIR/mail-folder-index.json`. Un mail Gmail peut se
voir proposer un dossier iCloud : il est alors rangé comme `move_email` le fait entre deux
comptes (copié, vérifié, archivé dans Gmail). Seuls les mails d'une boîte de réception ont
une suggestion, jamais un mail déjà rangé, ni les vôtres.

**Ce que l'assistant peut faire, et ce qu'il ne fait pas.** La suggestion est calculée par
le code et, pour la dernière étape seulement, à partir de ce que le modèle répond sur le
mail, qui est écrit par quelqu'un d'autre : sa réponse ne peut nommer que l'un de vos
dossiers ou un nouveau sous-dossier à côté de ceux qui existent, et elle ne s'exécute que
sur votre geste, exactement comme affichée. Dans la discussion, elle attend comme toute
écriture après une lecture (`create_email_folder`, puis `move_email`) : jamais dans une
tâche planifiée, au plus une par demande, et rangée tout de suite seulement sous une règle
que vous avez donnée pour tout le dossier, quand le dossier vient de votre propre
historique de classement et que le mail ne contient aucun mot adressé à un assistant.
Toutes les règles du classement
restent : jamais la corbeille, les indésirables, les envoyés ni les brouillons, rien n'est
supprimé.

**Des suggestions aux règles.** Acceptez deux fois le même dossier pour les mails d'un
expéditeur (dans la discussion ou l'app) et le code propose, une fois : « Toujours ranger
les mails de sam@example.com dans « Locataires/Sam » ? ». Oui crée un [accord
permanent](standing-approvals.md) pour cet expéditeur seulement, par le même mécanisme et
les mêmes contrôles que les autres ; non veut dire qu'il n'est plus jamais proposé. Pour
l'instant, une telle règle vous propose encore chaque mail de cet expéditeur d'un geste :
un From se falsifie, alors elle ne range jamais seule ([pourquoi](standing-approvals.md)).
L'écran
Mails de l'app Lineup liste ces règles, ce qu'elles ont fait ces 30 derniers jours, et
annule un classement ([standing-approvals.md](standing-approvals.md#lécran-mails)).

`MAIL_FOLDER_SUGGESTIONS=false` les éteint ; avec le hub, l'app Lineup les liste parmi les
fonctions (`mail_folders`) et les allume ou les éteint aussitôt. Les expéditeurs écartés
sont gardés dans `DATA_DIR/mail-folder-suggestions.json`.

### Envoyer un mail

**En clair.** Dites « envoie-le à Sam » et l'assistant vous montre le mail en entier (de
qui il vient, À, Cc, Cci, l'objet, le texte et les fichiers) avec un bouton **Envoyer**. Il
ne part que quand vous touchez Envoyer pour ce mail précis. Vous avez alors quelques
secondes pour annuler ; ensuite il part de votre propre serveur de mail, une copie arrive
dans vos Envoyés et le brouillon va à la corbeille. Rien d'autre ne change : l'assistant
n'envoie toujours rien de lui-même.

**L'allumer.** Boîte par boîte, éteint par défaut : allumez-le dans l'app Lineup (Réglages,
Envoi de mails), ou mettez `"send": true` dans le compte (il faut `"write": true`).
L'interrupteur de l'app l'emporte dès que vous vous en êtes servi. `MAIL_SEND=false` éteint
l'envoi pour tous les comptes ; l'app le liste parmi les fonctions (`mail_send`) et peut
l'éteindre aussitôt.

**Ce que l'assistant peut faire, et ce qu'il ne fait pas.**

- **Seulement un brouillon, seulement le vôtre.** `send_email_draft` prend un compte et
  l'identifiant d'un brouillon donné par `list_email_drafts` : il envoie ce qui est dans
  votre dossier Brouillons, octet pour octet tel qu'on vous l'a montré. L'assistant écrit ou
  modifie le brouillon d'abord, comme avant.
- **Seulement sur votre geste sur ce mail.** L'envoi attend toujours, même quand vous l'avez
  demandé dans une demande qui n'a rien lu. Il se fait sur votre geste sur sa propre carte
  dans l'app, ou sur sa propre option du choix WhatsApp ou Telegram : jamais sur un « oui »
  écrit ou dit (un message peut être collé ou dicté), jamais avec un autre mail dans le
  même geste. Un plan que vous avez approuvé, une tâche programmée ou un message venu d'un
  appareil verrouillé peuvent seulement le proposer.
- **Jamais de lui-même.** Aucun [accord permanent](standing-approvals.md) ne peut couvrir
  un envoi, et « demande-moi de moins en moins » n'en compte jamais un. Après avoir lu un
  mail ou une page, l'assistant peut encore proposer un envoi que vous avez demandé ; il
  attend votre geste comme les autres.
- **Exactement ce que vous avez vu.** Quand la carte est faite, le code lit le brouillon et
  garde son SHA-256. À votre geste, il relit le brouillon, et encore une fois au moment où
  il part : un seul octet changé (par vous dans votre app de mail, ou par autre chose) et
  rien n'est envoyé, on vous le dit. Ce qui part est ce brouillon, avec seulement sa date
  mise à maintenant, un Message-ID ajouté quand il n'en a pas, et sa ligne Cci retirée des
  en-têtes (ces adresses le reçoivent quand même).
- **Montré en entier, ou pas du tout.** Chaque destinataire par son adresse seule (un nom
  affiché pourrait passer pour quelqu'un d'autre) avec leur nombre, le texte entier, le
  nom, le type et la taille de chaque fichier. Un brouillon qui ne peut pas être montré en
  entier n'est jamais proposé : plus de 50 destinataires, un texte de plus de 2000
  caractères, une version HTML qui dit autre chose que le texte, un caractère invisible
  où que ce soit dans l'expéditeur, une adresse, l'objet, le texte ou le nom d'un fichier
  (caractères de largeur nulle, inversions bidi qui changent l'ordre d'un texte,
  séparateurs de ligne ; un emoji assemblé par un liant de largeur nulle compte aussi), ou
  une partie qui n'est ni le texte ni un fichier (une image intégrée). Vous les envoyez
  depuis votre app de mail. Rien n'est nettoyé pour l'affichage : guillemets et
  tabulations s'affichent tels quels, si bien que ce que vous approuvez est exactement ce
  qui part.
- **Aucun champ ne peut passer pour un autre.** Dans WhatsApp et Telegram, où le choix
  tient en une ligne de texte, le compte, l'adresse seule de l'expéditeur et chaque
  destinataire viennent d'abord ; puis l'objet, chaque fichier et le texte, chacun entre
  ⟦ ⟧. Un objet comme « Hi; to boss@example.com » s'affiche
  `subject: ⟦Hi; to boss@example.com⟧`, et un brouillon dont l'objet, un nom de fichier
  ou le texte contient ⟦ ou ⟧ (ou un objet avec un saut de ligne) n'est jamais proposé.
  La carte de l'app montre chaque champ à part.
- **Lu en entier quand d'autres l'ont écrit.** Quand la demande qui a proposé l'envoi a lu
  un contenu écrit par d'autres (l'avertissement jaune de la carte) et que le texte est
  replié derrière « Afficher plus », le bouton **Envoyer** de l'app reste grisé tant que
  vous ne l'avez pas déplié une fois. Un mail que vous avez dicté vous-même garde Envoyer
  prêt. Dans WhatsApp et Telegram, un tel mail n'a pas d'option à lui quand sa ligne est
  trop longue pour en tenir une : un court message vous renvoie vers l'app.
- **Quelques secondes pour annuler.** Après votre geste, le mail attend
  `MAIL_SEND_UNDO_SECONDS` (10) : la carte de l'app fait le décompte avec un bouton
  **Annuler** ; dans WhatsApp et Telegram, un choix « Annuler l'envoi / Envoyer
  maintenant » arrive dessous. Une annulation après le départ le dit. Éteindre l'envoi,
  pour la boîte ou pour toutes, annule ce qui attend encore.
- **Une limite.** Au plus `MAIL_SEND_PER_HOUR` (10) mails par heure, tous comptes
  confondus : au-delà, l'assistant garde le brouillon et le dit.
- **Chaque envoi gardé.** Chaque envoi, annulation ou échec est gardé 30 jours dans
  `DATA_DIR/mail-send.json` (à qui, l'objet, les noms des fichiers, comment ça s'est fini ;
  jamais le texte) et listé dans l'app sous Réglages, Envoi de mails.
- **Les erreurs en une ligne.** Une connexion refusée, des destinataires refusés, un serveur
  injoignable : la carte et la discussion le disent en une phrase courte, et rien n'est
  retenté tout seul.

**Comment il est envoyé.** Par la soumission SMTP : le port 587 avec STARTTLS (refusé quand
le serveur n'en propose pas) ou 465 en TLS dès le départ, avec le mot de passe
d'application du compte, sauf si `smtp_username` et `smtp_password` disent autre chose, ou
avec sa connexion OAuth (XOAUTH2) pour une boîte connectée avec Microsoft. Le
serveur est `smtp_host`, ou le serveur IMAP avec `imap.` changé en `smtp.` ; sans l'un ni
l'autre, le compte ne peut pas envoyer. Ensuite une copie est enregistrée dans le dossier
Envoyés, sauf sur Gmail (reconnu à sa capacité `X-GM-EXT-1`), qui range lui-même ce que son
serveur SMTP envoie ; `"sent_copy": false` fait de même pour un autre fournisseur qui le
fait aussi. Le brouillon va à la corbeille du compte, seulement s'il est encore celui qui
est parti.

| Fournisseur | Serveur SMTP | Remarques |
|---|---|---|
| iCloud Mail | `smtp.mail.me.com`, 587 | Le même mot de passe pour app. Quand votre identifiant IMAP n'est que la partie avant le `@`, mettez l'adresse complète dans `smtp_username`. |
| Gmail | `smtp.gmail.com`, 587 ou 465 | Le même mot de passe d'application. Gmail garde la copie dans Envoyés lui-même : l'assistant n'en ajoute pas une seconde. |
| Fastmail | `smtp.fastmail.com`, 587 ou 465 | Le même mot de passe d'application, avec le droit d'envoyer. |
| Un autre fournisseur | son serveur d'envoi | Renseignez `smtp_host` quand son nom n'est pas celui du serveur IMAP avec `smtp.`. |
| Outlook.com, Microsoft 365 | `smtp.office365.com`, 587 | La connexion Microsoft faite dans Comptes (XOAUTH2), avec le mail en lecture et écriture : elle demande alors `SMTP.Send` ([accounts.md](accounts.md#ce-qui-change-pour-lassistant)). Une boîte professionnelle ou scolaire a besoin que son administrateur laisse SMTP AUTH activé. |

Aucun n'a encore été essayé sur le vrai service : les tests font tourner tout le chemin
contre un serveur SMTP simulé et un serveur IMAP simulé.

## Agenda

```bash
CALDAV_URL=https://caldav.example.com/dav/
CALDAV_USERNAME=me@example.com
CALDAV_PASSWORD=app-password
CALDAV_CALENDARS=              # only these, by name; empty: all
CALDAV_WRITE=false             # true: the agent may add events
CALDAV_DEFAULT_CALENDAR=       # where new events go, by name
```

| Fournisseur | `CALDAV_URL` | Mot de passe |
|---|---|---|
| iCloud | `https://caldav.icloud.com` | Un mot de passe pour app, comme pour iCloud Mail. Identifiant : l'adresse mail de votre compte Apple. |
| Fastmail | `https://caldav.fastmail.com/dav/` | Un mot de passe d'application avec l'accès aux agendas. |
| Nextcloud | `https://<your host>/remote.php/dav` | Paramètres > Sécurité > Appareils et sessions > Créer un nouveau mot de passe d'application. |
| Un autre serveur CalDAV (Radicale, Baikal, un hébergeur…) | son adresse DAV | Le mot de passe du compte, ou un mot de passe d'application. |
| Google Agenda, Outlook / Microsoft 365 | | Pas par CalDAV : ajoutez le compte dans l'écran Comptes de Lineup, qui se connecte chez Google ou Microsoft et lit leurs agendas par leurs propres API ([accounts.md](accounts.md)). |

Les nouveaux événements vont dans l'agenda nommé dans `CALDAV_DEFAULT_CALENDAR`. Sans ce
réglage, dans celui que le serveur indique comme agenda par défaut (iCloud et Fastmail le
font ; c'est le réglage de votre téléphone ou du site du fournisseur), et si le serveur
n'en indique aucun, dans le premier agenda qui accepte des événements, parmi ceux de
`CALDAV_CALENDARS` si vous en avez listé. L'assistant dit dans quel agenda l'événement a
été mis.

Un événement a un titre, un début, une fin (une heure, ou une journée pour un événement
sur la journée entière, quand aucune n'est donnée), un lieu et des notes. Les heures sont
dans le fuseau `TIMEZONE`.

Avec plusieurs comptes (l'écran Comptes de Lineup, [accounts.md](accounts.md)), l'agenda
réunit les agendas affichés de tous ; un nouvel événement va dans l'agenda que vous
nommez, sinon dans celui marqué par défaut.

## Anniversaires des contacts

```bash
CARDDAV_URL=https://contacts.example.com
CARDDAV_USERNAME=              # empty: the CalDAV login
CARDDAV_PASSWORD=
```

Les fournisseurs affichent un agenda « Anniversaires » construit à partir de vos
contacts, mais ne le servent généralement pas en CalDAV (iCloud ne le fait pas).
L'assistant lit donc les anniversaires dans les contacts eux-mêmes et les affiche comme
des événements sur la journée entière dans l'agenda, avec l'âge quand le contact a une
année de naissance. Cela marche aussi sans agenda.

| Fournisseur | `CARDDAV_URL` |
|---|---|
| iCloud | `https://contacts.icloud.com` |
| Fastmail | `https://carddav.fastmail.com/dav/` |
| Nextcloud | `https://<your host>/remote.php/dav` |
| Un autre serveur CardDAV | son adresse DAV |
| Google Contacts | Non pris en charge (connexion OAuth). |

Les contacts sont lus au plus toutes les six heures, et seuls les noms et les
anniversaires sont gardés : rien d'autre d'un contact n'atteint le modèle, et aucun
contact n'est jamais modifié.

## Ce qui a été essayé

Le code a d'abord été écrit pour iCloud (mail, agenda, contacts) et Gmail (mail). Les
tests le font tourner contre des serveurs simulés, dont un avec des noms de dossiers à
points sous la boîte de réception et sans marques de dossiers spéciaux. Fastmail,
Nextcloud et les autres serveurs sont gérés grâce aux standards ci-dessus mais n'ont pas
été essayés sur les vrais services : si quelque chose cloche avec le vôtre, les réglages
de dossiers par compte sont la première chose à essayer, et un ticket qui donne le nom du
fournisseur est le bienvenu.
