import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from box import Box


@pytest.fixture
def box() -> Iterator[Box]:
    # Not tmp_path, which is too long for the name of a socket.
    with tempfile.TemporaryDirectory(prefix="gw", ignore_cleanup_errors=True) as folder:
        made = Box(Path(folder))
        yield made
        made.close()
