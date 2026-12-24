# Security policy

Please do not report vulnerabilities in a public issue. Use
[**Report a vulnerability**](https://github.com/virgial/personal-ai-assistant-server/security/advisories/new)
instead; only the maintainers can read that. Describe how to reproduce it and
leave out real passwords and personal data.

This is an early preview maintained in spare time. Only the latest version on
`main` gets fixes.

The stack has had a local security pass: secret and dependency scans, and a
penetration test from outside (no login) and from a compromised container. Open
relay is closed, services run with non-superuser per-service database logins,
and no service can read another's data. Web scanners (OWASP ZAP baseline and
Nikto) found only low-severity, app-level header notes; information-leak and
duplicate headers at the proxy were fixed. One known residual: a compromised
internet-facing container shares the internal network with the databases and
can reach their ports, but not log in to another service's database.

Data that can be read without a login counts as a vulnerability, also when an
included service does this by design. Problems inside Stalwart, Bulwark, ZITADEL,
Paperless-ngx, SearXNG or imap-mcp themselves are best reported to that project.
