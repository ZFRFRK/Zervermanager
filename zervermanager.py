#!/usr/bin/env python3
"""Zervermanager entry point. The code lives in the zm/ package.

`zervermanager.<name>` reads and writes are forwarded to the module that owns
<name>, so existing scripts and tests keep working.
"""
import importlib
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_MODULES = [importlib.import_module("zm." + name) for name in (
    'constants', 'certs', 'webauth', 'apps', 'care', 'webfeatures', 'dryrun', 'storage', 'localssl', 'dkim', 'minecraft', 'prefs', 'auth', 'safety', 'webapi', 'core', 'ui', 'terms', 'backups', 'sitemeta', 'apache', 'nginx', 'dns', 'apache_sites', 'nginx_sites', 'proxy_sites', 'docker', 'wordpress', 'network', 'system', 'menus', 'mariadb', 'mail', 'services', 'metrics', 'terminal', 'webserver', 'netaccess', 'qrcodegen', 'cli',
)]


# Built once: a test may delete a name and later restore it in the same module.
_OWNERS = {}
for _module in _MODULES:
    for _name, _value in vars(_module).items():
        if not _name.startswith("__") and _value not in _MODULES:
            _OWNERS.setdefault(_name, _module)
_owner = _OWNERS.get


class _Forwarding(types.ModuleType):
    def __getattr__(self, name):
        module = _owner(name)
        if module is None:
            raise AttributeError(name)
        return getattr(module, name)

    def __setattr__(self, name, value):
        module = _owner(name)
        if module is None:
            super().__setattr__(name, value)
        else:
            setattr(module, name, value)

    def __delattr__(self, name):
        module = _owner(name)
        if module is None:
            super().__delattr__(name)
        else:
            delattr(module, name)


sys.modules[__name__].__class__ = _Forwarding

if __name__ == "__main__":
    from zm.cli import entry
    entry()
