# aoc-bot

Solve Advent of Code puzzles locally with [OpenCode](https://opencode.ai/). The default command checks the signed-in AoC account and solves its first released day that is not complete yet. It fetches the puzzle, asks OpenCode to write the solution and example fixtures, then runs the examples and submits the answers from Python. Solution files stay local by default in the Git-ignored `solutions/` directory.

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/), and OpenCode 2.x.

## First-time setup

1. Install OpenCode and start it in this repository:

   ```bash
   opencode
   ```

2. OpenCode's included free models are available without connecting an account. If you want a model from another provider, connect that provider in OpenCode with `/connect` first. See [OpenCode providers](https://opencode.ai/docs/providers).

3. Follow [the session-cookie guide](#get-your-advent-of-code-session-cookie) below.

4. Install the project dependencies:

   ```bash
   uv sync
   ```

## Get your Advent of Code session cookie

The bot uses the `session` cookie from your Advent of Code browser login to read your account progress, fetch your personalized input, and submit answers.

1. Sign in to [adventofcode.com](https://adventofcode.com) in your browser.
2. Open the browser developer tools. Usually press **F12** or **Ctrl+Shift+I**.
3. Find the site's cookies:
   - **Chrome or Edge:** open **Application** → **Storage** → **Cookies** → `https://adventofcode.com`.
   - **Firefox:** open **Storage** → **Cookies** → `https://adventofcode.com`.
4. Find the row named `session`. Copy the **Value** field only. Do not include the text `session=`.
5. In the project folder, open `.env` in a text editor and add this line, replacing the placeholder with the copied value:

   ```dotenv
   AOC_SESSION=PASTE_THE_VALUE_HERE
   ```

6. Save the file. On Linux or macOS, restrict it to your user:

   ```bash
   chmod 600 .env
   ```

`.env` is ignored by Git. Treat the cookie like a password: don't paste it into chat, screenshots, issues, or commits. If the bot says the session is invalid, sign in to Advent of Code again, copy the current `session` value, and replace the old value in `.env`.

## Daily use

Run:

```bash
uv run aoc
```

The first run lists the models available in OpenCode and asks you to choose one. This includes free models and any models from providers you connected. The choice is saved in the ignored `.aoc/config.json` file and reused on later runs. To choose another model, run:

```bash
uv run aoc model
```

The solver checks the AoC calendar for the selected year and picks the earliest released day without both stars. For example, on day 4, if day 1 is complete and day 2 is not, it starts day 2. It also resumes a day where Part 1 is complete but Part 2 is still pending.

To solve every incomplete day in the year in one run:

```bash
uv run aoc batch
```

For a past year, this goes through the whole event and skips days that already have both stars on your account. For the current year, it stops at the latest puzzle released so far. You can also choose a year or day range:

```bash
uv run aoc batch --year 2024
uv run aoc batch --year 2024 --start 10 --end 25
```

Batch runs use the saved OpenCode model. For each puzzle, the bot starts one session and resumes it with the next part or the latest validation error. On the event finale, the bot claims the last star directly after Part 1.

### OpenCode limits and usage

- The bot allows six OpenCode turns per day by default. Override the limit with `AOC_SOLVE_ATTEMPTS`. The `aoc` agent in `opencode.json` allows 60 model steps per turn. Change `agents.aoc.steps` to adjust that limit.
- Set `AOC_OPENCODE_FALLBACK_MODEL` to an available `provider/model#variant` to use it after two failed turns on the same part. Use `AOC_OPENCODE_FALLBACK_AFTER` to change that threshold. Each new part starts with the regular model.
- The latest run for each day writes wall-clock time, the model per turn, and OpenCode's reported steps, tokens, cache usage, and cost to `.aoc/YEAR/DAY/opencode-usage.json`. Usage is `null` when the session has no exportable usage data. Use `opencode stats --project . --days 30 --models --tools --cost` for project totals.

To solve a different year, set `AOC_YEAR`:

```bash
AOC_YEAR=2024 uv run aoc
```

To target one specific day instead of choosing from account progress:

```bash
AOC_YEAR=2025 AOC_DAY=3 uv run aoc
```

## Commands

| Command | Purpose |
|---|---|
| `uv run aoc` | Solve the next incomplete released day for the current year |
| `uv run aoc solve-day` | Same as the default command |
| `uv run aoc batch` | Solve all incomplete released days in the current year |
| `uv run aoc model` | Choose and save an OpenCode model |
| `uv run aoc batch --year 2021 --start 1 --end 25` | Solve a selected range sequentially |
| `uv run aoc prepare` | Fetch the puzzle into `.aoc/YEAR/DAY/` |
| `uv run aoc puzzle 1` | Print the fetched Part 1 puzzle |
| `uv run aoc check-examples 1` | Run the local solution on the Part 1 examples |
| `uv run aoc submit 1` | Check the examples, then run the solution on the puzzle input and submit its answer |

Use `uv run aoc --help` for the full command list. Set `AOC_DRY_RUN=true` to solve and check only Part 1's example without submitting or pushing. Set `OPENCODE_MODEL` to temporarily override the saved model.

## Solution files

Solutions are written to `solutions/YEAR/DAY/part1.py` and `part2.py`. Each file must define:

```python
def solve(data: str) -> str:
    ...
```

The agent records the example inputs and expected answers in `.aoc/YEAR/DAY/examples-part1.json` and `examples-part2.json`. When writing a solution by hand, save its examples in the same format:

```json
[{"input": "1\n2\n", "expected": "3"}]
```

Add an optional `options` object to pass keyword arguments to `solve` for an example. Run `uv run aoc check-examples 1` to verify Part 1 locally. The event finale's last star requires no Part 2 solution file.

Run the bot's test suite with `uv run python -m unittest discover -s tests`.

## Monitoring and recovery

| Command | Behavior |
|---|---|
| `uv run aoc doctor` | Check local configuration without contacting the site or printing credentials |
| `uv run aoc status --year 2025` | Read the account calendar once. Add `--offline` for the last local calendar and puzzle snapshots |
| `uv run aoc history --limit 10` | Show recent runs, including interruptions and dry runs |
| `uv run aoc stats --year 2025` | Group time and reported usage by model or combination of models |
| `uv run aoc resume` | Retry the most recent interrupted or failed solve in the current dry-run mode |
| `uv run aoc batch --year 2024 --continue-on-error` | Complete the requested range, list failed days and exit nonzero if any failed |
| `uv run aoc test --all` | Check every local solution against its saved examples, offline |
| `uv run aoc test --year 2025 --day 3 --part 1` | Check a specific solution offline |
| `uv run aoc watch` | Wait locally for the next puzzle at midnight in New York, then prepare it once |
| `uv run aoc watch --solve` | Also solve and submit on release. Set `AOC_DRY_RUN=true` to suppress submissions |

Run these commands from the project root. The live turn timer appears in interactive terminals. Offline snapshots can lag behind submissions. Missing examples appear as unverified and give a nonzero exit code. The watcher stays in the foreground and waits until the next event if the current one has ended.

The bot stores runs, session IDs, per-turn timing, usage, submission feedback and hashes of inputs and answers in `.aoc/history.sqlite3`. Keep this folder private. Older usage JSON files appear as legacy records when a day has no SQLite history. The bot blocks repeat submissions of rejected answers for the same input and part across restarts.

A normal solve automatically continues an interrupted session for the same puzzle, input and dry-run mode. Use `AOC_YEAR` and `AOC_DAY` to narrow the search for `resume`. It checks current progress online and reuses the OpenCode session if available. Resuming keeps the original budget and never pushes. Increase exhausted limits before resuming.

### Limits and model selection

Set these variables in the shell. Only `AOC_SESSION` is loaded from the local `.env`.

| Setting | Meaning |
|---|---|
| `AOC_MAX_SECONDS` | Optional elapsed time budget per solve. Caps the remaining agent timeout. Validation and network operations may extend past the deadline |
| `AOC_MAX_TOKENS` | Optional total reported input, output and reasoning tokens, excluding cache |
| `AOC_MAX_COST` | Optional reported cost in USD |
| `AGENT_TIMEOUT_SECONDS` | Per-turn timeout, default 1800 |
| `AOC_SOLVER_TIMEOUT_SECONDS` | Per-example or puzzle input timeout, default 60 |
| `AOC_SOLVER_MEMORY_MB` | Address space limit on supported POSIX hosts, default 1024 MiB |

Token and cost limits are checked between turns. A single turn may exceed them. If the required usage report is unavailable, the bot stops before another turn. Costs depend on provider reporting and may differ from billing. A configured fallback can take over immediately after a timeout or repeated rejected answer. Otherwise the failure threshold applies.

## Model benchmarks

Benchmark trials require Linux and Bubblewrap. Each trial runs a standalone OpenCode server in a temporary profile with the selected provider login and no previous sessions. The advisor is allowed. The agent can write a fresh solution in its temporary workspace. The repository, saved solutions and original examples are kept outside that workspace. Network access remains available for model calls. The benchmark instructs the agent to avoid external solutions. A missing sandbox stops the trial.

Replace both IDs with models available in OpenCode. Each model gets one new turn per selected day in a temporary directory. This uses provider quota and can incur charges. Solve budgets apply to solve sessions only. The agent timeout still applies to each trial.

```bash
uv run aoc benchmark --year 2025 --days 1 2 3 --part 1 --models provider/fast provider/strong
```

Prepare the puzzles and save their examples first. The benchmark tests each candidate against the same existing examples, ignores examples generated during the trial, and never submits answers. Add `--verify-input` to compare the candidate's result with your existing local solution on the same private input. This assumes your reference solution is correct. The input is supplied only to the solver. Reports are written under `.aoc/benchmarks/`.

Use `--select-best` to save the model with the most passing days, breaking ties by total agent time. If no trial passes the saved preference stays unchanged. `OPENCODE_MODEL` still overrides the preference.

## Isolation and publishing

The bot runs each generated solution in a fresh Python subprocess with a minimal environment. On Linux, install Bubblewrap and set `AOC_SOLVER_SANDBOX=required` to require filesystem and network isolation. The default `auto` uses Bubblewrap when installed and warns if unavailable. If the kernel blocks Bubblewrap, execution fails. Explicit `process` mode provides process limits with host filesystem and network access. Use it only for trusted code. The separate OpenCode agent retains host filesystem access. It receives an allowlist of environment variables, so configure provider credentials through OpenCode's `/connect`.

Publishing is opt-in via `solve-day --push`, `batch --push` or `aoc push --year YEAR --day DAY`. Check that the destination is appropriate for your solutions. Only the selected day's `part1.py` and `part2.py` are force-added and committed. Publishing requires a clean staging area and a branch synchronized with origin. Once committed, those files remain tracked by Git.

## Development checks

```bash
uv sync --locked
uv run ruff check src tests
uv run mypy src
uv run python -m unittest discover -s tests
```

CI runs these checks on Python 3.12 and 3.14 using process mode. Run the suite locally on Linux with Bubblewrap to exercise the filesystem isolation test.
