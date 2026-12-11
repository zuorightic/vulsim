from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.autopipe.compiler import native_root


class CompilerResourceTests(unittest.TestCase):
    def test_exporter_sees_complete_configuration_during_restage(self):
        with TemporaryDirectory() as build:
            root = native_root(build)
            config = root / 'experiments/arithmetic_dse/configs'
            installed = {path.name: path for path in config.rglob('*.json')}

            def copy_in_parts(source, destination):
                data = source.read_bytes()
                with Path(destination).open('wb') as stream:
                    stream.write(data[:1])
                    stream.flush()
                    self.assertEqual(installed[source.name].read_bytes(), data)
                    stream.write(data[1:])

            with patch('tools.autopipe.compiler.shutil.copyfile', side_effect=copy_in_parts):
                native_root(build)
