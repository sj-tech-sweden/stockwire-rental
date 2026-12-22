# Contributing

Thank you for helping! Bug reports and ideas are as welcome as code.

## Bugs, ideas and questions

[Open an issue](https://github.com/sj-tech-sweden/stockwire-rental/issues/new/choose). Look first if
someone has already reported the same thing. You can write in English or Swedish.

Report security problems [privately](SECURITY.md).

## Code

For anything bigger than a small fix, open an issue first, so that we can agree on the idea before you
spend time on it.

1. Fork the repository and create a branch, such as `fix/label-margins`.
2. Start the app with demo data. The [README](README.md#development) has the commands, and the
   [Development Guide](docs/DEVELOPMENT_GUIDE.md) the details.
3. Make your change, with a test for it.
4. Run the tests:

   ```bash
   cd backend && ruff check . && pytest
   cd frontend && npm run lint && npm run test:smoke && npm run build
   ```
5. Open a pull request and fill in the template.

[AGENTS.md](AGENTS.md) has the conventions, for people as well as AI assistants. The most important:

- **The stable API must not break.** `docs/API_REFERENCE.md` says which part that is. Ask first.
- **Commit messages** follow [Conventional Commits](https://www.conventionalcommits.org/), such as
  `fix(labels): keep the margins when printing`. They decide the next version number and become the
  release notes.
- **Every text in the app** is in both English and Swedish. If you don't know Swedish, say so in the
  pull request, and we help.
- **Changes work without a network**, and show up for others who have the same page open.
- **Help articles** in the app are updated together with the feature.

An AI assistant may write the code, but you must understand it and have tried it.

## License

Your contribution is published under the [MIT license](LICENSE), like the rest of the project.
