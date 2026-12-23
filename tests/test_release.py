import pytest

from amini import __version__
from amini.cli import main as cli
from amini.package_cli import main as package_cli


@pytest.mark.parametrize("entrypoint", [cli, package_cli])
def test_version_commands(entrypoint, capsys):
    with pytest.raises(SystemExit) as result:
        entrypoint(["--version"])
    assert result.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_release_version():
    assert __version__ == "1.0.0"
