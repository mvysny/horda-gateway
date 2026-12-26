import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from host import Host


@pytest.fixture
def host() -> Iterator[Host]:
    # Not tmp_path, which is too long for the name of a socket.
    with tempfile.TemporaryDirectory(prefix="gw", ignore_cleanup_errors=True) as folder:
        made = Host(Path(folder))
        yield made
        made.close()
