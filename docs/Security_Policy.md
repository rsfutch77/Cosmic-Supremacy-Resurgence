# Security policy

How the project protects the data in `docs/Data_Record.md` (Privacy_Checklist ICO-S-1 to ICO-S-4). The detailed assessment is the Security checklist, kept private because it maps the attack surface.

Reviewed at each release, with the checklists (REL-5), and when the data held changes. Approved by the operator: Robert, 8 December 2026.

## Who is responsible

The operator: one person, who holds the project's administrator credentials, runs the referee and decides each incident (ICO-S-3). There is no one else with access. If that changes, each person's access and duties are written here first.

## What is protected, and how

- **Players' data online.** Firestore and Storage deny players any direct read or write; only the public galaxy listing is readable (`server/beta_firestore.rules`, `server/beta_storage.rules`). Players reach their data only through the relay, which checks each request's sign-in and serves a player only their own seat, orders, notes and views.
- **Credentials and secrets.** Administrator credentials stay on the operator's machines. Secrets never go in the repository: the Google sign-in client secret, the analytics API secret and the code-signing settings are kept outside it.
- **The launcher.** Every release is signed with one identity (Release_Checklist SS-5); the updater installs an update only when the programs in it carry that signature (`updater.signature_problem`), and caps what it downloads.
- **Recovery.** Backups as `docs/Data_Record.md`, Copies; restoring as `docs/Runbook.md`.
- **Spending.** Budget alerts and an automatic stop on the project's billing (Operations_Checklist FB-KYPP).

## Incidents

Handled as `docs/Runbook.md`, Incidents: severity, who is told and when, and a written review afterwards. A breach of personal data is a severity 1 incident. Whether a regulator or the players affected must be told, and how fast, depends on the law that applies (PRIV-6): unverified, for counsel.

## Processors (ICO-S-4)

Google, through Firebase and Google Cloud, stores and processes everything held online. Its data processing terms for Google Cloud cover them; that they are accepted for project `cs-resurgence` is unverified: check the project's privacy and security settings in the console.

Google Analytics receives the site's visit data and the relay's turn events, under Google's terms for Analytics.
