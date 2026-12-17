"""Source-level gate for application-owned, cross-platform artifact code.

Callers pass only owned source files; maintained third-party packages may have
native extensions and platform implementations. No binary-suffix blacklist.
"""
import ast
import re

OS_MODULES = {"ctypes", "msvcrt", "fcntl", "winreg", "win32crypt", "win32api", "win32com", "win32process", "win32job"}
OS_COMMANDS = {"taskkill", "taskkill.exe", "schtasks", "schtasks.exe", "powershell.exe", "cmd.exe", "reg.exe"}


def source_violations(files):
    violations = []
    for name, content in sorted(files.items()):
        if not name.endswith('.py'):
            continue
        text = content.decode('utf-8-sig') if isinstance(content, bytes) else content
        tree = ast.parse(text, filename=name)
        for node in ast.walk(tree):
            reason = None
            if isinstance(node, ast.Import):
                if any(alias.name.split('.')[0] in OS_MODULES for alias in node.names):
                    reason = 'business code imports an OS-specific API'
            elif isinstance(node, ast.ImportFrom) and (node.module or '').split('.')[0] in OS_MODULES:
                reason = 'business code imports an OS-specific API'
            elif isinstance(node, (ast.Name, ast.Attribute)):
                symbol = node.id if isinstance(node, ast.Name) else node.attr
                if 'dpapi' in symbol.lower():
                    reason = 'OS-bound credential field'
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                value = node.value
                if value.lower() in OS_COMMANDS or 'rsync.exe' in value.lower() or '/cygdrive/' in value.lower():
                    reason = 'OS-specific subprocess command'
                elif re.search(r'[A-Za-z]:[\\/].*pythonw?\.exe', value, re.I):
                    reason = 'fixed Windows interpreter path'
                elif 'dpapi' in value.lower() and value not in {'.dpapi'}:
                    reason = 'OS-bound credential reference'
            if reason:
                violations.append(f'{name}:{node.lineno}: {reason}')
    return violations


def validate_business_sources(files):
    violations = source_violations(files)
    if violations:
        raise ValueError('Artifact portability check failed:\n' + '\n'.join(violations))
