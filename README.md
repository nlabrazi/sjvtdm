<a id="readme-top"></a>

<!-- PROJECT SHIELDS -->
[![Contributors][contributors-shield]][contributors-url]
[![Forks][forks-shield]][forks-url]
[![Stargazers][stars-shield]][stars-url]
[![Issues][issues-shield]][issues-url]
[![MIT License][license-shield]][license-url]
[![LinkedIn][linkedin-shield]][linkedin-url]

<!-- TABLE OF CONTENTS -->
<details>
  <summary>Table of Contents</summary>
  <ol>
    <li>
      <a href="#about-the-project">About The Project</a>
      <ul>
        <li><a href="#description">Description</a></li>
        <li><a href="#main-features">Main Features</a></li>
        <li><a href="#article-pipeline">Article Pipeline</a></li>
        <li><a href="#built-with">Built With</a></li>
      </ul>
    </li>
    <li>
      <a href="#getting-started">Getting Started</a>
      <ul>
        <li><a href="#prerequisites">Prerequisites</a></li>
        <li><a href="#installation">Installation</a></li>
        <li><a href="#configuration">Configuration</a></li>
        <li><a href="#usage">Usage</a></li>
        <li><a href="#tests">Tests, Coverage &amp; CI</a></li>
      </ul>
    </li>
    <li>
      <a href="#contributing">Contributing</a>
      <ul>
        <li><a href="#license">License</a></li>
        <li><a href="#contact">Contact</a></li>
      </ul>
    </li>
  </ol>
</details>

<!-- ABOUT THE PROJECT -->
<a id="about-the-project"></a>
# 🧠 About The Project — SJVTDM

<p align="center">
  <a href="https://github.com/nlabrazi/sjvtdm">
    <img src="public/assets/images/screenshot.png" alt="SJVTDM Telegram News Bot Screenshot" width="100%" />
  </a>
</p>

<a id="description"></a>
### ℹ️ Description

**SJVTDM** is a Python 3.15 Telegram news aggregation bot that collects fresh tech and gaming news from RSS feeds and Reddit, generates concise French summaries powered by **Gemini** (local **Trafilatura** article extraction + **Gemini URL Context**), deduplicates entries in **PostgreSQL 18**, and publishes formatted briefs to a personal or private Telegram channel.

- 📰 **Curated Multi-Source Ingestion (`sources/catalog.py`)**: Collects articles from **Polygon**, **gHacks Technology News**, **HackerNoon**, **Les Numeriques**, **Tom's Hardware**, and Reddit (**`/r/technology`**, **`/r/gaming`**).
- ✂️ **French Summaries with Gemini (`utils/gemini_client.py` + `utils/article_fetcher.py`)**: Extracts article text safely with Trafilatura (rejecting private/loopback hosts) or falls back to verified **Gemini URL Context** (`gemini-3.5-flash-lite`) to craft 2–3 sentence French briefs.
- 💬 **Reddit Thread Synthesis**: Follows external Reddit posts to their original publisher articles, and synthesizes Reddit self-posts with up to five substantive public comments.
- 🛟 **Resilient Local Fallback**: Automatically falls back to local extractive summarization (Sumy/NLTK) whenever Gemini is unconfigured, rate-limited, unreachable, or produces a duplicate excerpt.
- 🖼️ **Rich Telegram Delivery (`telegram/notifier.py`)**: Sends the source image (including Open Graph / Twitter image extraction fallback for gHacks) as a Telegram photo with HTML summary and article link, falling back to text-only messages on image rejection and respecting `Retry-After` rate limits.
- 🧹 **Automated Retention Cleanup (`utils/clean_bot_data.py`)**: Purges outdated PostgreSQL records beyond `RETENTION_DAYS` (default `3`) to keep storage lean.

---

<a id="main-features"></a>
## 🚀 Main Features

- 🔁 Fetch news across configured RSS feeds (`sources/rss_fetcher.py`)
- 📥 Aggregate Reddit content via PRAW (`sources/reddit_fetcher.py`)
- 🔗 Follow external Reddit posts to their original publisher articles
- 🧠 Deduplicate already-sent URLs with **PostgreSQL** (`database/db.py`)
- 🛡️ SSRF-hardened local HTML extraction with `trafilatura` (`utils/article_fetcher.py`)
- ✅ Verify Gemini URL Context retrieval before accepting remote URL summaries
- ✍️ Retry generated summaries when they duplicate the source title or preview
- ⚡ Per-run circuit breaker and per-host URL Context skip thresholds for resilience
- 📤 Deliver grouped content to Telegram with rate limiting (`MAX_MESSAGES_PER_MINUTE`)
- 🛟 Fall back to text-only Telegram messages when remote images are rejected
- ⏳ Retry Telegram deliveries automatically when `Retry-After` is returned
- ⏱️ Run on demand locally or on a VPS via scheduled cron (`RUN_MODE=bot` / `RUN_MODE=clean`)
- 📜 Maintain dedicated logs for push runs, cleanup runs, and Telegram sends (`logs/`)

