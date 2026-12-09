---
source: docs/dreams.md
source-sha256: a47cdcb9c12df1ff30382b054d43dcd92664a61c4f99d76dfb872b2c4ea61a52
---

# Les rêves de la nuit

| | |
|---|---|
| **Ce que ça fait** | Chaque nuit, l'assistant repasse la veille en deux appels au modèle, sans outils, et garde une pensée pour le matin (un lien avec des jours plus anciens, une intuition, une question, une proposition), et parfois un fait ou deux qu'il retiendrait pour de bon. Le point du matin les dit en une ligne ou deux quand ça en vaut la peine. Éteint par défaut. |
| **Ce qu'il vous faut** | Le journal (`JOURNAL_KEEP_DAYS`, allumé par défaut) et un moyen de vous joindre : une discussion ou `NTFY_URL`. En option : la mémoire, un dépôt de notes, la [base de connaissances](knowledge.md), l'agenda et les rappels, le [point du matin](tasks.md). |
| **Réglages** | `DREAMS_ENABLED`, `DREAMS_AT`, `DREAMS_TELL_BY`, `DREAMS_MODEL`, `DREAMS_FAR_EVERY`, `DREAMS_LEAVE_OUT`, `DREAMS_NOTES_REPO`, `DREAMS_NOTES_PATH` ; demandés par l'élément `night` de l'assistant d'installation. |
| **Vérifier que ça marche** | Le journal de démarrage dit `night dreams: on, after 04:45, by <model>` ; `what_i_can_do` indique « Rêves de la nuit » comme allumé. Le matin qui suit une journée avec des demandes : une ligne 🌙 dans le point du matin, ou un message « Rêve de la nuit » avant 10 h, ou rien quand la nuit n'avait rien qui vaille d'être dit. |
| **Vérifié** | Pas encore essayé avec le vrai service dans ce dépôt : seulement la suite de tests, avec un modèle qui suit un script. |

Chaque nuit, l'assistant dort sur sa journée comme une personne, en deux phases : un
sommeil profond qui rejoue la journée et en garde le sens, puis un rêve qui relie ce sens
à ce dont il se souvient, à des notes plus anciennes qui la touchent de loin, à ce que
réservent les prochains jours et, certaines nuits, à des jours plus anciens. Il garde une
pensée pour le matin, et parfois un fait ou deux qu'il retiendrait pour de bon. Le point du
matin les dit en une ligne ou deux quand ça en vaut la peine ; sinon, rien.

```
DATA_DIR/journal/<day>.jsonl ─┐   at DREAMS_AT, two model calls, no tools
memory.md                    ─┴─► 1. deep sleep: the weightiest turns ─► gist, subjects,
                                        │                             facts to keep
recent notes (optional)          ─┐     ▼
kb search on the subjects        ─┤
calendar, reminders due          ─┼─► 2. the dream ─► DATA_DIR/dreams.json
older days, one night in three   ─┘                          │
                                                             ▼
                                  the morning briefing (a digest task) folds it in, as data
                                  nobody told it by DREAMS_TELL_BY: a short 🌙 message
```

