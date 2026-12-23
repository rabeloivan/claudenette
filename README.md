# Claudenette

A local tester for 42 Piscine and Common Core projects: it checks the norm, forbidden functions, the
files you turn in and how your code behaves, so you find the mistakes before you submit:

- **Calls your code directly:** your C functions are compiled into its own test programs and tried with
  edge cases, NULL pointers, failed allocations and memory leaks. Python code is imported and called.
- **[Explains each failure](#reading-the-result):** what was called, what was expected and what your code
  returned.
- **[Covers the Piscine and the Common Core](#supported-projects):** from C00 to Agent Smith. The projects
  marked *(preview)* are not validated yet.
- **[Installs without sudo](#install):** its dependencies stay in its own folder.

> Unofficial, not affiliated with 42.

Its tests are its own, not the Moulinette's, so passing here does not guarantee passing there. Use it as a
second opinion, not as a replacement for your own tests. Made by a 42 student, for 42 students.

![Claudenette --compact on a get_next_line submission: both parts OK, 125/100](assets/compact-get-next-line.png)

## Table of Contents

- [Install](#install)
- [Usage](#usage)
- [Supported Projects](#supported-projects)
- [Reading the Result](#reading-the-result)
- [Limits](#limits)
- [Update and Uninstall](#update-and-uninstall)
- [Help](#help)
- [Acknowledgments](#acknowledgments)
- [License](#license)

## Install

```bash
git clone https://github.com/rabeloivan/claudenette.git ~/claudenette
python3 ~/claudenette/install.py
```

It needs Python 3.10 or newer, and it is made for Ubuntu 22.04, the system of the campus machines. It also
runs on macOS. The C tools (`cc`, `make`, `ar`, `nm`) must already be installed, as they are on campus.

Then add an alias, so you can type `claudenette` anywhere. Use the line for your shell (`echo $SHELL` shows
which one it is).

zsh:

```bash
echo "alias claudenette='python3 ~/claudenette/main.py'" >> ~/.zshrc && source ~/.zshrc
```

bash:

```bash
echo "alias claudenette='python3 ~/claudenette/main.py'" >> ~/.bashrc && source ~/.bashrc
```

fish:

```bash
echo "alias claudenette='python3 ~/claudenette/main.py'" >> ~/.config/fish/config.fish && source ~/.config/fish/config.fish
```

<details>
<summary><b>What does it install?</b></summary>

Only Python packages, all in `~/claudenette/.deps/`: `rich`, `norminette`, `flake8`, `mypy`,
`python-dotenv` and `PyYAML`, plus the libraries the Python Modules use (`numpy`, `pandas`, `matplotlib`,
`requests` and `pydantic`). Nothing else on your system changes. Norminette is pinned to 3.3.60.

</details>

<details>
<summary><b>Can the options complete with Tab?</b></summary>

Yes: `claudenette --sk` becomes `--skip-`. Add the lines for your shell.

zsh (these lines replace the alias, so keep them after it):

```bash
cat >> ~/.zshrc <<'EOF'
unalias claudenette 2>/dev/null
function claudenette { python3 ~/claudenette/main.py "$@"; }
(( $+functions[compdef] )) || { autoload -Uz compinit && compinit -u; }
compdef _gnu_generic claudenette
EOF
source ~/.zshrc
```

bash:

```bash
echo 'complete -W "--compact --mandatory --bonus --skip-norm --skip-flake8 --skip-mypy --skip-fn --skip-extra --format --version --help" claudenette' >> ~/.bashrc && source ~/.bashrc
```

fish (first delete the alias line from `~/.config/fish/config.fish`):

```bash
echo 'function claudenette; python3 ~/claudenette/main.py $argv; end' >> ~/.config/fish/config.fish
echo 'complete -c claudenette -f -a "--compact --mandatory --bonus --skip-norm --skip-flake8 --skip-mypy --skip-fn --skip-extra --format --version --help"' >> ~/.config/fish/config.fish
```

</details>

## Usage

Run it **from inside the project directory**. The directory's name tells Claudenette which project to grade.

```bash
cd ~/piscine/C01
claudenette                     # every exercise in C01
claudenette ex03                # only ex03
claudenette ex00 ex03           # ex00 and ex03
claudenette ft_swap.c           # the exercise that turns in this file

cd ~/libft
claudenette ft_strchr ft_split  # only these functions
claudenette --compact           # one line per function, no details
```

Arguments are substring filters, so `ex0` matches `ex00` to `ex09`. A filtered run scores only what it ran:
run the whole project to know where you stand.

| Option | What it does |
| --- | --- |
| `--compact` | Show the summary table only, without the details of each case |
| `--mandatory` | Grade only the mandatory part (projects with a bonus) |
| `--bonus` | Grade only the bonus part; the status is then `UNKNOWN`, since the mandatory part is not graded |
| `--skip-norm` | Do not run norminette (C projects) |
| `--skip-flake8` | Do not run flake8 (Python projects) |
| `--skip-mypy` | Do not run mypy (Python projects that use it) |
| `--skip-fn` | Do not check for forbidden functions |
| `--skip-extra` | Do not check for files the subject does not ask you to turn in |
| `--format json` | Print one JSON document (each exercise's status, the score, the status) instead of the report |
| `--version` | Print the Claudenette version and exit |
| `--help` | Show the options and exit |

A `--skip-` option marks the exercises it affects `SKIPPED` and the status `UNKNOWN`, never `PASSED`. An
option that does not apply to the project, such as `--skip-mypy` on C00 or `--bonus` on a project without a
bonus, stops the run with a message.

<details>
<summary><b>It says the current directory is not a supported project.</b></summary>

You ran it from the wrong place. `cd` into the project directory itself (for example `~/piscine/C01`, not
`~/piscine`), and check that its name matches [the tables below](#supported-projects).

</details>

<details>
<summary><b>It says a tool is missing.</b></summary>

Install the tool, or filter to exercises that do not use it. Claudenette refuses to grade without a tool it
needs, rather than pass you without checking (C10 ex03, for example, needs `hexdump`).

</details>

## Supported Projects

The number after each name is the version of the subject. Directory names are case-insensitive, and
`C00` to `C13` also accept a hyphen or an underscore (`c-00`, `c_00`).

<details>
<summary><b>Piscine</b></summary>

| Project | Run from | Good to know |
| --- | --- | --- |
| C00 (8) | `C00` | |
| C01 (6) | `C01` | |
| C02 (6) | `C02` | |
| C03 (5) | `C03` | |
| C04 (5) | `C04` | |
| C05 (7) | `C05` | |
| C06 (8) | `C06` | |
| C07 (6) | `C07` | |
| C08 (14) | `C08` | |
| C09 (5.0) | `C09` | |
| C10 (7.1) | `C10` | |
| C11 (8.0) | `C11` | |
| C12 (9.1) | `C12` | |
| C13 (6.0) | `C13` | |
| rush00 (8.0) | `rush00` | Grades all five variants and scores 0 or 100–125 |
| rush01 (8.0) | `rush01` | The bonus is the 5×5, 7×7 and 9×9 maps |
| rush02 (11.0) | `rush02` | The bonus is another-language dictionary and `-` reading standard input |
| bsq (9.2) | `bsq` | |
| shell00 (5.1) | `shell00` | |
| shell01 (8.1) | `shell01` | |

</details>

<details>
<summary><b>Piscine Reloaded</b></summary>

| Project | Run from | Good to know |
| --- | --- | --- |
| Piscine Reloaded (2.2) | `piscine_reloaded` or `piscine-reloaded` | Do not turn in `ft_putchar`: Claudenette supplies its own |

</details>

<details>
<summary><b>Milestone 0</b></summary>

| Project | Run from | Good to know |
| --- | --- | --- |
| libft (19.3) | `libft` (the subject names no folder: clone your repository as `libft`) | 43 mandatory functions, list functions included; no bonus |

</details>

<details>
<summary><b>Milestone 1</b></summary>

| Project | Run from | Good to know |
| --- | --- | --- |
| ft_printf (12.1) | `ft_printf` | A `bonus` rule enables two bonus groups. Output is compared against Linux/glibc, even on macOS |
| get_next_line (14.3) | `get_next_line` | `BUFFER_SIZE` from 1 to 10000000; the bonus covers several file descriptors. Last, one line is read and the file closed: memory still allocated then (valgrind's "still reachable") makes the result `UNKNOWN`, never `KO` |
| push_swap (1.2) *(preview)* | `push_swap` | Every strategy flag and `--bench` are checked; 3 values in at most 5 operations and 5 values in at most 15; adaptive under 2000 operations for 100 values and 12000 for 500. A `bonus` rule enables the checker |

</details>

<details>
<summary><b>Milestone 2</b></summary>

| Project | Run from | Good to know |
| --- | --- | --- |
| Born2beroot (5.2) *(preview)* | `born2beroot` | Two modes. In your repository, `signature.txt` is compared with your VM's disk (VirtualBox or UTM). Inside the VM, run with `sudo` from a folder named `born2beroot`: the whole setup is checked, from SSH and the firewall to the password policy, sudo and `monitoring.sh`. Starting the VM changes its signature, so test on a copy |
| A-Maze-ing (2.3) *(preview)* | `a-maze-ing`, `a_maze_ing` or `amazeing` | The output file is checked cell by cell: walls, border, "42", perfect maze or playable board, shortest path. Reproducibility uses the seed key of your default configuration file (any key with "seed" in its name), else `SEED`; the display runs headless |
| Python Module 00: Growing Code (3.0) *(preview)* | `python-module-00`, `python_module_00` or `Python00` | flake8 replaces norminette; ex7 also runs mypy |
| Python Module 01: Code Cultivation (3.2) *(preview)* | `python-module-01`, `python_module_01` or `Python01` | |
| Python Module 02: Garden Guardian (3.0) *(preview)* | `python-module-02`, `python_module_02` or `Python02` | |
| Python Module 03: Data Quest (3.1) *(preview)* | `python-module-03`, `python_module_03` or `Python03` | |
| Python Module 04: Data Archivist (3.0) *(preview)* | `python-module-04`, `python_module_04` or `Python04` | |
| Python Module 05: Code Nexus (3.1) *(preview)* | `python-module-05`, `python_module_05` or `Python05` | |
| Python Module 05-bis: The Codex (1.0) *(preview)* | `python-module-05-bis`, `python_module_05_bis` or `Python05bis` | `.env` loading uses python-dotenv, installed with Claudenette |
| Python Module 06: The Codex (2.0) *(preview)* | `python-module-06`, `python_module_06` or `Python06` | |
| Python Module 06-bis: Code Nexus (1.0) *(preview)* | `python-module-06-bis`, `python_module_06_bis` or `Python06bis` | |
| Python Module 07: DataDeck (3.0) *(preview)* | `python-module-07`, `python_module_07` or `Python07` | |
| Python Module 08: The Matrix (3.2) *(preview)* | `python-module-08`, `python_module_08` or `Python08` | |
| Python Module 09: Cosmic Data (3.0) *(preview)* | `python-module-09`, `python_module_09` or `Python09` | Pydantic models; the libraries the subject uses come with the installer |
| Python Module 10: Functional Programming (3.2) *(preview)* | `python-module-10`, `python_module_10` or `Python10` | |

</details>

<details>
<summary><b>Milestone 3</b></summary>

| Project | Run from | Good to know |
| --- | --- | --- |
| codexion (1.5) *(preview)* | `codexion` | The log is replayed against the rules: neighbours never share a dongle, cooldown, burnout logged within 10 ms, edf liveness. Also leaks and data races (ThreadSanitizer) |
| fly-in (3.1) *(preview)* | `fly-in` or `fly_in` | Every turn is replayed: zone and link capacities, restricted and blocked zones. At most 1.25 × the optimum on the 9 maps; the bonus is the optimum. Needs the subject's map files, anywhere in your repository or in `~/claudenette/tests/fly_in/maps` |
| call-me-maybe (1.7) *(preview)* | `call-me-maybe` or `call_me_maybe` | The static checks (structure, forbidden packages, lint) always run. The program run needs `uv`, and your project run once with internet (`uv sync`, then your program) so its packages and Qwen/Qwen3-0.6B are cached; otherwise it is UNKNOWN. The 5-minute limit is measured on your machine |

</details>

<details>
<summary><b>Milestone 4</b></summary>

| Project | Run from | Good to know |
| --- | --- | --- |
| NetPractice (6.3) *(preview)* | `netpractice`, `net_practice` or `net-practice` | Each `levelN.json` is checked on the board the interface builds for your login (README first line, else `$USER`) with the interface's own goals. Needs the subject's `net_practice.1.10.tgz` in `~/claudenette/tests/netpractice/levels` |
| RAG against the machine (2.0) *(preview)* | `rag-against-the-machine`, `rag_against_the_machine` or `rag` | flake8, mypy, the subject's pydantic models, Fire and tqdm; then your pipeline runs in a scratch copy: index within 5 minutes, both public datasets searched (recall@5 at least 0.80 docs and 0.50 code), evaluate, single search, degenerate inputs, and answers. Needs `uv`, your project run once with internet so its packages (and Qwen/Qwen3-0.6B, for the answers) are cached, and the subject's `vllm-0.10.1.zip` and `datasets_public.zip` in `~/claudenette/tests/rag/data` |
| Pac-Man (1.5) *(preview)* | `pac-man`, `pac_man` or `pacman` | flake8, mypy, docstrings, Makefile, the assigned maze package (not your own generator), a packaging script or spec and a project-management directory; then `pac-man.py` is started (never played) with your `.venv` or `venv`, else `python3`: command-line errors end with a clear message, faulty configurations keep the game running and print a message. An MLX game runs only on Linux; on Linux without a display, any library other than pygame needs `xvfb-run` |

</details>

<details>
<summary><b>Milestone 5</b></summary>

| Project | Run from | Good to know |
| --- | --- | --- |
| Inception *(preview)* | `inception` | Read from its files, never started: the Makefile, `docker-compose.yml` (services, own images, restart, network, nginx alone on 443, named volumes in `/home/<login>/data`, `.env`), every Dockerfile (penultimate stable Debian or Alpine, no password, no `tail -f` or endless loop, TLSv1.2/1.3), `USER_DOC.md` and `DEV_DOC.md`, and no credentials tracked by git |
| treenity *(preview)* | `treenity`, `tree_nity` or `tree-nity` | Your git history against the subject's gitinette rules; then `make`, `make test`, `re` and `clean` in a scratch copy (C++17 or Go); then `./server` and `./client` driven through the exact commands, stdout and exit codes (an example session, errors and their precedence, offsets, raw mode, ordering, two servers, SIGTERM with no IPC resource left); then the attached fish and aquarium. Not checked: the hand-written client hashmap, the thread or goroutine per topic and the prefix structure. The last part needs Linux and the subject's `tree-nity-attachments.tar.gz` in `~/claudenette/tests/treenity/data` |
| The Answer Protocol (1.4) *(preview)* | `tap`, `the-answer-protocol` or `the_answer_protocol` | The server is started with your `make run-server` and driven over TCP with RFC 42TAP: the world is walked with LOOK and MOVE, then commands, events between clients, framing and disconnects. Needs `make` and your language's toolchain |
| Agent Smith (1.1) *(preview)* | `agent-smith`, `agent_smith` or `agentsmith` | Your `pyproject.toml`, the subject's models and the forbidden libraries are read; then your MCP tool servers are driven over stdio, your sandbox is probed (imports, paths, network, builtins, timeout, memory) and your MBPP agent runs against a local scripted model. Not checked: real LLM providers and the SWE-bench Docker images. Needs `uv`, `git` and your project run once with internet (`uv sync`) so its packages are cached; the memory limit is checked only on Linux |

</details>

Where a subject asks for a README.md (libft and every project after it), Claudenette
only adds a note about it; the README never changes the result.

**Preview modules** are marked *(preview)*. They have not been validated at all: they
were written from our own reading of the subject, by someone who has not reached that
project yet, and never checked against a real, graded submission. They may be wrong,
sometimes badly, and a KO there may be our mistake. If a result looks wrong,
[open an issue](https://github.com/rabeloivan/claudenette/issues/new?template=bug_report.yml)
with the case number and your reasoning, and we will check it and fix the module.

<details>
<summary><b>Where are the subjects?</b></summary>

The PDFs are 42's material and are not included. Get them from the intranet.

</details>

## Reading the Result

Without `--compact`, every case is shown. When one fails, you see the call, what was expected and what your
code did. Here, `ft_swap` loses the first value:

```text
 ✖ [1] a=13, b=23
       Call:     ft_swap(a=13, b=23)
       Expected: '23 13'
       Got:      '23 23'
       Reason:   set a and b
```

Each exercise ends with a status:

| Status | Meaning |
| --- | --- |
| `OK` | Everything passed |
| `KO` | Your code compiled but behaved incorrectly |
| `NORM ERR` | Norminette error |
| `FLAKE8 ERR` | flake8 error (Python modules) |
| `FORBIDDEN FN` | You called a function the subject does not allow |
| `MYPY ERR` | mypy found a type error the subject does not ask you to keep (Python modules) |
| `EXTRA FILES` | Files the subject does not ask you to turn in |
| `ABSENT` | A file you must turn in is missing |
| `SKIPPED` | Passed what ran, but you skipped a check with a `--skip-` option |
| `UNKNOWN` | A required check could not run reliably here (no score is given), or a check found something the subject does not rule on (shown as `?`, the score is given) |
| `CRASH` | Claudenette itself failed. That is our bug, not necessarily yours |

When several apply, the most severe wins: `EXTRA FILES` > `NORM ERR` / `FLAKE8 ERR` >
`FORBIDDEN FN` > `MYPY ERR` > `CRASH` > `UNKNOWN` > `KO` > `SKIPPED` > `OK`.

**The score stops at the first failure.** Exercises count in order, and the first
one that is not `OK` (or `SKIPPED`) ends the count. If `ex00` fails, the score is 0
no matter how many later exercises pass, so fix them in order. `PASSED` starts at 50.

**Bonus.** A bonus is graded only when the mandatory part is 100%. If the mandatory
part is `UNKNOWN`, the bonus is `UNKNOWN` too. A complete bonus
gives 125/100; one of ft_printf's two bonus groups alone gives 112/100.
With a `--skip-` option the bonus is still graded, but it adds no points
and the status is `UNKNOWN`.

**Exit code.** `0` for `PASSED`, `1` for `FAILED`, `2` when there is no verdict.
So `claudenette && git push` pushes only when you pass.

<details>
<summary><b>Everything is <code>EXTRA FILES</code>.</b></summary>

The directory may contain only the files you turn in, plus `.git`; in the Piscine and
the Python Modules this includes the repository root, next to your `exNN/` folders.
Object files, `libft.a`, executables, output captures and logs all count, and so does
`.gitignore` unless the subject asks for one. Run `make fclean` and move
other files out. Claudenette builds in a scratch copy, so it never adds files itself.

</details>

<details>
<summary><b>I got KO for passing NULL, but the subject never mentions NULL.</b></summary>

For functions you design yourself, Claudenette requires that NULL does not crash.
This is Claudenette's own rule, not 42's. Functions that reproduce a libc function,
like `ft_strlen` in Libft, are not tested with NULL.

</details>

<details>
<summary><b>The Moulinette gave me 100, but Claudenette says KO.</b></summary>

That is possible. Claudenette's tests are not the Moulinette's: it checks cases
such as `malloc` failures, write errors and memory leaks that the Moulinette may
not test. The case description tells you exactly what failed; it is usually worth
fixing.

</details>

<details>
<summary><b>My bonus was not tested.</b></summary>

The mandatory part is not 100% yet. Fix it first, then the bonus runs.

</details>

## Limits

- **Not the Moulinette:** its tests are different, so either one can find a mistake the other misses.
- **Preview modules:** they were never checked against a real submission, so a KO there may be Claudenette's
  mistake.
- **Uneven review:** every exercise of every supported project is tested, on Ubuntu and macOS. Libft,
  ft_printf, get_next_line and C00–C13 had the most review; bsq, the rushes and the shell modules had less, so
  a gap is likelier there.
- **Not everything is checked:** some projects have parts it does not check or run. They are listed in
  "Good to know", in [the tables](#supported-projects).

## Update and Uninstall

Update:

```bash
cd ~/claudenette && git pull && python3 install.py
```

Uninstall: delete `~/claudenette` and remove the `claudenette` lines you added to your shell's config file
(`~/.zshrc`, `~/.bashrc` or `~/.config/fish/config.fish`).

## Help

Found a bug? [Open an issue](https://github.com/rabeloivan/claudenette/issues/new).

## Acknowledgments

Test inputs and ideas were adapted from the
[Francinette](https://github.com/xicodomingues/francinette) ecosystem: Alelievr,
Fsoares, Tripouille, War Machine and its C Piscine suites, with credit to Francisco /
fsoares-, alelievr, Tripouille, cacharle, jtoty, badam and their contributors.
Claudenette uses its own harnesses and interface.

The report style, with its banner, per-exercise results and a score that stops at the
first failure, follows [mini-moulinette](https://github.com/k11q/mini-moulinette) by
Khairul Haaziq (k11q), MIT license. No mini-moulinette code is included.

For the Python modules, [Germinette](https://github.com/ExceptedPrism3/germinette) by
42 Heilbronn students (MIT license) was a second reading of the subjects we compared
ours against. No Germinette code is included.

For codexion, the [Codexion Visualizer](https://codexion-visualizer.sacha-dev.me/), a
student-made log checker and simulator, was a cross-check: its simulator agrees with
every simulation Claudenette expects to complete or to burn out. No visualizer code is
included.

## License

MIT. See [LICENSE](LICENSE).
