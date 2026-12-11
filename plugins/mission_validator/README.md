# SCAF — Plugin `mission_validator`

Extension expérimentale séparée du HUD OpenXR stable. **Aucun commit ou tag Git n'est créé automatiquement.**

## Contenu

- `plugins/mission_validator/cli.py` : inspection d'un `.miz`, validation des règles générales, génération de données synthétiques.
- `plugins/mission_validator/navigation.py` : moteur d'analyse de route, waypoints et segments.
- `plugins/mission_validator/navigation_cli.py` : interface de validation de navigation manuelle.
- `plugins/mission_validator/mission_binding.py` : association de mission et session, mode `bind` et `watch`.
- `core/dcs/lua/hooks/SCAF_Mission_Hook.lua` : enregistre chaque lancement de mission dans un journal utilisateur.
- `tools/generate_navigation_demo.py` et `tools/apply_navigation_export.py` : tests et export de position locale DCS.
- `tests/test_mission_validator.py`, `tests/test_navigation.py`, `tests/test_mission_binding.py` : tests unitaires.

## Intégration dans une branche de travail

1. Fermer DCS et les processus SCAF avant toute mise à jour.
2. Sauvegarder le dépôt et examiner `git status` (conserver les modifications non committées).
3. Décompresser l'archive dans le dépôt SCAF. Elle contient des versions nettoyées de certains fichiers préexistants : comparer les différences si ces fichiers ont été modifiés localement.
4. Ne **pas** installer le hook Lua automatiquement depuis le ZIP ; suivre la procédure ci-dessous.
5. Si les anciens noms existaient, retirer **après comparaison** :
   - `plugins/mission_validator/mv002.py` (remplacé par `navigation_cli.py`)
   - `tools/generate_mv002_demo.py` (remplacé par `generate_navigation_demo.py`)
   - `tools/apply_mv002_export.py` (remplacé par `apply_navigation_export.py`)
   - `tests/test_mv002.py` (remplacé par `test_navigation.py`)
   - anciens guides d'installation comportant les numéros internes.

Les identifiants de protocole (`scaf.mission-plan.v1`, `scaf.navigation.v1`, etc.) sont conservés pour ne pas casser les fichiers déjà produits. Les noms de chantier ont été retirés du code/commentaires livrés.

## Tests hors ligne (CMD Windows)

Depuis la racine du dépôt :

```cmd
python -m unittest discover -s tests -v
python tools\apply_navigation_export.py
python tools\apply_navigation_export.py --apply
python tools\generate_navigation_demo.py --out data\mission_validator\navigation-demo
python -m plugins.mission_validator.navigation_cli data\mission_validator\navigation-demo --plan data\mission_validator\navigation-demo\mission_plan.json --radius 500
```

L'outil d'export est idempotent et inspecte les points d'ancrage avant modification. Si l'export local était déjà appliqué, il ne doit pas créer un second champ de position. Il crée des `.navigation.bak` s'il modifie effectivement les sources. **Vérifier le diff avant de committer.**

## Test manuel d'association sans DCS

Une session enregistrée et clôturée possède `metadata.json` (`completed=true`) et `telemetry.jsonl`.

```cmd
python -m plugins.mission_validator.mission_binding bind "data\sessions\ID_SESSION" --miz "C:\chemin\ma-mission.miz"
```

Si la mission possède plusieurs groupes du même type d'avion :

```cmd
python -m plugins.mission_validator.mission_binding bind "data\sessions\ID_SESSION" --miz "C:\chemin\ma-mission.miz" --group "Nom exact du groupe"
```

Les fichiers `mission_binding.json`, `mission_plan.json` et, si possible, `navigation_validation.json` sont créés dans le dossier de session.

Une association réussie n'implique pas que la route soit validée : `navigation_overall` peut être `FAIL` ou `UNKNOWN`. Les anciennes sessions sans `local_position` retournent `UNKNOWN` pour la navigation.

## Détection automatique sur le PC de l'ENSC

1. Installer le hook fourni dans `Saved Games\DCS\Scripts\Hooks\SCAF_Mission_Hook.lua`. Utiliser le dossier réel de profil DCS (parfois `DCS.openbeta`). Ne pas toucher au répertoire d'installation de DCS.
2. Le hook écrit `Saved Games\DCS\Scripts\SCAF_mission_events.tsv` à chaque démarrage de simulation. Il ne fonctionne pas lorsque DCS est fermé.
3. Démarrer le Core, le bridge et DCS comme d'habitude, puis lancer un **troisième processus** :

```powershell
$Repo = (Resolve-Path '.').Path
$Events = Join-Path $env:USERPROFILE 'Saved Games\DCS\Scripts\SCAF_mission_events.tsv'
Set-Location $Repo
python -m plugins.mission_validator.mission_binding watch --events "$Events" --sessions-dir data/sessions --interval 1
```

4. Terminer un vol. Une fois la session déclarée `completed=true`, le processus de surveillance l'associe au lancement récent de mission et génère la validation de navigation.
5. En cas d'ambiguïté entre plusieurs groupes `Client` du même avion, le processus ne choisit pas à la place du joueur. Utiliser `bind ... --group "Nom du groupe"` sur la session concernée.

Ce mécanisme est **à qualifier dans DCS**. Les missions multijoueurs peuvent utiliser des chemins `.miz` temporaires ou inaccessibles. Le journal d'événements est local et peut contenir des chemins propres au poste : **ne jamais le committer**.

### Limites

- L'association repose sur l'heure de lancement et celle du début d'enregistrement de la session ; elle n'est pas encore une preuve d'identité cryptographique. Si deux démarrages ont lieu à la même seconde, un état `AMBIGUOUS_MISSION_EVENT` est retourné plutôt qu'une sélection arbitraire.
- Fenêtre d'association de 30 minutes par défaut (modifiable via `--window-seconds`). Un vol démarré trop tard peut rester non associé.
- La sélection automatique d'un groupe fonctionne uniquement s'il y a exactement un groupe pilotable correspondant au **type** d'avion ; elle ne permet pas de choisir automatiquement entre deux groupes avec le même type.
- Les coordonnées DCS locales doivent être enregistrées via l'export de navigation. Les données GPS seules ne suffisent pas.
- Le hook fourni remplace un ancien hook SCAF de même nom : sauvegarder les éventuelles modifications locales. Il ne fusionne pas automatiquement les callbacks d'autres hooks.
- Le validateur analyse une trajectoire échantillonnée et ne remplace ni les objectifs/flags natifs de DCS ni une qualification de sécurité aérienne.
- Cette livraison n'ajoute pas le lancement du watcher au script PowerShell principal, ni la validation tactique (option B).

## Avant le commit

```cmd
git status --short
git diff --check
git diff --stat
python -m unittest discover -s tests -v
```

Ne pas ajouter les fichiers d'enregistrement, les journaux utilisateur, les `.bak`, les dossiers `__pycache__`, ni les `.miz` tiers au dépôt. Conserver le tag `vr-1.0.0` inchangé.
