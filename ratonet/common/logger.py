"""Logging padronizado para todos os módulos RatoNet."""

from __future__ import annotations

import logging
import re
import sys

# C0, DEL, C1 e separadores de linha Unicode: um nome com \n forjaria linhas inteiras no log.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


class _StripControl(logging.Filter):
    """Troca caracteres de controle da mensagem (nomes vêm de cadastro anônimo) por '?'."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if _CONTROL.search(message):
            record.msg, record.args = _CONTROL.sub("?", message), ()
        return True


_strip_control = _StripControl()


def get_logger(name: str) -> logging.Logger:
    """Retorna um logger configurado com formato padronizado."""
    logger = logging.getLogger(f"ratonet.{name}")

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(
            logging.Formatter(
                "[%(asctime)s] %(levelname)-8s %(name)s | %(message)s",
                datefmt="%H:%M:%S",
            )
        )
        logger.addFilter(_strip_control)  # no logger: vale para todo handler, inclusive os do root
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)

    return logger
