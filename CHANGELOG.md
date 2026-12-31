# Changelog

All notable changes to **SJVTDM** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- Log recoverable Telegram `sendPhoto` HTTP `400` rejections at `WARNING` level in `telegram/notifier.py` when falling back to `sendMessage`, avoiding false-positive `[ERROR]` alerts in Loki / `daily_vps_report` while keeping `ERROR` logging for failed deliveries
- Catch raw `urllib3.exceptions.HTTPError` (such as `ProtocolError` / `IncompleteRead`) and `OSError` during `response.raw.read()` in `utils/article_fetcher.py` so dropped upstream streams fall back cleanly instead of aborting the entire digest run
- Emit structured application logs to both file and `stdout` in `utils/logger.py` so Sentinel `run_job.sh` captures them in `cron_runner.log` and `cron-status.json` (`last_log`) for Loki and UI visibility
- Classify official Gemini Interactions API `error.code` values (`rate_limit_exceeded`, `too_many_requests`, `quota_exceeded`, `service_unavailable`, `payment_required`, `authentication`, `model_not_found`, etc.) so transient rate limits and overloads are logged accurately and distinguished from daily quota exhaustion
- Add bounded retries honoring `Retry-After` (capped at 65s) for transient Gemini `HTTP 429` rate limits and `HTTP 5xx` (`503`) responses instead of immediately tripping the run circuit breaker
- Force outbound Gemini API requests over IPv4 by default (`GEMINI_FORCE_IPV4=true`) via a session-scoped `IPv4HTTPAdapter` to avoid OVH IPv6 GeoIP rejections (`User location is not supported`) without changing host-wide networking
- Log a safe, allowlisted Gemini HTTP error `reason` and immediately open the run circuit breaker on global location/API key `HTTP 400` rejections instead of retrying until `HTTP 429`

## [v0.10.6] - 2026-11-19

### Changed

- Update coverage configuration to fail under 80%
- Add comprehensive tests for database module

## [v0.10.5] - 2026-11-12

### Changed

- Pin GitHub Actions Python to 3.15.2
- Align Jenkins Python to 3.15.2

## [v0.10.4] - 2026-11-12

### Changed

- Update postgres docker tag to v18
- Update actions/upload-artifact action to v7
- Update actions/setup-python action to v7
- Update actions/checkout action to v7
- Update dependency python to 3.15
- Update dependency coverage to v7.17.3

## [v0.10.3] - 2026-11-12

### Changed

- Add renovate configuration file

## [v0.10.2] - 2026-11-04

### Changed

- Update gemini configuration and add article fetching capability

## [v0.10.1] - 2026-11-04

### Fixed

- Improve url context failure error messaging

## [v0.10.0] - 2026-11-02

### Added

- Add circuit breaker for gemini api with detailed logging

## [v0.9.0] - 2026-09-25

### Added

- Add proxy fallback for gHacks article fetching

## [v0.8.0] - 2026-09-24

### Added

- Add fallback image retrieval for gHacks articles

### Changed

- Setup test coverage and CI/CD pipelines

## [v0.7.2] - 2026-09-20

### Changed

- Use virtual environment for python dependencies and tests

## [v0.7.1] - 2026-09-19

### Changed

- Add Jenkinsfile for CI pipeline

## [v0.7.0] - 2026-09-03

### Added

- Enhance article fallback handling and message formatting

## [v0.6.0] - 2026-07-30

### Added
- génération de résumés français via Gemini URL Context, sans modèle local
- synthèse des self-posts Reddit à partir de leur contenu et de commentaires publics pertinents
- envoi des images distantes avec `sendPhoto` sans transit des fichiers par le VPS
- configuration du modèle, du timeout et de la longueur maximale des résumés
- suite de tests unitaires versionnée et workflow d’intégration continue

### Changed
- activation d'un effort de raisonnement Gemini moyen et validation des résumés entre 180 et 480 caractères
- conservation des articles en attente lorsque Gemini et le fallback local ne produisent pas un résumé substantiel
- suivi de l’URL éditoriale originale pour les posts Reddit externes
- vérification du succès de URL Context avant d’accepter un résumé d’article
- résumés portés à deux ou trois phrases et 480 caractères par défaut
- détection et nouvelle tentative lorsque Gemini recopie le titre ou la preview RSS
- fallback automatique vers le résumé extractif existant en cas d’indisponibilité
- remplacement des previews Telegram redondantes par une photo et sa légende
- fallback vers un message texte sans preview lorsque Telegram refuse une image distante
- centralisation du chargement de configuration et des variables d’environnement
- refactor de `main.py` avec point d’entrée explicite et moins d’effets de bord
- utilisation de clés de sources stables pour éviter la logique basée sur les titres distants
- amélioration du fallback de résumé, surtout pour Reddit quand la description est vide
- ajout de timeouts HTTP et validation des URLs injectées dans les messages Telegram
- correction du nettoyage des logs et mutualisation des opérations de base de données
- suppression du code mort et des variables d’environnement obsolètes

## [0.3.0] - 2025-04-24

### Added
- ✅ HTML-based Telegram messages (replacing MarkdownV2)
- 🖼️ Image preview with clickable link via invisible `&#8205;`
- 🧠 Summary: cleaned HTML, 2-sentence max per article
- 📊 Rate limiting:
  - Global: max 20 messages/minute
  - Per-source: max 10 messages
- 🧩 Batching by source with 10s delay between each
- 📝 Escape handling with `html.escape` to avoid tag parsing issues

### Fixed
- ❌ No more `429 Too Many Requests` Telegram API errors
- 🧼 Removed `<p>` tags and fixed malformed Telegram HTML
- 🔍 Removed "Unknown Source" bug from terminal output

### Changed
- 🧠 Switched formatting logic from `notifier.py` to `main.py`
- 🎨 Refined Telegram layout for cleaner UX
- ⬆️ Logs improved: clearer, grouped, and minimal

---

## [0.2.0] - 2025-04-17

### Changed
- Refactored Telegram message structure:
  - Grouped articles by source
  - Added emoji headers and counts per digest
  - Styled formatting with MarkdownV2

### Fixed
- Avoided 429 rate-limit errors by reducing sends

### Removed
- `.pyc` and `__pycache__` files removed and `.gitignore` updated

---

## [0.1.0] - 2025-04-16

### Added
- Initial project setup: `sjvtdm`
- Modules: `rss_fetcher`, `notifier`, `twitter_fetcher`, etc.
- `README.md`, `CHANGELOG.md`, `.env` template
