---
source: docs/app-store.md
source-sha256: 6960685e98dead02c20403d394fbf2dc082761a0564ebf1a9811f07324523a57
---

# Publier Lineup sur l'App Store

La liste de contrôle de qui soumet Lineup (l'app iPhone, iPad et Mac de [apple/](../../apple)) à
l'App Store : ce qui a été vérifié face aux règles d'Apple, les textes et les réponses à
coller dans App Store Connect, les captures d'écran, et les étapes, dans l'ordre. L'identité
du build et les workflows Xcode Cloud sont dans
[apple/AppStore/RELEASE.md](../../apple/AppStore/RELEASE.md).

Les textes de la fiche ci-dessous sont des copies des fichiers de
[apple/AppStore/metadata](../../apple/AppStore/metadata), que la CI vérifie face aux limites
d'Apple (`python3 apple/AppStore/check_metadata.py --release`) ; un test garde les deux
identiques.

## Avant de soumettre

Ce que seul l'éditeur peut faire, hors du dépôt :

- [ ] **Xcode Cloud, le workflow App Store** : ses actions d'archive (`Lineup-iOS`, et
  `Lineup-macOS` pour le Mac) utilisent la distribution **« TestFlight and App Store »**. Un
  build archivé en « TestFlight (Internal Testing Only) » ne peut jamais être soumis à la
  revue.
