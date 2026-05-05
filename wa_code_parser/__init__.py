# wa_code_parser/__init__.py
from wa_code_parser.wa_py_parser import PARSER_INFO as _py_info
from wa_code_parser.wa_md_parser import PARSER_INFO as _md_info

# ext -> parser info
PARSER_REGISTRY: dict = {}
for _info in [_py_info, _md_info]:
    for _ext in _info["exts"]:
        PARSER_REGISTRY[_ext] = _info