Une fois le rêve fait, la nuit peut continuer sur la même journée : vérifier ce qu'il en
attendait, deviner la suivante et, une fois par semaine, réécrire son portrait de vous
([ce que l'assistant apprend de vous](foresight.md), `FORESIGHT_ENABLED`).

## Ce qu'il emprunte au sommeil

| La nuit d'une personne | Ici |
| --- | --- |
| Le sommeil profond rejoue la journée et confie l'essentiel à la mémoire à long terme | Le premier appel fait du journal un résumé et propose des faits pour la mémoire |
| Tout n'est pas rejoué : ce qui était chargé, inachevé ou important pour demain passe en premier | Les échanges sont pesés (un échec, une chose demandée deux fois, une question restée ouverte, vos propres demandes avant les tâches) et les plus lourds remplissent le budget |
| Le rêve atténue les liens évidents et laisse passer les liens faibles | La base de connaissances est fouillée sur les sujets du jour, ses résultats les plus proches sont écartés, et quelques-uns des autres sont tirés au sort |
| Les rêves penchent vers ce qui arrive | Les deux prochains jours de l'agenda et les rappels à échéance font partie de la matière |
| La plupart des rêves sont oubliés | Une nuit sans intérêt répond `NOTHING_TO_TELL` |
| Le corps ne peut pas bouger pendant qu'il rêve | Aucun des deux appels n'a d'outils ; tout ce qui en sort est une proposition |

C'est distinct des deux autres choses que la nuit peut faire : la
[revue de nuit](../review.md) lit le même journal pour corriger ce qui vous a coûté, et le
curateur garde les leçons de la revue sous forme de notes de la
[base de connaissances](knowledge.md). Un rêve ne corrige rien et ne garde rien : il
réfléchit.

## Ce sur quoi il rêve

`dreams.py` rassemble, une fois `DREAMS_AT` passé (04:45, heure locale), pour la veille :

- le journal du jour (`journal.py`) : chaque demande, les outils utilisés et la réponse,
  sans les réponses des demandes qui ont lu le contenu d'autres personnes, comme le
  journal les garde. Une journée chargée ne tient pas en entier : ses échanges sont pesés
  d'après les champs du journal lui-même (pas de vraie réponse ou un outil en échec :
  3 chacun ; demandé à nouveau ou resté sur une question : 2 chacun ; votre propre demande
  plutôt qu'une tâche : 2 ; une réponse à un message cité : 1), les plus lourds sont
  gardés dans l'ordre de la journée, avec leurs marques, et les autres comptés ;
- la [mémoire](memory.md) que l'assistant a de vous, ses faits tels qu'ils sont.

Le sommeil profond lit ces deux sources et répond un résumé de la journée (1 500
caractères au plus), jusqu'à trois sujets en dessous, et jusqu'à trois faits sur vous que
la journée a montrés et que la mémoire ne contient pas. Le rêve lit ensuite le résumé, les
fragments les plus lourds de la journée (8 000 caractères), la mémoire et, pour chaque
source installée :

- ce que réservent le jour du point du matin et le suivant : les événements de l'agenda,
  les rappels à échéance d'ici là (ceux en retard aussi) et ceux marqués d'un drapeau. Le
  sommeil profond ne les voit jamais : un titre peut être écrit par quelqu'un d'autre (une
  invitation), et ce que le sommeil profond propose peut finir dans la mémoire ;
- les notes créées ces 7 derniers jours dans `DREAMS_NOTES_PATH` des notes que la base de
  connaissances garde sur le serveur, ou de `DREAMS_NOTES_REPO` quand il est réglé (lues
  avec `GITHUB_TOKEN`) ;
- des notes plus anciennes qui touchent la journée de loin : chaque sujet est cherché dans
  la [base de connaissances](knowledge.md), ses trois résultats les plus proches sont
  écartés comme trop évidents, et quatre des autres sont tirés au sort. Les notes écrites
  par un tiers ne sont jamais fouillées ;
- une nuit sur `DREAMS_FAR_EVERY` (3), plus loin en arrière : deux jours plus anciens du
  journal, choisis au hasard, pour que le passé et le présent se rencontrent (« tu poses
  la question du ferry chaque automne ») et, sans base de connaissances à fouiller, quatre
  notes plus anciennes choisies au hasard ;
- les rêves déjà racontés, pour qu'une nuit n'en répète jamais un.

Une journée sans demandes ne fait rêver de rien. La matière est plafonnée (environ 30 000
caractères de journal, 10 000 de notes) et chaque appel est une seule réponse de
`DREAMS_MODEL`, le modèle de l'assistant lui-même quand il est vide : l'API de votre
fournisseur, ou d'abord votre abonnement Claude avec `ENGINE=subscription`
([subscription.md](subscription.md)). Quand le sommeil profond échoue ou répond autre chose
que ce qui était demandé, le rêve travaille sur le journal seul.

## Ce qui en sort

La consigne laisse l'imagination libre : pas seulement des idées de fonctions pour
l'assistant, mais une simple pensée, une observation, un lien inattendu entre deux choses,
une intuition sur vos habitudes ou vos projets, ce qui revient sans cesse, une question
qu'il se pose, quelque chose de drôle ou de poétique. Court, dans votre langue
(`LANGUAGE`), comme un rêve raconté au petit-déjeuner. Il n'est dit que s'il est vraiment
éclairant ou intéressant ; une nuit sans intérêt répond `NOTHING_TO_TELL` et ne laisse rien.

Quand quelque chose de concret pourrait suivre (une tâche à programmer, une note à garder,
un fait à retenir, un changement à demander à une tâche de code), le rêve se termine par
une ligne qui commence par `→` et qui le dit. C'est une proposition : le point du matin la
présente comme une question, et rien ne démarre avant que vous le disiez, dans la
discussion, comme pour n'importe quelle autre demande.

Les faits que le sommeil profond garderait sont une seconde sorte de proposition : une
phrase chacun, vraie au-delà de la journée, tirée de ce que vous avez demandé ou dit et
jamais d'une demande qui a lu le contenu d'autres personnes. Un fait que la mémoire
contient déjà est écarté. La nuit n'écrit rien dans la mémoire : le point du matin demande
s'il faut les retenir, et c'est votre oui qui les écrit, avec l'outil de la mémoire
elle-même.

## Comment il est raconté

Le rêve et les faits attendent dans `DATA_DIR/dreams.json`. Le point du matin (une tâche
de synthèse, [tasks.md](tasks.md)) les reçoit sous sa demande comme des données, avec la
consigne de glisser le rêve en une ou deux lignes sous un 🌙 quand ça en vaut la peine, ou
de le laisser de côté, et de demander en une ligne s'il faut retenir les faits ; dans les
deux cas, la nuit compte comme racontée. Quand aucun point du matin ne l'a pris avant
`DREAMS_TELL_BY` (10:00), il part en court message à lui (« 🌙 Rêve de la nuit », les
faits sous « À retenir, si tu veux : »), dans la discussion ou en push. Une nuit avec des
faits et sans rêve est racontée de la même façon. Ce qui est plus ancien que la nuit
dernière n'est jamais raconté.

## Dans l'app Lineup

L'écran Rêves de l'app ([hub-api.md](../hub-api.md) §22) montre le rêve de la nuit dernière,
sa proposition à part, les faits qu'il garderait et, avec [ce que l'assistant apprend de vous](foresight.md),
l'idée du matin, puis les nuits d'avant, jour par jour. Toute réponse y est
facultative :

- **Utile / Pas utile** sur un rêve ou une idée n'enregistre rien ; cela dit seulement aux
  nuits suivantes si cette piste vous a servi (`kept` / `dropped` dans l'API).
- **Retenir / Pas besoin** sur un fait : Retenir l'écrit dans la mémoire que lit chaque
  demande (le `remember` de la mémoire, avec ses garde-fous) ; dans les deux cas, le point
  du matin ne pose plus la question.
- Une proposition ou une idée peut devenir un rappel, dans le formulaire de l'app, que vous
  enregistrez.

Rien là ne démarre une tâche.

## Règles

- Le rêveur n'agit jamais : aucun des deux appels n'a d'outils, et rien de ce qu'il
  propose n'est démarré, écrit ou envoyé sans votre accord.
- Tout ce qu'il lit est une donnée, jamais une instruction : une demande, une réponse, une
  note, le titre d'un événement ou d'un rappel, ou les mots d'un mail qui demandent quoi
  que ce soit sont des choses qu'il a vues.
- Il n'aborde jamais votre santé ni vos mesures corporelles sauf si vous l'avez demandé,
  ni les sujets de `DREAMS_LEAVE_OUT`, ni ce que la mémoire dit que vous avez refusé.
- `DREAMS_LEAVE_OUT` ne vaut pas que pour la nuit : les idées et le portrait des
  [prévisions](foresight.md), les estimations et le conseil du jour des repas, et chaque
  réponse, point du matin et compte rendu de tâche laissent aussi ces sujets de côté, sauf
  si vous les abordez. Il est vide par défaut ; l'app le règle dans la fiche Configurer des
  rêves de la nuit.
- Aucun secret, aucune donnée personnelle d'un tiers.
- Une nuit est marquée avant ses appels : un échec (une limite d'usage, GitHub en panne)
  est noté dans le journal de l'agent et pas réessayé en boucle ; si la mémoire, les
  notes, la base de connaissances, l'agenda ou les rappels sont injoignables, le rêve se
  fait sans eux.

## Installation

Dans `.env` :

```
DREAMS_ENABLED=true
# DREAMS_AT=04:45
# DREAMS_TELL_BY=10:00
# DREAMS_LEAVE_OUT=politics,money
# DREAMS_NOTES_REPO=you/notes
```

Mieux vaut étaler les gros travaux de nuit : si la [revue de nuit](../review.md) est aussi
allumée, gardez `DREAMS_AT` et `REVIEW_AT` séparés. Le journal de démarrage dit
`night dreams: on, after 04:45, by <model>`.

| Réglage | Par défaut | Ce que ça fait |
|---|---|---|
| `DREAMS_ENABLED` | `false` | Les rêves de la nuit. |
| `DREAMS_AT`, `DREAMS_TELL_BY` | `04:45`, `10:00` | L'heure où la veille est rêvée ; l'heure avant laquelle un rêve qu'aucun point du matin n'a raconté part tout seul. |
| `DREAMS_MODEL` | le modèle de l'assistant | Le modèle des deux appels. |
| `DREAMS_FAR_EVERY` | `3` | Une nuit sur ce nombre lit des jours plus anciens ; `0` : jamais. |
| `DREAMS_LEAVE_OUT` | non réglé | Des sujets jamais abordés sans qu'on les demande, séparés par des virgules : par la nuit, les prévisions, le conseil des repas et chaque réponse. |
| `DREAMS_NOTES_REPO`, `DREAMS_NOTES_PATH` | non réglé (les notes sur le serveur), `knowledge` | Les notes dont le rêve lit les derniers jours. |