---

<a id="article-pipeline"></a>
### 🧭 Article Pipeline

```text
RSS article ───────────────→ Trafilatura text / verified Gemini URL Context ─┐
Reddit external post ──────→ original publisher URL ─────────────────────────┤
Reddit self-post + comments ─→ Gemini text synthesis ────────────────────────┤
                                                                             ↓
                                                      French brief (2–3 sentences,
                                                     180–480 characters by default)
                                                                             ↓
                                               Telegram photo + summary + article link
```

1. **Content Extraction & Gemini Synthesis**: `utils/article_fetcher.py` verifies the hostname resolves strictly to public IP addresses, downloads HTML up to 2 MB, and extracts the main text via `trafilatura` (up to 12,000 characters). When local extraction succeeds, the article text is sent directly to Gemini (`gemini-3.5-flash-lite`, `GEMINI_THINKING_LEVEL=minimal`); otherwise, Gemini fetches the URL remotely via verified **URL Context**.
2. **Failure Isolation & Local Fallback**: If `GEMINI_API_KEY` is missing, quota is exhausted, the page is inaccessible, or the output copies the feed preview, the bot falls back automatically to local extractive summarization (in the source language). The minimum character length is a quality target and never causes an article to be dropped.
3. **Circuit Breaker & Logging**: Gemini logs report operation, model, elapsed time, and failure category without ever logging API keys or response bodies. Two consecutive timeouts, network errors, or server errors suspend Gemini for the rest of the run; HTTP `401`, `403`, `404`, and `429` suspend it immediately (logging numeric `Retry-After` headers when present). Per-article failures (e.g. unreachable publisher URLs) do not open the global circuit; two consecutive URL Context failures on a single host skip URL Context for that host when a usable RSS excerpt exists.
4. **Images & Telegram Delivery**: For gHacks articles without an RSS image, the bot extracts Open Graph or Twitter image metadata after deduplication and before sending. Image URLs are passed directly to Telegram (link previews disabled) without downloading media to the VPS; rejected images trigger a clean text-only retry.

---

<a id="built-with"></a>
### 🏗️ Built With

* [![Python 3.15][Python.io]][Python-url]
* [![PostgreSQL 18][PostgreSQL.js]][PostgreSQL-url]
* [![Gemini API][Gemini.io]][Gemini-url]
* [![Telegram][Telegram.io]][Telegram-url]

<p align="right">(<a href="#readme-top">back to top</a>)</p>

---

<!-- GETTING STARTED -->
<a id="getting-started"></a>
# ✅ Getting Started

<a id="prerequisites"></a>
### 📋 Prerequisites

- **Python 3.15** (CI is pinned to `3.15.2`)
- **PostgreSQL** (CI validates against **PostgreSQL 18**)
- A Telegram bot token and target chat/channel ID
- Optional: a free **Gemini API key** from Google AI Studio (for French AI summaries) and **Reddit API credentials** (for subreddit ingestion)

<a id="installation"></a>
### 💻 Installation

```bash
# Clone the repository
git clone https://github.com/nlabrazi/sjvtdm.git
cd sjvtdm

# Create a virtual environment and install dependencies
python -m venv venv
source venv/bin/activate  # or .\venv\Scripts\activate on Windows
pip install -r requirements.txt

# Copy the environment template
cp .env.example .env
```

<a id="configuration"></a>
### 🧩 Configuration

Set at least your database connection, Telegram credentials, and Gemini API key in `.env` (see [`.env.example`](.env.example)):

```dotenv
# Required: Telegram delivery
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id

# Required: PostgreSQL (use DATABASE_URL OR PGHOST/PGDATABASE/PGUSER/PGPASSWORD/PGPORT)
DATABASE_URL=postgresql://user:password@localhost:5432/sjvtdm

# Recommended: Gemini French summaries
GEMINI_API_KEY=your_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_THINKING_LEVEL=minimal
GEMINI_TIMEOUT_SECONDS=45
SUMMARY_MIN_CHARACTERS=180
SUMMARY_MAX_CHARACTERS=480

# Optional: Reddit ingestion
REDDIT_CLIENT_ID=
REDDIT_CLIENT_SECRET=
REDDIT_USER_AGENT=

# Optional: Runtime tuning
HTTP_TIMEOUT_SECONDS=10
HTTP_USER_AGENT=sjvtdm/1.0
MAX_MESSAGES_PER_MINUTE=20
MAX_MESSAGES_PER_SOURCE=10
RETENTION_DAYS=3
```

<a id="usage"></a>
### ▶️ Usage

Run locally or via VPS cron jobs using [`start.sh`](start.sh):

```bash
# Fetch, summarize, deduplicate, and push new articles to Telegram
RUN_MODE=bot ./start.sh

# Clean up old database entries beyond RETENTION_DAYS
RUN_MODE=clean ./start.sh
```

<a id="tests"></a>
### 🧪 Tests, Coverage & CI

