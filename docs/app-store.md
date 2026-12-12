# Publishing Lineup on the App Store

The checklist for whoever submits Lineup (the iPhone, iPad and Mac app in [apple/](../apple)) to
the App Store: what was audited against Apple's rules, the texts and answers to paste into
App Store Connect, the screenshots, and the steps, in order. The build's identity and the
Xcode Cloud workflows are in [apple/AppStore/RELEASE.md](../apple/AppStore/RELEASE.md).

The store texts below are copies of the files of
[apple/AppStore/metadata](../apple/AppStore/metadata), which CI checks against Apple's
limits (`python3 apple/AppStore/check_metadata.py --release`); a test keeps the two equal.

## Before you submit

Things only the publisher can do, outside the repository:

- [ ] **Xcode Cloud, the App Store workflow**: its archive actions (`Lineup-iOS`, and
  `Lineup-macOS` for the Mac) use the distribution **"TestFlight and App Store"**. A build
  archived as "TestFlight (Internal Testing Only)" can never be submitted for review.
- [ ] **Xcode Cloud, the environment**: `LINEUP_BUNDLE_ID`, `LINEUP_APP_GROUP`,
  `LINEUP_KEYCHAIN_SERVICE`, `LINEUP_ID_PREFIX` and `LINEUP_TEAM_ID` set
  ([RELEASE.md](../apple/AppStore/RELEASE.md#the-builds-identity)), and
  **`LINEUP_ASSISTANT_NAME` empty or absent**: set, it becomes a Siri name of the app
  (`INAlternativeAppNames`) for everyone who installs the store build, and puts that name
  in the binary. The assistant's name comes from each user's hub, never from the build.
  `ci_post_clone.sh` warns when it is set.
- [ ] **Xcode Cloud, the links**: remove `LINEUP_LINK_HOST` from the workflow and set
  `LINEUP_UNIVERSAL_LINKS=YES` instead. The build is then associated with the default
  `lineup-agent.tech` (`applinks:lineup-agent.tech`, `LineupLinkHost`), whose
  `apple-app-site-association` already names the store build's app id
  (`LINEUP_SITE_APP_IDS` on the site): every user's hub that sets `LINEUP_LINK_HOST=lineup-agent.tech`
  sends `https://lineup-agent.tech/h/<its host>/<kind>/<rest>`, which the app opens only when
  paired with that hub ([hub.md](hub.md#universal-links)). Set to one person's server, the
  store build would carry that host for everyone, and no other user's shared link would ever
  open the app. Do the same in the TestFlight workflow when it builds the same bundle id.
  The publisher's own hub keeps working by its own address; its own-domain links
  (`https://<its host>/lineup/…`) then open its web app in Safari, until it sends shared
  links too (`LINEUP_LINK_HOST=lineup-agent.tech` on that server).
- [ ] **The site redeployed** after this page and [privacy.md](privacy.md) and
  [support.md](support.md) are merged ([site.md](site.md#deploying-it)), so that
  `https://lineup-agent.tech/docs/privacy/`, `/docs/support/` and their `/fr/docs/` twins
  answer: App Review opens them.
- [ ] **The app in four languages**: the store page goes out in French, English, Spanish
  and Chinese, the languages the interface speaks, with screenshots taken in each.
- [ ] **A test hub, optional but recommended**: the review notes offer App Review a live hub
  on request. Have one ready with fictional data and a pairing code you can make on the
  day (never your own hub).
- [ ] **HealthKit on the App ID**: Certificates, Identifiers & Profiles › the app's identifier
  › Capabilities › HealthKit, with "Background Delivery" ticked, before the first build that
  carries `com.apple.developer.healthkit` and `com.apple.developer.healthkit.background-delivery`
  (`apple/Config/Lineup.entitlements`, `LineupLinks.entitlements`). Without it Xcode Cloud's
  export fails ("provisioning profile doesn't include the entitlement"). Then answer App
  Store Connect's Health questions: the app reads Health, writes nothing, shares nothing with
  third parties, and the policy says so ([privacy.md](privacy.md#apple-health)).
- [ ] **The EU trader status** (Digital Services Act), in App Store Connect › Business:
  without it the app is not distributed in the European Union. A trader's address and
  contact are shown on the store page.
- [ ] **The push relay answers at its public address**: the publisher's relay runs (free
  for now), and every hub without its own APNs key uses
  `https://lineup-agent.tech/relay/v1` by default ([hub.md](hub.md#push-notifications)).
  `curl -s -o /dev/null -w '%{http_code}' -X POST https://lineup-agent.tech/relay/v1/push`
  answers `401`, not `404`. The texts here say so together: the "Notifications" section of
  [privacy.md](privacy.md#notifications) and its French twin, the App Privacy answer below
  (Identifiers › Device ID), `NSPrivacyCollectedDataTypes` in
  `apple/App/Shared/Resources/PrivacyInfo.xcprivacy`, and the review notes
  ([privacy-labels.md](../apple/AppStore/privacy-labels.md) has the details). Stopping the
  relay, or keeping no token hash, changes all of them back to "Data Not Collected".

## Review audit

Checked on 2026-12-08 against the [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/)
(last updated October 16, 2026). Search `apple/App`, `apple/Extensions` and
`apple/Packages/HubKit/Sources` again before each submission.

| Guideline | What Apple checks | Where Lineup stands |
|---|---|---|
| 2.1(a) App completeness | Full access for the reviewer: a demo account, or a fully featured demo mode, and live back-end services | No account and no back end of ours. "Try the demo" on the first screen runs the whole app on fictional data, with no network (`HubStore/DemoMode.swift`), labelled by a banner on every list. The review notes say where it is and offer a live test hub |
| 2.3.3, 2.3.8, 2.3.14 Screenshots and assets | The app in use, fit for all audiences, no misleading claims | Taken from the demo data by `apple/AppStore/screenshots.sh`: real screens, fictional people and repositories |
| 2.3.7 Name, subtitle, keywords | 30 characters, unique name, no third-party marks or other apps' names | "Lineup" and "Lineup Assistant" are taken: see [the name](#name-and-subtitle). `forbidden_words.txt` keeps third-party marks out of the texts |
| 2.5.1 Public APIs | No private API | None in Release: the one `dlsym` (Mac snapshots) compiles in Debug only; no `NSSelectorFromString`, `NSClassFromString` or private framework |
| 2.5.4 Background modes | Each declared mode used for its purpose | `location` serves one user-visible feature only, "Regular tracking" (off by default, its own switch with a battery note, the blue status-bar indicator shown while it runs): the user's own location history with short trips, and a recent last known position for a lost phone, both on the user's own server. Significant changes, visits and region monitoring need no background mode. The review notes say where the switch is. `audio` plays a guided workout's spoken cues with the screen locked; `fetch` and `remote-notification` refresh the lists and widgets |
| 2.5.6 Web browsing | WebKit for any in-app browser | No web view: links open in Safari. The server's remote browser is never shown in the app |
| 4.2 Minimum functionality | More than a website, useful on its own | Native iPhone, iPad and Mac app (widgets, Live Activities, controls, Shortcuts, the share sheet, menu bar, offline copy). It needs the user's server, and the demo shows everything without one |
| 4.5.4 Push notifications | Not required for the app to work | The app works fully without them; they are asked for on the last onboarding step, optional |
| 5.1.1(i) Privacy policy | A link in App Store Connect **and inside the app** | Was missing in the app: Settings › About now links the privacy policy and the support page (`LINEUP_SITE_HOST`) |
| 5.1.1(ii), (iii) Permissions | Purpose strings, only what the feature needs | Every purpose string is present and says where the data goes (camera, photos, microphone, Face ID, location when in use and always, AlarmKit, local network) |
| 5.1.1(v) Account deletion | Deletion in the app when it creates accounts | No account is created. Unpairing deletes the device's token and data |
| 5.1.2(i) Third-party AI | Disclose where personal data goes, including to a third-party AI, and get permission | The app sends nothing to an AI provider: the user's own hub calls the model provider the user chose, with their own account. Settings › About says so, as do the privacy policy and the review notes. Residual risk: a reviewer may still ask for an in-app consent; the answer is that the user configured that provider on their own server |
| 5.1.3 Health and health research | Health data not used for advertising or marketing, not stored in iCloud, not shared with third parties without consent; the policy says what is read and why | The app only reads Health, type by type as the user ticks it (Settings › Health, iOS asks for each), writes nothing, and sends what it reads to the user's own hub only: never iCloud, never the publisher, never an ad or analytics SDK. The privacy policy has an "Apple Health" section and the purpose string says the same. Unticking a type, leaving Health or unpairing has the hub delete it. HealthKit and its background delivery are entitlements (`com.apple.developer.healthkit`, `…healthkit.background-delivery`) that need the capability on the App ID. The demo has no Health screen: the review notes say so and offer a test hub where it is on |
| 1.2 User-generated content | Filtering and reporting for content shared between users | Nothing is shared between users: each person sees only their own hub's data |
| 5.2.1 Third-party marks | No marks without permission | The description names WhatsApp, Telegram, Home Assistant and Hostinger only to say what Lineup works with (`description_marks.txt`); no AI provider is named, and the name, subtitle, keywords and promotional text carry no mark at all (`forbidden_words.txt`, guideline 2.3.7). In the app, GitHub and Azure DevOps name the sources of the Work lists, and "Claude" the coding agent the user's own computers run (five strings, such as "Confier à Claude…"): they say what the user connected, not who made the app. A reviewer could still ask; then word them generically |
| Export compliance | Encryption declared | `ITSAppUsesNonExemptEncryption` is `NO`: only Apple's HTTPS stack, the Keychain and a SHA-256 hash, all exempt. No question per build |
| Personal data in the build | Nothing personal in a public build | None in the code, the fixtures or the strings (names like Jo and Sam, `example.com` hosts). The assistant's name comes from the hub (`GET /about`, "Assistant" by default); only `LINEUP_ASSISTANT_NAME` could add one, see above |
| Debug tools | No test menus in the store build | The component gallery opens in Debug builds only; the screenshot hooks (`-HubMock`, `-HubRoute`…) answer only to launch arguments |

Found and left as they are, not review blockers:

- The `NSExceptionDomains` entries in both `Info.plist` files are IP ranges (`10.0.0.0/8`…),
  which App Transport Security does not read; it does not apply to IP addresses at all, so
  plain HTTP to a home address works anyway, and `HubClient` is what limits it to home
  network ranges. A hub named `something.local` would need `NSAllowsLocalNetworking`.
- The iOS app runs on the iPad too (`TARGETED_DEVICE_FAMILY` 1,2, all four orientations), so
  App Store Connect asks for iPad 13" screenshots (below). The hub's silent "where is it?"
  push stays for the iPhone: an iPad ignores it.

## Store texts

French is the app's primary language (`developmentLanguage: fr`). Paste each block into App
Store Connect › the app › the version (description, keywords, promotional text, what's new,
URLs) and › App Information (name, subtitle), in French, English, Spanish and Chinese: the
app's interface speaks all four.

### Name and subtitle

The plain "Lineup" is taken on the App Store, and so are "Lineup Assistant" and "Lineup:
Your Own Assistant" (checked on 2026-12-08). App Store Connect accepted "Lineup – Personal
Assistant" in English. The home-screen name stays "Lineup" (`CFBundleDisplayName`). A store name is
unique across the whole store: if one is refused, take the next line of
`metadata/<locale>/name_options.txt`, with its subtitle.

| Locale | First choice | Then |
|---|---|---|
| French | Lineup – Assistant personnel | Lineup – Ton propre assistant · Lineup – Agent auto-hébergé · Lineup - Home Agent |
| English | Lineup – Personal Assistant (accepted) | Lineup – Self-Hosted Agent · Lineup - Home Agent |
| Spanish | Lineup – Asistente personal | |
| Chinese | Lineup – 私人助理 | |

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

### French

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

Support URL `https://lineup-agent.tech/fr/docs/support/`, privacy policy URL
`https://lineup-agent.tech/fr/docs/privacy/`.

### English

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

Support URL `https://lineup-agent.tech/docs/support/`, privacy policy URL
`https://lineup-agent.tech/docs/privacy/`.

### Spanish and Chinese

The same fields are in [metadata/es-ES](../apple/AppStore/metadata/es-ES) and
[metadata/zh-Hans](../apple/AppStore/metadata/zh-Hans), within Apple's limits. The site has
no Spanish or Chinese pages: their URLs are the English ones. The demo button's label
("Probar la demo", "试用演示") is the app's own.

### Review notes

App Store Connect › the version › App Review Information › Notes. Sign-in required: **no**.
Contact: a person who answers within a day.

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

### Category and copyright

- Primary category **Productivity**, secondary **Utilities**.
- Copyright: `2026 The Lineup contributors` (change it to the publisher's name if you
  prefer; it is shown on the store page).
- Content rights: the app shows only the user's own data, no third-party content.
- Price: free, no in-app purchase.

### Age rating

App Store Connect › App Information › Age Rating. Expected result: **9+**, because of the
health and wellness content.

| Question | Answer | Why |
|---|---|---|
| Parental controls | No | |
| Age assurance | No | |
| Unrestricted web access | No | No in-app browser; links open in Safari |
| User-generated content | No | Nothing is shared between users |
| Social media | No | |
| Messaging and chat | No | The chat is with the user's own assistant, never with other people |
| Shared location | No | The position goes to the user's own server only, never to another person |
| Advertising | No | |
| Mature themes (profanity, horror, alcohol, dating) | None | |
| Medical or treatment information | None | |
| Health or wellness topics | **Yes** | Calorie and protein estimates, meal advice, workout programmes |
| Sexuality, nudity, violence, weapons | None | |
| Gambling, simulated gambling, contests, loot boxes | None | |

### App Privacy

App Store Connect › App Privacy. Privacy policy URL:
`https://lineup-agent.tech/docs/privacy/`.

- **Do you or your third-party partners collect data from this app?** **Yes**, one type:

  | Data type | Linked to the user | Used for tracking | Purposes |
  |---|---|---|---|
  | Identifiers › Device ID | No | No | App Functionality |

- Why: Apple counts as collected what leaves the device so that the publisher or its
  partners can read it beyond serving the request. The app's push token goes to the user's
  hub, which, without an APNs key of its own, registers it with the publisher's push relay;
  the relay keeps its SHA-256 with the hub's random id for as long as the hub pushes to
  it. A hash of a device-level identifier is pseudonymous, not anonymous, so it is
  declared. It is not linked: there is no account, and the hub's name at the relay is the
  same "Home hub" for everyone. Nothing else is collected: what passes through the relay
  with each push (a generic text, the kind of event, a badge, an opaque reference) is not
  kept beyond handing it to Apple, and everything else Lineup sends goes to the user's own
  server, which the publisher cannot reach. The app has no analytics, no advertising, no
  crash SDK and no third-party SDK (its one package, Apple's swift-markdown, runs on the
  device). Crash reports come from Apple's own opt-in sharing, which is not declared.
- **Tracking**: no. `NSPrivacyTracking` is false and there is no tracking domain.

## Screenshots

Taken from the demo data with `sh apple/AppStore/screenshots.sh` (light, 9:41, full
battery), and kept on the branch
[chore/proof/app-store-screenshots](https://github.com/robinalexandre/lineup/tree/chore/proof/app-store-screenshots).

| Platform | Size | Needed | Files |
|---|---|---|---|
| iPhone 6.9" | 1320 × 2868 portrait | Yes, 1 to 10; smaller iPhones reuse them | `iphone-6.9/<language>/01-today.png` … `10-places.png` (10) |
| iPhone Duo | 2853 × 2007, the inner display in landscape | Optional until April 2027, then required for builds made with the iOS 27.1 SDK or later; with them the store page shows the "Made for iPhone Duo" badge | `iphone-duo/<language>/01-today.png` … `10-recipe.png` (10) |
| iPad 13" | 2752 × 2064, landscape | Yes, 1 to 10, since the app runs on the iPad; smaller iPads reuse them | `ipad-13/<language>/01-today.png` … `10-recipe.png` (10) |
| Mac | 2560 × 1600 | Yes, for the Mac platform | `mac/<language>/01-today.png` … `05-knowledge.png` (5) |

The order on the store page: Today, a pull request, Work, the Features screen with its
switches, a connector signed in, Accounts, the password fill sheet, meals, knowledge,
places; on the iPhone Duo: Today beside a handoff, a pull request beside its list, the
assistant beside its portrait, Features, the connector and Accounts (no fill sheet: its
keyboard covers it in landscape), meals, knowledge, a workout programme, a recipe; on the
iPad, the same ten as on the Duo. The Settings screens open from launch arguments of the demo (`-SettingsOpen`,
`-SettingsConfigure`, `-SettingsFill`, `-SettingsScrollTo`); on the
Mac: Today, a pull request, sport, meals, knowledge. Each set is in French, English, Spanish
and Chinese, the sample data included (`LINEUP_SHOT_LANGUAGE=en`, `es`, `zh-Hans`;
`LINEUP_SHOT_SETS=iphone`, `duo`, `ipad` or `mac` takes one set only).

The Duo pictures show the unfolded phone held in landscape, where a list and its item sit
side by side. App Store Connect also takes the cover display (1398 × 2034) and the inner one in
portrait (2007 × 2853), but those are the single-column iPhone layout. No command unfolds the
simulator, so the script moves the app to a resizable session of the inner display's size
(890 × 626 pt) and scales the picture to the inner display's pixels; it has no status bar
([ARCHITECTURE §9.3](../apple/ARCHITECTURE.md#93-folded-and-unfolded-on-the-iphone-duo-simulator)).
The iPad pictures are landscape too, where the sidebar, a list and its item fit side by side:
no command rotates a simulator,
so the script has a UI test (`StoreScreenshotTests`) turn it on its side first; they keep the
status bar. Apple's [screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/)
list the sizes.

## In App Store Connect, step by step

1. **Create the app record** (Apps › + › New App), unless it exists: platforms iOS (add
   macOS later), name from [the name](#name-and-subtitle), primary language French, the
   store build's bundle id (`LINEUP_BUNDLE_ID`), an SKU of your choice (`lineup-ios`).
2. **Get a build**: run the App Store workflow in Xcode Cloud (distribution "TestFlight
   and App Store"). The build shows in TestFlight after processing; install it from
   TestFlight once, tap "Try the demo", and check Settings › About opens both pages.
3. **App Information**: name and subtitle per localization (add English, Spanish and
   Chinese with the "+" next to the language), category, content rights, age rating
   (above).
4. **Pricing and Availability**: free; every country, or France and the EU first.
5. **App Privacy**: privacy policy URL, then "Yes, we collect data": Identifiers › Device
   ID, not linked, not tracking, App Functionality (above).
6. **The version (1.0)**: for French, English, Spanish and Chinese, the promotional text,
   description, keywords, support URL, what's new; the screenshots of the 6.9" iPhone, of
   the iPhone Duo and of the 13" iPad; then **Build** › pick the Xcode Cloud build; App Review Information: no
   sign-in, contact, the notes.
7. **Release**: "Manually release this version", the first time.
8. **Add for Review**, then **Submit**. The first review usually takes from a day to a few
   days; a question comes back in App Store Connect's messages (Resolution Center).
9. **The Mac, when ready**: on the same record, "+" next to the platforms › macOS. It
   shares the bundle id (one purchase for both); it needs its own build (the workflow's
   `Lineup-macOS` archive), its Mac screenshots, and its own submission.
10. **Updates**: raise `MARKETING_VERSION` in `apple/Config/Base.xcconfig`, run the
    workflow, create the new version in App Store Connect, write `release_notes.txt`,
    submit.

## What usually gets such an app rejected

| Reason | How it was pre-empted |
|---|---|
| 2.1: the reviewer cannot get past the first screen without a server or an account | "Try the demo" on the first screen, the whole app on sample data; the notes say where it is and offer a live test hub |
| 2.1: the reviewer cannot find a feature the notes or the description name | The notes walk through each tab and where Settings, the demo's exit and the policy are |
| 2.5.4: a background mode the reviewer cannot see in use | `location` serves the regular tracking switch alone, which the notes point to and justify (a user-visible feature, off by default); the notes say how to hear `audio` working |
| 2.5.4 / 5.1.1: continuous background location | Off by default behind its own switch with a battery note, the blue indicator shown, the data on the user's own server only, a stated purpose (the user's own history and a lost phone) |
| 5.1.1(i): no privacy policy inside the app | Settings › About links it |
| 5.1.2(i): data sent to a third-party AI without disclosure | The app sends nothing to an AI; About, the policy and the notes say the user's server calls the provider the user chose |
| 4.2: "the app needs an external service and does little on its own" | The description says it is the app of a self-hosted server, and the demo shows a full native app |
| 2.3: metadata that does not match the app, or placeholder text | Texts written from the demo's screens; `check_metadata.py --release` refuses a placeholder or a forbidden word |
| 5.1.1: permission asked at launch with no reason | Each permission is asked when its feature is first used, with a purpose string that says where the data goes |
