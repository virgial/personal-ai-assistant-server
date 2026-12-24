# Contributing

Thanks for helping. Bug reports, documentation fixes and test results from real
servers are all welcome. For larger changes, please open an issue first.

## Try your change

```bash
npm run check                 # configuration and syntax
npm test                      # unit tests of the manage app, in Docker
./scripts/setup.sh --local    # the whole stack on your own computer
docker compose up -d --build
./scripts/check_access.sh     # after the wizard and the mail server setup
```

You need Docker, Node.js (only as a script runner, there is nothing to install)
and Python 3.

## Rules

- **Everything requires a login.** Read this part of [CLAUDE.md](CLAUDE.md) before
  you add a service or address, and add it to `scripts/check_access.sh`.
- Add new settings to `.env.example`, with comments on their own line.
- Never commit `.env`, certificates or real domain data.
- Update the documentation together with the behaviour.

[CLAUDE.md](CLAUDE.md) also describes the architecture, for people as well as AI
tools. By contributing you agree that your work is released under the
[MIT license](LICENSE).
