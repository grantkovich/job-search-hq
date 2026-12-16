# Contributing

Bug reports, ideas and fixes are welcome, from job seekers as much as from developers.

## Report a bug or suggest a change

Open a [new issue](https://github.com/grantkovich/job-search-hq/issues/new/choose) and pick **Bug report** or **Feature request**. Remove anything personal first: names, email addresses, employers, resume text, and any token or key.

**Security problems:** never open a public issue for one. Follow [SECURITY.md](SECURITY.md), which reaches the maintainer privately.

## Send a change

For anything bigger than a small fix, open an issue first so we can agree on it. That includes adding a new dependency.

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). Run these before you open a pull request:

```
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]" -r requirements.lock
ruff check src tests
pytest
bandit -q -r src -ll
pip-audit -r requirements.lock
```

`pytest` uses a fake Claude and a fake Google, so it needs no accounts and touches nothing real.

- Add a test for what you change.
- A database change is a new migration in [migrations.py](src/jobhq/migrations.py). Never edit an existing one.
- A dependency version bump updates `pyproject.toml`, `requirements.lock` and `uv.lock` together.
- Never commit real data, tokens or keys, in tests or anywhere else.

## Versions and release notes

Each version gets its own section in [CHANGELOG.md](CHANGELOG.md), and that section is used as the version's release notes. If people who use the app will notice your change, add a line under **Unreleased**.

## License and credit

Contributions are released under the [MIT License](LICENSE), the same as the rest of the project.

Job Search HQ is built by [Grant Kovich](https://www.linkedin.com/in/grantkovich/). It started from Mads Lorentzen's [ai-job-search](https://github.com/ai-job-search-dev/ai-job-search) Claude Code framework (MIT).
