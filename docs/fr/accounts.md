---
source: docs/accounts.md
source-sha256: 7e54d491ac6f4b5723258ae9a5a9a330ff678deb25ad0a99c78fe603b4773ee2
---

# Comptes : vos boîtes mail, agendas et contacts dans une seule liste

| | |
|---|---|
| **Ce que ça fait** | Liste dans l'app Lineup chaque compte personnel que l'assistant lit (iCloud, Google, Outlook / Microsoft 365, Fastmail, Hostinger, OVHcloud ou tout hébergeur IMAP) : vous en ajoutez un, cochez ce qu'il faut en utiliser (mail, envoi, agendas, anniversaires des contacts), le mettez en pause ou le retirez, sans redémarrage. Google Agenda et les comptes Microsoft se connectent par OAuth ; Gmail et les autres prennent un mot de passe d'application. |
| **Ce qu'il vous faut** | Le hub et l'app Lineup (Apple ou web). Google Agenda et Microsoft se connectent par défaut avec les clients partagés de Lineup ; le propriétaire d'un serveur peut enregistrer les siens ([plus bas](#ce-que-le-propriétaire-du-serveur-met-en-place)). Sans eux, Gmail et les fournisseurs à mot de passe d'application marchent toujours. |
| **Réglages** | `ACCOUNTS_IN_APP` (activé), `GOOGLE_IOS_CLIENT_ID`, `GOOGLE_WEB_CLIENT_ID`, `GOOGLE_WEB_CLIENT_SECRET`, `GOOGLE_MAIL_OAUTH` (avancé, désactivé), `MICROSOFT_CLIENT_ID`, `MICROSOFT_TENANT`. Tous les réglages : [settings.md](../settings.md#mail-and-calendar). |
| **Vérifier que ça marche** | Lineup > Réglages > Comptes liste les comptes de votre `.env`. Ajoutez-en un et cochez son mail : « un mail de ma banque aujourd'hui ? » le lit aussitôt. Mettez-le en pause : l'assistant cesse aussitôt de le lire. |
| **Vérifié** | Pas encore essayé contre Google ni Microsoft : les connexions, Google Agenda, Microsoft Graph et XOAUTH2 (IMAP, et SMTP pour l'envoi) ont été testés contre leurs réponses documentées, enregistrées dans `tests/fixtures/accounts/`. La liste, la reprise du `.env`, la pause, le retrait et l'interrupteur d'envoi ont été testés contre des serveurs simulés. |

## En quelques mots

Lineup > Réglages > **Comptes** montre une carte par compte. Chaque carte dit ce que
l'assistant en utilise :

- **Mail** : le lire, ou le lire et y écrire (brouillons, drapeaux, classement dans vos
  dossiers). Il ne supprime jamais un mail et n'en envoie jamais de lui-même.
- **Envoyer après votre geste** : affiché tant que votre serveur envoie des mails
  (`MAIL_SEND`). C'est le même interrupteur que Réglages > Envoi des mails : un brouillon
  de cette boîte ne part que quand vous appuyez sur Envoyer pour lui
  ([mail-calendar.md](mail-calendar.md#envoyer-un-mail)). Une boîte qui ne peut pas
  envoyer dit pourquoi (elle est en lecture seule, n'a pas de serveur SMTP, ou sa
  connexion Microsoft a été faite en lecture seule).
- **Agenda** : quels agendas apparaissent dans votre agenda, dans lesquels de nouveaux
  événements peuvent aller, et celui où ils vont quand vous n'en nommez aucun (un seul
  pour tous vos comptes).
- **Contacts** : les anniversaires de vos contacts dans l'agenda.

**Ajouter un compte** demande le fournisseur, ce qu'il faut utiliser, puis la connexion :

| Fournisseur | Connexion | Mail | Agenda | Contacts |
|---|---|---|---|---|
| iCloud | Un mot de passe pour app ([account.apple.com](https://account.apple.com)) | oui | oui | oui |
| Google Agenda | La page de connexion de Google, depuis l'app iPhone ou Mac (l'app web aussi quand le serveur a son propre client web) | non | oui | non |
| Gmail | Un mot de passe d'application ([myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)) | oui | non | non |
| Outlook.com, Hotmail, Microsoft 365 | Un code à taper sur microsoft.com/devicelogin | oui | oui | non |
| Fastmail | Un mot de passe d'application | oui | oui | oui |
| Hostinger, OVHcloud | Le mot de passe de la boîte | oui | non | non |
| Un autre hébergeur | Son mot de passe, et ses adresses IMAP, SMTP, CalDAV ou CardDAV | oui | oui | oui |

Un serveur que vous saisissez vous-même n'est appelé que sur ses ports habituels (IMAP 993
ou 143 ; SMTP 465, 587, 25 ou 2525 ; CalDAV et CardDAV 443 ou 8443) et seulement quand
toutes les adresses de son nom sont publiques : un nom qui mène au réseau de votre propre
serveur (bouclage, adresse privée ou lien-local, adresse de métadonnées du cloud) est
refusé à l'ajout du compte, donc un serveur de mail sur votre réseau domestique ne peut pas
être ajouté ainsi. La même vérification se refait à chaque connexion (lire le mail, la
surveillance du mail, l'envoi, les agendas, les carnets d'adresses) : le serveur se
connecte à une adresse qu'il vient de vérifier tandis que TLS vérifie toujours le nom
saisi, ne suit aucune redirection, et refuse une adresse renvoyée par le serveur CalDAV ou
CardDAV qui n'est pas en `https` sur 443 ou 8443. Les adresses des fournisseurs eux-mêmes ne
sont pas vérifiées, ni les serveurs du `.env`, où un serveur sur votre réseau domestique est
le choix du propriétaire du serveur.

Un compte Google utilisé pour les deux fait deux cartes : son agenda connecté avec Google,
son Gmail avec un mot de passe d'application. Gmail par la connexion Google demande le
champ d'application mail restreint de Google, qu'un client partagé par beaucoup de monde ne
peut demander qu'après une évaluation de sécurité annuelle payante ; le propriétaire d'un
serveur avec son propre client Google peut l'activer
([plus bas](#gmail-avec-la-connexion-google-avancé)).

Le mot de passe, ou la connexion Google ou Microsoft, part une fois vers votre serveur et
y reste : aucune app ne le garde, et aucune réponse du serveur ne le contient plus jamais.

Un interrupteur met en pause le compte entier ou un seul service : l'assistant cesse
aussitôt de le lire, et rien n'est envoyé à ce fournisseur tant qu'il est en pause.
**Retirer** l'enlève aussitôt de la liste (pour Google, la connexion est aussi révoquée) ;
vous pourrez l'ajouter de nouveau plus tard.

## Ce qui change pour l'assistant

Rien dans ce qu'il a le droit de faire : les mêmes outils, les mêmes règles
([mail-calendar.md](mail-calendar.md)). Il lit la liste telle qu'elle est : un compte
ajouté, mis en pause ou retiré compte dès la demande suivante, sans redémarrage.

- Le **mail** de chaque compte passe par IMAP. Les comptes Microsoft se connectent avec
  XOAUTH2 (leur jeton d'accès, renouvelé à partir de la connexion), puisque Microsoft a
  supprimé les mots de passe d'application ; Gmail avec son mot de passe d'application.
  L'envoi passe par le serveur SMTP du compte (celui du fournisseur, ou celui que vous avez
  saisi), avec le même mot de passe. Une boîte Microsoft envoie par `smtp.office365.com`
  (587, STARTTLS) avec XOAUTH2 et son jeton d'accès, une fois TLS établi ; sa connexion ne
  demande `SMTP.Send` que si vous cochez le mail en lecture et écriture, donc une boîte
  connectée en lecture seule vous demande de vous reconnecter avant de pouvoir envoyer.
- Les **agendas** : iCloud, Fastmail et les autres hébergeurs par CalDAV ; Google par l'API
  Google Agenda ; Outlook et Microsoft 365 par Microsoft Graph. Les événements récurrents
  arrivent occurrence par occurrence. Un nouvel événement va dans l'agenda que vous avez
  nommé, sinon dans celui par défaut, après votre accord comme avant ; « déjà dans votre
  agenda ? » regarde tous les agendas de tous les comptes, même ceux masqués.
- Les **anniversaires** viennent des contacts CardDAV (iCloud, Fastmail, autres
  hébergeurs). Les contacts Google et Microsoft ne sont pas lus.
- Les **nouveaux mails dès leur arrivée** (IMAP IDLE) démarrent et s'arrêtent avec chaque
  boîte. Les relances, les suggestions de dossier et l'écran Mails utilisent aussi les
  boîtes de la liste ; ils démarrent avec votre première boîte en écriture ajoutée dans
  l'app, et s'arrêtent avec la dernière retirée, sans redémarrage.

## Les comptes du `.env`

Les comptes déjà présents dans le `.env` (`MAIL_ACCOUNTS`, `CALDAV_*`, `CARDDAV_*`)
apparaissent dans la liste, marqués comme réglés sur le serveur, une carte par connexion
(une boîte iCloud, son agenda et ses contacts avec le même identifiant Apple font une
seule carte). Leurs mots de passe restent dans le `.env` et ne sont jamais écrits dans le
fichier de la liste.

- La pause, les services, les agendas affichés et le retrait marchent aussi pour eux, et
  sont gardés au démarrage suivant. Quand vous changez un de leurs réglages dans le `.env`
  (`"write"`, `CALDAV_WRITE`, `CALDAV_CALENDARS`), le `.env` l'emporte pour ce réglage.
- Un compte retiré dans l'app reste dehors au démarrage suivant, jusqu'à ce que son mot de
  passe change dans le `.env`.
- Dans les deux sens : un serveur plus ancien ne lit que le `.env`, donc revenir à l'un
  d'eux garde les comptes du `.env` et laisse de côté ceux ajoutés dans l'app ; une app
  plus ancienne n'affiche pas d'écran Comptes et ne change rien ([compat.md](../compat.md)).

Une boîte du `.env` peut aussi utiliser la connexion de l'app au lieu d'un mot de passe :
`{"name":"Work","host":"outlook.office365.com","username":"me@example.com","oauth":"microsoft"}`
utilise la connexion Microsoft faite dans Comptes pour cette adresse (`"oauth":"google"`
seulement avec `GOOGLE_MAIL_OAUTH`). Leurs réglages d'envoi (`send`, `smtp_host`,
`smtp_port`, `smtp_username`, `smtp_password`, `sent_copy`) sont repris ; une fois
l'interrupteur utilisé dans l'app, le choix de l'app l'emporte, comme sur l'écran d'envoi.

## Ce qui est gardé

`DATA_DIR/accounts.json`, en mode 600 : pour chaque compte, le fournisseur, l'adresse, les
serveurs, les choix et le secret (un mot de passe d'application, ou un jeton de
renouvellement Google ou Microsoft), plus les comptes du `.env` que vous avez retirés
(sous forme d'empreinte). Les jetons d'accès restent en mémoire. Sauvegardez-le avec le
reste de `DATA_DIR` ; qui le lit peut lire vos mails, comme avec le `.env`.

## Ce que le propriétaire du serveur met en place

**Google.** Le client Google partagé de Lineup est utilisé par défaut : le
`GOOGLE_IOS_CLIENT_ID` par défaut (`814447775749-d7k68jif2mbhdg60u50nn4e2v303j8qp.apps.googleusercontent.com`).
C'est un **client iOS** (PKCE, sans secret, public par nature) : les apps iPhone et Mac se
connectent avec, et l'app web demande de connecter Google Agenda depuis l'une d'elles. Il
ne demande que les champs d'application de l'agenda. L'app est en mode **Test** chez Google
tant que Google ne l'a pas validée : d'ici là, seuls les comptes Google ajoutés comme
utilisateurs de test peuvent se connecter, et Google met fin à chaque connexion au bout de
7 jours. Votre propre client
(ci-dessous) le remplace : mettez son identifiant dans `GOOGLE_IOS_CLIENT_ID` (vide coupe la
connexion Google), et pour votre propre build de l'app Apple, `LINEUP_GOOGLE_IOS_CLIENT_ID`
et `LINEUP_GOOGLE_URL_SCHEME` dans `Config/Signing.xcconfig`. Un serveur avec son propre
client web (`GOOGLE_WEB_CLIENT_ID`) se connecte aussi depuis l'app web.

**Microsoft.** L'app Microsoft partagée de Lineup est utilisée par défaut : le
`MICROSOFT_CLIENT_ID` par défaut (`15b86e82-737d-44ae-9341-7222832c11a3`), avec
`MICROSOFT_TENANT=common`. C'est un **client public** (la connexion par code, sans secret)
pour les comptes professionnels, scolaires et personnels, avec les autorisations déléguées
`Calendars.Read`, `Calendars.ReadWrite`, `IMAP.AccessAsUser.All`, `SMTP.Send`,
`offline_access` et `User.Read` ; `openid`, `profile` et `email` sont demandés à la
connexion. Chaque connexion ne demande que ce que vous avez coché : l'agenda en lecture ou
en écriture, le mail, et `SMTP.Send` avec le mail en lecture et écriture. Si vous hébergez
votre serveur, vous pouvez enregistrer votre propre app (ci-dessous), une fois et
gratuitement, et mettre son identifiant dans `MICROSOFT_CLIENT_ID` ; vide coupe la
connexion Microsoft. Certaines organisations professionnelles ou scolaires ne laissent que
leur administrateur consentir à une app extérieure, ou coupent la connexion IMAP ou SMTP
(SMTP AUTH) de leurs boîtes : c'est leur administrateur qui décide.

### Google

Dans la [console Google Cloud](https://console.cloud.google.com/) :

1. **Créez un projet** (n'importe quel nom, par exemple « Lineup »).
2. **API et services > Bibliothèque** : activez l'**API Google Calendar**. Gmail (IMAP et
   SMTP avec un mot de passe d'application) n'a besoin d'aucune API.
3. **Google Auth Platform > Branding** (l'écran de consentement) : le nom de l'app, un
   e-mail d'assistance, la page d'accueil, les liens vers la politique de confidentialité
   et les conditions ; sous **Domaines autorisés**, le domaine de ces pages et celui du
   `PUBLIC_URL` de votre serveur.
4. **Audience** : **Externe**. Tant qu'elle est en **Test**, ajoutez vos comptes Google
   comme utilisateurs de test ; Google fait alors expirer la connexion au bout de 7 jours,
   donc appuyez sur **Publier l'application** (En production) une fois que ça marche. Sans
   validation, les utilisateurs voient « Google n'a pas validé cette application » et
   continuent par **Paramètres avancés** ; 100 utilisateurs au plus peuvent se connecter.
5. **Accès aux données** : ajoutez les champs d'application `openid`,
   `.../auth/userinfo.email`, `https://www.googleapis.com/auth/calendar.events`,
   `https://www.googleapis.com/auth/calendar.calendarlist.readonly` (tous deux
   *sensibles*). Google compare mot pour mot les champs demandés à cette liste : Lineup
   demande donc toujours ces deux-là, même pour un agenda en lecture seule (il n'écrit alors
   jamais), et jamais `calendar.readonly`. Pas `https://mail.google.com/` : Gmail reste en
   mot de passe d'application.
6. **Clients > Créer un client > iOS** : l'identifiant de bundle de l'app Lineup (le
   `LINEUP_BUNDLE_ID` de votre build, ou celui de l'app de l'App Store). Son identifiant
   de client (`….apps.googleusercontent.com`) est `GOOGLE_IOS_CLIENT_ID` ; il n'y a pas de
   secret. L'app le lit sur votre serveur et revient par
   `com.googleusercontent.apps.…:/oauth2redirect`.
7. Facultatif, pour l'app web : **Clients > Créer un client > Application Web**, sous
   **URI de redirection autorisés** `https://<votre serveur>/v1/accounts/google/callback`
   (votre `PUBLIC_URL` et ce chemin). Son identifiant et son secret sont
   `GOOGLE_WEB_CLIENT_ID` et `GOOGLE_WEB_CLIENT_SECRET`. Sans lui, l'app web demande de
   connecter Google Agenda depuis l'app iPhone ou Mac.
8. **Validation**, pour lever l'avertissement et la limite de 100 utilisateurs (nécessaire
   pour un client partagé par beaucoup, comme celui de Lineup) : **Centre de validation >
   Préparer la validation**. Google demande le domaine de la page d'accueil validé dans
   Search Console, une politique de confidentialité qui dit à quoi servent les données
   Google et que cet usage suit les règles d'usage limité de la politique sur les données
   utilisateur des services d'API Google, une ligne par champ d'application sur son utilité,
   et une vidéo non répertoriée de la connexion et des données utilisées. Les champs
   sensibles de l'agenda prennent de quelques jours à quelques semaines ; pas d'évaluation
   de sécurité.

#### Gmail avec la connexion Google (avancé)

`GOOGLE_MAIL_OAUTH=true` permet à Gmail de se connecter en IMAP avec la connexion Google
(XOAUTH2) au lieu d'un mot de passe d'application, pour un propriétaire de serveur qui a
son propre client Google. Il ajoute `https://mail.google.com/` à la connexion : un champ
d'application *restreint*, que Google ne laisse demander à un client utilisé par d'autres
qu'après validation et une évaluation de sécurité annuelle (CASA) par un laboratoire agréé,
payante. Pour vos propres comptes en **Test** ou sans validation (100 utilisateurs au
plus), ajoutez ce champ dans **Accès aux données**. Ce champ couvre aussi SMTP : une telle
boîte envoie avec la même connexion (XOAUTH2 sur `smtp.gmail.com`).

### Microsoft

Seulement pour votre propre app à la place de celle partagée par Lineup. Dans le
[centre d'administration Microsoft Entra](https://entra.microsoft.com/) (ou le portail
Azure), avec n'importe quel compte Microsoft (un compte Azure gratuit suffit) :

1. **Applications > Inscriptions d'applications > Nouvelle inscription** : n'importe quel
   nom ; **Types de comptes pris en charge** : *Comptes dans un annuaire d'organisation
   (tout locataire Microsoft Entra ID, multilocataire) et comptes Microsoft personnels*.
   Pas d'URI de redirection.
2. Copiez l'**ID d'application (client)** : c'est `MICROSOFT_CLIENT_ID`. Laissez
   `MICROSOFT_TENANT=common` (comptes professionnels, scolaires et personnels).
3. **Authentification > Paramètres avancés > Autoriser les flux de clients publics :
   Oui**, puis Enregistrer : cela active la connexion par code. Ne créez ni secret ni
   certificat.
4. **Autorisations de l'API > Ajouter une autorisation > Microsoft Graph > Déléguées** :
   `Calendars.Read`, `Calendars.ReadWrite`, `offline_access`, `openid`, `profile`, `email`
   (`User.Read` y est déjà). Puis **Ajouter une autorisation > API utilisées par mon
   organisation > Office 365 Exchange Online > Déléguées** : `IMAP.AccessAsUser.All` et
   `SMTP.Send` (l'envoi).
5. **Personnalisation et propriétés > Vérification de l'éditeur**, pour que des personnes
   d'autres organisations professionnelles ou scolaires puissent se connecter : Microsoft
   demande un identifiant Microsoft Partner Network (Cloud Partner Program) et un domaine
   vérifié. Les comptes personnels et votre propre organisation marchent sans. Certaines
   organisations demandent aussi le consentement de leur administrateur, et qu'IMAP reste
   activé pour la boîte (centre d'administration Exchange).

## Quand une connexion expire

Google ou Microsoft peuvent refuser une connexion plus tard (le mot de passe a changé,
l'accès a été retiré, les 7 jours de Google en mode Test). La carte indique alors **Se
reconnecter** ; le mail et l'agenda du compte s'arrêtent jusqu'à ce que vous le fassiez,
et vous reconnecter avec le même compte garde ses choix. Il en va de même pour demander
qu'un agenda reçoive de nouveaux événements, ou qu'une boîte Microsoft envoie, après une
connexion en lecture seule.
