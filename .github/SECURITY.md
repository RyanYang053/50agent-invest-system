# Security

Report vulnerabilities through the repository's **Security** tab (Report a vulnerability). If that is not available, open an issue that only asks for a private contact. Include the affected version, the impact and a minimal reproduction with made-up data.

Never post credentials, account identifiers or financial statements.

What Atlas is meant to guarantee, so that a break in any of these is a vulnerability:

- Nothing in this repository can place a live order.
- The desk contacts only the hosts listed in `src/atlas_pro/desk/sources.py` and the model provider you choose. A provider's key is sent only to that provider.
- `atlas web` answers only requests from the same computer and rejects requests started by other web sites.
- Reports load nothing from the network and run only the bundled script.
- Text from filings and models is escaped, and is never executed or treated as instructions.
