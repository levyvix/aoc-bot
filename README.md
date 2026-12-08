# aoc-bot

Solve Advent of Code puzzles locally with [OpenCode](https://opencode.ai/). The default command checks the signed-in AoC account and solves its first released day that is not complete yet. It fetches the puzzle, asks OpenCode to write the solution and example fixtures, then runs the examples and submits the answers from Python. Solution files stay local in the Git-ignored `solutions/` directory.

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

The solver checks the AoC calendar for the selected year and picks the earliest released day without both stars. For example, on day 4, if days 1 is complete and day 2 is not, it starts day 2. It also resumes a day where Part 1 is complete but Part 2 is still pending.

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

- The bot allows six OpenCode turns per day by default. Override the limit with `AOC_SOLVE_ATTEMPTS`. The `aoc` agent in `opencode.json` allows 20 model steps per turn. Change `agents.aoc.steps` to adjust that limit.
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
