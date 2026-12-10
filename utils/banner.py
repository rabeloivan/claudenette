"""The CLAUDENETTE banner printed at the top of every run, with the version."""
from rich.text import Text

from utils import __version__
from utils.ui import BANNER_WIDTH, console


# The approved banner, byte for byte: its trailing spaces and its width.
CLAUDENETTE_ART = r"""
 ▄████▄   ██▓    ▄▄▄       █    ██ ▓█████▄ ▓█████  ███▄    █ ▓█████▄▄▄█████▓▄▄▄█████▓▓█████ 
▒██▀ ▀█  ▓██▒   ▒████▄     ██  ▓██▒▒██▀ ██▌▓█   ▀  ██ ▀█   █ ▓█   ▀▓  ██▒ ▓▒▓  ██▒ ▓▒▓█   ▀ 
▒▓█    ▄ ▒██░   ▒██  ▀█▄  ▓██  ▒██░░██   █▌▒███   ▓██  ▀█ ██▒▒███  ▒ ▓██░ ▒░▒ ▓██░ ▒░▒███   
▒▓▓▄ ▄██▒▒██░   ░██▄▄▄▄██ ▓▓█  ░██░░▓█▄   ▌▒▓█  ▄ ▓██▒  ▐▌██▒▒▓█  ▄░ ▓██▓ ░ ░ ▓██▓ ░ ▒▓█  ▄ 
▒ ▓███▀ ░░██████▒▓█   ▓██▒▒▒█████▓ ░▒████▓ ░▒████▒▒██░   ▓██░░▒████▒ ▒██▒ ░   ▒██▒ ░ ░▒████▒
░ ░▒ ▒  ░░ ▒░▓  ░▒▒   ▓▒█░░▒▓▒ ▒ ▒  ▒▒▓  ▒ ░░ ▒░ ░░ ▒░   ▒ ▒ ░░ ▒░ ░ ▒ ░░     ▒ ░░   ░░ ▒░ ░
  ░  ▒   ░ ░ ▒  ░ ▒   ▒▒ ░░░▒░ ░ ░  ░ ▒  ▒  ░ ░  ░░ ░░   ░ ▒░ ░ ░  ░   ░        ░     ░ ░  ░
░          ░ ░    ░   ▒    ░░░ ░ ░  ░ ░  ░    ░      ░   ░ ░    ░    ░        ░         ░   
░ ░          ░  ░     ░  ░   ░        ░       ░  ░         ░    ░  ░                    ░  ░
░                                   ░                                                       
"""  # noqa: W291,E501


def print_header() -> None:
    """Print the banner and the version line."""
    lines = CLAUDENETTE_ART.strip("\n").split("\n")
    for line in lines:
        console.print(Text(line, style="orange3"))

    print()
    msg = f"Claudenette version {__version__}"
    console.print(Text(f"{msg:^{BANNER_WIDTH}s}", style="italic bright_black"))
    print()
    console.print(Text("-" * BANNER_WIDTH, style="bright_black"))
    print()
