"""Born2beroot 5.2: the signature in the repository, or the VM's setup from
inside it."""


from utils.spec import TestMap

from ..libft import get_advisories as readme_advisories
from .repository import run_signature
from .vm import advisories as vm_advisories, in_vm, mapping as vm_mapping

__all__ = ['get_mapping', 'get_advisories']
PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the VM mapping inside the machine, else the repository
    mapping.
    """
    if in_vm():
        return vm_mapping()
    # "You only need to submit the expected README.md file, and a signature.txt
    # file at the root of your Git repository."
    return {
        'signature.txt': (
            'signature',
            run_signature,
            [],
            {
                'skip_precheck': True,
                'allowed_files': ['.git', 'README.md', 'signature.txt'],
                'turn_in_files': ['README.md', 'signature.txt'],
            },
        )
    }


def get_advisories() -> list[str]:
    """Return the advisories of the VM or of the repository."""
    if in_vm():
        return vm_advisories()
    return readme_advisories()


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