Install development dependencies ([`requirements-dev.txt`](requirements-dev.txt)) and run the `unittest` suite with branch coverage. Coverage is configured in [`.coveragerc`](.coveragerc) with **`branch = True`** and an enforced **80% minimum coverage threshold (`fail_under = 80`)**:

```bash
pip install -r requirements-dev.txt
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
python -m coverage html
```

Open `htmlcov/index.html` to inspect per-file line and branch coverage. Unit tests under `tests/` cover database logic (`tests/test_db.py`), article fetching & SSRF checks (`tests/test_article_fetcher.py`), Gemini client & fallback policies (`tests/test_gemini_client.py`, `tests/test_summarizer.py`), RSS/Reddit fetchers, Telegram notifications, cleanup, and configuration.

#### PostgreSQL Integration Tests

Integration tests under `tests/integration/test_database.py` require an explicit `TEST_DATABASE_URL` pointing to a **dedicated test database** (they never fall back to `DATABASE_URL`). Each test isolates itself in a unique temporary schema and drops it on teardown:

```bash
TEST_DATABASE_URL=postgresql://test_user:test_password@localhost:5432/sjvtdm_test \
  python -m coverage run -m unittest discover -s tests -v
```

Without `TEST_DATABASE_URL`, PostgreSQL integration tests are skipped while unit tests (including `tests/test_db.py`) still run; an unreachable configured `TEST_DATABASE_URL` fails the suite. External APIs (Gemini, Telegram, Reddit) are mocked in tests.

#### Continuous Integration & Renovate

- **GitHub Actions ([`.github/workflows/tests.yml`](.github/workflows/tests.yml))**: Runs on **Python 3.15.2** with a **PostgreSQL 18** service container, executing the complete unit + PostgreSQL integration suite, enforcing the 80% branch coverage threshold, and uploading `coverage.xml` and `htmlcov/`.
- **Jenkins ([`Jenkinsfile`](Jenkinsfile))**: Uses `nabster-ci` on `python:3.15.2` to run unit tests with coverage enforcement, archive `coverage.xml` / `htmlcov/**`, and send Telegram build status notifications.
- **Renovate ([`renovate.json`](renovate.json))**: Automates dependency updates targeting `staging`.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

---

<!-- CONTRIBUTING -->
<a id="contributing"></a>
# 🙌 Contributing

Contributions are welcome. Keep changes focused, documented, and backed by tests when applicable.

1. 🍴 Fork the repository
2. 🔧 Create a feature branch from `staging` (`git checkout -b feat/my-feature`)
3. 💬 Commit your changes using [Conventional Commits](https://www.conventionalcommits.org/) (`git commit -m "feat: add my feature"`)
4. 🚀 Push to your fork (`git push origin feat/my-feature`)
5. 📬 Open a Pull Request targeting `staging`

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- LICENSE -->
<a id="license"></a>
### 📄 License

Distributed under the **MIT License**. See [`LICENSE`](LICENSE) for full terms.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- CONTACT -->
<a id="contact"></a>
### 📬 Contact

- 💼 [LinkedIn][linkedin-url]
- 🌐 [Portfolio](https://www.nabster.dev/)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- MARKDOWN LINKS & IMAGES -->
[contributors-shield]: https://img.shields.io/github/contributors/nlabrazi/sjvtdm.svg?style=for-the-badge
[contributors-url]: https://github.com/nlabrazi/sjvtdm/graphs/contributors
[forks-shield]: https://img.shields.io/github/forks/nlabrazi/sjvtdm.svg?style=for-the-badge
[forks-url]: https://github.com/nlabrazi/sjvtdm/network/members
[stars-shield]: https://img.shields.io/github/stars/nlabrazi/sjvtdm.svg?style=for-the-badge
[stars-url]: https://github.com/nlabrazi/sjvtdm/stargazers
[issues-shield]: https://img.shields.io/github/issues/nlabrazi/sjvtdm.svg?style=for-the-badge
[issues-url]: https://github.com/nlabrazi/sjvtdm/issues
[license-shield]: https://img.shields.io/badge/license-MIT-green?style=for-the-badge
[license-url]: LICENSE
[linkedin-shield]: https://img.shields.io/badge/-LinkedIn-black.svg?style=for-the-badge&logo=linkedin&colorB=555
[linkedin-url]: https://www.linkedin.com/in/nabil-labrazi/
[Python.io]: https://img.shields.io/badge/Python%203.15-3776AB?style=for-the-badge&logo=python&logoColor=white
[Python-url]: https://www.python.org/
[PostgreSQL.js]: https://img.shields.io/badge/PostgreSQL%2018-316192?style=for-the-badge&logo=postgresql&logoColor=white
[PostgreSQL-url]: https://www.postgresql.org/
[Gemini.io]: https://img.shields.io/badge/Gemini%20API-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white
[Gemini-url]: https://ai.google.dev/
[Telegram.io]: https://img.shields.io/badge/Telegram-26A5E4?style=for-the-badge&logo=telegram&logoColor=white
[Telegram-url]: https://core.telegram.org/bots
