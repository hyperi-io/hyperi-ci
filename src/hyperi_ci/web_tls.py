# Project:   HyperI CI
# File:      src/hyperi_ci/web_tls.py
# Purpose:   TLS settings for the public sites hyperi-ci fetches from
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""scalo's ``public-web`` TLS profile as an ``ssl.SSLContext``."""

import functools
import ssl

from scalo.crypto import CryptoProfile
from scalo.logger import logger


@functools.cache
def web_context() -> ssl.SSLContext:
    """Return a client context on scalo's ``public-web`` profile.

    The lists are applied here because ``scalo.crypto.ssl_context`` also reads
    the config files of the directory it runs in, which are the consumer's.

    Returns:
        The context, or Python's default one where OpenSSL is older than 3.5 and
        rejects the profile. Both verify the certificate and the hostname.

    """
    lists = CryptoProfile.PUBLIC_WEB.openssl_lists()
    context = ssl.create_default_context()
    try:
        context.set_groups(lists.groups)
        context.set_server_sigalgs(lists.sigalgs)
        context.set_client_sigalgs(lists.sigalgs)
        context.set_ciphersuites(lists.tls13_ciphersuites)
        # nosemgrep: no-set-ciphers -- narrows TLS 1.2 to the profile's suites
        context.set_ciphers(lists.tls12_ciphers)
    except ssl.SSLError as exc:
        logger.info(
            f"{ssl.OPENSSL_VERSION} rejects the public-web TLS profile, "
            f"using Python's default TLS settings: {exc}"
        )
        return ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion[lists.min_protocol.replace(".", "_")]
    return context
