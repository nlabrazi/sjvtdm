import logging
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from utils import logger as logger_module


class LoggerTests(unittest.TestCase):
    def test_setup_logger_writes_to_file_and_stdout_without_duplicating_handlers(self):
        logger_name = "test_sjvtdm_dual_handler_logger"
        test_logger = logging.getLogger(logger_name)
        for handler in list(test_logger.handlers):
            test_logger.removeHandler(handler)
            handler.close()

        with TemporaryDirectory() as temp_dir:
            logs_dir = Path(temp_dir)
            with patch.object(logger_module, "LOGS_DIR", logs_dir):
                configured = logger_module.setup_logger(logger_name, "test.log")
                configured_again = logger_module.setup_logger(logger_name, "test.log")

            try:
                self.assertIs(configured, configured_again)
                self.assertFalse(configured.propagate)
                file_handlers = [
                    h for h in configured.handlers if isinstance(h, logging.FileHandler)
                ]
                stream_handlers = [
                    h
                    for h in configured.handlers
                    if type(h) is logging.StreamHandler
                ]
                self.assertEqual(len(file_handlers), 1)
                self.assertEqual(len(stream_handlers), 1)

                configured.info("Hello Sentinel")
                file_handlers[0].flush()
                content = (logs_dir / "test.log").read_text(encoding="utf-8")
                self.assertIn("[INFO]", content)
                self.assertIn("Hello Sentinel", content)
            finally:
                for handler in list(configured.handlers):
                    configured.removeHandler(handler)
                    handler.close()


if __name__ == "__main__":
    unittest.main()
