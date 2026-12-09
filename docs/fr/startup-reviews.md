---
source: docs/startup-reviews.md
source-sha256: 902f1235f4a4c35af30a6df5bd4bcb91275eb04ee8edbe82afbe3a31011becb2
---

# Analyses de startups

| | |
|---|---|
| **Ce que ça fait** | Analyse une startup dans laquelle vous pourriez investir : une analyse à part lit les documents du dossier (deck, business plan, modèle financier, conditions, captures de la page du dossier), vérifie sur le web les affirmations, le marché, les concurrents et l'état de la technologie, et envoie quelques minutes plus tard un avis (investir, à creuser, passer) avec un mémo PDF dans la discussion. Compare des dossiers déjà analysés et répartit un budget entre eux. Une analyse pour vous : elle n'investit, ne signe et ne paie jamais rien. |
| **Ce qu'il vous faut** | L'extra `documents` (le mémo est un PDF ; l'image Docker l'a), et l'abonnement Claude (`ENGINE=subscription`) ou l'API d'Anthropic (`LLM_PROVIDER=anthropic`) : l'analyse a besoin de la recherche et de la lecture web. Une discussion, ou `NTFY_URL` pour l'avis seul. En option : le [navigateur distant](../browser.md), pour lire un dossier sur la plateforme par laquelle vous investissez. |
| **Réglages** | `STARTUP_REVIEWS_ENABLED`, `STARTUP_REVIEW_MODEL`, `STARTUP_REVIEW_PLATFORM`, `STARTUP_REVIEW_SITES`, `STARTUP_REVIEW_MAX_SEARCHES`, `STARTUP_REVIEW_MAX_FETCHES` ; l'élément `startups` de l'assistant d'installation, ou l'interrupteur et la fiche Configurer de l'app. |
| **Vérifier que ça marche** | Le journal de démarrage dit `startup reviews: on` ; `review_startup` et `compare_startups` sont dans ses outils. Envoyez un deck et demandez « est-ce que j'investis dans cette startup ? » : l'assistant dit qu'elle a démarré, et une ligne 📈 avec le mémo arrive quelques minutes plus tard. |
| **Vérifié** | Repris d'un déploiement privé, où elle a tourné sur de vrais dossiers par l'abonnement et par l'API. Depuis ce dépôt, elle n'a tourné que face à un modèle scripté et à une exécution d'abonnement scriptée, jamais face aux vrais services. |

« Est-ce que j'investis dans cette startup ? », « compare ces trois dossiers et répartis
5 000 entre eux » : l'assistant confie les documents à une analyse à part et poursuit la
discussion. L'avis, sa phrase-titre et le mémo arrivent d'eux-mêmes dans la discussion ;
le mémo est gardé dans la conversation, pour que vous puissiez poser des questions dessus
ensuite.

```bash
STARTUP_REVIEWS_ENABLED=true
STARTUP_REVIEW_PLATFORM="Example Club"       # facultatif : où vous investissez, comme vous l'appelez
STARTUP_REVIEW_SITES=club.example.com        # facultatif : ses sites
```

## Comment se déroule une analyse

1. Les documents : les fichiers que vous envoyez dans la discussion et, avec le navigateur
   distant, la data room du dossier téléchargée depuis les sites de la plateforme
   (`STARTUP_REVIEW_SITES`) dans la même demande. Les PDF et les images vont tels quels à
   l'analyse (une capture de page entière découpée en écrans), les fichiers Word, Excel,
   PowerPoint et OpenDocument sous forme de texte.
2. Ce que dit la page du dossier (tour, valorisation, ticket minimum, l'analyse de la
   plateforme elle-même) les accompagne, tel que l'assistant l'a recopié.
3. L'analyse tourne en arrière-plan, d'abord sur l'abonnement Claude, sinon sur l'API
   d'Anthropic, avec la recherche et la lecture web : le registre des sociétés, le passé
   des fondateurs, la presse, les clients, les brevets, les concurrents et leurs levées, la
   taille du marché selon d'autres sources que le deck. Elle note une grille en huit parties
   (équipe, problème, technologie, marché, concurrence, traction et finances, conditions,
   risques), dit pour chaque affirmation clé si elle est confirmée, contredite ou
   invérifiable, et finit par un avis et les questions à poser aux fondateurs.