- [ ] **Xcode Cloud, l'environnement** : `LINEUP_BUNDLE_ID`, `LINEUP_APP_GROUP`,
  `LINEUP_KEYCHAIN_SERVICE`, `LINEUP_ID_PREFIX` et `LINEUP_TEAM_ID` renseignés
  ([RELEASE.md](../../apple/AppStore/RELEASE.md#the-builds-identity)), et
  **`LINEUP_ASSISTANT_NAME` vide ou absent** : renseigné, il devient un nom Siri de l'app
  (`INAlternativeAppNames`) pour tous ceux qui installent le build de l'App Store, et met ce
  nom dans le binaire. Le nom de l'assistant vient du hub de chaque utilisateur, jamais du
  build. `ci_post_clone.sh` prévient quand il est renseigné.
- [ ] **Xcode Cloud, les liens** : retirez `LINEUP_LINK_HOST` du workflow et mettez
  `LINEUP_UNIVERSAL_LINKS=YES` à la place. Le build est alors associé au domaine par défaut
  `lineup-agent.tech` (`applinks:lineup-agent.tech`, `LineupLinkHost`), dont
  l'`apple-app-site-association` nomme déjà l'identifiant du build de l'App Store
  (`LINEUP_SITE_APP_IDS` sur le site) : le hub de chaque utilisateur qui règle
  `LINEUP_LINK_HOST=lineup-agent.tech` envoie `https://lineup-agent.tech/h/<son hôte>/<kind>/<rest>`,
  que l'app n'ouvre que si elle est appairée à ce hub ([hub.md](hub.md#liens-universels)).
  Réglé sur le serveur d'une personne, le build de l'App Store porterait cet hôte pour tout le
  monde, et aucun lien partagé d'un autre utilisateur n'ouvrirait jamais l'app. Faites pareil
  dans le workflow TestFlight s'il construit le même bundle id. Le hub de l'éditeur continue de
  marcher par sa propre adresse ; ses liens sur son propre domaine
  (`https://<son hôte>/lineup/…`) ouvrent alors son app web dans Safari, jusqu'à ce qu'il
  envoie lui aussi des liens partagés (`LINEUP_LINK_HOST=lineup-agent.tech` sur ce serveur).
- [ ] **Le site redéployé** une fois cette page, [privacy.md](privacy.md) et
  [support.md](support.md) fusionnées ([site.md](../site.md#deploying-it)), pour que
  `https://lineup-agent.tech/docs/privacy/`, `/docs/support/` et leurs jumelles `/fr/docs/`
  répondent : la revue d'Apple les ouvre.
- [ ] **L'app en quatre langues** : la fiche sort en français, anglais, espagnol et
  chinois, les langues que parle l'interface, avec des captures prises dans chacune.
- [ ] **Un hub de test, facultatif mais conseillé** : les notes de revue proposent à Apple un
  hub réel sur demande. Gardez-en un prêt, avec des données fictives et un code
  d'appairage que vous pouvez créer le jour même (jamais votre propre hub).
- [ ] **HealthKit sur l'identifiant d'app** : Certificates, Identifiers & Profiles › l'identifiant
  de l'app › Capabilities › HealthKit, avec « Background Delivery » coché, avant la première
  build qui porte `com.apple.developer.healthkit` et
  `com.apple.developer.healthkit.background-delivery` (`apple/Config/Lineup.entitlements`,
  `LineupLinks.entitlements`). Sans cela l'export d'Xcode Cloud échoue (« le profil de
  provisionnement n'inclut pas le droit »). Puis répondre aux questions de Santé d'App Store
  Connect : l'app lit Santé, n'écrit rien, ne partage rien avec des tiers, et la politique le
  dit ([privacy.md](privacy.md#apple-santé)).
- [ ] **Le statut de professionnel dans l'UE** (Digital Services Act), dans App Store Connect
  › Business : sans lui, l'app n'est pas distribuée dans l'Union européenne. L'adresse et le
  contact d'un professionnel s'affichent sur la fiche.
- [ ] **Le relais de notifications répond à son adresse publique** : le relais de l'éditeur
  tourne (gratuit pour l'instant), et chaque hub sans sa propre clé APNs utilise
  `https://lineup-agent.tech/relay/v1` par défaut ([hub.md](hub.md#notifications-push)).
  `curl -s -o /dev/null -w '%{http_code}' -X POST https://lineup-agent.tech/relay/v1/push`
  répond `401`, pas `404`. Les textes d'ici le disent ensemble : la section
  « Notifications » de [privacy.md](privacy.md#notifications) et sa version anglaise, la
  réponse « App Privacy » plus bas (Identifiants › Identifiant de l'appareil),
  `NSPrivacyCollectedDataTypes` dans `apple/App/Shared/Resources/PrivacyInfo.xcprivacy`, et
  les notes de revue ([privacy-labels.md](../../apple/AppStore/privacy-labels.md) donne le
  détail). Arrêter le relais, ou ne garder aucune empreinte de jeton, les ramène tous à
  « Données non collectées ».

## Audit face à la revue

Vérifié le 2026-12-08 face aux
[App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) (mises à
jour le 16 octobre 2026). Refaites la recherche dans `apple/App`, `apple/Extensions` et
`apple/Packages/HubKit/Sources` avant chaque soumission.

| Règle | Ce qu'Apple vérifie | Où en est Lineup |
|---|---|---|
| 2.1(a) App complète | Un accès complet pour la revue : un compte de démo, ou un mode démo complet, et des services en ligne | Pas de compte ni de serveur chez nous. « Essayer la démo » sur le premier écran fait tourner toute l'app sur des données fictives, sans réseau (`HubStore/DemoMode.swift`), signalée par un bandeau sur chaque liste. Les notes de revue disent où la trouver et proposent un hub de test réel |
| 2.3.3, 2.3.8, 2.3.14 Captures et visuels | L'app en usage, pour tous publics, sans promesse trompeuse | Prises sur les données de démo par `apple/AppStore/screenshots.sh` : de vrais écrans, des personnes et des dépôts fictifs |
| 2.3.7 Nom, sous-titre, mots-clés | 30 caractères, nom unique, ni marque tierce ni nom d'une autre app | « Lineup » et « Lineup Assistant » sont pris : voir [le nom](#nom-et-sous-titre). `forbidden_words.txt` tient les marques tierces hors des textes |
| 2.5.1 API publiques | Aucune API privée | Aucune en Release : le seul `dlsym` (captures Mac) ne compile qu'en Debug ; ni `NSSelectorFromString`, ni `NSClassFromString`, ni framework privé |
| 2.5.4 Modes d'arrière-plan | Chaque mode déclaré sert à son usage | `location` ne sert qu'une fonction visible de l'utilisateur, le « Suivi régulier » (désactivé par défaut, son propre interrupteur avec une note sur la batterie, l'indicateur bleu affiché pendant qu'il tourne) : l'historique de l'utilisateur avec les trajets courts, et une dernière position récente en cas de téléphone perdu, les deux sur le serveur de l'utilisateur. Les changements significatifs, les visites et la surveillance de régions n'ont besoin d'aucun mode. Les notes disent où est l'interrupteur. `audio` joue les annonces vocales d'une séance guidée écran verrouillé ; `fetch` et `remote-notification` rafraîchissent les listes et les widgets |
| 2.5.6 Navigation web | WebKit pour tout navigateur intégré | Aucune vue web : les liens s'ouvrent dans Safari. Le navigateur à distance du serveur n'est jamais montré dans l'app |
| 4.2 Fonctionnalité minimale | Plus qu'un site web, utile seule | App native iPhone, iPad et Mac (widgets, activités en direct, commandes, Raccourcis, feuille de partage, barre des menus, copie hors ligne). Elle a besoin du serveur de l'utilisateur, et la démo montre tout sans lui |
| 4.5.4 Notifications | Pas nécessaires au fonctionnement | L'app marche entièrement sans elles ; elles sont demandées à la dernière étape de l'accueil, facultatives |
| 5.1.1(i) Politique de confidentialité | Un lien dans App Store Connect **et dans l'app** | Il manquait dans l'app : Réglages › À propos renvoie maintenant à la politique de confidentialité et à la page d'assistance (`LINEUP_SITE_HOST`) |
| 5.1.1(ii), (iii) Autorisations | Des textes d'usage, seulement ce que la fonction demande | Chaque texte d'usage est présent et dit où vont les données (appareil photo, photos, micro, Face ID, position pendant l'utilisation et toujours, AlarmKit, réseau local) |
| 5.1.1(v) Suppression de compte | Suppression dans l'app quand elle crée des comptes | Aucun compte n'est créé. Désappairer efface le jeton et les données de l'appareil |
| 5.1.2(i) IA tierce | Dire où vont les données personnelles, y compris vers une IA tierce, et obtenir l'accord | L'app n'envoie rien à un fournisseur d'IA : c'est le hub de l'utilisateur qui appelle le fournisseur choisi par l'utilisateur, avec son propre compte. Réglages › À propos le dit, comme la politique de confidentialité et les notes de revue. Risque restant : la revue peut quand même demander un accord dans l'app ; la réponse est que l'utilisateur a configuré ce fournisseur sur son propre serveur |
| 5.1.3 Santé et recherche en santé | Les données de santé ne servent ni à la publicité ni au marketing, ne vont pas dans iCloud, ne sont pas partagées avec des tiers sans accord ; la politique dit ce qui est lu et pourquoi | L'app ne fait que lire Santé, type par type selon la case cochée (Réglages › Santé, iOS demande pour chacun), n'écrit rien, et n'envoie ce qu'elle lit qu'au hub de l'utilisateur : jamais à iCloud, jamais à l'éditeur, jamais à un SDK de publicité ou de mesure. La politique de confidentialité a une section « Apple Santé » et le texte d'autorisation dit la même chose. Décocher un type, quitter Santé ou désappairer fait effacer les données par le hub. HealthKit et sa livraison en arrière-plan sont des droits (`com.apple.developer.healthkit`, `…healthkit.background-delivery`) qui demandent la capacité sur l'identifiant d'app. La démo n'a pas d'écran Santé : les notes de revue le disent et proposent un hub de test où il est activé |
| 1.2 Contenu des utilisateurs | Filtrage et signalement pour un contenu partagé entre utilisateurs | Rien n'est partagé entre utilisateurs : chacun ne voit que les données de son propre hub |
| 5.2.1 Marques tierces | Aucune marque sans autorisation | La description cite WhatsApp, Telegram, Home Assistant et Hostinger seulement pour dire avec quoi Lineup fonctionne (`description_marks.txt`) ; aucun fournisseur d'IA n'est nommé, et le nom, le sous-titre, les mots-clés et le texte promotionnel ne portent aucune marque (`forbidden_words.txt`, règle 2.3.7). Dans l'app, GitHub et Azure DevOps nomment les sources des listes Pro, et « Claude » l'agent de code que font tourner les ordinateurs de l'utilisateur (cinq textes, comme « Confier à Claude… ») : ils disent ce que l'utilisateur a connecté, pas qui a fait l'app. La revue peut quand même poser la question ; il faudra alors les formuler de façon générique |
| Conformité export | Le chiffrement déclaré | `ITSAppUsesNonExemptEncryption` vaut `NO` : seulement la pile HTTPS d'Apple, le trousseau et un hash SHA-256, tous exemptés. Aucune question par build |
| Données personnelles dans le build | Rien de personnel dans un build public | Rien dans le code, les données d'exemple ni les textes (des noms comme Jo et Sam, des hôtes `example.com`). Le nom de l'assistant vient du hub (`GET /about`, « Assistant » par défaut) ; seul `LINEUP_ASSISTANT_NAME` pourrait en ajouter un, voir plus haut |
| Outils de débogage | Pas de menu de test dans le build de l'App Store | La galerie de composants ne s'ouvre qu'en Debug ; les crochets de captures (`-HubMock`, `-HubRoute`…) ne répondent qu'à des arguments de lancement |

Trouvé et laissé tel quel, sans bloquer la revue :

- Les entrées `NSExceptionDomains` des deux `Info.plist` sont des plages d'IP
  (`10.0.0.0/8`…), qu'App Transport Security ne lit pas ; ATS ne s'applique de toute façon pas
  aux adresses IP, donc le HTTP simple vers une adresse de la maison marche quand même, et
  c'est `HubClient` qui le limite aux plages du réseau de la maison. Un hub nommé
  `quelquechose.local` demanderait `NSAllowsLocalNetworking`.
- L'app iOS tourne aussi sur l'iPad (`TARGETED_DEVICE_FAMILY` 1,2, les quatre orientations),
  donc App Store Connect demande des captures d'iPad 13" (plus bas). Le push silencieux du hub
  « où est-il ? » reste pour l'iPhone : un iPad l'ignore.

## Textes de la fiche

Le français est la langue principale de l'app (`developmentLanguage: fr`). Collez chaque bloc
dans App Store Connect › l'app › la version (description, mots-clés, texte promotionnel,
nouveautés, URL) et › Informations sur l'app (nom, sous-titre), en français, anglais,
espagnol et chinois : l'interface de l'app parle les quatre.

### Nom et sous-titre

Le simple « Lineup » est pris sur l'App Store, ainsi que « Lineup Assistant » et « Lineup:
Your Own Assistant » (vérifié le 2026-12-08). App Store Connect a accepté « Lineup – Personal
Assistant » en anglais. Le nom sur l'écran d'accueil reste « Lineup » (`CFBundleDisplayName`). Un nom
est unique sur tout le store : s'il est refusé, prenez la ligne suivante de
`metadata/<locale>/name_options.txt`, avec son sous-titre.

| Langue | Premier choix | Ensuite |
|---|---|---|
| Français | Lineup – Assistant personnel | Lineup – Ton propre assistant · Lineup – Agent auto-hébergé · Lineup - Home Agent |
| Anglais | Lineup – Personal Assistant (accepté) | Lineup – Self-Hosted Agent · Lineup - Home Agent |
| Espagnol | Lineup – Asistente personal | |
| Chinois | Lineup – 私人助理 | |

<!-- metadata: fr-FR/name.txt -->
```text
Lineup – Assistant personnel
```

<!-- metadata: fr-FR/subtitle.txt -->
```text
Ton IA privée, sur ton serveur
```

<!-- metadata: en-US/name.txt -->
```text
Lineup – Personal Assistant
```

<!-- metadata: en-US/subtitle.txt -->
```text
Private AI on a server you run
```

### Français

<!-- metadata: fr-FR/promotional_text.txt -->
```text
Nouveau : tous tes comptes mail et agenda réunis, chaque fonction réglée depuis l’app, des veilles de prix. Ton assistant IA, sur ton serveur, agit sur ton accord.
```

<!-- metadata: fr-FR/description.txt -->
```text
Ton propre assistant personnel, sur ton propre serveur. Il lit tes mails, tient ta journée, veille sur ta maison, suit tes repas et ton sport, et agit pour toi dès que tu dis oui. Tes données restent à toi.

UN ASSISTANT QUI AGIT POUR TOI
• Demande en mots simples, à l’écrit ou à la voix : il cherche sur le web, lit tes mails, tes fichiers et tes notes, et te répond.
• Il prépare tes mails et ne les envoie que sur ton geste, note tes rendez-vous, crée tes rappels, écrit des PDF et remplit des formulaires.
• Il surveille un prix ou une recherche sur les sites de ton choix, et ne te prévient que quand ça change.
• Avant tout, tu vois exactement ce qu’il va faire, et tu valides d’un geste.

DANS LES DISCUSSIONS QUE TU UTILISES DÉJÀ
• Parle-lui dans l’app, sur WhatsApp ou Telegram, en message vocal, ou avec Siri sur iPhone, HomePod, Mac et CarPlay.
• Briefings, alertes et questions t’arrivent là ; tu réponds d’un geste.

TA JOURNÉE SUR UN ÉCRAN
• Aujourd’hui : tout ce qui t’attend, résumé en une phrase.
• Un briefing le matin : ton premier rendez-vous et l’heure de partir, les mails qui attendent une réponse, tes rappels, la météo, les colis en route.

TOUT SE RÈGLE DEPUIS L’APP
• Tes mails, agendas et contacts iCloud, Google ou Microsoft, réunis dans un écran Comptes.
• Chaque fonction se cherche, s’active et se configure depuis l’app, sans terminal.
• Une connexion à remplir ? Les mots de passe de ton iPhone s’en chargent, derrière Face ID.

TA MAISON, BIEN EN MAIN
• Lumières, enceintes, télé, serrure connectée, caméras, distributeur pour animaux : en direct, ou par Home Assistant.
• « Qu’est-ce qui se passe dans le jardin ? » : une photo fraîche et une phrase qui la décrit.
• En partant, il te dit ce qui reste ouvert ou allumé, et le règle sur ton accord.

OÙ TU ES, OÙ TU ÉTAIS
• Tes lieux, et des tâches qui se lancent quand tu arrives ou repars.
• Les jours que tu choisis gardés en historique, derrière Face ID : « où j’étais hier vers 15 h ? »

REPAS, SPORT ET SANTÉ
• Un journal des repas en photo : calories et protéines estimées, ta journée face à tes objectifs, et un conseil sur ce qu’il manque.
• Des programmes d’entraînement écrits pour toi, planifiés à tes jours et heures, une séance guidée avec annonces vocales, tes progrès semaine après semaine.
• Des recettes pas à pas, des minuteurs qui sonnent même en silencieux, ton poids, ton sommeil et ton cœur.

POUR CEUX QUI CODENT
• Pull requests, revues, CI et issues des dépôts que tu suis, sur GitHub, GitLab ou Azure DevOps, avec fusion et relance depuis l’app.
• Des tâches de code qui finissent en pull request, suivies et pilotées depuis ton téléphone.

IL SE SOUVIENT, ET IL APPREND À TE CONNAÎTRE
• Il retient ce que tu lui dis et fouille tes notes avant de dire qu’il ne sait pas.
• Chaque nuit, il repense à ta journée et te laisse une idée pour le matin ; chaque semaine, un portrait de toi que tu adoptes ou pas.
• Les petites tâches que tu valides toujours, il propose de les faire seul, et tu reprends la main quand tu veux.

FAITE POUR L’IPHONE, L’IPAD ET LE MAC
• Widgets, centre de contrôle, activités en direct, Raccourcis, et sur le Mac la barre des menus et une palette de commandes.
• Marche hors ligne, Face ID verrouille ton espace Pro, en français, anglais, espagnol et chinois.

PRIVÉE PAR CONCEPTION
• Ton assistant tourne sur ton serveur, avec le modèle d’IA de ton choix, même un modèle chez toi.
• Pas de compte chez nous, pas de pub, aucun pistage : nous ne voyons jamais tes données.
• Ses règles de sécurité sont dans son code : ce qu’il lit dans un mail ou une page web ne peut jamais le faire agir seul.

COMMENT ÇA MARCHE
• Installe le serveur, gratuit et open source, sur toute machine ou en un clic chez Hostinger, puis appaire l’app avec un code ou un QR code.
• Envie de voir d’abord ? Touche « Essayer la démo » et parcours chaque écran sur des données d’exemple, sans serveur.

Ton assistant, ton serveur, tes règles. Bienvenue dans Lineup.
```

<!-- metadata: fr-FR/keywords.txt -->
```text
ia,privé,auto-hébergé,chatbot,domotique,maison connectée,mail,agenda,rappels,repas,sport,prix
```

<!-- metadata: fr-FR/release_notes.txt -->
```text
• Corrige un plantage au lancement sur iPad et iPhone.
• Lineup tourne maintenant nativement sur l’iPad, avec une barre latérale et une liste à côté de son élément.
• Comptes, Fonctionnalités, Mails, Veilles et Mots de passe, comme dans la 1.0.2.
```

URL d'assistance `https://lineup-agent.tech/fr/docs/support/`, URL de la politique de
confidentialité `https://lineup-agent.tech/fr/docs/privacy/`.

### Anglais

<!-- metadata: en-US/promotional_text.txt -->
```text
New: all your mail and calendar accounts in one place, every feature set up from the app, and price watches. Your own AI assistant, on your server, acting on your yes.
```

<!-- metadata: en-US/description.txt -->
```text
Your own personal assistant, running on your own server. It reads your mail, keeps your day, watches your home, follows your meals and workouts, and acts for you the moment you say yes. Your data stays yours.

AN ASSISTANT THAT ACTS FOR YOU
• Ask in plain words, typed or spoken: it searches the web, reads your mail, your files and your notes, and answers.
• It drafts your emails and sends them only on your tap, adds events to your calendar, sets reminders, writes PDFs and fills in forms.
• It watches a price or a search across the sites you pick, and tells you only when it changes.
• Before anything happens, you see exactly what it will do, and approve it with one tap.

IN THE CHATS YOU ALREADY USE
• Talk to it in the app, on WhatsApp or Telegram, with voice messages, or with Siri on iPhone, HomePod, Mac and CarPlay.
• Its briefings, alerts and questions come to you there, and you answer with a tap.

YOUR DAY ON ONE SCREEN
• Today: everything that needs you, summed up in one sentence.
• A morning briefing: your first appointment and when to leave, emails waiting for an answer, reminders, birthdays, the weather, parcels on the way.

EVERYTHING SET UP FROM THE APP
• Your iCloud, Google or Microsoft mail, calendars and contacts, together on one Accounts screen.
• Find, turn on and configure every feature from the app, no terminal needed.
• A login to fill in? Your iPhone's passwords take care of it, behind Face ID.

YOUR HOME, UNDER CONTROL
• Lights, speakers, TV, smart lock, cameras, pet feeder: driven directly, or through Home Assistant.
• "What's happening in the garden?" gets a fresh picture and a line describing it.
• When you leave, it tells you what is still unlocked or on, and fixes it on your yes.

WHERE YOU ARE, WHERE YOU WERE
• Your places, and tasks that run when you arrive or leave.
• The days you choose kept as a history, behind Face ID: "where was I yesterday at 3 pm?"
• Lost your phone? Ask where it is and make it ring.

FOOD, SPORT AND HEALTH
• A food journal from a photo: calories and protein estimated, your day against your targets, and advice on what to add.
• Workout programmes written for you and planned on your days and times, a guided runner with voice cues and a Live Activity, your progress week after week.
• Recipes step by step, timers that ring even in silent mode, and your weight, sleep and heart rate from your connected scale and watch.

FOR PEOPLE WHO CODE
• Pull requests, reviews, CI runs and issues from the repositories you follow on GitHub, GitLab or Azure DevOps, with merge and re-run from the app.
• Coding jobs that end in a pull request, followed and answered from your phone.

IT REMEMBERS, AND IT LEARNS YOU
• It remembers what you tell it, and searches your notes and past conversations before saying it doesn't know.
• Everything it knows, drawn as a map you can explore.
• Each night it thinks your day over and leaves you a thought for the morning; once a week, a portrait of you that you adopt or drop.
• The small jobs you always approve, it offers to do by itself. You take that back any time.

MADE FOR IPHONE, IPAD AND MAC
• Widgets, Control Center controls, Live Activities, Shortcuts and Spotlight.
• On the Mac: a full app, a menu bar extra, keyboard shortcuts and a command palette.
• Works offline, Face ID locks your work space, in English, French, Spanish and Chinese.

PRIVATE BY DESIGN
• Your assistant runs on your server, with the AI model you choose, even one running at home.
• No account with us, no analytics, no ads, no tracking: we never see your data.
• Its safety rules live in its code: what it reads in an email or a web page can never make it act on its own.

HOW IT WORKS
• Install the free, open-source server on any computer or server, or in one click at Hostinger, then pair the app with a code or a QR code.
• Want to look first? Tap "Try the demo" and explore every screen on sample data, no server needed.

Your assistant, your server, your rules. Welcome to Lineup.
```

<!-- metadata: en-US/keywords.txt -->
```text
ai,private,self-hosted,chatbot,smart home,email,calendar,reminders,meals,workout,price tracker
```

<!-- metadata: en-US/release_notes.txt -->
```text
• Fixes a crash on launch on iPad and iPhone.
• Lineup now runs natively on the iPad, with a sidebar and a list beside its item.
• Accounts, Features, Mail, Watches and Passwords, as in 1.0.2.
```

URL d'assistance `https://lineup-agent.tech/docs/support/`, URL de la politique de
confidentialité `https://lineup-agent.tech/docs/privacy/`.

### Espagnol et chinois

Les mêmes champs sont dans [metadata/es-ES](../../apple/AppStore/metadata/es-ES) et
[metadata/zh-Hans](../../apple/AppStore/metadata/zh-Hans), dans les limites d'Apple. Le site
n'a pas de pages en espagnol ni en chinois : leurs URL sont les anglaises. Le libellé du
bouton de démo (« Probar la demo », « 试用演示 ») est celui de l'app.

### Notes pour la revue

App Store Connect › la version › Informations pour la revue › Notes. Connexion requise :
**non**. Contact : une personne qui répond dans la journée. Les notes restent en anglais,
la langue de la revue.

<!-- metadata: review_information/notes.txt -->
```text
Lineup is the app of a personal assistant the user hosts on their own server, called their "hub" (open-source software: github.com/robinalexandre/lineup). There is no account, and no backend of ours apart from a push relay for notifications (below): the app talks only to the hub the user pairs it with. A reviewer has no hub, so the app has a built-in demo on fictional sample data that shows every screen and feature. In the demo nothing is sent over the network.

HOW TO REVIEW (iPhone)
1. Launch the app. The first screen is "Welcome".
2. Tap "Try the demo" ("Essayer la démo"), the text button under "Pair this device".
3. The app opens on sample data. A banner at the top of the lists says it is a demo and that nothing is sent.
4. Every tab can be explored: Today, Work (Pro), Personal (Perso), the assistant's chat, Places, Search. Settings is the gear button at the top of Today.
5. Settings > About has the privacy policy and support links, and "Leave the demo" (the banner too).
The interface follows the device language: English, French, Spanish or Simplified Chinese.

ON THE MAC
The same "Try the demo" button is in the welcome window; Lineup > Settings (Cmd-,) > About leaves it.

A LIVE SERVER, IF YOU PREFER
Reply in App Store Connect and we will send a test hub's address and a pairing code valid during your review.

THE ASSISTANT AND AI
The assistant's answers are written by the AI model the user chose on their own server (their own provider account or a local model). The app only shows them. The publisher runs no AI service and receives no content; the privacy policy says so. In the demo the answers are canned.

HEALTH (iPhone and iPad only)
Settings > Health appears only when the app is paired with a hub that has it on, so not in the demo: reply and we will send a test hub where it is on. The user ticks each type (steps, workouts, sleep, heart rate, resting heart rate, HRV, weight, active energy) and iOS asks for each. The app only reads Health, never writes, and sends what it reads to the user's own hub only (not to iCloud, not to us), in the background through HealthKit background delivery. Unticking a type deletes it from the hub. It lets the user's assistant answer about their week, sleep and training.

PERMISSIONS
All optional, asked when the feature is first used:
- Notifications and alarms: the onboarding's last step (not in the demo). Alarms ring kitchen and workout timers.
- Camera: photographing a meal, scanning the pairing QR code.
- Photo library: attaching a photo to a meal.
- Microphone: a voice message to the assistant.
- Face ID: optional lock of the work space and of the position history.
- Location: off by default, turned on in Settings > Devices > Location. Region monitoring, visits and significant changes for the user's own places; positions go only to the user's own hub.
- Health: see above.
- Local network: reaching a hub that runs at home.

BACKGROUND MODES
- location: only for "Regular tracking" ("Suivi régulier"), a switch in Settings > Devices > Location, off by default: a position about every 100 m (blue indicator shown) for the history on the user's own server and to find a phone that went silent.
- audio: a guided workout's spoken cues keep playing while the screen is locked.
- fetch and remote-notification: refresh the lists and widgets when the hub reports a change.
Notifications are optional.

PUSH NOTIFICATIONS
Unless the user's hub has an Apple push key of its own, it hands pushes to our push relay (lineup-agent.tech), which signs them and passes them to APNs. The relay gets only a generic text, the kind of event, a badge and an opaque reference; the app's Notification Service Extension fetches the real text from the user's hub. The relay keeps a SHA-256 hash of the push token, declared in App Privacy as Device ID, not linked, not used for tracking.

ENCRYPTION
Only Apple's HTTPS stack, Keychain and a SHA-256 hash (exempt). ITSAppUsesNonExemptEncryption is NO.
```

## Questionnaires

### Catégorie et copyright

- Catégorie principale **Productivité**, secondaire **Utilitaires**.
- Copyright : `2026 The Lineup contributors` (mettez le nom de l'éditeur si vous préférez ;
  il s'affiche sur la fiche).
- Droits sur le contenu : l'app ne montre que les propres données de l'utilisateur, aucun
  contenu tiers.
- Prix : gratuit, sans achat intégré.

### Classification par âge

App Store Connect › Informations sur l'app › Classification par âge. Résultat attendu :
**9+**, à cause du contenu santé et bien-être.

| Question | Réponse | Pourquoi |
|---|---|---|
| Contrôle parental | Non | |
| Vérification de l'âge | Non | |
| Accès web illimité | Non | Pas de navigateur intégré ; les liens s'ouvrent dans Safari |
| Contenu généré par les utilisateurs | Non | Rien n'est partagé entre utilisateurs |
| Réseaux sociaux | Non | |
| Messagerie et discussion | Non | La discussion se fait avec l'assistant de l'utilisateur, jamais avec d'autres personnes |
| Position partagée | Non | La position ne va qu'au serveur de l'utilisateur, jamais à une autre personne |
| Publicité | Non | |
| Thèmes pour adultes (grossièretés, horreur, alcool, rencontres) | Aucun | |
| Informations médicales ou de traitement | Aucune | |
| Santé ou bien-être | **Oui** | Estimations de calories et de protéines, conseils sur les repas, programmes d'entraînement |
| Sexualité, nudité, violence, armes | Aucune | |
| Jeux d'argent, simulés, concours, coffres à butin | Aucun | |

### App Privacy

App Store Connect › App Privacy. URL de la politique de confidentialité :
`https://lineup-agent.tech/docs/privacy/`.

- **Collectez-vous, vous ou vos partenaires, des données depuis cette app ?** **Oui**, un
  type :

  | Type de données | Lié à l'utilisateur | Utilisé pour le suivi | Finalités |
  |---|---|---|---|
  | Identifiants › Identifiant de l'appareil | Non | Non | Fonctionnement de l'app |

- Pourquoi : Apple compte comme collecté ce qui quitte l'appareil de façon à ce que l'éditeur
  ou ses partenaires puissent le lire au-delà du traitement de la requête. Le jeton de
  notifications de l'app va au hub de l'utilisateur, qui, sans sa propre clé APNs,
  l'enregistre auprès du relais de notifications de l'éditeur ; le relais en garde le
  SHA-256 avec l'identifiant aléatoire du hub tant que le hub lui envoie des notifications.
  L'empreinte d'un identifiant d'appareil est pseudonyme, pas anonyme : elle se déclare.
  Elle n'est pas liée : il n'y a pas de compte, et le nom du hub au relais est le même
  « Home hub » pour tous. Rien d'autre n'est collecté : ce qui passe par le relais avec
  chaque notification (un texte générique, le genre d'événement, une pastille, une
  référence opaque) n'est pas gardé au-delà de sa remise à Apple, et tout le reste de ce
  que Lineup envoie va au serveur de l'utilisateur, que l'éditeur ne peut pas joindre.
  L'app n'a ni mesure d'audience, ni publicité, ni SDK de plantage, ni SDK tiers (son seul
  paquet, swift-markdown d'Apple, tourne sur l'appareil). Les rapports de plantage viennent
  du partage facultatif d'Apple, qui ne se déclare pas.
- **Suivi** : non. `NSPrivacyTracking` vaut false et il n'y a aucun domaine de suivi.

## Captures d'écran

Prises sur les données de démo avec `sh apple/AppStore/screenshots.sh` (clair, 9:41,
batterie pleine), et gardées sur la branche
[chore/proof/app-store-screenshots](https://github.com/robinalexandre/lineup/tree/chore/proof/app-store-screenshots).

| Plateforme | Taille | Demandé | Fichiers |
|---|---|---|---|
| iPhone 6,9" | 1320 × 2868 portrait | Oui, de 1 à 10 ; les iPhone plus petits les reprennent | `iphone-6.9/<langue>/01-today.png` … `10-places.png` (10) |
| iPhone Duo | 2853 × 2007, l'écran intérieur en paysage | Facultatif jusqu'en avril 2027, puis demandé pour les builds faits avec le SDK iOS 27.1 ou plus récent ; avec elles, la fiche affiche le badge « Made for iPhone Duo » | `iphone-duo/<langue>/01-today.png` … `10-recipe.png` (10) |
| iPad 13" | 2752 × 2064, paysage | Oui, de 1 à 10, puisque l'app tourne sur l'iPad ; les iPad plus petits les reprennent | `ipad-13/<langue>/01-today.png` … `10-recipe.png` (10) |
| Mac | 2560 × 1600 | Oui, pour la plateforme Mac | `mac/<langue>/01-today.png` … `05-knowledge.png` (5) |

L'ordre sur la fiche : Aujourd'hui, une pull request, Pro, l'écran Fonctionnalités et ses
interrupteurs, un connecteur connecté, Comptes, la feuille de remplissage des mots de passe,
les repas, le savoir, les lieux ; sur l'iPhone Duo : Aujourd'hui à côté d'un handoff, une
pull request à côté de sa liste, l'assistant à côté de son portrait, Fonctionnalités, le
connecteur et Comptes (pas la feuille de remplissage : en paysage, son clavier la cache), les
repas, le savoir, un programme d'entraînement, une recette ; sur l'iPad, les dix mêmes que
sur le Duo. Les écrans des Réglages
s'ouvrent par des arguments de lancement de la démo (`-SettingsOpen`, `-SettingsConfigure`,
`-SettingsFill`, `-SettingsScrollTo`) ; sur le Mac : Aujourd'hui, une pull request, le sport, les repas, le savoir.
Chaque série existe en français, en anglais, en espagnol et en chinois, données d'exemple
comprises (`LINEUP_SHOT_LANGUAGE=en`, `es`, `zh-Hans` ; `LINEUP_SHOT_SETS=iphone`, `duo`,
`ipad` ou `mac` ne prend qu'une série).

Les images du Duo montrent le téléphone ouvert tenu en paysage, où une liste et son élément
sont côte à côte. App Store Connect prend aussi l'écran extérieur (1398 × 2034) et l'écran
intérieur en portrait (2007 × 2853), mais ce sont la mise en page iPhone à une colonne. Aucune
commande n'ouvre le simulateur : le script place l'app dans une session redimensionnable à la
taille de l'écran intérieur (890 × 626 pt) et met l'image aux pixels de l'écran intérieur ;
elle n'a pas de barre d'état
([ARCHITECTURE §9.3](../../apple/ARCHITECTURE.md#93-folded-and-unfolded-on-the-iphone-duo-simulator)).
Les images de l'iPad sont aussi en paysage, où la barre latérale, une liste et son élément
tiennent côte à côte : aucune commande ne
fait pivoter un simulateur, donc le script le fait d'abord tourner par un test d'interface
(`StoreScreenshotTests`) ; elles gardent la barre d'état. Les tailles sont dans les [spécifications des captures](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/)
d'Apple.

## Dans App Store Connect, pas à pas

1. **Créez la fiche de l'app** (Apps › + › Nouvelle app), si elle n'existe pas :
   plateformes iOS (ajoutez macOS plus tard), le nom pris dans [le nom](#nom-et-sous-titre),
   langue principale français, le bundle id du build de l'App Store (`LINEUP_BUNDLE_ID`), un
   SKU de votre choix (`lineup-ios`).
2. **Obtenez un build** : lancez le workflow App Store dans Xcode Cloud (distribution
   « TestFlight and App Store »). Le build apparaît dans TestFlight après traitement ;
   installez-le une fois depuis TestFlight, touchez « Essayer la démo », et vérifiez que
   Réglages › À propos ouvre les deux pages.
3. **Informations sur l'app** : nom et sous-titre par langue (ajoutez l'anglais,
   l'espagnol et le chinois avec le « + » à côté de la langue), catégorie, droits sur le
   contenu, classification par âge (plus haut).
4. **Prix et disponibilité** : gratuit ; tous les pays, ou la France et l'UE d'abord.
5. **App Privacy** : l'URL de la politique de confidentialité, puis « Oui, nous collectons
   des données » : Identifiants › Identifiant de l'appareil, non lié, pas de suivi,
   fonctionnement de l'app (plus haut).
6. **La version (1.0)** : pour le français, l'anglais, l'espagnol et le chinois, le texte
   promotionnel, la description, les mots-clés, l'URL d'assistance, les nouveautés ; les
   captures de l'iPhone 6,9", de l'iPhone Duo et de l'iPad 13" ; puis **Build** › choisissez le build Xcode
   Cloud ; Informations pour la revue : pas de connexion, le contact, les notes.
7. **Publication** : « Publier manuellement cette version », la première fois.
8. **Ajouter pour la revue**, puis **Soumettre**. La première revue prend en général d'un
   jour à quelques jours ; une question arrive dans les messages d'App Store Connect
   (Resolution Center).
9. **Le Mac, quand il est prêt** : sur la même fiche, « + » à côté des plateformes › macOS.
   Il partage le bundle id (un seul achat pour les deux) ; il lui faut son propre build
   (l'archive `Lineup-macOS` du workflow), ses captures Mac, et sa propre soumission.
10. **Les mises à jour** : augmentez `MARKETING_VERSION` dans `apple/Config/Base.xcconfig`,
    lancez le workflow, créez la nouvelle version dans App Store Connect, écrivez
    `release_notes.txt`, soumettez.

## Ce qui fait d'habitude refuser une telle app

| Motif | Comment il a été devancé |
|---|---|
| 2.1 : la revue ne passe pas le premier écran sans serveur ni compte | « Essayer la démo » sur le premier écran, toute l'app sur des données d'exemple ; les notes disent où elle est et proposent un hub de test réel |
| 2.1 : la revue ne trouve pas une fonction que les notes ou la description nomment | Les notes passent chaque onglet en revue et disent où sont les Réglages, la sortie de la démo et la politique |
| 2.5.4 : un mode d'arrière-plan qu'on ne voit pas servir | `location` ne sert que l'interrupteur du suivi régulier, que les notes montrent et justifient (une fonction visible, désactivée par défaut) ; les notes disent comment entendre `audio` fonctionner |
| 2.5.4 / 5.1.1 : la position en continu en arrière-plan | Désactivée par défaut derrière son propre interrupteur avec une note sur la batterie, l'indicateur bleu affiché, les données sur le serveur de l'utilisateur seulement, un but annoncé (son propre historique et un téléphone perdu) |
| 5.1.1(i) : pas de politique de confidentialité dans l'app | Réglages › À propos y renvoie |
| 5.1.2(i) : des données envoyées à une IA tierce sans le dire | L'app n'envoie rien à une IA ; À propos, la politique et les notes disent que le serveur de l'utilisateur appelle le fournisseur qu'il a choisi |
| 4.2 : « l'app dépend d'un service externe et fait peu de choses seule » | La description dit que c'est l'app d'un serveur auto-hébergé, et la démo montre une app native complète |
| 2.3 : une fiche qui ne correspond pas à l'app, ou un texte provisoire | Des textes écrits à partir des écrans de la démo ; `check_metadata.py --release` refuse un texte provisoire ou un mot interdit |
| 5.1.1 : une autorisation demandée au lancement sans raison | Chaque autorisation est demandée au premier usage de sa fonction, avec un texte d'usage qui dit où vont les données |
