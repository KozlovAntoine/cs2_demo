# Extension « CS2 Utilities · commentaires »

Lit les commentaires de @mbablyat_cs sur Instagram et TikTok dans le Chrome habituel, avec les sessions du profil
déjà connecté. Elle ne fait rien tant que `social_comments.py` n'ouvre pas un onglet avec son lien de lecture
(`#cs2-comments=…`). Elle lit seulement : aucun commentaire, like ni message n'est envoyé.

## Installation (une fois)

1. Dans Chrome, sur le profil connecté à mbablyat, ouvrir `chrome://extensions`.
2. Activer **Mode développeur** (en haut à droite).
3. **Charger l'extension non empaquetée** → choisir le dossier `E:\cs2_demo\comments_extension`.

Après une modification d'un fichier du dossier, cliquer sur ↻ sur la carte de l'extension.

## Utilisation

```
python social_comments.py --from "2026-12-01" --to "2026-12-23 23:59"
```

Deux onglets s'ouvrent (Instagram, TikTok), se lisent et se ferment seuls. Si TikTok montre un puzzle ou si un compte
est déconnecté, l'onglet reste ouvert : résoudre le puzzle ou se connecter suffit, il réessaie toutes les 10 s.
