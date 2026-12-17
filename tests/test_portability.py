import pytest
from pinecone.runtime.portability import validate_business_sources


@pytest.mark.parametrize('code', [
    'import ctypes', 'from winreg import OpenKey', 'import msvcrt',
    "x = node['credential_dpapi_path']", "command = ['taskkill', '/F']",
    "python = 'C:/runtime/python.exe'",
])
def test_blocks_business_os_bindings(code):
    with pytest.raises(ValueError, match='Artifact portability'):
        validate_business_sources({'entry.py': code})


def test_allows_cross_platform_libraries_and_native_library_assets():
    validate_business_sources({'entry.py': 'import psutil\nfrom py_mini_racer import MiniRacer',
                               'third_party/mini_racer.dll': b'not Python',
                               'third_party/libmini_racer.so': b'not Python'})
