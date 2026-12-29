"""Pix "copia e cola" estático (BR Code do Banco Central). Sem gateway: a baixa é manual."""

import binascii
import unicodedata


def _campo(ident, valor):
    return f"{ident}{len(valor):02d}{valor}"


def _ascii(texto, tamanho):
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return sem_acento.strip()[:tamanho]


def codigo_pix(chave, nome, cidade, valor=None):
    conta = _campo("00", "br.gov.bcb.pix") + _campo("01", chave.strip())
    corpo = (
        _campo("00", "01")
        + _campo("26", conta)
        + _campo("52", "0000")
        + _campo("53", "986")  # real
        + (_campo("54", f"{valor:.2f}") if valor else "")
        + _campo("58", "BR")
        + _campo("59", _ascii(nome, 25))
        + _campo("60", _ascii(cidade, 15))
        + _campo("62", _campo("05", "***"))
        + "6304"
    )
    return corpo + f"{binascii.crc_hqx(corpo.encode(), 0xFFFF):04X}"
