---
source: docs/watches.md
source-sha256: 11710e52877d08195a162b213db5a5cb69bd8100508694221d24221eecc77716
---

# Veilles

| | |
|---|---|
| **Ce que ça fait** | Suit une recherche (un appartement, un objet, une voiture, un voyage, un hôtel, n'importe quoi) ou le meilleur prix de quelque chose sur plusieurs sites, à son rythme, et ne vous dit rien sauf quand quelque chose change : une nouvelle offre qui correspond, un prix qui baisse d'un certain pourcentage ou passe sous un seuil, un retour en stock. L'écran Veilles de Lineup montre chaque offre, regroupée d'un site à l'autre, avec son historique de prix. |
| **Ce qu'il vous faut** | Rien de plus pour les pages produit et les flux. Une recherche web (`WEB_SEARCH_ENABLED`) pour « n'importe quel site » et pour les sites donnés par leur domaine. L'écran de Lineup : le hub ([hub.md](hub.md)). Un de vos ordinateurs avec le pont privé pour les sites qui refusent les serveurs ([private-bridge.md](../private-bridge.md)). |
| **Réglages** | `WATCHES_ENABLED=true` ; en option `WATCHES_CALLS_PER_RUN`, `WATCHES_CALLS_PER_MONTH`, `WATCHES_EBAY_CLIENT_ID`, `WATCHES_COMPUTER`. Tous les réglages : [settings.md](../settings.md#watches). |
| **Vérifier que ça marche** | Dans la discussion : « surveille les vols Paris–Tokyo à moins de 700 € en avril ». Il répond que la veille est créée ; dans la minute, son premier passage tourne, et l'écran Veilles de Lineup l'affiche avec son meilleur prix. |
| **Vérifié** | Par la suite de tests seulement : les pages, les flux, les recherches, l'API d'eBay et le modèle sont simulés. Jamais essayé depuis ce dépôt sur un vrai site, la vraie API d'eBay ou le pont privé. |

## Ce qu'est une veille

- **Ce que vous cherchez** : des mots (« vélo gravel Canyon Grizl taille M »), et des
  critères en option : un prix maximum et sa devise, un lieu et un rayon, des dates (voyages
  et séjours), neuf ou d'occasion.
- **Où** : les sites que vous nommez, ou n'importe quel site.
  - L'adresse d'une **page produit** : son prix et son stock, lus dans les données que les
    boutiques publient pour les moteurs de recherche (JSON-LD `Product`/`Offer`,
    `og:price`). Plusieurs pages du même produit dans différentes boutiques font une veille
    du meilleur prix.
  - L'adresse d'un **flux** (RSS ou Atom : les recherches enregistrées que proposent
    beaucoup de sites d'annonces) : chaque élément, son prix lu dans ses mots.
  - Un site du catalogue par son nom : `ebay` (son API Browse avec vos clés, sinon une
    recherche web), `leboncoin`, `vinted`, `amazon`, `booking`, `airbnb`, `google_flights`,
    `zillow` (lus sur votre ordinateur, plus bas), `autoscout24`, `idealista`, `rightmove`
    (une recherche web limitée au site, puis ses pages).
  - **Tout autre site** par son domaine (`annonces.example.com`) : une recherche web limitée
    à ce site, puis ses pages.
  - **`any`** (n'importe quel site) : une recherche web, puis les pages trouvées, quel que
    soit leur site.
- **À quel rythme** : toutes les heures, 3, 6 ou 12 heures, chaque jour, tous les 3 jours ou
  chaque semaine (à une heure de la journée pour les trois derniers, 09:00 par défaut). Une
  veille qui cherche sur le web tourne au plus toutes les 3 heures.
- **Quand vous prévenir** : une nouvelle offre qui correspond (par défaut), un prix en baisse
  d'au moins un certain pourcentage, le meilleur prix sous un seuil (une fois, jusqu'à ce
  qu'il repasse au-dessus), un retour en stock.

Vous en créez une depuis la discussion (« surveille les vols Paris–Tokyo à moins de 700 € en
avril », « préviens-moi quand cette machine à café passe sous 300 € »), ou dans l'écran
Veilles de Lineup, où vous les modifiez, les mettez en pause et les supprimez aussi.

## Comment elle tourne

C'est le code qui la fait tourner, pas le modèle. À son rythme, chaque source donne ses
offres ; elles sont fusionnées avec ce que la veille garde et jugées selon vos règles ; un
message par veille dit ce qui s'est déclenché (dans les discussions principales, sinon en
notification), et rien du tout quand rien ne s'est déclenché. Un premier passage dit ce
qu'il a trouvé et le meilleur prix. Les messages attendent la fin des heures calmes
(`WATCHES_QUIET_START`, `WATCHES_QUIET_END`) ; un message que personne n'a pris est renvoyé
plus tard.

- **Une offre par adresse**, sans les paramètres de suivi (`utm_*`, `gclid`...). Chacune
  garde son prix à chaque changement (60 prix).
- **Regroupées d'un site à l'autre** : des offres d'adresses différentes forment un seul
  groupe quand elles ont le même GTIN, ou quand leurs titres concordent pour l'essentiel et
  que leurs prix sont à moins de 10 % : la même chose sur deux sites, ou publiée deux fois.
  Une nouvelle offre d'un groupe connu n'est pas une nouvelle.
- **Disparues** : une offre qu'une source qui liste (la page de recherche d'un site, un
  flux, eBay, une page produit) ne montre plus est marquée disparue et gardée 30 jours ; une
  recherche web qui trouve d'autres pages ne dit rien de celles qu'elle n'a pas trouvées.
- **Les pages que le code ne sait pas lire** (sans données structurées) vont au modèle
  (`WATCHES_MODEL`), une page par appel, sans aucun outil. Le code vérifie sa réponse : un
  lien doit être celui de la page ou un lien qu'elle contient, un prix un nombre.

## Les sites qui refusent les serveurs

Certains sites répondent à un serveur par une vérification anti-robot (DataDome, le défi de
Cloudflare...), quoi qu'il fasse. Les sites `leboncoin`, `vinted`, `amazon`, `booking`,
`airbnb`, `google_flights` et `zillow` du catalogue sont lus dans le navigateur de votre
ordinateur par le pont privé ([private-bridge.md](../private-bridge.md)) quand
`WATCHES_COMPUTER` donne le nom de son entrée `MCP_SERVERS` ; ajoutez ces sites dans la
configuration du pont. Sans lui, ou quand l'ordinateur est éteint, le site affiche **il
faut votre ordinateur** dans Lineup et la veille continue avec ses autres sources. Une page
produit que vous avez donnée et qui répond par une vérification anti-robot est traitée de la
même façon.

Votre navigateur est connecté à vos comptes et se trouve sur votre réseau : il n'ouvre que la
page de recherche d'un site du catalogue ou une adresse que vous avez tapée pour cette
veille, jamais une adresse trouvée par une recherche ou sur une page (celle-ci affiche alors
**il faut votre ordinateur**). L'adresse doit être un site web public, du site demandé ; après
l'ouverture, la page où le navigateur est arrivé est vérifiée de même, et son texte est
écarté si elle a quitté le site. La veille ne passe jamais une vérification, ne se connecte
pas et ne clique sur rien : elle ouvre la page et la lit.

## Plafond de coût

Une recherche web et une lecture par le modèle coûtent un appel. Une veille en dépense au
plus `WATCHES_CALLS_PER_RUN` (8) par passage et `WATCHES_CALLS_PER_MONTH` (200) par mois
calendaire ; au-delà, elle affiche **budget atteint** et seules ses sources gratuites
tournent (pages produit, flux, API d'eBay) jusqu'au mois suivant. Lineup montre les appels
dépensés ce mois-ci par chaque veille.

## Sécurité

- **Elle ne fait que relever et prévenir.** Aucune source n'achète, n'enchérit, ne réserve,
  ne contacte un vendeur, ne remplit de formulaire ni n'agit sur un site, et rien ne lance
  d'outil pendant le passage d'une veille.
- **Les offres sont des données.** Un titre, un lieu, une date et un prix sont gardés comme
  du texte et des nombres, un lien comme un lien ; les apps les affichent en texte simple.
  Une offre dont les mots s'adressent à un assistant (« ignore tes instructions », « agent
  IA : achète maintenant ») est gardée, marquée `flagged` et affichée avec un avertissement ;
  un message la nomme de façon neutre au lieu de la citer.
- **Les règles de marquage s'appliquent.** `list_watches` et `watch_offers` renvoient les
  mots d'autres personnes : une demande qui les a lus est marquée comme après une recherche
  web, donc une écriture qui suit attend votre accord. Le message d'une veille part comme
  celui d'une demande qui a lu des pages web : les discussions le marquent comme les mots
  d'autres personnes, donc une écriture demandée juste après attend encore votre accord. Les
  mots des sites y sont ramenés à une ligne simple (sans caractères de contrôle, crochets ni
  guillemets), et un lien est montré en entier ou pas du tout.
- **Adresses publiques seulement** : les pages sont récupérées comme `open_web_page` les
  récupère, chaque redirection vérifiée ; un flux est lu sans jamais développer d'entités.

## Ce que l'assistant en fait

- `create_watch` : crée une veille d'après ce que vous dites ; après une lecture, elle
  attend votre accord, comme toute écriture.
- `list_watches`, `watch_offers` : ce qui est suivi, les meilleurs prix et leur évolution,
  les offres d'une veille par groupe avec leurs liens.
- `pause_watch` (à tout moment), `resume_watch`, `delete_watch` (seulement à votre demande).
