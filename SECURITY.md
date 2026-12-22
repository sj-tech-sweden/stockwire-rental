# Security

## Report a security problem

**Please don't open an issue for it.** Issues are public.

[Report it privately on GitHub](https://github.com/sj-tech-sweden/stockwire-rental/security/advisories/new)
instead. Only the maintainers can read the report. You need a GitHub account.

Tell us, as far as you know:

- what someone could do, and what they need for it, such as an account with a certain role
- how to reproduce it
- which version you use (`git describe --tags --always`)

Don't include real customer data or passwords. Test on your own install, never on someone else's.

This is a small project, so an answer can take some days. We keep you informed in the report, and
credit you when the fix is released, unless you don't want that.

## Supported versions

Only the latest [release](https://github.com/sj-tech-sweden/stockwire-rental/releases) gets security
fixes. See [Upgrading](docs/UPGRADING.md).

## Keep your install safe

- Read [Before you open it to the internet](docs/INSTALL.md#before-you-open-it-to-the-internet).
- Use [HTTPS](docs/HTTPS.md).
- Give each person their own account, with the lowest role that is enough for their work.
- Keep `infra/env/.env` and your [backups](docs/BACKUP.md) private.
