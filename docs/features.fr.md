# Tout ce que fait Lineup

Tout ce que Lineup peut faire pour vous, une ligne par fonction, rangée par catégorie.
**Intégré** marche dès le départ ; **En option** reste éteint tant que vous ne l'allumez
pas, et dit ce qu'il lui faut. Quoi que vous allumiez, les mêmes
[règles](../README.md#security-model) vous protègent : l'assistant n'agit jamais sur ce
qu'il lit dans un mail ou une page web sans vous le demander, et vous voyez tout avant que
ça arrive. Les liens mènent à la documentation, en français sauf les pages techniques.

## Il apprend à vous connaître

<!-- category: learns -->

Avec le temps, il apprend comment vous vivez et travaillez, en fait plus avant que vous demandiez et vous demande moins : une pensée chaque matin, des habitudes qu'il vérifie face à ce que vous avez vraiment fait, des idées, de petites tâches qu'il propose de faire seul quand vous dites toujours oui, un portrait de vous que vous lisez puis adoptez ou écartez. Tout reste sur votre ordinateur.

- **Une nuit pour y repenser** : chaque nuit, il repasse votre journée et garde une pensée pour le matin : un lien avec un jour plus ancien, une intuition, une question, une suggestion ; parfois un fait à retenir, gardé seulement si vous dites oui. _En option : allumé dans les réglages._ [En savoir plus](dreams.md) <!-- hub: dreams -->
- **Il apprend vos habitudes** : chaque nuit, il devine ce que vous lui demanderez le lendemain, puis vérifie avec ce que vous avez vraiment fait ; les sortes de pronostics qui se réalisent sont gardées, les autres abandonnées. _En option : les pensées de la nuit ci-dessus._ [En savoir plus](foresight.md#guesses-checked) <!-- hub: foresight -->
- **Prêt avant que vous demandiez** : une fois ses pronostics assez souvent justes, le point du matin prépare ce dont vous avez d'habitude besoin (la météo de votre sortie de l'après-midi) et vous le propose en une ligne ; un pronostic ne le fait jamais agir. _En option : les habitudes ci-dessus._ [En savoir plus](foresight.md#silent-until-they-prove-right)
- **Une idée certains matins** : une tâche qu'il pourrait faire pour vous, une habitude qu'il pourrait prendre en charge, un lien entre deux de vos projets, posée en question ; rien ne démarre sans votre accord. _En option : les habitudes ci-dessus._ [En savoir plus](foresight.md#ideas) <!-- tools: foresight -->
- **Votre portrait** : une fois par semaine, il écrit comment il vous voit (comment vous travaillez, comment vous décidez, ce qui compte pour vous en ce moment, vos rythmes) ; vous le lisez en entier, puis l'adoptez ou l'écartez, et il ne s'en sert qu'une fois adopté. _En option : les habitudes ci-dessus._ [En savoir plus](foresight.md#the-portrait) <!-- tools: foresight -->
- **« Tu me connais bien ? »** : il vous dit combien de ses derniers pronostics se sont réalisés. _En option : les habitudes ci-dessus._ [En savoir plus](foresight.md#guesses-checked) <!-- tools: foresight -->
- **Il vous demande de moins en moins** : une fois que vous avez approuvé quelques fois la même petite tâche (un mail rangé dans le même dossier, un drapeau, un rappel coché dans la même liste), il vous demande une fois s'il peut la faire seul désormais ; vous pouvez aussi le lui demander vous-même. Seulement de petites tâches que l'on peut défaire et qui n'envoient rien. _En option : allumé, des mails ou des Rappels Apple, une discussion._ [En savoir plus](standing-approvals.md) <!-- tools: standing_approvals; hub: autonomy -->
- **Repris quand vous voulez** : « qu'est-ce que tu fais sans me demander ? » les liste avec le nombre de fois où chacun a servi ; une phrase, ou un geste dans l'app, en reprend un. _En option : ce qui précède._ [En savoir plus](standing-approvals.md#how-a-rule-is-made) <!-- hub: autonomy -->
- **Ce qu'il a lu demande toujours votre oui** : une telle permission couvre exactement son dossier ou sa liste, rien d'autre ; ce qu'un mail ou une page pourrait le pousser à faire vous attend toujours. _Intégré._ [En savoir plus](standing-approvals.md#where-a-rule-applies)
- **Ce qu'il sait de vous, sur un écran** : dans l'app, le portrait ligne par ligne, les faits qu'il retient avec le jour où chacun a été gardé, ceux qu'une nuit garderait et la réussite de ses devinettes ; chaque ligne s'adopte, se reformule ou s'oublie d'un geste. _En option : la mémoire ou le portrait ci-dessus._ [En savoir plus](hub-api.md#21-portrait) <!-- hub: portrait -->
- **Ses nuits, dans l'app** : la pensée de la nuit dernière et les nuits d'avant ; vous dites si une pensée ou une idée vous a été utile, ce qui oriente seulement les nuits suivantes, ou vous en faites un rappel que vous enregistrez ; un fait qu'une nuit garderait n'entre dans sa mémoire que sur votre geste, et rien n'attend de réponse. _En option : les pensées de la nuit ci-dessus._ [En savoir plus](hub-api.md#22-dreams) <!-- hub: dreams -->
- **Ce qu'il apprend reste à vous** : gardé dans des fichiers sur votre propre ordinateur, jamais utilisé pour entraîner une IA ; le portrait est à vous de lire, d'adopter ou d'écarter, la mémoire un fichier texte que vous pouvez modifier. _Intégré._ [En savoir plus](foresight.md)
- **Des sujets qu'il n'aborde jamais** : nommez les sujets qu'il doit laisser de côté ; la nuit, ses idées, le conseil des repas et chaque réponse les évitent tant que vous n'en parlez pas. _En option : réglé dans les réglages des rêves de la nuit._ [En savoir plus](dreams.md#rules) <!-- hub: dreams -->

## Il se souvient, et vous voyez tout

<!-- category: memory -->

Il retient ce que vous lui dites, garde la trace de vos conversations passées et cherche dans vos propres notes avant de dire qu'il ne sait pas. Tout ce qu'il sait tient dans des fichiers que vous pouvez lire et ranger, et dans l'app sous forme de carte.

- **Il retient ce que vous lui dites** : « retiens que l'anniversaire de ma sœur est en mai », une ligne datée dans un simple fichier texte que vous pouvez lire, modifier ou vider ; « oublie… » l'enlève. _Intégré._ [En savoir plus](memory.md#facts-memorymd) <!-- tools: memory -->
- **Ce qui vaut un temps** : un invité cette semaine, un voyage, une adresse provisoire : il cesse de s'en servir après le dernier jour. _Intégré._ [En savoir plus](memory.md#facts-memorymd) <!-- tools: memory -->
- **Rien d'ajouté dans votre dos** : un mail ou une page web ne peut jamais lui faire retenir ou oublier quelque chose ; après en avoir lu un, il vous montre les mots exacts et attend votre oui. Les mots de passe et les clés sont refusés. _Intégré._ [En savoir plus](memory.md#facts-memorymd) <!-- tools: memory -->
- **Comment il a réussi** : les étapes d'un travail qui s'est bien passé, retrouvées la fois suivante au lieu de chercher à nouveau. _Intégré._ [En savoir plus](memory.md#procedures-proceduresmd) <!-- tools: procedures -->
- **Les conversations passées** : un journal de ce que vous avez demandé et de ce qu'il a répondu, cherché et relu par jour. _Intégré._ [En savoir plus](memory.md#past-conversations) <!-- tools: past_conversations -->
- **Les alertes refusées** : une alerte dont vous ne voulez plus se tait jusqu'à ce que vous la rappeliez. _Intégré._ [En savoir plus](memory.md#alerts-you-turned-down) <!-- tools: turned_down -->
- **Vos propres notes** : vos notes cherchées par mots, par sens et par les liens entre elles avant qu'il dise ne pas savoir ; le sens est calculé sur votre propre machine, rien n'est envoyé ailleurs. Les notes sont gardées sur votre serveur avec leur historique ; un dépôt Git est facultatif. _En option : la base de connaissances, active par défaut._ [En savoir plus](knowledge.md) <!-- tools: knowledge; hub: kb -->
- **Tout ce qu'il sait, en carte** : vos notes et ce qu'il retient de vous dessinés en carte dans l'app, avec les liens et les notes voisines de chacune, une liste et une recherche. _En option : la base de connaissances._ [En savoir plus](hub.md#the-knowledge-base) <!-- hub: kb -->
- **Ce qu'il retient, rangé par sujet** : chaque fait et chaque procédure devient une note sur la carte, rangée sous un à trois sujets à côté de vos propres notes. _En option : la base de connaissances, active par défaut avec elle._ [En savoir plus](memory-notes.md) <!-- tools: memory_notes; hub: memory_notes -->
- **Travail et maison séparés** : les notes placées dans l'espace Pro ou Perso selon leurs sujets, pour qu'un ordinateur qui demande un espace ne reçoive jamais une note de l'autre. _En option : la base de connaissances et l'app._ [En savoir plus](hub.md#pro-and-perso)
- **Des leçons dans vos notes** : ce que la revue de nuit a appris devient des notes de votre base de connaissances. _En option : la revue de nuit et l'extra curation._ [En savoir plus](review.md#lessons-for-your-knowledge-base-optional)
- **Vos documents aussi** : vos espaces de stockage et les fichiers que vous lui envoyez sont lus et cherchés par ce qu'ils disent (voir Fichiers et espaces de stockage). _En option : un espace de stockage._ [En savoir plus](drives.md#search-inside-the-files)
- **Gardé où vous voulez** : la mémoire dans des fichiers sur votre ordinateur ou dans un dépôt GitHub privé à vous, un changement à la fois, une copie locale quand GitHub est en panne. _En option : un jeton GitHub pour le dépôt._ [En savoir plus](memory.md#where-the-two-files-live-memory_store) <!-- tools: memory -->
- **Des dépôts chiffrés** : mémoire, notes et tâches lues et écrites dans un dépôt chiffré avec git-crypt. _En option : la clé du dépôt._ [En savoir plus](memory.md#optional-a-repository-encrypted-with-git-crypt)

## Lui parler

<!-- category: talk -->

Une discussion dans l'app, Siri, WhatsApp, Telegram, Home Assistant Assist, Google Home et Alexa, des messages vocaux compris et répondus à voix haute, des notifications push, un point du matin, votre propre client.

- **Des questions en langage courant** : demandez n'importe quoi et rebondissez sur la réponse ; les réponses sont écrites pour être dites, affichées en notification ou lues dans une discussion. _Intégré._ [En savoir plus](setup.md#5-talking-to-it)
- **Anglais, français, espagnol et chinois** : l'assistant répond dans votre langue, et les apps comme les mots que son code écrit lui-même (notifications, briefings, boutons, page de configuration) parlent les quatre. _Intégré._ [En savoir plus](settings.md)
- **Que sais-tu faire ?** : il dit ce qu'il peut vraiment faire maintenant, d'après les outils allumés, et ce qui tourne tout seul. _Intégré._ [En savoir plus](setup.md#6-check-update-back-up) <!-- tools: capabilities -->
- **Le point du matin et le bilan du soir** : le premier rendez-vous et l'heure de partir, les mails qui attendent une réponse, les pull requests à relire, les rappels, la météo et les créneaux dehors, la pensée de la nuit ; les rubriques sont à vous. _Intégré._ [En savoir plus](tasks.md#the-briefing-and-the-recap-by-themselves)
- **Siri et Raccourcis** : demandez depuis un iPhone, un HomePod, un Mac ou CarPlay ; Siri continue d'écouter après chaque réponse jusqu'à « non merci », et un Mac construit les Raccourcis pour vous. _En option : l'agent joignable depuis votre téléphone._ [En savoir plus](siri-shortcut.md)
- **Des Raccourcis tout prêts** : le point du matin quand le réveil s'arrête, un Raccourci par question fréquente, une vérification « je pars ». _En option : les Raccourcis Siri et un Mac pour les construire._ [En savoir plus](siri-shortcut.md#ready-made-shortcuts-macos)
- **Home Assistant Assist** : parlez-lui depuis des satellites vocaux, l'app compagnon sur Android et les montres. _En option : Home Assistant._ [En savoir plus](integrations.md#home-assistant-assist)
- **Le point du matin sur une enceinte** : une automatisation Home Assistant le dit sur n'importe quelle enceinte, à une heure, quand le réveil sonne ou quand quelqu'un rentre. _En option : Home Assistant._ [En savoir plus](integrations.md#briefing-on-a-speaker-from-home-assistant)
- **Google Home et Alexa** : le point du matin via une routine Home Assistant ; les questions libres demandent votre propre skill. _En option : Home Assistant et une routine._ [En savoir plus](integrations.md#google-home--google-assistant)
- **Une discussion WhatsApp** : écrivez-lui, envoyez fichiers et messages vocaux, validez ses propositions d'un geste ; ses points du matin et ses alertes arrivent là, dans « message à vous-même » ou sur un numéro à lui. _En option : une passerelle WAHA que vous faites tourner (un client WhatsApp non officiel)._ [En savoir plus](chat.md#whatsapp) <!-- hub: whatsapp -->
- **Une discussion Telegram** : la même conversation avec un bot à vous, pour une personne ou plusieurs, chacune avec sa conversation. _En option : un bot Telegram._ [En savoir plus](chat.md#telegram) <!-- hub: telegram -->
- **Valider d'un geste** : ce qui attend votre accord arrive en sondage à cocher ; « oui », « oui sauf 2 » ou un pouce levé sur son message marchent aussi. _Intégré._ [En savoir plus](chat.md#what-works-the-same-in-both) <!-- tools: proposals -->
- **Des questions à choix** : quand il lui faut votre choix, il propose quelques réponses à toucher, avec quelques secondes pour changer d'avis. _En option : une discussion._ [En savoir plus](chat.md#what-works-the-same-in-both) <!-- tools: proposals -->
- **Des nouvelles pendant qu'il travaille** : il montre qu'il écrit, glisse une ligne de temps en temps sur une longue demande, et dit quand une tourne encore. _En option : une discussion._ [En savoir plus](chat.md#what-works-the-same-in-both)
- **Messages vocaux compris** : parlez au lieu d'écrire ; votre voix devient du texte à la maison et n'en sort jamais. _En option : l'extra voice (un modèle Whisper local)._ [En savoir plus](chat.md) <!-- hub: voice_messages -->
- **Réponses à voix haute** : un message vocal reçoit un message vocal en retour. _En option : les messages vocaux compris et une clé ElevenLabs._ [En savoir plus](chat.md#voice-replies) <!-- hub: voice_replies -->
- **Vos autres discussions WhatsApp** : il lit à la demande les discussions que vous avez listées (un groupe de famille, un club) et les marque lues quand vous le demandez. _En option : la discussion WhatsApp ci-dessus._ [En savoir plus](chat.md) <!-- tools: whatsapp_chats -->
- **Des discussions qui survivent à un redémarrage** : la conversation, ce qui attend votre accord et les fichiers échangés restent après un redémarrage, puis s'oublient. _Intégré._ [En savoir plus](memory.md#a-chat-across-restarts)
- **Des réponses envoyées dans votre discussion** : une question posée à la voix ou un point du matin peut arriver dans votre discussion, pour y répondre plus tard par écrit. _En option : une discussion._ [En savoir plus](chat.md#what-works-the-same-in-both)
- **Les discussions principales** : là où il vous écrit de lui-même et pose ses propres questions, l'app, WhatsApp ou Telegram, plusieurs à la fois si vous voulez, choisies dans les réglages de l'app ; une question posée dans chacune n'a qu'une réponse, là où vous répondez en premier. _En option : au moins deux discussions._ [En savoir plus](chat.md#main-chats)
- **Notifications push** : points du matin, comptes rendus de tâches et alertes sur n'importe quel téléphone ou ordinateur. _En option : un sujet ntfy._ [En savoir plus](integrations.md#phone-and-desktop-notifications-ntfy) <!-- hub: ntfy -->
- **Vos propres programmes** : une adresse web qu'un script, Home Assistant ou une minuterie peut appeler pour poser une question, avoir le point du matin, envoyer un fichier ou lire les derniers comptes rendus. _Intégré (une API HTTP)._ [En savoir plus](integrations.md)
- **Une discussion dans l'app** : écrivez ou parlez à l'assistant directement dans l'app Lineup, sur iPhone, Mac ou le web, sans messagerie ; ce qu'il propose arrive en carte à cocher, et seul votre geste l'approuve ; son nom en haut ouvre sa fiche, ce qu'il sait et fait seul, avec un point quand quelque chose vous attend. _En option : l'app Lineup connectée (allumée avec elle par défaut)._ [En savoir plus](chat.md#the-lineup-app) <!-- hub: chat -->

## L'app Lineup

<!-- category: app -->

iPhone, Mac et web : Aujourd'hui, rappels, passations, tâches de l'assistant, espaces Pro et Perso, widgets, activités en direct, Raccourcis, recherche, notifications, une démo sans serveur, en anglais, français, espagnol et chinois simplifié.

- **Connecter l'app** : touchez le lien que l'assistant vous envoie, tapez un code ou scannez un QR code ; chaque téléphone ou ordinateur a sa propre clé, que vous pouvez lui reprendre. _En option : le hub allumé, l'agent joignable en HTTPS._ [En savoir plus](hub.md#pairing-the-first-device) <!-- tools: hub_pairing -->
- **Vos appareils** : quel appareil a appairé lequel, un autre appareil appairé depuis un appareil déjà appairé, un appareil révoqué avec ceux qu'il a appairés. _En option : le hub._ [En savoir plus](hub.md#pairing-the-first-device)
- **Aujourd'hui** : un écran avec ce qui compte maintenant, des rubriques que vous réordonnez, une phrase qui résume la journée. _En option : le hub._ [En savoir plus](hub.md#today-the-overview)
- **Espaces Pro et Perso** : le travail et la maison séparés par vos règles ; un filtre de concentration n'en montre qu'un. _En option : le hub._ [En savoir plus](hub.md#pro-and-perso)
- **Le travail confidentiel loin de l'écran verrouillé** : nommez les hôtes, dépôts et ordinateurs de votre travail ; une PR, une exécution, une note ou une réponse qui en nomme un est Pro, et son texte ne voyage jamais dans une notification. _En option : le hub._ [En savoir plus](hub.md#pro-and-perso)
- **Les rappels dans l'app** : ajoutés, modifiés, reportés, terminés, restaurés et supprimés, sans jamais écraser un changement fait sur un ordinateur. _En option : un dépôt de notes._ [En savoir plus](hub.md#the-notes) <!-- hub: reminders -->
- **Les passations dans l'app** : écrites, modifiées, répondues, closes et restaurées ; une exécution revenue avec une question reçoit sa réponse depuis le téléphone. _En option : un dépôt de notes._ [En savoir plus](hub.md#the-notes) <!-- hub: handoffs -->
- **Les tâches de l'assistant** : ce qu'il va lancer, sauté, annulé ou passé de Pro à Perso ; les tâches de vos autres assistants à côté. _En option : un dépôt de notes._ [En savoir plus](hub.md#the-notes) <!-- hub: tasks -->
- **Des demandes à l'assistant** : confiez-lui quelque chose depuis l'app ; il répond dans votre discussion. _En option : le hub et une discussion._ [En savoir plus](hub.md#handing-things-to-the-assistant) <!-- hub: requests -->
- **Confier à une tâche de code** : une passation, une pull request, une exécution en échec ou une session devient le brief d'une tâche (corriger, relire, diagnostiquer, continuer), ses réponses revenant sous la note. _En option : le hub et les tâches de code._ [En savoir plus](hub.md#handing-things-to-the-assistant) <!-- hub: jobs -->
- **Les réglages de l'assistant** : les relances en attente, les règles de la sentinelle et les appareils qu'elle connaît, vos accords permanents, depuis l'app. _En option : le hub et ces fonctions._ [En savoir plus](hub.md#the-agents-own-switches)
- **Notifications** : un push quand quelque chose vous attend, avec des actions (fait, plus tard, fusionner, répondre) ; catégories, pastille et titres masqués au choix de chaque appareil. _En option : le hub ; les push passent par le relais gratuit de l'app publiée, ou par votre propre clé Apple._ [En savoir plus](hub.md#push-notifications) <!-- hub: push -->
- **Widgets, commandes et activités en direct** : ce qui vous attend, les rappels, les repas et la séance sur l'écran d'accueil et l'écran verrouillé ; une séance et des minuteurs dans la Dynamic Island. _En option : l'app native._ [En savoir plus](hub.md)
- **« Demande à Lineup » avec Siri** : « Dis Siri, demande à Lineup », puis votre demande : Siri dit la réponse et l'échange arrive dans la discussion de l'app, sans Raccourci à construire ; ce qu'il propose n'est jamais validé à la voix. _En option : l'app native et la discussion de l'app._ [En savoir plus](siri-shortcut.md)
- **Raccourcis, Spotlight et actions rapides** : terminer ou reporter un rappel, noter un repas, lancer une séance ou un minuteur depuis Siri, Spotlight ou l'écran d'accueil. _En option : l'app native._ [En savoir plus](hub.md)
- **Recherche et palette du Mac** : une recherche sur tout ce que sert le hub ; sur Mac, une palette, une icône dans la barre des menus et un raccourci global. _En option : l'app native._ [En savoir plus](hub.md)
- **Verrou Pro** : l'espace Pro derrière Face ID ou Touch ID. _En option : l'app native._ [En savoir plus](hub.md#pro-and-perso)
- **Hors connexion** : ce que vous écrivez sans réseau attend dans une file d'envoi et part quand le hub répond ; l'écran des données montre la fraîcheur de chaque source. _En option : l'app native._ [En savoir plus](hub.md)
- **Clair, sombre et densité** : l'apparence du système ou la vôtre, des listes plus denses sur Mac. _En option : l'app native._ [En savoir plus](hub.md)
- **Essayer sans hub** : une démo sur des données d'exemple, toutes les fonctions montrées, sans serveur. _En option : l'app native._ [En savoir plus](../README.md#the-native-lineup-app)
- **Lineup sur le web** : les mêmes écrans dans un navigateur, installables comme une app web, servis par votre agent. _En option : le hub, HTTPS._ [En savoir plus](lineup-web.md)
- **Des liens qui ouvrent l'app** : les liens que l'assistant envoie ouvrent le bon écran, via votre propre domaine pour une app que vous signez, ou lineup-agent.tech une fois l'app publiée. _En option : le hub._ [En savoir plus](hub.md#universal-links)
- **Des fonctions allumées depuis l'app** : Réglages › Fonctionnalités liste tout ce que sait faire le serveur, par catégorie, avec une recherche ; il allume ou éteint n'importe quelle fonction pour tous les appareils, ses données gardées, et la configure sur place : une clé, un jeton ou une adresse dans sa feuille Configurer, testés avant d'être enregistrés, les secrets gardés sur le serveur seulement. _En option : le hub._ [En savoir plus](hub.md#turning-features-off-and-on-from-the-app)

## Mails et agenda

<!-- category: mail -->

Toute boîte IMAP lue, fouillée, en brouillons et rangée, un brouillon envoyé seulement sur votre geste, agendas CalDAV, anniversaires, relances, colis, l'heure de partir.

- **Mails lus et cherchés** : les mails récents, une recherche, un message entier, plusieurs comptes ; les dossiers ouverts en lecture seule et rien marqué comme lu. _En option : une boîte IMAP avec un mot de passe d'application._ [En savoir plus](mail-calendar.md#mail) <!-- tools: mail -->
- **Brouillons, drapeaux et classement** : brouillons écrits et modifiés, drapeaux, nouveaux dossiers, messages déplacés, même vers un autre compte ; il ne supprime jamais un mail, et n'en envoie jamais un de lui-même. _En option : l'écriture allumée pour cette boîte._ [En savoir plus](mail-calendar.md#mail) <!-- tools: mail -->
- **Envoyé sur votre geste, jamais seul** : demandez-lui d'envoyer un mail et il vous montre le brouillon en entier (de, à, cc, cci, objet, texte, fichiers) ; il ne part que quand vous touchez Envoyer pour ce mail précis, un geste par mail, avec quelques secondes pour annuler ; un brouillon changé après votre geste ne part pas, une limite par heure s'applique, et chaque envoi est listé dans l'app. Jamais sous un accord permanent, jamais sur un « oui » écrit. _En option : l'envoi allumé pour cette boîte, et son serveur SMTP._ [En savoir plus](mail-calendar.md#sending-an-email) <!-- tools: mail_send; hub: mail_send -->
- **Les manies de chaque fournisseur** : les libellés et « Tous les messages » de Gmail, les noms de dossiers en six langues, les dossiers spéciaux trouvés seuls. _En option : une boîte IMAP._ [En savoir plus](mail-calendar.md#what-differs-between-providers-and-how-it-is-handled) <!-- tools: mail -->
- **Relances** : quand personne n'a répondu à un mail que vous avez envoyé, il demande dans la discussion et rédige la relance d'un geste. _En option : une boîte en écriture et une discussion._ [En savoir plus](mail-calendar.md#follow-ups) <!-- hub: followups -->
- **Les nouveaux mails dès leur arrivée** : votre serveur de mail le prévient dès qu'un mail arrive, et seul ce qui compte vous parvient, en moins d'une minute ; ce qu'il propose attend votre accord, et rien n'est dit quand rien ne compte. _En option : une boîte mail et une discussion ou ntfy (activé par défaut)._ [En savoir plus](mail-calendar.md#new-mail-as-it-arrives) <!-- hub: mail_realtime -->
- **Suggestions de dossier** : quand vous lisez un mail, il propose le dossier où vous rangez les mails de cet expéditeur, ou un nouveau à côté de dossiers semblables ; rien ne bouge sans votre geste, et un expéditeur écarté est laissé tranquille un mois. _En option : une boîte en écriture (activé par défaut)._ [En savoir plus](mail-calendar.md#folder-suggestions) <!-- hub: mail_folders -->
- **Ce qu'il fait seul sur vos mails** : un écran Mails liste vos règles de classement et de drapeau (« les mails de Sam sont rangés dans Locataires/Sam »), en met une en pause ou la supprime, et montre ce qu'elles ont fait ces 30 derniers jours avec un Annuler ; acceptez deux fois le même dossier pour un expéditeur et il propose la règle de cet expéditeur. _En option : les accords permanents et une boîte en écriture._ [En savoir plus](standing-approvals.md#the-mails-screen) <!-- hub: mail_automations -->
- **Agenda** : votre journée et votre semaine sur tous vos agendas, et de nouveaux événements quand vous l'autorisez. _En option : un agenda CalDAV (iCloud, Fastmail, Nextcloud…)._ [En savoir plus](mail-calendar.md#calendar) <!-- tools: calendar -->
- **Tous vos comptes dans une liste** : un écran Comptes ajoute iCloud, Google, Outlook / Microsoft 365, Fastmail ou tout hébergeur IMAP, coche ce qu'il faut en utiliser (mail, agendas, anniversaires), en met un en pause ou le retire, sans redémarrage ; Google et Microsoft se connectent par OAuth, le mail Gmail et Outlook par XOAUTH2. _En option : le hub, et pour Google ou Microsoft le client OAuth du propriétaire du serveur._ [En savoir plus](accounts.md) <!-- tools: calendar_google, calendar_microsoft ; hub: accounts -->
- **Anniversaires des contacts** : les anniversaires dans l'agenda et le point du matin. _En option : des contacts CardDAV, même connexion._ [En savoir plus](mail-calendar.md#contacts-birthdays) <!-- tools: contacts -->
- **L'heure de partir** : le temps de route jusqu'à un rendez-vous et l'heure de partir, avec une marge, depuis OpenStreetMap. _Intégré._ [En savoir plus](mail-calendar.md) <!-- tools: travel -->
- **Colis** : les livraisons notées depuis les mails d'expédition et listées jusqu'à leur arrivée. _En option : une boîte mail._ [En savoir plus](mail-calendar.md) <!-- tools: deliveries -->
- **Déjà fait ?** : avant de proposer une écriture, il regarde ce que vous avez déjà fait : le rendez-vous dans un de vos agendas, le mail déjà envoyé ou en brouillon, le rappel déjà là, le document déjà rangé. _Intégré._ [En savoir plus](mail-calendar.md#what-you-already-did) <!-- tools: likeness -->

## Fichiers et espaces de stockage

<!-- category: files -->

Google Drive, iCloud Drive, OneDrive, Dropbox, votre NAS, S3 et bien d'autres via rclone, fouillés par nom et par contenu ; des PDF écrits, des formulaires remplis, des dessins et des images générées.

- **Google Drive et Google Photos** : votre Drive parcouru, fouillé, lu et rangé ; Google Photos pour ce que vous ajoutez. _En option : une connexion dans le navigateur, une fois._ [En savoir plus](drives.md#which-services) <!-- tools: drives; hub: drives -->
- **iCloud Drive** : la même chose sur le stockage d'Apple, sa connexion renouvelée en une commande quand Apple la redemande. _En option : le mot de passe et un code de votre compte Apple, une fois._ [En savoir plus](drives.md#password-and-code-icloud-drive) <!-- tools: drives -->
- **OneDrive et SharePoint** : personnel, professionnel et bibliothèques SharePoint. _En option : une connexion dans le navigateur, une fois._ [En savoir plus](drives.md#which-services) <!-- tools: drives -->
- **Dropbox, Box, MEGA, pCloud, Proton Drive et d'autres** : Yandex Disk, Jottacloud, HiDrive, Koofr, Zoho WorkDrive, put.io et les autres services que parle rclone. _En option : une connexion au service._ [En savoir plus](drives.md#which-services) <!-- tools: drives -->
- **Votre NAS ou votre propre serveur** : les dossiers partagés d'un NAS à la maison, Nextcloud, ownCloud, Seafile. _En option : son adresse et un mot de passe ou une clé (WebDAV, SMB, SFTP ou FTP)._ [En savoir plus](drives.md#password-or-key) <!-- tools: drives -->
- **Stockage objet** : Amazon S3 et compatibles (Cloudflare R2, MinIO, Wasabi, Scaleway, DigitalOcean Spaces), Backblaze B2, Google Cloud Storage, Azure Blob Storage. _En option : une clé d'accès._ [En savoir plus](drives.md#which-services) <!-- tools: drives -->
- **Recherche par nom et par contenu** : un fichier trouvé par son nom ou par les mots qu'il contient, dans un index tenu à jour ; ce qui a changé récemment ; la taille d'un dossier. _En option : un espace de stockage._ [En savoir plus](drives.md#search-inside-the-files) <!-- tools: drives -->
- **Papiers scannés lus** : une lettre ou une facture scannée lue par l'IA, quelques-unes par heure, pour la retrouver par ce qu'elle dit. _En option : un espace de stockage et l'API d'Anthropic._ [En savoir plus](drives.md#search-inside-the-files)
- **Lus et rangés, jamais écrasés** : fichiers lus, copiés, déplacés, renommés dans des dossiers qu'il crée ; rien n'est jamais remplacé. _En option : un espace de stockage._ [En savoir plus](drives.md#what-the-agent-does) <!-- tools: drives -->
- **Une copie de ce qu'il supprime** : une suppression demande votre propre message et garde une copie 30 jours, que vous pouvez lister, remettre en place ou vider. _En option : un espace de stockage._ [En savoir plus](drives.md#what-the-agent-does) <!-- tools: drive_trash -->
- **Seulement les dossiers que vous partagez** : un stockage limité à certains dossiers, réuni à un autre, chiffré, ou en lecture seule. _En option : un espace de stockage._ [En savoir plus](drives.md#sharing-only-some-folders-and-other-wrappers)
- **Mails et stockage ensemble** : un fichier joint à un brouillon de mail, le document d'un mail rangé dans un espace de stockage. _En option : un espace de stockage et une boîte en écriture._ [En savoir plus](drives.md#what-the-agent-does) <!-- tools: drives -->
- **Les fichiers que vous envoyez** : PDF, photos, texte, Word, Excel, PowerPoint, OpenDocument et iWork lus dans la conversation. _Intégré._ [En savoir plus](documents.md)
- **Des PDF écrits** : une lettre, un résumé ou un tableau en PDF, remis et gardés pour un nouvel envoi. _Intégré (avec Docker)._ [En savoir plus](documents.md) <!-- tools: documents -->
- **Formulaires remplis, pages extraites, PDF fusionnés** : un formulaire PDF rempli, des pages extraites, plusieurs PDF réunis. _Intégré (avec Docker)._ [En savoir plus](documents.md#pages) <!-- tools: pdf_forms, pdf_pages -->
- **Schémas, dessins et animations** : un plan ou un schéma dessiné, une animation en vidéo ou en GIF. _Intégré (avec Docker)._ [En savoir plus](documents.md) <!-- tools: illustrations -->
- **Images et clips faits pour vous** : dessinés par une IA d'après ce que vous décrivez. _En option : une clé Google ou OpenAI._ [En savoir plus](documents.md) <!-- tools: generation; hub: pictures -->
- **Des calculs et des tableaux** : le calcul se fait dans une boîte fermée chez le fournisseur de l'IA, jamais sur votre ordinateur. _En option : l'API d'Anthropic._ [En savoir plus](documents.md) <!-- tools: code_runner -->

## Maison et appareils

<!-- category: home -->

Deux voies, seules ou ensemble : Hue, Nuki, Netatmo, PetKit, Devialet, Google TV, Apple TV, caméras Aqara et RTSP, votre box, chacun piloté directement sans box domotique à installer, ou tout ce que pilote votre Home Assistant ; une vérification quand vous partez, et une sentinelle qui alerte et n'agit jamais.

- **Philips Hue** : lumières et scènes, sans Home Assistant. _En option : un pont Hue._ [En savoir plus](home-devices.md#philips-hue) <!-- tools: hue; hub: home_devices -->
- **Enceinte Devialet** : volume, lecture, pause, suivant, une entrée choisie, ce qui joue. _En option : une Devialet Phantom._ [En savoir plus](home-devices.md#devialet-phantom) <!-- tools: devialet; hub: home_devices -->
- **Google TV et Android TV** : allumer, éteindre, les apps, les chaînes en direct, et « mets le dernier épisode de cette série » trouvé à l'écran. _En option : un appareil Google TV ou Android TV, appairé une fois._ [En savoir plus](home-devices.md#google-tv--android-tv) <!-- tools: android_tv, tv_navigator, adb; hub: home_devices -->
- **Apple TV et HomePod** : ce qui joue, lecture, pause, volume. _En option : une Apple TV ou un HomePod, appairé une fois._ [En savoir plus](home-devices.md#apple-tv-and-homepods) <!-- tools: apple_media; hub: home_devices -->
- **Serrure connectée** : l'état et l'historique de la serrure Nuki, verrouillée sur demande. _En option : une serrure Nuki._ [En savoir plus](home-devices.md#nuki-smart-lock) <!-- tools: nuki; hub: home_devices -->
- **Une porte qui s'ouvre sur preuve** : les six chiffres de votre app d'authentification ou des lettres d'une phrase secrète, jamais la parole du modèle. _En option : une serrure et les codes d'ouverture configurés._ [En savoir plus](home-devices.md#unlock-codes) <!-- tools: unlock_codes -->
- **Netatmo** : l'état des caméras et qui elles reconnaissent à la maison, la station météo et les mesures du thermostat ; la surveillance coupée seulement sur votre oui. _En option : un compte Netatmo._ [En savoir plus](home-devices.md#netatmo-cameras-weather-station-thermostat) <!-- tools: netatmo; hub: home_devices -->
- **Une photo des caméras, maintenant** : « qu'est-ce qui se passe dans le jardin ? » reçoit une photo fraîche et une ligne qui la décrit. _En option : une caméra Netatmo ou presque n'importe quelle caméra de surveillance (RTSP)._ [En savoir plus](home-devices.md#cameras) <!-- tools: cameras; hub: cameras -->
- **Une caméra Aqara réveillée et tournée** : réveillée pour la photo, tournée vers ce que vous demandez, rendormie. _En option : une caméra Aqara (une API non officielle)._ [En savoir plus](home-devices.md#an-aqara-camera-woken-and-turned-unofficial) <!-- tools: aqara -->
- **Un événement de caméra gardé** : l'image ou le court clip qu'une caméra a enregistré d'un événement, gardé et envoyé. _En option : des caméras Netatmo._ [En savoir plus](home-devices.md#cameras) <!-- tools: cameras -->
- **Distributeur et litière** : leur état, un repas maintenant, un nettoyage maintenant, et un push quand croquettes ou litière manquent. _En option : des appareils PetKit._ [En savoir plus](home-devices.md#petkit-feeder-and-litter-box) <!-- tools: petkit; hub: home_devices -->
- **Qui est à la maison** : les appareils de votre réseau et quel téléphone est là, en lecture seule. _En option : une box prise en charge (une Livebox d'Orange pour l'instant)._ [En savoir plus](home-devices.md#router) <!-- tools: router, livebox; hub: router -->
- **Home Assistant, l'autre voie** : tout ce que pilote votre Home Assistant, trouvé, lu et commandé par ses services, à la place des appareils pilotés directement ou à côté (chaque appareil par une seule des deux) ; serrures, alarmes et volets demandent votre oui dans un message suivant. _En option : Home Assistant._ [En savoir plus](home-devices.md#2-home-assistant) <!-- tools: home_assistant; hub: home_assistant -->
- **La maison joignable de partout** : même quand Lineup tourne sur un serveur lointain, il joint vos appareils de la maison par un routeur de sous-réseau Tailscale chez vous (une Apple TV, un Raspberry Pi). _En option : Tailscale ou un VPN._ [En savoir plus](home-devices.md#reaching-the-home-network) <!-- tools: tunnel -->
- **En partant de la maison** : ce qui reste déverrouillé, allumé ou en lecture quand vous partez, réglé sur votre oui ; une lumière que vous lui avez fait allumer peu avant, pour le chat ou pour faire croire à une présence, est laissée telle quelle. _En option : un appareil ci-dessus ou Home Assistant, et une automatisation du téléphone._ [En savoir plus](home-devices.md#leaving-home) <!-- hub: departure_check -->
- **En partant, tout seul** : la même vérification quand l'app quitte la zone de la maison ou que votre téléphone quitte le Wi-Fi. _En option : la position ou la box._ [En savoir plus](home-devices.md#leaving-home) <!-- hub: leaving_home, leaving_home_wifi -->
- **La sentinelle** : un nouvel appareil sur le réseau, du mouvement pendant votre absence avec la photo et une ligne qui la décrit, des piles faibles, des appareils hors ligne ; elle alerte et n'agit jamais. _En option : allumée, une box, Netatmo ou Nuki, et une discussion ou un push ; le mouvement pendant votre absence demande aussi la position de Lineup, la surveillance du Wi-Fi au départ ou une présence Home Assistant._ [En savoir plus](home-devices.md#the-sentinel) <!-- hub: sentinel -->
- **La sentinelle depuis la discussion** : « que surveille la sentinelle ? », une règle coupée ou rallumée, un appareil marqué connu. _En option : la sentinelle._ [En savoir plus](home-devices.md#the-sentinel)

## Voiture

<!-- category: car -->

Son état et sa position, verrouillée ou chauffée sur votre oui, déverrouillée seulement sur preuve, et ce que vous avez laissé ouvert (une Audi pour l'instant).

- **L'état de la voiture** : verrouillée ou non, portes et fenêtres, carburant ou charge, autonomie, kilométrage, entretien à prévoir ; un relevé ancien est dit comme tel, et la voiture peut être réveillée pour un relevé frais. _En option : une voiture prise en charge (une Audi pour l'instant, via une API non officielle)._ [En savoir plus](home-devices.md#car) <!-- tools: car, audi; hub: car -->
- **Où elle est garée** : la dernière position de la voiture. _En option : une voiture prise en charge._ [En savoir plus](home-devices.md#car) <!-- tools: car -->
- **Verrouillage et chauffage** : la verrouiller, la chauffer avant de partir. _En option : une voiture prise en charge et son code._ [En savoir plus](home-devices.md#car) <!-- tools: car -->
- **Déverrouiller sur preuve** : la voiture ne s'ouvre qu'avec un code de votre app d'authentification ou des lettres de votre phrase secrète. _En option : une voiture prise en charge et les codes d'ouverture._ [En savoir plus](home-devices.md#car) <!-- tools: car, unlock_codes -->
- **En quittant la voiture** : ce qui reste ouvert ou déverrouillé quand votre téléphone se détache de la voiture, sans prendre un passage à CarPlay pour un départ. _En option : une voiture prise en charge et des automatisations du téléphone._ [En savoir plus](siri-shortcut.md#leaving-the-car)

## Lieux et trajets

<!-- category: places -->

Où vous êtes et où vous étiez, des tâches à l'arrivée ou au départ, le temps de trajet, une maison qui bouge, Localiser.

- **Où suis-je ?** : votre position, « où est mon téléphone ? », en mots si vous voulez les noms de rue. _En option : la position et Lineup sur votre téléphone._ [En savoir plus](location.md) <!-- tools: location, place_names; hub: location, place_names -->
- **Où étais-je ?** : les jours que vous choisissez gardés en séjours et trajets, même courts avec le suivi régulier, « où étais-je hier vers 15 h ? », derrière Face ID dans l'app et une clé d'accès sur le web. _En option : la position._ [En savoir plus](location.md) <!-- tools: location -->
- **Téléphone perdu** : avec le suivi régulier, un mot de l'assistant quand le téléphone se tait pendant des heures, avec sa dernière position et sa batterie. _En option : la position et Lineup sur votre téléphone._ [En savoir plus](location.md#a-lost-phone)
- **Lieux et tâches à l'arrivée** : vos lieux (la maison, les spots de saison, ceux que vous nommez) et une tâche qui tourne quand vous arrivez ou partez. _En option : la position, et les tâches dans GitHub pour les modifier dans l'app._ [En savoir plus](location.md#tasks-on-arrival-or-departure)
- **Temps de trajet** : la durée du trajet en voiture depuis la maison, depuis OpenStreetMap, sans compte. _Intégré._ [En savoir plus](mail-calendar.md) <!-- tools: travel -->
- **Une maison qui bouge** : vos prochaines maisons avec leurs dates ; la météo, les activités et les alertes vous suivent. _En option : vos prochaines maisons dans les réglages._ [En savoir plus](outdoor.md#ridexp-optional)
- **Localiser** : vos appareils et, à la demande, ceux de votre famille, avec un lien vers la carte ; un son joué sur un appareil perdu ; sa connexion gardée en vie. _En option : une connexion iCloud._ [En savoir plus](apple.md) <!-- tools: find_my; hub: icloud -->

## Météo et plein air

<!-- category: outdoors -->

La météo partout, le vent par spot, le surf par plage, des créneaux secs pour un tour à vélo ou une randonnée, le vent mesuré maintenant, les marées, et un message quand un bon créneau arrive.

- **Météo** : à la maison ou ailleurs, aujourd'hui et les jours qui viennent, depuis Open-Meteo sans clé. _Intégré._ [En savoir plus](outdoor.md) <!-- tools: weather -->
- **Sports de vent par spot** : wingfoil, kitesurf, planche à voile et voile, le vent par spot et par heure. _En option : vos spots._ [En savoir plus](outdoor.md#activities) <!-- tools: weather, outdoor; hub: outdoor -->
- **Surf par plage** : vagues, période et vent par plage, et les marées. _En option : vos plages._ [En savoir plus](outdoor.md#spots) <!-- tools: surf; hub: outdoor -->
- **Terre et montagne** : un créneau sec pour le vélo, la course, la randonnée, l'escalade ou le golf ; neige et UV pour le ski. _En option : vos activités._ [En savoir plus](outdoor.md#activities) <!-- tools: outdoor; hub: outdoor -->
- **Des spots de saison** : un spot surveillé seulement pendant ses mois. _En option : vos spots._ [En savoir plus](outdoor.md#spots)
- **Le vent mesuré maintenant** : balises Pioupiou, bulletins d'aéroport du monde entier, stations officielles en France. _En option : un spot, un identifiant gratuit pour Météo-France._ [En savoir plus](outdoor.md#wind-measured-now) <!-- tools: live_wind -->
- **Des alertes pour un bon créneau** : un message quand les conditions que vous aimez arrivent, une fois par jour au plus, heures calmes respectées. _En option : une discussion ou un push._ [En savoir plus](outdoor.md#alerts)
- **« Préviens-moi quand ça souffle vraiment »** : le vent mesuré vérifié toutes les dix minutes jusqu'à ce que ça souffle. _En option : une source de vent mesuré et une discussion ou un push._ [En savoir plus](outdoor.md#alerts)
- **Prévisions et marées RideXP** : le vent, les vagues et les tables de marée des ports depuis RideXP au lieu d'Open-Meteo. _En option : allumé dans les réglages._ [En savoir plus](outdoor.md#ridexp-optional) <!-- tools: ridexp -->

## Alimentation et santé

<!-- category: health -->

Un journal alimentaire à partir d'une photo, des programmes d'entraînement et leur lecteur, des recettes avec minuteurs, le poids, le sommeil, le cœur et le sport de Withings, le tout gardé sur votre serveur.

- **Journal alimentaire** : des repas notés avec une photo ou quelques mots, ou dits dans la discussion, estimés par le modèle, avec les totaux du jour face à vos objectifs et un mot sur son équilibre. _En option : allumé dans Fonctionnalités (éteint par défaut), et un modèle qui lit les images._ [En savoir plus](meals.md) <!-- tools: meals; hub: meals -->
- **Des estimations que vous corrigez** : vos chiffres l'emportent ; redemandez une estimation ou un conseil, qui peut pointer vers une de vos recettes. _En option : les repas._ [En savoir plus](meals.md#estimates-and-advice) <!-- tools: meals -->
- **Une recette en repas** : les portions mangées d'une recette notées d'un geste, estimées d'après ses ingrédients. _En option : les repas et les guides._ [En savoir plus](meals.md)
- **Un push quand la journée est estimée** : le nombre de repas, les protéines et le titre du conseil, sur les appareils qui le demandent. _En option : les repas et les notifications._ [En savoir plus](meals.md#estimates-and-advice)
- **Programmes d'entraînement** : des programmes écrits par l'assistant et suivis dans l'app ; vos séances relues pour faire progresser les suivantes. _En option : les guides._ [En savoir plus](guides.md) <!-- tools: guides; hub: guides -->
- **Le lecteur de séance et son bilan** : la séance jouée exercice par exercice, puis ce qui a été fait et le ressenti, tour par tour ; l'historique par jour et par semaine. _En option : les guides._ [En savoir plus](guides.md#workout-history)
- **Des séances dites dans la discussion** : « j'ai fait la séance A à 7 h, tous les tours » est noté, jamais deux fois. _En option : les guides._ [En savoir plus](guides.md#what-the-assistant-does-with-it) <!-- tools: guides -->
- **Recettes et guides pas à pas** : ingrédients cochés, puis une étape à la fois avec des minuteurs ; modifiés dans l'app, un guide supprimé restauré sous 30 jours. _En option : les guides._ [En savoir plus](guides.md#kinds-of-guides) <!-- tools: guides -->
- **Minuteurs** : plusieurs à la fois avec des durées en un geste, dans l'app, la Dynamic Island et la barre en cours. _En option : les guides._ [En savoir plus](guides.md#kinds-of-guides)
- **Des photos des exercices** : une photo de chaque exercice depuis une banque du domaine public. _En option : les photos d'exercices allumées._ [En savoir plus](documents.md) <!-- tools: illustrations -->
- **Le sport de la semaine** : les activités Withings et les séances notées dans l'app, réunies avec des totaux par jour et par sport. _En option : Withings ou les guides._ [En savoir plus](health.md#workouts) <!-- tools: workouts; hub: workouts -->
- **Objectifs et vue Activité** : quelques objectifs à long terme (séances, pas, minutes actives, un poids que vous choisissez) avec un anneau de progression chacun, et les jours de la semaine d'un coup d'œil ; le briefing n'en dit un mot que si l'un est en retard ou atteint. _En option : allumé dans Fonctionnalités (au départ seulement s'il y a des données de sport) ; séances, Withings ou le journal alimentaire pour mesurer._ [En savoir plus](goals.md) <!-- tools: goals; hub: goals -->
- **Apple Santé** : pas, séances, sommeil, fréquence cardiaque, fréquence au repos, VFC, poids et énergie active depuis votre iPhone ou iPad, envoyés en arrière-plan à votre serveur seulement, type par type selon votre choix, et fusionnés avec Withings sans compter deux fois une marche. _En option : allumé dans Fonctionnalités ; l'app Lineup sur un iPhone ou un iPad._ [En savoir plus](apple-health.md) <!-- hub: apple_health -->
- **Poids, sommeil et activité** : pesées, pas, sommeil et leur évolution, dits seulement quand vous demandez. _En option : des appareils Withings._ [En savoir plus](health.md) <!-- tools: withings, withings_health -->
- **Projets** : planifiez toute longue tâche (vacances, un itinéraire, des hôtels, un déménagement) en étapes datées que l'assistant propose et que vous validez, chacune devenant un rappel, avec un coup de main à chaque étape quand son jour arrive ; il ne réserve ni ne paie jamais. Vos objectifs y figurent aussi. _En option : allumé dans Fonctionnalités ; un dépôt de notes pour les rappels._ [En savoir plus](projects.md) <!-- tools: projects; hub: projects -->
- **Le cœur et d'autres mesures** : fréquence cardiaque, tension, oxygène, température, VO2 max, ECG et fibrillation, âge vasculaire. _En option : des appareils Withings qui les mesurent._ [En savoir plus](health.md) <!-- tools: withings_health -->
- **Withings reconnecté depuis le téléphone** : un lien à usage unique vers la connexion Withings, sans ordinateur. _En option : Withings et l'agent joignable en HTTPS._ [En savoir plus](health.md#reconnect-from-the-phone) <!-- tools: withings -->

## Rappels et tâches

<!-- category: tasks -->

Des tâches programmées qui se taisent quand il n'y a rien de neuf, des rappels sur votre téléphone, dans un dépôt ou dans Rappels d'Apple.

- **Des rappels sur votre téléphone** : « rappelle-moi à six heures » dit à Siri devient un rappel sur l'appareil. _Intégré._ [En savoir plus](integrations.md) <!-- tools: general -->
- **Tâches programmées** : « rappelle-moi demain à dix heures », « chaque lundi dis-moi… », jusqu'à une date, silencieuses quand il n'y a rien de neuf ; une veille de l'actualité repart de zéro à chaque fois. _En option : une discussion ou un push._ [En savoir plus](tasks.md) <!-- tools: scheduled_tasks -->
- **Des tâches glissées dans le point du matin** : une vérification quotidienne dite dans le point du matin plutôt que dans un message à part. _En option : une discussion ou un push._ [En savoir plus](tasks.md#a-task-file)
- **Les tâches dans GitHub** : les tâches en fichiers dans un dépôt à vous, modifiables depuis n'importe quel ordinateur. _En option : un dépôt de notes._ [En savoir plus](tasks.md#where-tasks-are-kept-tasks_store)
- **Les comptes rendus pour un client** : les derniers comptes rendus récupérés par Home Assistant ou un script, pour les lire à voix haute. _En option : les tâches allumées._ [En savoir plus](tasks.md#what-it-needs)
- **Rappels et passations** : des rappels et des notes pour vos sessions de code dans un dépôt à vous, lus et écrits par l'assistant. _En option : un dépôt de notes sur GitHub._ [En savoir plus](tasks.md#the-notes-repository) <!-- tools: assistant_notes, assistant_reminders -->
- **Rappels Apple** : lus, ajoutés, modifiés et cochés. _En option : une connexion iCloud._ [En savoir plus](apple.md) <!-- tools: reminders; hub: icloud -->

## Web et navigateur

<!-- category: web -->

La recherche avec n'importe quel modèle, des pages lues de site en site, les pages hostiles repérées, des enquêtes, et un vrai Chrome pour les sites derrière votre connexion.

- **Recherche sur le web** : des réponses du web avec n'importe quel modèle : la recherche de Claude, DuckDuckGo, Brave ou Tavily. _Intégré._ [En savoir plus](web.md#search) <!-- tools: web -->
- **Votre propre moteur de recherche** : un conteneur SearXNG à côté de l'agent. _En option : Docker._ [En savoir plus](web.md#search)
- **Pages web** : pages et documents publics lus, de site en site. _Intégré._ [En savoir plus](web.md#reading-pages) <!-- tools: web_pages; hub: web_pages -->
- **Les pages hostiles repérées** : une page qui parle à un assistant arrête la navigation libre ; les sites du service public de votre pays restent ouverts après une lecture privée. _Intégré._ [En savoir plus](web.md#reading-pages) <!-- tools: web_pages -->
- **Enquêtes** : les métadonnées d'une photo ou d'un document, une recherche d'image inversée, quand et chez qui un domaine a été enregistré et ses archives, un lieu trouvé sur la carte. _En option : allumées dans les réglages._ [En savoir plus](web.md#investigations) <!-- tools: osint; hub: investigations -->
- **Données publiques** : la plateforme des données ouvertes de la France, en lecture seule, quand vous vivez en France. _En option : la maison en France._ [En savoir plus](web.md) <!-- tools: data_gouv; connectors: data_gouv -->
- **Veilles** : une recherche ou un prix suivi sur plusieurs sites (un appartement, un objet, une voiture, un voyage, un hôtel), dit seulement pour une nouvelle offre, une baisse, un prix sous un seuil ou un retour en stock ; chaque offre, regroupée d'un site à l'autre avec son historique de prix, dans Lineup. _En option : les veilles._ [En savoir plus](watches.md) <!-- hub: watches -->
- **Des veilles au coût plafonné** : « n'importe quel site » cherche sur le web et lit les pages trouvées, dans un nombre d'appels par passage et par mois ; les pages produit, les flux et l'API d'eBay ne coûtent rien. _En option : les veilles et la recherche web._ [En savoir plus](watches.md#cost-cap)
- **Les sites derrière votre connexion** : un vrai Chrome où vous vous connectez depuis un lien ; il y ouvre ensuite des pages, clique, tape et télécharge un relevé ou une facture. _En option : le conteneur du navigateur._ [En savoir plus](browser.md) <!-- tools: browser; hub: browser -->
- **Fichiers envoyés à un site** : un fichier gardé de la conversation part dans un champ d'envoi de la page ouverte, champs cachés et zones de glisser-déposer compris. Le fichier joint ou nommé en entier dans votre message part tout de suite sur un site que vous avez nommé ou un onglet déjà ouvert ; tout autre cas attend votre accord, qui montre le fichier et le site. _En option : le conteneur du navigateur._ [En savoir plus](browser.md#what-the-agent-does-with-it)
- **Pages modernes, captures, vos onglets** : les pages qui ne marchent que dans un vrai navigateur, une capture gardée pour un brouillon, un onglet laissé ouvert repris. _En option : le conteneur du navigateur._ [En savoir plus](browser.md#what-the-agent-does-with-it) <!-- tools: browser -->
- **Les vérifications anti-robot vous reviennent** : un contrôle anti-robot vous est rendu, à passer dans la page du navigateur ; le navigateur clique et tape comme une main. _En option : le conteneur du navigateur._ [En savoir plus](browser.md#robot-checks-and-what-a-check-sees)
- **Le navigateur depuis un téléphone** : sa page utilisable sur un iPhone, avec un champ natif rempli depuis votre trousseau. _En option : le conteneur du navigateur._ [En savoir plus](browser.md#from-a-phone)
- **Les connexions depuis vos mots de passe** : le remplissage automatique de votre téléphone remplit une connexion dans le navigateur à distance, seulement sur le site affiché, et les sessions survivent aux redémarrages. _En option : le conteneur du navigateur._ [En savoir plus](browser.md#logins-from-your-phones-passwords) <!-- hub: password_fill -->
- **Les connexions depuis un coffre de mots de passe** : un coffre Bitwarden, Vaultwarden ou 1Password dédié, d'où le navigateur se connecte sans que l'assistant voie une connexion. _En option : le navigateur et un coffre, désactivé par défaut._ [En savoir plus](browser.md#logins-from-a-password-vault) <!-- tools: vault_fill; hub: vault_bitwarden, vault_onepassword -->
- **Une page de connexion devant** : une clé d'accès, ou un mot de passe et un code à usage unique, ou votre seul tailnet. _En option : le navigateur et Caddy, Traefik ou Tailscale._ [En savoir plus](browser.md#with-caddy-or-traefik-behind-a-login-page)
- **Vu depuis un autre pays** : des pages et des prix tels qu'un visiteur d'ailleurs les voit. _En option : le navigateur et un abonnement VPN._ [En savoir plus](browser.md#seen-from-another-country-optional) <!-- tools: vpn -->
- **Les sites qui refusent un serveur** : envoyés par votre VPN ou votre connexion à la maison. _En option : le navigateur, et un VPN ou une machine à la maison._ [En savoir plus](browser.md#sites-that-refuse-a-server) <!-- tools: home_exit -->
- **Un navigateur sur votre propre ordinateur** : pour les rares sites qui refusent même ça, seulement ceux que vous listez. _En option : un ordinateur sur votre tailnet._ [En savoir plus](private-bridge.md) <!-- connectors: private_bridge -->

## Travail et code

<!-- category: code -->

Pour qui code : pull requests et dépôts, des tâches de code qui finissent en pull request, une veille de sécurité, vos sessions Claude Code, des passations qui se lancent seules, vos serveurs.

- **Les pull requests qui vous attendent** : sur GitHub, dans le point du matin ou quand vous demandez. _En option : un jeton GitHub._ [En savoir plus](tasks.md#the-notes-repository) <!-- tools: github -->
- **Vos dépôts lus** : listés, parcourus et fouillés. _En option : un jeton GitHub et la lecture des dépôts allumée._ [En savoir plus](tasks.md#reading-your-repositories) <!-- tools: repos -->
- **Les dépendances fragiles repérées** : les fichiers de verrouillage de npm, pnpm, Composer, Poetry, uv, Pipfile ou des requirements épinglés vérifiés auprès d'OSV.dev. _En option : la lecture des dépôts._ [En savoir plus](tasks.md#reading-your-repositories) <!-- tools: vulnerabilities -->
- **Tâches de code** : un correctif ou une fonction sur un de vos dépôts, fait par Claude Code ou Codex, qui finit en pull request ; demandée, suivie et arrêtée depuis la discussion. _En option : un jeton GitHub et un abonnement Claude, un abonnement ChatGPT ou l'API d'Anthropic._ [En savoir plus](jobs.md) <!-- tools: jobs -->
- **Le bon modèle pour chaque tâche** : un modèle choisi selon la difficulté, des lignes de progression si vous voulez, un plafond de dépense sur l'exécuteur d'Anthropic. _En option : les tâches de code._ [En savoir plus](jobs.md#how-it-works)
- **Des tâches autorisées à lancer du code** : une tâche programmée que vous avez autorisée lance des tâches de code sur les dépôts nommés, quelques-unes par passage. _En option : les tâches de code._ [En savoir plus](jobs.md#tasks-allowed-to-start-jobs)
- **Veille de sécurité** : une dépendance avec une faille critique, haute ou malveillante montée à la version corrigée d'OSV.dev, une pull request par dépôt. _En option : les tâches de code, la lecture des dépôts et une tâche autorisée à lancer du code._ [En savoir plus](jobs.md#tasks-allowed-to-start-jobs) <!-- tools: vulnerabilities -->
- **Les sessions du coder suivies et répondues** : chaque session Claude Code du conteneur coder, où elle en est, ses questions et demandes de permission posées dans votre discussion, votre réponse transmise. _En option : les tâches de code avec le conteneur coder._ [En savoir plus](jobs.md#every-session-of-the-coder-followed-and-answered-through-the-agent)
- **Remote Control** : le coder comme votre propre Claude Code, ouvert depuis claude.ai ou l'app Claude sur votre abonnement, vos dépôts gardés clonés là-bas. _En option : le conteneur coder et une connexion Claude complète._ [En savoir plus](jobs.md#remote-control-the-coder-as-your-own-claude-code)
- **Un coder qui fait le ménage** : worktrees, clones et caches nettoyés toutes les heures. _En option : le conteneur coder._ [En savoir plus](jobs.md#claude-code-on-your-subscription-claude_code)
- **Les sessions Claude Code dans l'app** : vos sessions de chaque ordinateur listées, lues et cherchées, les ouvertes marquées ; les secrets masqués avant de partir. Sur les ordinateurs que vous activez, parlez à une session ou lancez-en une dans un dépôt et une branche, et répondez à ses demandes de permission et à ses questions depuis l'app. _En option : les sessions et un envoyeur sur chaque ordinateur ; un exécuteur à côté pour parler depuis l'app._ [En savoir plus](sessions.md) <!-- hub: sessions -->
- **Activité de dev** : pull requests, demandes de relecture, pipelines et tickets suivis dans l'app, avec un push quand l'un vous attend ; approuver, fusionner et relancer si vous l'autorisez ; envoyer un check en échec, un commentaire de revue ou un conflit à la session qui travaille sur la branche, d'un tap. _En option : l'activité de dev, un jeton GitHub et les notes du skill pr-watch._ [En savoir plus](dev-activity.md) <!-- hub: dev -->
- **Dépôts suivis** : vous choisissez les dépôts sur GitHub, GitLab ou Azure DevOps, et pour chacun ses pull requests, pipelines, tickets, veille de sécurité ou tâches de code ; mis en pause, ajoutés ou retirés depuis l'app, connexion par un code ou un jeton saisi dans l'app, en lecture seule tant que vous n'autorisez pas les actions. _En option : l'activité de dev._ [En savoir plus](dev-activity.md#followed-repositories)
- **GitHub en quelques secondes, GitLab et Azure DevOps aussi** : le webhook de GitHub fait suivre l'app en quelques secondes ; GitLab et Azure DevOps lus par le serveur avec un jeton, ou Azure DevOps d'après ce qu'ont écrit vos ordinateurs. _En option : l'activité de dev._ [En savoir plus](dev-activity.md#webhooks)
- **Des passations qui se lancent seules** : une note écrite dans l'app tourne sur un de vos ordinateurs sans personne devant, signée par la clé du hub, et rend compte. _En option : la signature des passations et l'exécuteur sur vos ordinateurs._ [En savoir plus](hub.md#handoffs-that-run-by-themselves) <!-- hub: handoff_signing -->
- **Une exécution répondue, recadrée ou copiée** : une exécution qui pose une question reçoit sa réponse, repart avec un autre périmètre, dépôt ou branche, ou est copiée pour un autre dépôt, depuis l'app ou la discussion. _En option : la signature des passations._ [En savoir plus](hub.md#handoffs-that-run-by-themselves) <!-- tools: handoff_runs -->
- **Vos ordinateurs réveillés pour ça** : un ordinateur à la maison est réveillé quand une passation l'attend ou que son navigateur sert, ou quand vous le demandez : Wake-on-LAN, Home Assistant ou le proxy de veille d'un Mac. _En option : les ordinateurs à réveiller._ [En savoir plus](wake.md) <!-- tools: wake; hub: wake -->
- **Revue de nuit** : une pull request qui corrige ce qui a fait échouer l'agent la veille. _En option : les tâches de code et une copie privée de ce dépôt._ [En savoir plus](review.md)
- **Vos serveurs** : état, métriques, sauvegardes, pare-feu, une analyse antivirus, projets Docker et leurs journaux chez Hostinger ou Hetzner Cloud ; un redémarrage, un instantané ou un déploiement sur votre oui. _En option : un jeton d'API de l'hébergeur._ [En savoir plus](hosting.md) <!-- tools: hosting; hub: hosting -->

## Argent

<!-- category: money -->

Vos placements, en lecture seule, Qonto et sa paperasse, vos locations, et toute banque ou outil de comptabilité doté d'un serveur MCP.

- **Placements** : positions, plus-values, liquidités, l'historique de la valeur et les transactions ; jamais un ordre ni un virement. _En option : un compte Trade Republic (une API non officielle)._ [En savoir plus](investments.md) <!-- tools: trade_republic; hub: investments -->
- **Connecté depuis la discussion** : « connecte Trade Republic », confirmé dans son app ou avec un code ; la session gardée chiffrée. _En option : un compte Trade Republic._ [En savoir plus](investments.md#connecting) <!-- tools: trade_republic -->
- **Analyses de startups** : le deck et la data room d'un dossier vérifiés sur le web par une analyse à part, puis un avis et un mémo PDF dans la discussion ; des dossiers comparés et un budget réparti. _En option : à activer dans les réglages._ [En savoir plus](startup-reviews.md) <!-- tools: startups; hub: startup_reviews -->
- **Une banque ou un outil de comptabilité** : tout service qui propose un connecteur pour les assistants IA, lu librement et modifié seulement sur votre oui. _En option : le connecteur du service (un serveur MCP)._ [En savoir plus](connectors.md) <!-- tools: connectors; hub: connectors -->
- **Vos comptes Qonto** : un ou plusieurs comptes pro Qonto, chacun sous son propre nom : soldes, transactions de tous les comptes, factures, devis et clients, lus par le propre connecteur de Qonto ; il ne paie ni ne vire jamais rien. _En option : un compte Qonto et son connecteur connecté une fois._ [En savoir plus](qonto.md) <!-- tools: qonto; hub: connectors; connectors: qonto -->
- **La paperasse Qonto sur votre oui** : un justificatif joint à son paiement (jamais un PDF écrit par l'agent), une facture client en brouillon avec chaque ligne montrée, finalisée seulement quand vous le demandez et son PDF partagé, marquée payée. _En option : un connecteur Qonto avec les modifications permises._ [En savoir plus](qonto.md#what-the-agent-may-do) <!-- tools: qonto -->
- **Vos locations** : biens, baux, locataires, loyers et quittances dans Rentila, lus librement ; une modification ou une suppression seulement sur votre oui, et une suppression jamais par une tâche seule. _En option : le connecteur de Rentila et ses identifiants d'API._ [En savoir plus](connectors.md#rentila) <!-- tools: connectors; hub: connectors; connectors: rentila -->

## Apps et services

<!-- category: apps -->

Notes d'Apple et la connexion iCloud, tout service doté d'un serveur MCP.

- **Notes Apple** : cherchées et lues. _En option : une connexion iCloud._ [En savoir plus](apple.md) <!-- tools: apple_notes; hub: icloud -->
- **La connexion iCloud depuis la discussion** : quand Apple met fin à la session, la connexion se refait depuis une page à usage unique, jamais dans la discussion. _En option : une connexion iCloud._ [En savoir plus](apple.md#when-the-login-expires)
- **Connecteurs** : tout service qui propose un connecteur pour les assistants IA (un fournisseur cloud, un outil de gestion locative…), connecté une fois : lu librement, un changement toujours montré d'abord, ou en lecture seule. _En option : le connecteur du service (un serveur MCP) et une connexion._ [En savoir plus](connectors.md) <!-- tools: connectors, mcp_client; hub: connectors -->

## Sécurité

<!-- category: security -->

Tenu par le code, quoi qu'on dise au modèle : ce qu'il lit ne peut pas le faire agir, chaque écriture est montrée d'abord, mot pour mot, et serrures, suppressions et monde extérieur attendent votre oui.

- **Ce qu'il lit ne peut pas le faire agir** : dès qu'une requête a lu quelque chose écrit par d'autres, tout outil qui agit ou écrit est retenu jusqu'à la fin de celle-ci. _Intégré._ [En savoir plus](../README.md#security-model)
- **Votre accord, exactement sur ce qu'on vous a montré** : une action retenue est mise de côté avec ses arguments exacts et listée sous la réponse, écrite par le code ; elle ne s'exécute que sur votre oui. _Intégré._ [En savoir plus](../README.md#security-model) <!-- tools: proposals -->
- **Des plans validés en une fois** : un travail en plusieurs étapes montré en entier et validé une fois ; ce qui attend peut être listé ou abandonné. _Intégré._ [En savoir plus](chat.md#what-works-the-same-in-both) <!-- tools: proposals -->
- **Certaines actions attendent toujours** : l'écriture d'un connecteur, un déploiement, une porte, la surveillance d'une caméra, un plan en plusieurs étapes ; serrures et alarmes demandent votre oui dans un message suivant. _Intégré._ [En savoir plus](../README.md#security-model)
- **Suppressions et exécutions différées** : ce qui détruit n'arrive que sur votre propre message ; une tâche n'est programmée que depuis une requête qui n'a rien lu. _Intégré._ [En savoir plus](../README.md#security-model)
- **Ce qui sort de la maison** : après une lecture privée, une recherche attend ; une requête qui répète un numéro, une adresse ou un jeton de la demande est refusée ; seules des adresses publiques sont ouvertes. _Intégré._ [En savoir plus](../README.md#security-model)
- **Ce qui est gardé** : après avoir lu quelque chose écrit par d'autres, seules votre question et sa réponse restent, jamais ce qui a été lu ; les secrets sont refusés dans la mémoire et masqués dans ce qui est gardé. _Intégré._ [En savoir plus](../README.md#security-model)
- **Home Assistant tenu en laisse** : seulement les domaines d'entités que vous exposez, jamais un domaine interdit, et un service seulement sur son propre domaine. _En option : Home Assistant._ [En savoir plus](../README.md#security-model)
- **Un jeton pour chaque client** : l'API demande un jeton comparé en temps constant ; chaque appareil appairé et chaque envoyeur a le sien, gardé haché ; les quelques adresses ouvertes sont listées. _Intégré._ [En savoir plus](../README.md#security-model)
- **Les codes restent hors des journaux** : un code à usage unique, un mot de passe ou tout argument qu'un outil marque secret est masqué dans le journal du serveur et le journal des requêtes. _Intégré._ [En savoir plus](../README.md#security-model)
- **Les serveurs de mail saisis restent dehors** : un serveur de mail ou d'agenda saisi dans l'app n'est appelé que sur ses ports habituels et seulement quand toutes ses adresses sont publiques, jamais le réseau de votre propre serveur. _Intégré._ [En savoir plus](accounts.md)
- **Un tableau par fonction** : ce que chaque fonction peut faire et ne pas faire, sur sa propre page. _Intégré._ [En savoir plus](../README.md#security-model)
- **Des mises à jour sur votre oui** : chaque nouvelle version proposée dans votre discussion avec ses nouveautés, dans votre langue ; installée quand vous touchez le bouton (ou toute seule, si vous l'avez choisi), vérifiée, et annulée si elle échoue. _En option : un serveur du script d'installation ou du lien Hostinger (allumé par défaut)._ [En savoir plus](updates.md) <!-- tools: server_update -->

## Auto-hébergement

<!-- category: hosting -->

Un assistant d'installation, n'importe quel modèle ou votre abonnement Claude, Docker partout, Tailscale ou votre propre domaine, les secrets dans Doppler, mises à jour et sauvegardes en une commande.

- **Installé en une commande** : sur un serveur Debian ou Ubuntu neuf, une commande (ou un bloc collé à la création du serveur, ou un clic chez Hostinger) installe Docker et Lineup, ouvre une page de configuration dans votre navigateur pour les questions, et le lance à chaque démarrage. _Intégré._ [En savoir plus](install.md)
- **Assistant d'installation** : quelques questions, puis un seul menu de fonctions en option ; relancez-le pour en ajouter une. _Intégré._ [En savoir plus](setup.md)
- **Testé sur une machine neuve** : le démarrage rapide suivi mot pour mot sur un ordinateur vierge, comme le ferait un débutant, et ce qui l'a bloqué corrigé et noté. _Intégré._ [En savoir plus](clean-install.md)
- **N'importe quel modèle** : Claude, OpenAI, Mistral, Gemini, Groq, OpenRouter, un modèle local avec Ollama ou LM Studio, tout serveur compatible OpenAI. _Intégré._ [En savoir plus](setup.md#2-the-model)
- **Un modèle local à côté** : Ollama dans un conteneur près de l'agent, rien ne quitte la machine. _En option : Docker et assez de mémoire._ [En savoir plus](setup.md#2-the-model)
- **Votre abonnement Claude** : Claude répond sur votre propre abonnement via Claude Code au lieu de l'API. _En option : un abonnement Claude._ [En savoir plus](subscription.md)
- **Votre abonnement ChatGPT** : ChatGPT répond sur votre propre abonnement via Codex au lieu de l'API, connecté depuis la discussion. _En option : un abonnement ChatGPT._ [En savoir plus](chatgpt-subscription.md)
- **Tourne partout** : Docker Compose ou Python simple, sur un serveur à la maison, un Raspberry Pi, un NAS ou un VPS. _Intégré._ [En savoir plus](deployment.md)
- **Le joindre en sécurité** : le réseau de la maison, Tailscale ou Tailscale Funnel, Cloudflare Tunnel, ou votre propre domaine derrière Caddy ou Traefik. _En option : l'un d'eux._ [En savoir plus](setup.md#4-reaching-the-agent)
- **Les secrets dans un coffre** : les réglages dans Doppler ou un autre gestionnaire de secrets plutôt que dans un fichier en clair. _En option : un gestionnaire de secrets._ [En savoir plus](secrets.md)
- **Une image toute prête** : chaque version publiée prête à lancer, pour les ordinateurs courants et un Raspberry Pi 4 ou 5, avec la trace de sa fabrication et de son contenu, pour qu'une petite machine évite la construction. _En option : Docker Compose 2.24 ou plus récent et une version récupérée._ [En savoir plus](setup.md#a-prebuilt-image)
- **Seulement les bibliothèques utiles** : extras et paquets système ajoutés à l'image par un réglage. _Intégré._ [En savoir plus](settings.md#docker-compose)
- **Mise à jour en une commande** : récupérer et reconstruire, le coder laissé en marche s'il n'a pas changé. _Intégré._ [En savoir plus](setup.md#6-check-update-back-up)
- **N'importe quelle app avec n'importe quel serveur** : les apps se mettent à jour seules et votre serveur quand vous le dites, alors une app récente marche avec un serveur plus ancien et un serveur récent avec une app plus ancienne ; ce qu'un serveur n'a pas n'est simplement pas montré. _Intégré._ [En savoir plus](compat.md)
- **Vérifications de santé** : la santé de l'agent et de Home Assistant, et un journal de démarrage qui liste les outils et dit pourquoi une fonction est éteinte. _Intégré._ [En savoir plus](setup.md#6-check-update-back-up)
- **Se relève d'un blocage** : un processus bloqué note ce qu'il faisait et redémarre tout seul. _Intégré._ [En savoir plus](deployment.md)
- **Sauvegardes** : les données du hub dans une archive, prise pendant qu'il tourne. _En option : le hub._ [En savoir plus](hub.md#backing-it-up)
- **Un script par appareil** : appairage et connexion pour la télé, les appareils Apple, la voiture, les caméras, Withings, les codes d'ouverture, les connecteurs et le pont privé ; la connexion d'un stockage renouvelée en une commande. _En option : l'appareil._ [En savoir plus](home-devices.md)
- **Ce qui quitte votre serveur** : chaque flux listé, vers qui et pourquoi. _Intégré._ [En savoir plus](deployment.md#data-that-leaves-the-server)
- **Logiciel libre** : AGPL-3.0, aucun compte à créer, rien à acheter. _Intégré._ [En savoir plus](../README.md#license)