4. Le mémo est mis en page en PDF et envoyé avec une ligne 📈 ; son texte est gardé dans
   `DATA_DIR/startup-memos.json` (le dernier par startup, cinquante au plus, mode 600).

Deux analyses au plus tournent en même temps. Une analyse que vous attendez dit combien de
temps elle devrait prendre, d'après la durée des dernières, et la discussion apprend où
elle en est en chemin.

`compare_startups` confie les mémos gardés à une analyse de plus, sans aucun outil : elle
classe les dossiers, répartit votre budget (un ticket minimum ou rien pour chacun, ce qu'il
faut garder de côté) et envoie une ligne ⚖️ avec un PDF. Demandée dans le même message que
les analyses, elle les attend jusqu'à 45 minutes.

## Ce que l'assistant peut faire et ne pas faire

- **Une analyse à part qui ne contient rien de vous.** Elle voit les documents du dossier,
  les notes de la page et le web, jamais votre mémoire, vos e-mails, vos fichiers, vos
  comptes ni un outil qui écrit. Sa lecture web n'ouvre que des adresses déjà présentes
  (les documents, les résultats de recherche) ; sur l'abonnement, les outils WebFetch et
  Read de Claude Code sont tenus à cela et aux fichiers de l'analyse. Un deck hostile ne
  peut orienter que des recherches sur lui-même.
- **Refusée après un contenu privé.** Une demande qui a lu vos e-mails, vos fichiers ou
  votre agenda, ou des pages d'un site où vous êtes connecté autre que ceux de la
  plateforme, ne peut pas lancer d'analyse : les notes de l'assistant pourraient en
  répéter une partie. Un dossier découvert par e-mail devient un plan que vous approuvez,
  qui tourne ensuite dans une demande propre. Une page qui s'adresse à un assistant
  l'arrête aussi.
- **Seulement les fichiers du dossier.** Une analyse prend les fichiers que vous avez
  envoyés et ceux téléchargés depuis les sites de la plateforme dans la même demande, rien
  d'autre de la conversation (un fichier d'un drive ou d'un e-mail). Sans
  `STARTUP_REVIEW_SITES`, seulement les fichiers que vous avez envoyés, et tout site
  connecté lu dans la demande refuse l'analyse. Un fichier que vous avez envoyé n'y entre
  qu'une fois choisi par vous : nommé dans votre message, dans le plan que vous avez
  approuvé, ou dans l'analyse qui vous est montrée pour accord ; sinon l'analyse attend cet
  accord, avec la liste de ses fichiers.
- **Rien de ce qui était déjà là ne sort.** Le nom de la startup et les notes du dossier
  peuvent répéter ce que la demande a lu de la page du dossier, jamais votre mémoire ni ce
  que contenaient les tours précédents ; le site web que vous donnez est laissé de côté
  s'il le répétait.
- **Les demandes orientées attendent.** Une analyse demandée en réponse à un message cité
  d'une autre personne, ou après un résultat qui s'adressait à un assistant, attend votre
  accord.
- **Les mots des autres.** L'avis et le mémo reposent sur les documents de la startup et
  sur le web : ils arrivent dans la discussion marqués comme tels, donc une écriture
  demandée juste après attend encore votre accord. L'historique de la conversation ne
  garde que ce que le code a écrit (l'avis, le nom du fichier du mémo) ; les mots de
  l'analyse se relisent avec `read_startup_review`, qui compte comme une lecture du contenu
  des autres, et le mémo est gardé comme leur fichier, pas celui de l'assistant.
- **Une analyse, jamais un conseil qui agit.** Rien n'est investi, signé ni payé. La
  plupart des startups en amorçage échouent, et l'analyse sait que « passer » est une
  bonne réponse.

## Coûts

Sur l'API, une analyse est une longue requête avec jusqu'à
`STARTUP_REVIEW_MAX_SEARCHES` recherches et `STARTUP_REVIEW_MAX_FETCHES` pages, facturée
par Anthropic ; sur l'abonnement, elle compte dans l'usage de votre forfait. Une
comparaison est une requête courte.
