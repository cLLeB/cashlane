# Limites et suite

[English](../11-limits-and-next-steps.md) · **Français**

Ce que cette preuve de concept **ne fait pas encore**, pour que personne ne la prenne pour un produit fini.

## Pas testé sur de vrais appareils

Les pilotes sont construits à partir des protocoles publiés et testés avec des émulateurs qui les suivent. Ils n'ont encore rencontré ni vrai lecteur de billets, ni vrai monnayeur, ni vraie trémie, ni vraie imprimante. Les points de [Pas encore confirmé](07-appareils-et-protocoles.md#pas-encore-confirmé) doivent être vérifiés sur les vrais appareils.

## Pas encore construit

| Manque | Pourquoi c'est important | Étape suivante |
| --- | --- | --- |
| Terminal de carte | Les paiements par carte sont simulés. | Intégrer le SDK du terminal du prestataire de paiement choisi derrière `CardTerminal`. |
| Chiffrement eSSP | Nécessaire seulement pour un recycleur de billets (configuration `full_recycler`). | Échange de clés et couche AES dans `protocols/ssp.py`. |
| Codes de sécurité des trémies | Certaines trémies refusent de rendre sans. | À ajouter selon le modèle une fois la trémie choisie. |
| Modèle de temps approximatif | Les secondes par étape de la simulation sont des estimations. | Chronométrer de vraies personnes à une vraie caisse ou une maquette et mettre les chiffres dans `Assumptions`. |
| Une caisse par serveur | Les magasins ont plusieurs caisses et une seule vue pour le personnel. | Un poste central qui liste les caisses. |
| Pas de pesée, de balance de zone d'ensachage, de contrôle d'âge, de promotions ni de TVA sur les tickets | Habituel dans les vraies caisses automatiques. | La balance d'ensachage (`SimBaggingScale`, tare sac personnel, validation personnel), la TVA (5,5 % / 20 % HT/TVA/TTC) et les règles CB NFC/PIN sont désormais intégrées ; le pilote capteur réel, le contrôle d'âge et les promotions restent à faire. |
| Certification de caisse | Un magasin en France doit utiliser un logiciel de caisse certifié NF525 (ou équivalent). | Le journal scellé est le mécanisme de base ; la certification est une démarche à part. |

## En pause à la demande

* **LTspice :** le signal du bus ccTalk (ligne à collecteur ouvert avec résistance de tirage, capacité du câble, plusieurs appareils) et l'alimentation 12 V face au courant de démarrage des moteurs de trémies.
* **KiCad :** une carte d'interface : entrée 12 V, 5 V pour l'ordinateur, interface ccTalk, connecteurs et fusibles pour le lecteur et les trémies.

## Ordre conseillé pour la suite

1. Relire le logiciel et les résultats de [la simulation](04-simulation.md).
2. Choisir la configuration et acheter d'abord le lecteur de billets (le plus utile à tester), puis le monnayeur et les trémies.
3. Remplacer les liaisons des émulateurs par des ports série et rejouer les scénarios des tests de pilotes sur les vrais appareils.
4. Reprendre l'électronique dans LTspice et KiCad.
5. Ajouter le terminal de carte.
